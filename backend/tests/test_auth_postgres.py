from contextlib import ExitStack
from datetime import timedelta

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import func, inspect, select, update
from sqlalchemy.orm import Session

from app.auth import utcnow
from app.main import create_app
from app.models import AuthRateLimit, User, UserSession, WorkspaceItem
from app.security import token_hash, verify_password
from tests.conftest import migration_config, upgrade_database

pytestmark = pytest.mark.integration
ORIGIN = "http://localhost:5173"
PASSWORD = "integration test passphrase 42"


@pytest.fixture
def clients(postgres_engine, settings):
    upgrade_database(postgres_engine)
    with ExitStack() as stack:

        def create(client_ip="testclient", **overrides):
            config = settings.model_copy(
                update={
                    "auth_register_limit": 100,
                    "auth_login_limit": 100,
                    "auth_account_login_limit": 100,
                    **overrides,
                }
            )
            return stack.enter_context(
                TestClient(
                    create_app(config, engine=postgres_engine),
                    client=(client_ip, 50000),
                    base_url="https://testserver" if config.secure_cookies else "http://testserver",
                )
            )

        yield create


def csrf(client, origin=ORIGIN):
    response = client.get("/api/v1/auth/csrf", headers={"Origin": origin})
    assert response.status_code == 200
    return response.json()["csrf_token"]


def mutation(client, method, path, body=None, origin=ORIGIN):
    headers = {"Origin": origin, "X-CSRF-Token": csrf(client, origin)}
    return client.request(method, path, json=body, headers=headers)


def register(client, email="person@example.com", password=PASSWORD):
    return mutation(client, "POST", "/api/v1/auth/register", {"email": email, "password": password})


def test_registration_hashes_password_and_stores_only_token_digest(
    clients, postgres_engine, caplog
):
    client = clients()
    old_csrf = csrf(client)
    old_token = client.cookies.get("alc_session")
    response = register(client, " PERSON@EXAMPLE.COM ")
    assert response.status_code == 201
    assert response.json()["email"] == "person@example.com"
    assert set(response.json()) == {"id", "email"}
    raw = client.cookies.get("alc_session")
    assert raw != old_token
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "domain=" not in cookie and "max-age=43200" in cookie
    with Session(postgres_engine) as db:
        user = db.scalar(select(User))
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password(user.password_hash, PASSWORD)
        session = db.scalar(select(UserSession).where(UserSession.token_hash == token_hash(raw)))
        assert session.user_id == user.id and session.token_hash != raw
        previous = db.scalar(
            select(UserSession).where(UserSession.token_hash == token_hash(old_token))
        )
        assert previous.revoked_at is not None
        assert user.password_hash not in caplog.text
        assert session.token_hash not in caplog.text
    assert PASSWORD not in response.text + caplog.text
    assert raw not in response.text + caplog.text
    assert (
        client.post(
            "/api/v1/items",
            json={"label": "test"},
            headers={"Origin": ORIGIN, "X-CSRF-Token": old_csrf},
        ).status_code
        == 403
    )
    assert client.get("/api/v1/auth/me").json() == response.json()


def test_duplicate_normalized_account_is_not_overwritten(clients, postgres_engine):
    a, b = clients(), clients()
    assert register(a).status_code == 201
    response = register(b, " PERSON@example.com ", "another integration password")
    assert response.status_code == 409
    with Session(postgres_engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
    assert (
        mutation(
            b, "POST", "/api/v1/auth/login", {"email": "person@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "invalid", "password": PASSWORD},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 129},
        {"email": "a@example.com", "password": PASSWORD, "is_active": True},
    ],
)
def test_invalid_registration_is_sanitized(clients, payload):
    response = mutation(clients(), "POST", "/api/v1/auth/register", payload)
    assert response.status_code == 422
    assert payload["password"] not in response.text


def test_login_uses_identical_errors_for_unknown_email_and_wrong_password(clients):
    a, b = clients(), clients()
    assert register(a).status_code == 201
    wrong = mutation(
        b, "POST", "/api/v1/auth/login", {"email": "person@example.com", "password": "incorrect"}
    )
    unknown = mutation(
        b, "POST", "/api/v1/auth/login", {"email": "unknown@example.com", "password": "incorrect"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert (
        mutation(
            b, "POST", "/api/v1/auth/login", {"email": "PERSON@example.com", "password": PASSWORD}
        ).status_code
        == 200
    )
    assert b.get("/api/v1/auth/me").status_code == 200


def test_reauthentication_rotates_and_revokes_the_old_authenticated_session(clients):
    client = clients()
    assert register(client).status_code == 201
    old = client.cookies.get("alc_session")
    response = mutation(
        client, "POST", "/api/v1/auth/login", {"email": "person@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    assert client.cookies.get("alc_session") != old
    assert client.get("/api/v1/auth/me").status_code == 200
    client.cookies.clear()
    client.cookies.set("alc_session", old)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_logout_revokes_session_and_replay_is_rejected(clients, postgres_engine):
    client = clients()
    assert register(client).status_code == 201
    raw = client.cookies.get("alc_session")
    assert mutation(client, "POST", "/api/v1/auth/logout").status_code == 204
    assert not client.cookies.get("alc_session")
    client.cookies.set("alc_session", raw)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/items").status_code == 401
    with Session(postgres_engine) as db:
        assert (
            db.scalar(
                select(UserSession).where(UserSession.token_hash == token_hash(raw))
            ).revoked_at
            is not None
        )


def test_expired_session_cannot_be_restored_and_bootstrap_rotates(clients, postgres_engine):
    client = clients()
    assert register(client).status_code == 201
    raw = client.cookies.get("alc_session")
    with postgres_engine.begin() as db:
        db.execute(
            update(UserSession)
            .where(UserSession.token_hash == token_hash(raw))
            .values(expires_at=utcnow() - timedelta(seconds=1))
        )
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/items").status_code == 401
    csrf(client)
    assert client.cookies.get("alc_session") != raw


def test_persisted_session_survives_application_restart(clients):
    first = clients()
    assert register(first).status_code == 201
    second = clients()
    second.cookies.update(first.cookies)
    assert second.get("/api/v1/auth/me").json()["email"] == "person@example.com"


@pytest.mark.parametrize("origin", [None, "null", "https://attacker.example"])
def test_mutations_reject_missing_or_untrusted_origin(clients, origin):
    client = clients()
    token = csrf(client)
    headers = {"X-CSRF-Token": token, **({"Origin": origin} if origin else {})}
    response = client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "password": PASSWORD},
        headers=headers,
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "path,method,body",
    [
        ("/api/v1/auth/login", "POST", {"email": "a@example.com", "password": PASSWORD}),
        ("/api/v1/auth/register", "POST", {"email": "b@example.com", "password": PASSWORD}),
        ("/api/v1/auth/logout", "POST", None),
        ("/api/v1/items", "POST", {"label": "private"}),
    ],
)
def test_missing_csrf_header_rejected_for_all_writes(clients, path, method, body):
    client = clients()
    assert register(client, "a@example.com").status_code == 201
    assert client.request(method, path, json=body, headers={"Origin": ORIGIN}).status_code == 403


def test_csrf_tokens_are_bound_to_session_and_fetch_metadata_is_checked(clients):
    a, b = clients(), clients()
    first, second = csrf(a), csrf(b)
    assert first != second
    assert (
        a.post(
            "/api/v1/auth/register",
            json={"email": "a@example.com", "password": PASSWORD},
            headers={"Origin": ORIGIN, "X-CSRF-Token": second},
        ).status_code
        == 403
    )
    assert (
        a.post(
            "/api/v1/auth/register",
            json={"email": "a@example.com", "password": PASSWORD},
            headers={"Origin": ORIGIN, "X-CSRF-Token": first, "Sec-Fetch-Site": "cross-site"},
        ).status_code
        == 403
    )
    assert (
        a.get("/api/v1/auth/csrf", headers={"Origin": "https://attacker.example"}).status_code
        == 403
    )


def test_cross_user_read_update_delete_and_mass_assignment_are_blocked(clients, postgres_engine):
    a, b = clients(), clients()
    user_a = register(a, "a@example.com").json()
    assert register(b, "b@example.com").status_code == 201
    created = mutation(a, "POST", "/api/v1/items", {"label": "A private label"})
    assert created.status_code == 201
    item = created.json()
    path = f"/api/v1/items/{item['id']}"
    assert b.get("/api/v1/items").json() == []
    assert b.get(path).status_code == 404
    assert mutation(b, "PATCH", path, {"label": "stolen"}).status_code == 404
    assert mutation(b, "DELETE", path).status_code == 404
    assert (
        mutation(b, "POST", "/api/v1/items", {"label": "x", "owner_id": user_a["id"]}).status_code
        == 422
    )
    assert a.get(path).json()["label"] == "A private label"
    assert mutation(a, "PATCH", path, {"label": "Updated"}).json()["label"] == "Updated"
    assert mutation(a, "DELETE", path).status_code == 204
    assert a.get(path).status_code == 404
    with Session(postgres_engine) as db:
        assert db.scalar(select(func.count()).select_from(WorkspaceItem)) == 0


def test_item_patch_and_delete_also_require_csrf(clients):
    client = clients()
    assert register(client).status_code == 201
    item = mutation(client, "POST", "/api/v1/items", {"label": "private"}).json()
    path = f"/api/v1/items/{item['id']}"
    assert (
        client.patch(path, json={"label": "changed"}, headers={"Origin": ORIGIN}).status_code == 403
    )
    assert client.delete(path, headers={"Origin": ORIGIN}).status_code == 403
    assert client.get(path).json()["label"] == "private"


def test_login_rate_limit_persists_across_app_instances_and_ignores_spoofed_forwarded_ip(clients):
    first = clients(auth_login_limit=2)
    assert register(first).status_code == 201
    for _ in range(2):
        assert (
            mutation(
                first,
                "POST",
                "/api/v1/auth/login",
                {"email": "person@example.com", "password": "wrong"},
            ).status_code
            == 401
        )
    second = clients(auth_login_limit=2)
    second.cookies.update(first.cookies)
    token = csrf(second)
    response = second.post(
        "/api/v1/auth/login",
        json={"email": "person@example.com", "password": "wrong"},
        headers={"Origin": ORIGIN, "X-CSRF-Token": token, "X-Forwarded-For": "198.51.100.8"},
    )
    assert response.status_code == 429
    assert int(response.headers["retry-after"]) > 0


def test_registration_rate_limit_and_window_reset(clients, postgres_engine):
    client = clients(auth_register_limit=1)
    assert register(client, "a@example.com").status_code == 201
    assert register(client, "b@example.com").status_code == 429
    with postgres_engine.begin() as db:
        db.execute(update(AuthRateLimit).values(window_start=utcnow() - timedelta(hours=2)))
    assert register(client, "b@example.com").status_code == 201


def test_account_login_limit_is_shared_across_distinct_client_addresses(clients):
    first = clients(client_ip="198.51.100.1", auth_account_login_limit=1)
    assert register(first).status_code == 201
    assert (
        mutation(
            first,
            "POST",
            "/api/v1/auth/login",
            {"email": "person@example.com", "password": "wrong"},
        ).status_code
        == 401
    )
    second = clients(client_ip="198.51.100.2", auth_account_login_limit=1)
    second.cookies.update(first.cookies)
    response = mutation(
        second, "POST", "/api/v1/auth/login", {"email": "PERSON@example.com", "password": "wrong"}
    )
    assert response.status_code == 429


def test_bootstrap_rate_limit_covers_anonymous_session_creation(clients):
    for _ in range(2):
        assert clients(auth_bootstrap_limit=2).get("/api/v1/auth/csrf").status_code == 200
    assert clients(auth_bootstrap_limit=2).get("/api/v1/auth/csrf").status_code == 429


def test_deactivated_user_sessions_and_login_are_rejected(clients, postgres_engine):
    client = clients()
    assert register(client).status_code == 201
    with postgres_engine.begin() as db:
        db.execute(update(User).values(is_active=False))
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        mutation(
            client,
            "POST",
            "/api/v1/auth/login",
            {"email": "person@example.com", "password": PASSWORD},
        ).status_code
        == 401
    )


def test_production_cookie_flags(clients):
    client = clients(alc_environment="production", cors_origins=["https://alc.example.com"])
    response = mutation(
        client,
        "POST",
        "/api/v1/auth/register",
        {"email": "secure@example.com", "password": PASSWORD},
        origin="https://alc.example.com",
    )
    assert response.status_code == 201
    cookie = response.headers["set-cookie"].lower()
    assert cookie.startswith("__host-alc_session=")
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert "domain=" not in cookie


def test_auth_migration_can_rollback_without_removing_foundation(clients, postgres_engine):
    clients()
    with postgres_engine.begin() as connection:
        command.downgrade(migration_config(connection), "0002_enable_pgvector")
        tables = set(inspect(connection).get_table_names())
        assert "system_metadata" in tables
        assert not {"users", "user_sessions", "auth_rate_limits", "workspace_items"} & tables
    upgrade_database(postgres_engine)
    assert {"users", "user_sessions", "workspace_items"} <= set(
        inspect(postgres_engine).get_table_names()
    )


def test_login_upgrades_an_older_argon_hash(clients, postgres_engine):
    from argon2 import PasswordHasher

    from app.security import PASSWORD_HASHER

    client = clients()
    assert register(client).status_code == 201
    old = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1).hash(PASSWORD)
    with postgres_engine.begin() as connection:
        connection.execute(update(User).values(password_hash=old))
    assert (
        mutation(
            client,
            "POST",
            "/api/v1/auth/login",
            {"email": "person@example.com", "password": PASSWORD},
        ).status_code
        == 200
    )
    with Session(postgres_engine) as db:
        encoded = db.scalar(select(User.password_hash))
        assert encoded != old and not PASSWORD_HASHER.check_needs_rehash(encoded)


def test_pruning_expired_auth_metadata_preserves_users_items_and_active_sessions(
    clients, postgres_engine
):
    from app.maintenance import prune

    client = clients()
    assert register(client).status_code == 201
    assert mutation(client, "POST", "/api/v1/items", {"label": "keep this"}).status_code == 201
    with Session(postgres_engine) as db:
        db.add(UserSession(token_hash="f" * 64, expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    removed, _ = prune(postgres_engine)
    assert removed >= 1
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.get("/api/v1/items").json()[0]["label"] == "keep this"
