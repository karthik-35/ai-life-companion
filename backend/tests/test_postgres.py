import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.health import database_readiness, migration_heads
from app.main import create_app
from app.models import SystemMetadata
from tests.conftest import migration_config, upgrade_database

pytestmark = pytest.mark.integration


def test_upgrade_creates_seeded_schema(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.connect() as connection:
        assert set(inspect(connection).get_table_names()) == {
            "alembic_version",
            "system_metadata",
            "users",
            "user_sessions",
            "auth_rate_limits",
            "workspace_items",
            "conversations",
            "chat_turns",
            "messages",
        }
        assert (
            connection.scalar(
                select(SystemMetadata.value).where(SystemMetadata.key == "application")
            )
            == "ai-life-companion"
        )
        assert {
            connection.scalar(text("SELECT version_num FROM alembic_version"))
        } == migration_heads()
        row = connection.execute(select(SystemMetadata.created_at)).one()
        assert row.created_at.tzinfo is not None


def test_upgrade_is_repeatable(postgres_engine):
    upgrade_database(postgres_engine)
    upgrade_database(postgres_engine)
    assert database_readiness(postgres_engine).status == "ready"


def test_downgrade_and_reupgrade(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.begin() as connection:
        command.downgrade(migration_config(connection), "base")
        assert "system_metadata" not in inspect(connection).get_table_names()
    assert database_readiness(postgres_engine).status == "not_ready"
    upgrade_database(postgres_engine)
    assert database_readiness(postgres_engine).status == "ready"


def test_models_match_migrations(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.begin() as connection:
        command.check(migration_config(connection))


def test_data_persists_across_connections(postgres_engine):
    upgrade_database(postgres_engine)
    with Session(postgres_engine) as session:
        session.add(SystemMetadata(key="test_marker", value="durable"))
        session.commit()
    postgres_engine.dispose()
    with Session(postgres_engine) as session:
        assert session.get(SystemMetadata, "test_marker").value == "durable"


def test_api_startup_does_not_create_tables(settings, postgres_engine):
    with TestClient(create_app(settings, engine=postgres_engine)) as client:
        assert client.get("/health").status_code == 200
        response = client.get("/ready")
        assert response.status_code == 503
        assert response.json()["schema"] == "outdated"
    assert inspect(postgres_engine).get_table_names() == []


def test_api_ready_after_migration(settings, postgres_engine):
    upgrade_database(postgres_engine)
    with TestClient(create_app(settings, engine=postgres_engine)) as client:
        assert client.get("/api/v1/ready").json() == {
            "status": "ready",
            "database": "connected",
            "schema": "current",
        }
        assert client.get("/api/v1/ready").status_code == 200


def test_missing_seed_fails_readiness(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.begin() as connection:
        connection.execute(text("DELETE FROM system_metadata WHERE key = 'application'"))
    assert database_readiness(postgres_engine).schema_status == "outdated"


def test_missing_table_fails_readiness(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.begin() as connection:
        connection.execute(text("DROP TABLE system_metadata"))
    assert database_readiness(postgres_engine).schema_status == "outdated"


def test_stale_revision_fails_readiness(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = 'stale_revision'"))
    assert database_readiness(postgres_engine).status == "not_ready"


def test_pgvector_is_enabled_and_computes_distance(postgres_engine):
    upgrade_database(postgres_engine)
    with postgres_engine.connect() as connection:
        extension = connection.execute(
            text(
                "SELECT e.extversion, n.nspname AS schema_name "
                "FROM pg_catalog.pg_extension e "
                "JOIN pg_catalog.pg_namespace n ON n.oid = e.extnamespace "
                "WHERE e.extname = 'vector'"
            )
        ).one()
        assert extension.extversion
        assert extension.schema_name == "public"
        assert "public" not in connection.scalar(text("SELECT pg_catalog.current_schemas(false)"))
        assert (
            connection.scalar(
                text("SELECT pg_catalog.to_regoperator('public.<->(public.vector,public.vector)')")
            )
            is not None
        )
        # Qualifying the operand type does not qualify operator lookup. Keep the
        # isolated search_path intact and explicitly select pgvector's operator.
        assert connection.scalar(
            text("SELECT '[1,2,3]'::public.vector OPERATOR(public.<->) '[1,2,4]'::public.vector")
        ) == pytest.approx(1.0)


def test_failed_connection_recovers_without_restarting_application(settings, postgres_engine):
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError

    upgrade_database(postgres_engine)
    with TestClient(create_app(settings, engine=postgres_engine)) as client:
        assert client.get("/ready").status_code == 200
        with patch.object(
            postgres_engine,
            "connect",
            side_effect=OperationalError("connection interrupted", {}, Exception("offline")),
        ):
            assert client.get("/health").status_code == 200
            response = client.get("/ready")
            assert response.status_code == 503
            assert response.json()["database"] == "unavailable"
        assert client.get("/ready").status_code == 200
