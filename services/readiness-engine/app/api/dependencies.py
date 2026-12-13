from collections.abc import AsyncIterator
from dataclasses import dataclass
import hashlib
import time
from typing import Annotated
import uuid

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.db.session import get_session

_bearer_scheme = HTTPBearer(auto_error=False)
_ADMIN_CACHE_TTL_SECONDS = 30.0
_MAX_ADMIN_CACHE_SIZE = 256


@dataclass(frozen=True)
class AdminPrincipal:
    """Authenticated administrator identity verified through the platform auth service."""

    user_id: uuid.UUID
    email: str | None
    full_name: str | None
    role: str = "admin"


@dataclass(frozen=True)
class AuthenticatedUser:
    """Authenticated user identity verified through the platform auth service."""

    user_id: uuid.UUID
    email: str | None = None
    full_name: str | None = None
    role: str = "user"


_admin_principal_cache: dict[str, tuple[float, AdminPrincipal]] = {}


def clear_admin_cache() -> None:
    """Clear the in-memory verified admin token cache (used in unit tests)."""
    _admin_principal_cache.clear()


async def get_current_settings() -> Settings:
    return get_settings()


async def get_db_session(
    session: AsyncSession = Depends(get_session),  # noqa: B008
) -> AsyncIterator[AsyncSession]:
    yield session


async def verify_admin_token(token: str, auth_url: str) -> AdminPrincipal:
    """Validate Bearer token via Auth service /auth/me and enforce role == 'admin'."""
    cache_key = hashlib.sha256(f"{auth_url}:{token}".encode("utf-8")).hexdigest()
    now_mono = time.monotonic()
    cached = _admin_principal_cache.get(cache_key)
    if cached and now_mono < cached[0]:
        return cached[1]

    base = auth_url.rstrip("/")
    me_url = f"{base}/me" if base.endswith("/auth") else f"{base}/auth/me"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                me_url,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "AUTH_SERVICE_UNAVAILABLE",
                "message": "Administrator verification is temporarily unavailable because the authentication service could not be reached.",
            },
        ) from exc

    if response.status_code in (401, 403, 404):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not response.is_success:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "AUTH_SERVICE_ERROR",
                "message": "Authentication service returned an error while verifying administrator access.",
            },
        )

    try:
        body = response.json()
        user_id = uuid.UUID(str(body["id"]))
        role = str(body.get("role") or "").strip().lower()
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication profile",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges are required for Readiness Engine administration",
        )

    principal = AdminPrincipal(
        user_id=user_id,
        email=body.get("email"),
        full_name=body.get("full_name"),
        role="admin",
    )
    if len(_admin_principal_cache) >= _MAX_ADMIN_CACHE_SIZE:
        _admin_principal_cache.clear()
    _admin_principal_cache[cache_key] = (now_mono + _ADMIN_CACHE_TTL_SECONDS, principal)
    return principal


async def require_admin_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> AdminPrincipal:
    """Authenticate caller Bearer JWT with Auth service and require admin role."""
    if (
        not credentials
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await verify_admin_token(credentials.credentials.strip(), settings.auth_url)


async def verify_user_token(token: str, auth_url: str) -> AuthenticatedUser:
    """Validate Bearer token via Auth service /auth/me for any authenticated user."""
    base = auth_url.rstrip("/")
    me_url = f"{base}/me" if base.endswith("/auth") else f"{base}/auth/me"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                me_url,
                headers={"Authorization": f"Bearer {token}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "AUTH_SERVICE_UNAVAILABLE",
                "message": "Authentication service could not be reached.",
            },
        ) from exc

    if response.status_code in (401, 403, 404):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not response.is_success:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error_code": "AUTH_SERVICE_ERROR",
                "message": "Authentication service returned an error.",
            },
        )

    try:
        body = response.json()
        user_id = uuid.UUID(str(body["id"]))
        role = str(body.get("role") or "user").strip().lower()
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication profile",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AuthenticatedUser(
        user_id=user_id,
        email=body.get("email"),
        full_name=body.get("full_name"),
        role=role,
    )


async def require_authenticated_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    settings: Annotated[Settings, Depends(get_current_settings)],
) -> AuthenticatedUser:
    """Authenticate caller Bearer JWT with Auth service."""
    if (
        not credentials
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await verify_user_token(credentials.credentials.strip(), settings.auth_url)


def ensure_analysis_access(
    analysis_user_id: uuid.UUID,
    current_user: AuthenticatedUser,
) -> None:
    """Enforce that non-admin users can only access their own analyses."""
    if current_user.role != "admin" and analysis_user_id != current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access another student's readiness analysis",
        )
