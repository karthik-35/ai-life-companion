import logging
from pathlib import Path
from typing import Literal

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.models import SystemMetadata

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "ai-life-companion"
    version: str = __version__


class Readiness(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["connected", "unavailable"]
    schema_status: Literal["current", "outdated", "unknown"] = Field(alias="schema")


def migration_heads() -> set[str]:
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).resolve().parents[1] / "migrations")
    )
    return set(ScriptDirectory.from_config(config).get_heads())


def database_readiness(engine: Engine) -> Readiness:
    connected = False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            connected = True
            current = set(MigrationContext.configure(connection).get_current_heads())
            if current != migration_heads():
                return Readiness(status="not_ready", database="connected", schema="outdated")
            vector_enabled = connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            )
            if not vector_enabled:
                return Readiness(status="not_ready", database="connected", schema="outdated")
            # Also verify the migrated relation and seed, not only the revision stamp.
            name = connection.scalar(
                select(SystemMetadata.value).where(SystemMetadata.key == "application")
            )
            if name != "ai-life-companion":
                return Readiness(status="not_ready", database="connected", schema="outdated")
        return Readiness(status="ready", database="connected", schema="current")
    except SQLAlchemyError as exc:
        # Driver messages may contain connection details. Return and log only a safe classification.
        logger.warning("Database readiness failed (%s)", type(exc).__name__)
        return Readiness(
            status="not_ready",
            database="connected" if connected else "unavailable",
            schema="outdated" if connected else "unknown",
        )


@router.get("/health", response_model=Liveness)
def health() -> Liveness:
    """Process liveness; intentionally independent of PostgreSQL."""
    return Liveness()


@router.get("/ready", response_model=Readiness, responses={503: {"model": Readiness}})
def ready(request: Request) -> JSONResponse:
    """Readiness requires connectivity and the current migrated schema."""
    result = database_readiness(request.app.state.engine)
    return JSONResponse(
        status_code=200 if result.status == "ready" else 503,
        content=result.model_dump(by_alias=True),
        headers={"Cache-Control": "no-store"},
    )
