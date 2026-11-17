"""Dependency-free HTTP acceptance check for an already running Compose stack."""

import json
import os
from urllib.error import URLError
from urllib.request import urlopen


def main() -> None:
    frontend = os.environ.get("FRONTEND_URL", "http://localhost:5173").rstrip("/")
    backend = os.environ.get("BACKEND_URL", "http://localhost:8000").rstrip("/")
    for base in [backend, frontend]:
        for path, expected in [("/api/v1/health", "ok"), ("/api/v1/ready", "ready")]:
            with urlopen(base + path, timeout=10) as response:
                payload = json.load(response)
                if response.status != 200 or payload.get("status") != expected:
                    raise SystemExit(f"FAIL {base}{path}: unexpected health result")
            print(f"PASS {base}{path}")
    with urlopen(frontend, timeout=10) as response:
        if (
            response.status != 200
            or "<title>ALC · Your companion</title>" not in response.read().decode()
        ):
            raise SystemExit("FAIL frontend document")
    print("PASS frontend document — all five HTTP checks passed")


if __name__ == "__main__":
    try:
        main()
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit(f"FAIL smoke check: {exc}") from None
