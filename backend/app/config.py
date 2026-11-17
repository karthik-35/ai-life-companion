from ipaddress import ip_network
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    alc_environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr = SecretStr("postgresql+psycopg://alc:alc_local_dev@localhost:5434/alc")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    session_ttl_seconds: int = Field(default=43200, ge=60, le=604800)
    auth_login_limit: int = Field(default=30, ge=1, le=10000)
    auth_account_login_limit: int = Field(default=10, ge=1, le=10000)
    auth_register_limit: int = Field(default=5, ge=1, le=10000)
    auth_bootstrap_limit: int = Field(default=60, ge=1, le=10000)
    auth_trusted_proxies: list[str] = Field(default_factory=list)

    chat_default_provider: Literal["openai", "ollama", "mock"] = "ollama"
    openai_api_key: SecretStr = SecretStr("")
    openai_models: list[str] = Field(default_factory=lambda: ["gpt-4.1-mini"])
    ollama_models: list[str] = Field(default_factory=lambda: ["llama3.2"])
    ollama_base_url: str = "http://localhost:11434"
    chat_enable_mock: bool = False
    chat_timeout_seconds: int = Field(default=90, ge=1, le=180)
    chat_context_messages: int = Field(default=20, ge=2, le=100)
    chat_context_chars: int = Field(default=24000, ge=8000, le=100000)
    chat_message_max_chars: int = Field(default=8000, ge=1, le=8000)
    chat_max_output_tokens: int = Field(default=1024, ge=16, le=8192)
    chat_output_max_chars: int = Field(default=32000, ge=1, le=64000)
    chat_rate_limit: int = Field(default=20, ge=1, le=1000)
    chat_active_per_user: int = Field(default=2, ge=1, le=4)
    chat_max_conversations: int = Field(default=200, ge=1, le=1000)
    chat_max_messages: int = Field(default=1000, ge=2, le=10000)

    @field_validator("openai_models", "ollama_models")
    @classmethod
    def models(cls, values: list[str]) -> list[str]:
        import re

        if len(values) > 20 or any(
            not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,99}", v) for v in values
        ):
            raise ValueError("Models must be a bounded list of model identifiers")
        return list(dict.fromkeys(values))

    @field_validator("ollama_base_url")
    @classmethod
    def ollama_url(cls, value: str) -> str:
        from urllib.parse import urlsplit

        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in {"", "/"}
        ):
            raise ValueError("Ollama requires an HTTP(S) server origin without credentials")
        _ = parsed.port
        return value

    @model_validator(mode="after")
    def mock_configuration(self):
        if self.chat_enable_mock and self.alc_environment == "production":
            raise ValueError("Mock chat is prohibited in production")
        if self.chat_default_provider == "mock" and not self.chat_enable_mock:
            raise ValueError("Mock chat requires explicit opt-in")
        return self

    @field_validator("auth_trusted_proxies")
    @classmethod
    def trusted_proxies(cls, values: list[str]) -> list[str]:
        for value in values:
            if ip_network(value, strict=False).prefixlen == 0:
                raise ValueError("Trusted proxies must not include a default route")
        return values

    @property
    def secure_cookies(self) -> bool:
        return self.alc_environment == "production"

    @property
    def session_cookie_name(self) -> str:
        return "__Host-alc_session" if self.secure_cookies else "alc_session"

    @model_validator(mode="after")
    def production_origins(self):
        if self.secure_cookies and (
            not self.cors_origins
            or any(not origin.startswith("https://") for origin in self.cors_origins)
        ):
            raise ValueError("Production requires explicit HTTPS frontend origins")
        if self.secure_cookies and (
            "database_url" not in self.model_fields_set
            or make_url(self.database_url.get_secret_value()).password == "alc_local_dev"
        ):
            raise ValueError("Production requires explicit non-example database credentials")
        return self

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: SecretStr) -> SecretStr:
        try:
            url = make_url(value.get_secret_value())
            valid = url.drivername == "postgresql+psycopg" and bool(url.host and url.database)
        except Exception:
            valid = False
        if not valid:
            raise ValueError("DATABASE_URL must be a postgresql+psycopg URL with host and database")
        return value

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, origins: list[str]) -> list[str]:
        from urllib.parse import urlsplit

        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or "*" in origin
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("CORS_ORIGINS entries must be explicit HTTP(S) origins")
            # Accessing .port also validates a supplied port's syntax and range.
            _ = parsed.port
        return origins
