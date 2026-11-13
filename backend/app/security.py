"""Password and token primitives. No plaintext credentials or token material is logged."""

import base64
import hashlib
import hmac
import re
import secrets
from functools import lru_cache
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from email_validator import EmailNotValidError, validate_email

PASSWORD_HASHER = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, salt_len=16, type=Type.ID
)
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")
PASSWORD_WORK = BoundedSemaphore(4)


def normalize_email(value: str) -> str:
    try:
        result = validate_email(value.strip(), check_deliverability=False, allow_smtputf8=False)
    except EmailNotValidError:
        raise ValueError("Invalid email address") from None
    return result.ascii_email.casefold()


def hash_password(password: str) -> str:
    with PASSWORD_WORK:
        return PASSWORD_HASHER.hash(password)


def verify_password(encoded: str, password: str) -> bool:
    try:
        with PASSWORD_WORK:
            return PASSWORD_HASHER.verify(encoded, password)
    except (VerificationError, InvalidHashError):
        return False


@lru_cache(maxsize=1)
def dummy_password_hash() -> str:
    return hash_password(secrets.token_urlsafe(32))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def csrf_token(session_token: str) -> str:
    digest = hmac.digest(session_token.encode(), b"alc:csrf:v1", "sha256")
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def valid_csrf(session_token: str, supplied: str) -> bool:
    return bool(TOKEN_PATTERN.fullmatch(supplied)) and hmac.compare_digest(
        csrf_token(session_token), supplied
    )
