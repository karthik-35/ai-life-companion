import pytest
from pydantic import ValidationError

from app.config import Settings


def test_development_defaults_are_explicit(settings):
    assert settings.alc_environment == "test"
    assert settings.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]


def test_database_credentials_are_redacted():
    settings = Settings(
        _env_file=None, database_url="postgresql+psycopg://user:private-secret@localhost/alc"
    )
    assert "private-secret" not in repr(settings)
    assert "private-secret" not in str(settings.database_url)


@pytest.mark.parametrize("url", ["sqlite:///test.db", "postgresql://localhost/alc", "bad-url"])
def test_invalid_database_url_is_rejected(url):
    with pytest.raises(ValidationError, match="DATABASE_URL must"):
        Settings(_env_file=None, database_url=url)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.com",
        "https://example.com/path",
        "https://user:password@example.com",
        "invalid",
    ],
)
def test_invalid_cors_origin_is_rejected(origin):
    with pytest.raises(ValidationError, match="explicit HTTP"):
        Settings(_env_file=None, cors_origins=[origin])


def test_environment_variables_are_loaded(monkeypatch):
    monkeypatch.setenv("ALC_ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", '["https://alc.example.com"]')
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:secret@db/alc")
    settings = Settings(_env_file=None)
    assert settings.alc_environment == "production"
    assert settings.cors_origins == ["https://alc.example.com"]
    assert "@db/alc" in settings.database_url.get_secret_value()


def test_unknown_environment_is_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, alc_environment="typo")
