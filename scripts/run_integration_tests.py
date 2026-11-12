"""Run host PostgreSQL tests using the isolated service's resolved Compose settings."""

import json
import os
import subprocess
import sys
from pathlib import Path

from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]


def test_database_url(config: dict) -> URL:
    """Use the test service, never development DATABASE_URL or development credentials."""
    try:
        service = config["services"]["test-db"]
        environment = service["environment"]
        bindings = [
            port
            for port in service.get("ports", [])
            if int(port["target"]) == 5432 and port.get("protocol", "tcp") == "tcp"
        ]
        if len(bindings) != 1:
            raise ValueError
        binding = bindings[0]
        host = binding.get("host_ip")
        port = int(binding["published"])
        if host not in {"127.0.0.1", "::1"} or not 1 <= port <= 65535:
            raise ValueError
        return URL.create(
            "postgresql+psycopg",
            username=environment["POSTGRES_USER"],
            password=environment["POSTGRES_PASSWORD"],
            host=host,
            port=port,
            database=environment["POSTGRES_DB"],
        )
    except (KeyError, TypeError, ValueError):
        raise ValueError(
            "Expected one loopback PostgreSQL publication and isolated test settings"
        ) from None


def main(compose_command: list[str] | None = None) -> int:
    command = compose_command or ["docker", "compose"]
    result = subprocess.run(
        [*command, "--profile", "test", "config", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    url = test_database_url(json.loads(result.stdout))
    print(f"Running isolated PostgreSQL tests at {url.host}:{url.port}", flush=True)
    # The unredacted URL goes only into the child environment, never command text or logs.
    environment = {
        **os.environ,
        "TEST_DATABASE_URL": url.render_as_string(hide_password=False),
    }
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-m", "integration", "-v"],
        cwd=ROOT / "backend",
        env=environment,
        check=False,
    )
    return completed.returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:] or None))
    except (subprocess.CalledProcessError, OSError, ValueError):
        raise SystemExit(
            "Cannot resolve the isolated Compose test database; no tests were run"
        ) from None
