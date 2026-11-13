"""Prune expired authentication metadata; never deletes users or owned resources."""

from datetime import timedelta

from sqlalchemy import delete, or_
from sqlalchemy.exc import SQLAlchemyError

from app.auth import utcnow
from app.config import Settings
from app.db import create_db_engine
from app.models import AuthRateLimit, UserSession


def prune(engine) -> tuple[int, int]:
    now = utcnow()
    with engine.begin() as connection:
        sessions = connection.execute(
            delete(UserSession).where(
                or_(
                    UserSession.expires_at <= now,
                    UserSession.revoked_at <= now - timedelta(days=1),
                )
            )
        )
        limits = connection.execute(delete(AuthRateLimit).where(AuthRateLimit.expires_at <= now))
    return sessions.rowcount, limits.rowcount


if __name__ == "__main__":
    engine = create_db_engine(Settings())
    try:
        sessions, limits = prune(engine)
        print(f"Removed {sessions} expired/revoked sessions and {limits} expired rate buckets")
    except SQLAlchemyError:
        raise SystemExit("Authentication cleanup unavailable; check database access") from None
    finally:
        engine.dispose()
