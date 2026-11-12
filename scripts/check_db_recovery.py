"""Stop/restart the Compose development DB; require real API recovery without API restart."""

import json
import os
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def read(url: str) -> tuple[int, dict]:
    try:
        response = urlopen(url, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.code, json.load(response)


def require(url: str, expected: int, status: str, timeout: float = 30) -> dict:
    deadline = time.monotonic() + timeout
    while True:
        try:
            code, body = read(url)
            if code == expected and body.get("status") == status:
                return body
        except (URLError, TimeoutError):
            pass
        if time.monotonic() >= deadline:
            raise SystemExit(f"FAIL {url}: expected HTTP {expected} / {status}")
        time.sleep(0.5)


def main() -> None:
    backend = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    frontend = os.environ.get("FRONTEND_URL", "http://127.0.0.1:5173").rstrip("/")
    require(backend + "/api/v1/ready", 200, "ready")
    require(frontend + "/api/v1/ready", 200, "ready")
    try:
        subprocess.run(["docker", "compose", "stop", "db"], cwd=ROOT, check=True)
        require(backend + "/api/v1/health", 200, "ok")
        unavailable = require(backend + "/api/v1/ready", 503, "not_ready")
        if unavailable.get("database") != "unavailable":
            raise SystemExit("FAIL: readiness did not identify database unavailability")
        require(frontend + "/api/v1/ready", 503, "not_ready")
        print(
            "PASS: API stays live and direct/proxied readiness fails while DB is stopped"
        )
    finally:
        # Restore the DB even when a failure assertion raises. Never delete its volume.
        subprocess.run(
            ["docker", "compose", "up", "-d", "--wait", "db"], cwd=ROOT, check=True
        )
    require(backend + "/api/v1/ready", 200, "ready")
    require(frontend + "/api/v1/ready", 200, "ready")
    print("PASS: direct/proxied readiness recovers without restarting the API")


if __name__ == "__main__":
    try:
        main()
    except (
        subprocess.CalledProcessError,
        URLError,
        TimeoutError,
        json.JSONDecodeError,
    ) as exc:
        raise SystemExit(f"FAIL database recovery: {exc}") from None
