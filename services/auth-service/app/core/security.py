import uuid
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.config.settings import Settings

_password_hash = PasswordHash.recommended()  # Argon2id

# Verified when the email is unknown, so a failed login takes the same time either way.
_DUMMY_HASH = _password_hash.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _password_hash.verify(password, _DUMMY_HASH)
        return False
    return _password_hash.verify(password, password_hash)


def create_access_token(user_id: uuid.UUID, settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def read_access_token(token: str, settings: Settings) -> uuid.UUID | None:
    """Return the user ID in a valid, unexpired token, or None."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if "purpose" in payload:  # a password-reset link is never a login
            return None
        return uuid.UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


# ---------------------------------------------------------------- password reset links
_RESET = "password_reset"


def _hash_fingerprint(password_hash: str) -> str:
    """Ties a reset link to the current password: once the password changes, the link stops working."""
    import hashlib
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def create_password_reset_token(user_id: uuid.UUID, password_hash: str, settings: Settings) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "purpose": _RESET,
        "pwf": _hash_fingerprint(password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=settings.password_reset_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def read_password_reset_token(token: str, settings: Settings) -> tuple[uuid.UUID, str] | None:
    """(user id, password fingerprint) from a valid, unexpired reset token, or None."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        if payload.get("purpose") != _RESET:
            return None
        return uuid.UUID(payload["sub"]), str(payload["pwf"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        return None


def reset_token_matches(password_hash: str, fingerprint: str) -> bool:
    import hmac
    return hmac.compare_digest(_hash_fingerprint(password_hash), fingerprint)
