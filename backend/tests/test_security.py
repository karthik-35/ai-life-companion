from types import SimpleNamespace

import pytest
from argon2 import Type, extract_parameters
from pydantic import ValidationError

from app.auth import Identity, Registration, csrf_identity
from app.config import Settings
from app.security import (
    csrf_token,
    hash_password,
    new_token,
    normalize_email,
    token_hash,
    valid_csrf,
    verify_password,
)


@pytest.mark.parametrize(
    "email, expected",
    [
        ("  PERSON@Example.COM  ", "person@example.com"),
        ("person@bücher.de", "person@xn--bcher-kva.de"),
    ],
)
def test_email_is_canonical(email, expected):
    assert normalize_email(email) == expected


@pytest.mark.parametrize(
    "email", ["invalid", "Name <person@example.com>", "person@", "a\nb@example.com"]
)
def test_email_validation_rejects_invalid_identifiers(email):
    with pytest.raises(ValueError):
        normalize_email(email)


def test_argon2id_parameters_salts_and_verification():
    first = hash_password("a test password with spaces")
    second = hash_password("a test password with spaces")
    parameters = extract_parameters(first)
    assert parameters.type is Type.ID
    assert parameters.memory_cost == 65536 and parameters.time_cost == 3
    assert parameters.parallelism == 2
    assert parameters.hash_len == 32 and parameters.salt_len == 16
    assert first != second
    assert verify_password(first, "a test password with spaces")
    assert not verify_password(first, "incorrect test password")
    assert not verify_password("invalid hash", "any password")


def test_token_hash_and_csrf_domain_separation():
    raw, other = new_token(), new_token()
    assert len(raw) == len(other) == 43 and raw != other
    assert len(token_hash(raw)) == 64 and raw not in token_hash(raw)
    csrf = csrf_token(raw)
    assert csrf != raw and csrf != token_hash(raw)
    assert valid_csrf(raw, csrf)
    assert not valid_csrf(other, csrf)
    assert not valid_csrf(raw, "")
    assert not valid_csrf(raw, "x" * 10000)
    assert raw not in repr(Identity(SimpleNamespace(), None, raw))


@pytest.mark.parametrize("password", ["short", "x" * 14, "x" * 129])
def test_registration_password_bounds(password):
    with pytest.raises(ValidationError):
        Registration(email="user@example.com", password=password)


def test_credentials_repr_redacts_password():
    body = Registration(email="person@example.com", password="private test password")
    assert "private test password" not in repr(body)


def test_production_cookies_and_origin_configuration():
    settings = Settings(
        _env_file=None,
        alc_environment="production",
        cors_origins=["https://alc.example.com"],
        database_url="postgresql+psycopg://test:non-example@db/alc",
    )
    assert settings.secure_cookies
    assert settings.session_cookie_name == "__Host-alc_session"
    with pytest.raises(ValidationError, match="HTTPS"):
        Settings(
            _env_file=None, alc_environment="production", cors_origins=["http://localhost:5173"]
        )


@pytest.mark.parametrize("path", ["/api/v1/auth/me", "/api/v1/items"])
def test_protected_reads_require_authentication_without_opening_database(client, path):
    from unittest.mock import patch

    with patch.object(client.app.state.engine, "connect") as connection:
        response = client.get(path)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "authentication_required"
    assert response.headers["cache-control"] == "no-store"
    connection.assert_not_called()


@pytest.mark.parametrize("origin", [None, "https://attacker.example", "null"])
def test_untrusted_state_change_rejected_before_database_access(client, origin):
    from unittest.mock import patch

    headers = {"Origin": origin} if origin else {}
    with patch.object(client.app.state.engine, "connect") as connection:
        response = client.post(
            "/api/v1/auth/login",
            json={"email": "u@example.com", "password": "anything"},
            headers=headers,
        )
    assert response.status_code == 403
    connection.assert_not_called()


def test_invalid_password_never_appears_in_validation_response_or_logs(client, caplog):
    client.app.dependency_overrides[csrf_identity] = lambda: None
    try:
        response = client.post(
            "/api/v1/auth/register", json={"email": "u@example.com", "password": "secret"}
        )
    finally:
        client.app.dependency_overrides.clear()
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "secret" not in response.text + caplog.text


@pytest.mark.parametrize(
    "trusted, source, forwarded, expected",
    [
        ([], "10.0.0.2", "198.51.100.8", "10.0.0.2"),
        (["10.0.0.2/32"], "10.0.0.2", "198.51.100.8", "198.51.100.8"),
        (["10.0.0.0/24"], "10.0.0.2", "198.51.100.8, 10.0.0.3", "198.51.100.8"),
        (["10.0.0.2/32"], "10.0.0.2", "invalid", "10.0.0.2"),
    ],
)
def test_only_explicitly_trusted_proxies_can_supply_client_addresses(
    trusted, source, forwarded, expected
):
    from starlette.requests import Request

    from app.auth import client_address

    settings = Settings(_env_file=None, auth_trusted_proxies=trusted)
    request = Request(
        {
            "type": "http",
            "client": (source, 1234),
            "headers": [(b"x-forwarded-for", forwarded.encode())],
            "app": SimpleNamespace(state=SimpleNamespace(settings=settings)),
        }
    )
    assert client_address(request) == expected


@pytest.mark.parametrize("network", ["0.0.0.0/0", "::/0", "not-a-network"])
def test_proxy_allowlist_rejects_unsafe_or_invalid_networks(network):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, auth_trusted_proxies=[network])


def test_production_rejects_example_or_implicit_database_credentials():
    with pytest.raises(ValidationError, match="database credentials"):
        Settings(
            _env_file=None, alc_environment="production", cors_origins=["https://alc.example.com"]
        )


def test_cross_site_csrf_bootstrap_is_rejected_without_database_access(client):
    from unittest.mock import patch

    with patch.object(client.app.state.engine, "connect") as connection:
        response = client.get("/api/v1/auth/csrf", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 403
    connection.assert_not_called()


def test_password_work_has_bounded_concurrency(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Lock
    from time import sleep

    from app import security

    active = peak = 0
    lock = Lock()

    def work(_password):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        sleep(0.01)
        with lock:
            active -= 1
        return "test encoded value"

    monkeypatch.setattr(security, "PASSWORD_HASHER", SimpleNamespace(hash=work))
    with ThreadPoolExecutor(max_workers=12) as pool:
        assert len(list(pool.map(security.hash_password, ["test"] * 12))) == 12
    assert 1 < peak <= 4


def test_configuration_validation_does_not_print_database_credentials():
    with pytest.raises(ValidationError) as error:
        Settings(
            _env_file=None,
            alc_environment="production",
            cors_origins=["http://localhost:5173"],
            database_url="postgresql+psycopg://user:private-validation-secret@db/alc",
        )
    assert "private-validation-secret" not in str(error.value)
