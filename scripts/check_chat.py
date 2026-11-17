"""Run real-browser mock chat acceptance using only a disposable test-DB schema."""

import json
import os
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from run_integration_tests import test_database_url


def serve():
    import uvicorn
    from app.config import Settings
    from app.main import create_app
    from sqlalchemy import create_engine

    schema = os.environ["ALC_CHAT_TEST_SCHEMA"]
    if not schema.startswith("alc_chat_test_") or not schema.replace("_", "").isalnum():
        raise ValueError("Invalid test schema")
    settings = Settings(
        _env_file=None,
        alc_environment="test",
        database_url=os.environ["TEST_DATABASE_URL"],
        cors_origins=[os.environ["ALC_CHAT_UI_URL"]],
        chat_enable_mock=True,
        chat_default_provider="mock",
        openai_api_key="",
        auth_register_limit=100,
    )
    engine = create_engine(
        settings.database_url.get_secret_value(),
        hide_parameters=True,
        connect_args={"options": f"-c search_path={schema}"},
    )
    try:
        uvicorn.run(
            create_app(settings, engine=engine),
            host="127.0.0.1",
            port=int(os.environ["ALC_CHAT_API_PORT"]),
            access_log=False,
            log_level="warning",
        )
    finally:
        engine.dispose()


def wait_for(url, process):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Chat acceptance server exited before readiness")
        try:
            with urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (URLError, OSError):
            time.sleep(0.1)
    raise RuntimeError("Chat acceptance server did not become ready")


def main():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine
    from sqlalchemy.pool import NullPool

    resolved = subprocess.run(
        ["docker", "compose", "--profile", "test", "config", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    url = test_database_url(json.loads(resolved.stdout)).render_as_string(
        hide_password=False
    )
    schema = "alc_chat_test_" + uuid4().hex
    api_port = int(os.environ.get("CHAT_TEST_API_PORT", "8002"))
    ui_port = int(os.environ.get("CHAT_TEST_UI_PORT", "5175"))
    for port in (api_port, ui_port):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    api_url, ui_url = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{ui_port}"
    admin = create_engine(url, poolclass=NullPool, hide_parameters=True)
    engine = create_engine(
        url,
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"options": f"-c search_path={schema}"},
    )
    processes = []
    try:
        with admin.begin() as db:
            db.exec_driver_sql(f'CREATE SCHEMA "{schema}"')
        with engine.begin() as db:
            config = Config(str(ROOT / "backend/alembic.ini"))
            config.attributes["connection"] = db
            command.upgrade(config, "head")
        environment = {
            **os.environ,
            "TEST_DATABASE_URL": url,
            "ALC_CHAT_TEST_SCHEMA": schema,
            "ALC_CHAT_API_PORT": str(api_port),
            "ALC_CHAT_UI_URL": ui_url,
            "API_PROXY_TARGET": api_url,
            "CHAT_TEST_URL": ui_url,
        }
        log_dir = ROOT / ".local/validation"
        log_dir.mkdir(parents=True, exist_ok=True)
        with ExitStack() as log_stack:
            for name, args, cwd in [
                (
                    "api",
                    [sys.executable, str(Path(__file__).resolve()), "--serve"],
                    ROOT,
                ),
                (
                    "vite",
                    [
                        "npm",
                        "run",
                        "dev",
                        "--",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(ui_port),
                    ],
                    ROOT / "frontend",
                ),
            ]:
                path = log_dir / f"chat-{name}.log"
                log = log_stack.enter_context(path.open("w"))
                path.chmod(0o600)
                processes.append(
                    subprocess.Popen(
                        args,
                        cwd=cwd,
                        env=environment,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                )
            wait_for(api_url + "/ready", processes[0])
            wait_for(ui_url, processes[1])
            print(
                "Running deterministic browser chat acceptance against isolated PostgreSQL",
                flush=True,
            )
            subprocess.run(
                ["npm", "run", "test:chat"],
                cwd=ROOT / "frontend",
                env=environment,
                check=True,
            )
    finally:
        import signal

        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=5)
        engine.dispose()
        try:
            with admin.begin() as db:
                db.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        finally:
            admin.dispose()


if __name__ == "__main__":
    if "--serve" in sys.argv:
        serve()
    else:
        try:
            main()
        except (
            OSError,
            ValueError,
            RuntimeError,
            subprocess.CalledProcessError,
        ) as exc:
            raise SystemExit(
                f"Chat acceptance failed ({type(exc).__name__}); inspect ignored .local/validation/chat-*.log"
            ) from None
