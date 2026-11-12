import importlib.util
import json
import subprocess
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

spec = importlib.util.spec_from_file_location(
    "alc_integration_runner",
    Path(__file__).resolve().parents[1] / "run_integration_tests.py",
)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.fixture
def compose_config():
    return {
        "services": {
            "db": {
                "ports": [{"host_ip": "127.0.0.1", "published": "5434", "target": 5432}]
            },
            "test-db": {
                "environment": {
                    "POSTGRES_USER": "test_runner",
                    "POSTGRES_PASSWORD": "example:@/ test secret",
                    "POSTGRES_DB": "isolated_test",
                },
                "ports": [
                    {"host_ip": "127.0.0.1", "published": "5435", "target": 5432}
                ],
            },
        }
    }


def test_uses_isolated_service_publication_and_credentials(compose_config):
    url = runner.test_database_url(compose_config)
    assert (url.host, url.port, url.database) == ("127.0.0.1", 5435, "isolated_test")
    assert url.username == "test_runner"
    assert "example:" not in str(url)


def test_port_override_follows_resolved_compose_mapping(compose_config):
    compose_config["services"]["test-db"]["ports"][0]["published"] = "55435"
    assert runner.test_database_url(compose_config).port == 55435


def test_credential_characters_round_trip_without_changing_connection(compose_config):
    url = runner.test_database_url(compose_config)
    decoded = make_url(url.render_as_string(hide_password=False))
    assert (
        decoded.password
        == compose_config["services"]["test-db"]["environment"]["POSTGRES_PASSWORD"]
    )


@pytest.mark.parametrize(
    "bindings",
    [
        [],
        [{"target": 5432}],
        [{"host_ip": "0.0.0.0", "published": "5435", "target": 5432}],
    ],
)
def test_invalid_publication_fails_before_tests_start(compose_config, bindings):
    compose_config["services"]["test-db"]["ports"] = bindings
    with pytest.raises(ValueError, match="isolated test settings"):
        runner.test_database_url(compose_config)


def test_missing_test_service_never_falls_back_to_development(compose_config):
    del compose_config["services"]["test-db"]
    with pytest.raises(ValueError, match="isolated test settings"):
        runner.test_database_url(compose_config)


def test_runner_passes_test_url_via_child_environment_only(
    monkeypatch, capsys, compose_config
):
    monkeypatch.setenv(
        "TEST_DATABASE_URL", "postgresql+psycopg://ignored@localhost:5434/production"
    )
    calls = []

    def run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                arguments, 0, json.dumps(compose_config), ""
            )
        return subprocess.CompletedProcess(arguments, 0)

    monkeypatch.setattr(runner.subprocess, "run", run)
    assert runner.main(["docker", "compose", "--env-file", ".env"]) == 0
    assert calls[0][0][:4] == ["docker", "compose", "--env-file", ".env"]
    test_url = make_url(calls[1][1]["env"]["TEST_DATABASE_URL"])
    assert test_url.port == 5435 and test_url.database == "isolated_test"
    assert calls[1][0] == [
        runner.sys.executable,
        "-m",
        "pytest",
        "-m",
        "integration",
        "-v",
    ]
    assert test_url.password not in capsys.readouterr().out
