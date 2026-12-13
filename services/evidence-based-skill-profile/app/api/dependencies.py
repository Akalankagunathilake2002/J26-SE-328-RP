from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated
import uuid

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.db.session import get_session

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Authenticated student identity verified through the platform auth service."""

    user_id: uuid.UUID
    email: str | None = None
    full_name: str | None = None
    role: str = "user"


def get_current_settings() -> Settings:
    return get_settings()


async def get_db_session(
    session: AsyncSession = Depends(get_session),
) -> AsyncIterator[AsyncSession]:
    yield session


async def verify_user_token(token: str, auth_url: str) -> AuthenticatedUser:
    """Validate Bearer token via Auth service /auth/me and return the authenticated user."""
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
            detail="Authentication service is temporarily unavailable.",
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
            detail="Authentication service returned an unexpected error.",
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
    """Require a valid Bearer token from the platform auth service."""
    if not credentials or credentials.scheme.lower() != "bearer" or not credentials.credentials.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await verify_user_token(credentials.credentials.strip(), settings.auth_url)


def ensure_profile_ownership(
    requested_user_id: uuid.UUID,
    current_user: AuthenticatedUser,
) -> None:
    """Ensure the authenticated user owns the requested student profile."""
    if current_user.user_id != requested_user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to update another student's profile",
        )
