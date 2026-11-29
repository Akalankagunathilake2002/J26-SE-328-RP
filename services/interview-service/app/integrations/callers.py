"""Who is calling, and what C01 says about their applications. Both forward the caller's own token, so
the auth service and C01 make the access decisions (a company sees only applications to its own jobs)."""
from dataclasses import dataclass
from typing import Optional

import httpx
from fastapi import Header, HTTPException

from app.core.config import settings


@dataclass
class Caller:
    id: str
    full_name: str
    email: str
    role: str
    token: str


def _bearer(authorization: Optional[str]) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Log in to do this.")
    return authorization.split(" ", 1)[1].strip()


async def current_caller(authorization: Optional[str] = Header(default=None)) -> Caller:
    token = _bearer(authorization)
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.get(f"{settings.AUTH_URL.rstrip('/')}/auth/me", headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="The sign-in service is unreachable. Try again shortly.")
    if res.status_code != 200:
        raise HTTPException(status_code=401, detail="Your session has ended. Log in again.")
    me = res.json()
    return Caller(id=str(me["id"]), full_name=me["full_name"], email=me["email"], role=me.get("role", "user"), token=token)


async def c01_get(path: str, caller: Caller) -> dict:
    """GET a C01 company endpoint as the caller (raises 404/403 the way C01 answers)."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            res = await client.get(f"{settings.JOB_MARKET_URL.rstrip('/')}/jobs{path}",
                                   headers={"Authorization": f"Bearer {caller.token}"})
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="The jobs service is unreachable. Try again shortly.")
    if res.status_code == 404:
        raise HTTPException(status_code=404, detail="That application wasn't found in your company's applicants.")
    if res.status_code in (401, 403):
        raise HTTPException(status_code=403, detail="Only the company that received the application can do this.")
    if res.status_code != 200:
        raise HTTPException(status_code=502, detail="The jobs service couldn't answer. Try again shortly.")
    return res.json()
