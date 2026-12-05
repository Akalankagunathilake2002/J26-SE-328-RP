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
class AdminPrincipal:
    """Authenticated administrator identity verified through the platform auth service."""

    user_id: uuid.UUID
    email: str | None
    full_name: str | None
    role: str = "admin"


async def get_current_settings() -> Settings:
    return get_settings()


async def get_db_session(
    session: AsyncSession = Depends(get_session),  # noqa: B008
) -> AsyncIterator[AsyncSession]:
    yield session


async def verify_admin_token(token: str, auth_url: str) -> AdminPrincipal:
    """Validate Bearer token via Auth service /auth/me and enforce role == 'admin'."""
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
            detail="Authentication service unavailable",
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
            detail="Authentication service error",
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
            detail="Admin privileges are required to synchronize industry profiles",
        )

    return AdminPrincipal(
        user_id=user_id,
        email=body.get("email"),
        full_name=body.get("full_name"),
        role="admin",
    )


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
