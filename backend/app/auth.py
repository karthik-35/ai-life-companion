from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address, ip_network
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator
from sqlalchemy import case, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import APIError
from app.models import AuthRateLimit, User, UserSession
from app.security import (
    PASSWORD_HASHER,
    TOKEN_PATTERN,
    csrf_token,
    dummy_password_hash,
    hash_password,
    new_token,
    normalize_email,
    token_hash,
    valid_csrf,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["authentication"])


def utcnow() -> datetime:
    return datetime.now(UTC)


def get_db(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine, expire_on_commit=False) as session:
        yield session


DB = Annotated[Session, Depends(get_db)]


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def email_address(cls, value: str) -> str:
        return normalize_email(value)


class Registration(Credentials):
    password: SecretStr = Field(min_length=15, max_length=128)


class PublicUser(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str


@dataclass
class Identity:
    row: UserSession
    user: User | None
    raw_token: str = field(repr=False)


def identity(request: Request, db: Session) -> Identity | None:
    raw = request.cookies.get(request.app.state.settings.session_cookie_name, "")
    if not TOKEN_PATTERN.fullmatch(raw):
        return None
    row = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash(raw),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utcnow(),
        )
    )
    if row is None:
        return None
    user = db.get(User, row.user_id) if row.user_id else None
    if row.user_id and (user is None or not user.is_active):
        return None
    return Identity(row, user, raw)


def require_origin(request: Request) -> None:
    if request.headers.get("origin") not in request.app.state.settings.cors_origins:
        raise APIError(403, "csrf_failed", "Request could not be verified")
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise APIError(403, "csrf_failed", "Request could not be verified")


def csrf_identity(request: Request, db: DB) -> Identity:
    require_origin(request)
    context = identity(request, db)
    if context is None or not valid_csrf(
        context.raw_token, request.headers.get("x-csrf-token", "")
    ):
        raise APIError(403, "csrf_failed", "Request could not be verified")
    return context


CSRFIdentity = Annotated[Identity, Depends(csrf_identity)]


def current_user(request: Request, db: DB) -> User:
    context = identity(request, db)
    if context is None or context.user is None:
        raise APIError(401, "authentication_required", "Sign in to continue")
    return context.user


CurrentUser = Annotated[User, Depends(current_user)]


def client_address(request: Request) -> str:
    address = request.client.host if request.client else "unknown"
    networks = [
        ip_network(value, strict=False) for value in request.app.state.settings.auth_trusted_proxies
    ]
    try:
        direct = ip_address(address)
        if not any(direct in network for network in networks):
            return address
        chain = [
            ip_address(value.strip())
            for value in request.headers.get("x-forwarded-for", "").split(",")
        ]
        for candidate in reversed(chain):
            if not any(candidate in network for network in networks):
                return str(candidate)
    except ValueError:
        pass
    return address


def check_rate(request: Request, db: Session, operation: str, email: str | None = None) -> None:
    settings = request.app.state.settings
    address = client_address(request)
    if operation == "register":
        window, limit = 3600, settings.auth_register_limit
    elif operation == "login":
        window, limit = 300, settings.auth_login_limit
    else:
        window, limit = 300, settings.auth_bootstrap_limit
    subjects = [(f"{operation}:ip:{address}", limit)]
    if email is not None:
        subjects.append(
            (
                f"{operation}:email:{email}",
                settings.auth_account_login_limit if operation == "login" else limit,
            )
        )
    now = utcnow()
    start = datetime.fromtimestamp(int(now.timestamp()) // window * window, UTC)
    end = start + timedelta(seconds=window)
    exceeded = False
    # Commit counters before any account/session mutation so failed attempts stay
    # counted, using the existing connection to avoid pool starvation under load.
    if db.new or db.dirty or db.deleted:
        raise RuntimeError("Rate limiting must precede state changes")
    for subject, maximum in subjects:
        statement = (
            insert(AuthRateLimit)
            .values(bucket_key=token_hash(subject), window_start=start, attempts=1, expires_at=end)
            .on_conflict_do_update(
                index_elements=[AuthRateLimit.bucket_key],
                set_={
                    "attempts": case(
                        (AuthRateLimit.window_start == start, AuthRateLimit.attempts + 1), else_=1
                    ),
                    "window_start": start,
                    "expires_at": end,
                },
            )
            .returning(AuthRateLimit.attempts)
        )
        exceeded |= db.scalar(statement) > maximum
    db.commit()
    if exceeded:
        raise APIError(
            429,
            "rate_limited",
            "Too many attempts. Try again later.",
            {"Retry-After": str(max(1, int((end - now).total_seconds())))},
        )


def issue_session(
    request: Request,
    response: Response,
    db: Session,
    user: User | None,
    previous: Identity | None = None,
) -> str:
    if previous:
        previous.row.revoked_at = utcnow()
    raw = new_token()
    lifetime = request.app.state.settings.session_ttl_seconds if user else 900
    expiry = utcnow() + timedelta(seconds=lifetime)
    db.add(
        UserSession(
            token_hash=token_hash(raw), user_id=user.id if user else None, expires_at=expiry
        )
    )
    db.commit()
    settings = request.app.state.settings
    response.set_cookie(
        settings.session_cookie_name,
        raw,
        max_age=lifetime,
        expires=expiry,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
    return raw


@router.get("/csrf")
def csrf(request: Request, response: Response, db: DB) -> dict[str, str]:
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise APIError(403, "csrf_failed", "Request could not be verified")
    if request.headers.get("origin") is not None:
        require_origin(request)
    context = identity(request, db)
    if context:
        raw = context.raw_token
    else:
        check_rate(request, db, "bootstrap")
        raw = issue_session(request, response, db, None)
    return {"csrf_token": csrf_token(raw)}


@router.post("/register", response_model=PublicUser, status_code=201)
def register(
    body: Registration, request: Request, response: Response, db: DB, context: CSRFIdentity
) -> User:
    check_rate(request, db, "register", body.email)
    user = User(email=body.email, password_hash=hash_password(body.password.get_secret_value()))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise APIError(
            409, "registration_failed", "Unable to register with those details"
        ) from None
    issue_session(request, response, db, user, context)
    return user


@router.post("/login", response_model=PublicUser)
def login(
    body: Credentials, request: Request, response: Response, db: DB, context: CSRFIdentity
) -> User:
    check_rate(request, db, "login", body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    encoded = user.password_hash if user else dummy_password_hash()
    password = body.password.get_secret_value()
    valid = verify_password(encoded, password)
    if not valid or user is None or not user.is_active:
        raise APIError(401, "invalid_credentials", "Invalid email or password")
    if PASSWORD_HASHER.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    issue_session(request, response, db, user, context)
    return user


@router.post("/logout", status_code=204)
def logout(
    request: Request, response: Response, db: DB, context: CSRFIdentity, user: CurrentUser
) -> None:
    context.row.revoked_at = utcnow()
    db.commit()
    settings = request.app.state.settings
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )


@router.get("/me", response_model=PublicUser)
def me(user: CurrentUser) -> User:
    return user
