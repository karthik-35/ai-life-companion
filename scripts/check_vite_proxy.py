"""Verify the real Vite development proxy against an already running FastAPI API."""

import json
import os
import signal
import subprocess
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from smoke_auth import check_auth

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    port = int(os.environ.get("VITE_TEST_PORT", "5174"))
    backend = os.environ.get("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
    base = f"http://127.0.0.1:{port}"
    logs = ROOT / ".local/validation"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "vite-proxy.log").open("w") as output:
        process = subprocess.Popen(
            ["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", str(port)],
            cwd=ROOT / "frontend",
            env={**os.environ, "API_PROXY_TARGET": backend},
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 30
            while True:
                if process.poll() is not None:
                    raise SystemExit(
                        "Vite exited before readiness; inspect .local/validation/vite-proxy.log"
                    )
                try:
                    with urlopen(base, timeout=2) as response:
                        document = response.read().decode()
                        if (
                            "/src/main.tsx" in document
                            and "ALC · Your companion" in document
                        ):
                            break
                except URLError:
                    pass
                if time.monotonic() >= deadline:
                    raise SystemExit(
                        "Vite startup timed out; inspect .local/validation/vite-proxy.log"
                    )
                time.sleep(0.2)
            for path, expected in [
                ("/api/v1/health", "ok"),
                ("/api/v1/ready", "ready"),
            ]:
                with urlopen(base + path, timeout=10) as response:
                    payload = json.load(response)
                    if response.status != 200 or payload.get("status") != expected:
                        raise SystemExit(f"FAIL Vite proxy {path}")
                print(f"PASS Vite proxy {path}")
            check_auth(
                base,
                os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/"),
            )
            if process.poll() is not None:
                raise SystemExit("Vite exited during proxy validation")
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)


if __name__ == "__main__":
    try:
        main()
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit(f"FAIL Vite proxy: {exc}") from None
