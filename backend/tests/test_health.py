from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.health import Readiness, database_readiness
from app.main import create_app


@pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
def test_liveness_does_not_open_database_connection(client, path):
    with patch.object(client.app.state.engine, "connect") as connect:
        response = client.get(path)
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "ai-life-companion", "version": "0.1.0"}
    connect.assert_not_called()


@pytest.mark.parametrize("path", ["/ready", "/api/v1/ready"])
def test_ready_returns_current_database_status(client, path):
    with patch("app.health.database_readiness") as check:
        check.return_value = Readiness(status="ready", database="connected", schema="current")
        response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"status": "ready", "database": "connected", "schema": "current"}


def test_unavailable_database_returns_503_without_credentials(client, caplog):
    engine = MagicMock()
    engine.connect.side_effect = OperationalError(
        "postgresql://user:super-secret@db/alc", {}, Exception("private-error")
    )
    result = database_readiness(engine)
    assert result == Readiness(status="not_ready", database="unavailable", schema="unknown")
    assert "super-secret" not in caplog.text
    assert "private-error" not in caplog.text
    with patch("app.health.database_readiness", return_value=result):
        response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert "super-secret" not in response.text


def test_outdated_schema_returns_503(client):
    result = Readiness(status="not_ready", database="connected", schema="outdated")
    with patch("app.health.database_readiness", return_value=result):
        response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["schema"] == "outdated"


def test_cors_accepts_configured_origin(client):
    response = client.options(
        "/api/v1/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-credentials" not in response.headers


def test_cors_rejects_unconfigured_origin(client):
    response = client.options(
        "/api/v1/health",
        headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers


def test_request_id_is_generated_and_exposed(client):
    response = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert str(UUID(response.headers["x-request-id"])) == response.headers["x-request-id"]
    assert "X-Request-ID" in response.headers["access-control-expose-headers"]
    assert response.headers["x-content-type-options"] == "nosniff"


def test_valid_request_id_is_preserved(client):
    request_id = str(uuid4())
    assert (
        client.get("/health", headers={"X-Request-ID": request_id}).headers["x-request-id"]
        == request_id
    )


def test_invalid_request_id_is_replaced(client):
    response = client.get("/health", headers={"X-Request-ID": "unsafe-input"})
    UUID(response.headers["x-request-id"])
    assert response.headers["x-request-id"] != "unsafe-input"


def test_not_found_uses_error_envelope(client):
    response = client.get("/missing")
    assert response.status_code == 404
    assert response.json() == {"error": {"code": "http_404", "message": "Not Found"}}
    assert response.headers["x-request-id"]


def test_unexpected_error_is_sanitized(settings, caplog):
    app = create_app(settings)

    @app.get("/test-error")
    def test_error():
        raise RuntimeError("private-stack-details")

    with TestClient(app) as client:
        response = client.get("/test-error", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "private-stack-details" not in response.text + caplog.text


def test_openapi_documents_versioned_health_contract(client):
    response = client.get("/openapi.json")
    assert response.status_code == 200
    paths = response.json()["paths"]
    assert set(paths) == {
        "/api/v1/health",
        "/api/v1/ready",
        "/api/v1/auth/csrf",
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/logout",
        "/api/v1/auth/me",
        "/api/v1/items",
        "/api/v1/items/{item_id}",
        "/api/v1/conversations",
        "/api/v1/conversations/providers",
        "/api/v1/conversations/{conversation_id}",
        "/api/v1/conversations/{conversation_id}/messages",
    }
    assert "503" in paths["/api/v1/ready"]["get"]["responses"]


def test_application_disposes_owned_engine(settings):
    engine = MagicMock()
    with patch("app.main.create_db_engine", return_value=engine):
        with TestClient(create_app(settings)):
            engine.dispose.assert_not_called()
    engine.dispose.assert_called_once()


def test_application_preserves_injected_engine(settings):
    engine = MagicMock()
    with TestClient(create_app(settings, engine=engine)):
        pass
    engine.dispose.assert_not_called()
