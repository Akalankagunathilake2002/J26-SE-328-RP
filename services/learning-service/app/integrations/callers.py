"""Who is calling (from their login token, checked with the auth service) and C03's readiness analyses,
fetched with that same token so C03 decides who may read which analysis."""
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


async def current_caller(authorization: Optional[str] = Header(default=None)) -> Caller:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Log in to do this.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            res = await client.get(f"{settings.AUTH_URL.rstrip('/')}/auth/me", headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="The sign-in service is unreachable. Try again shortly.")
    if res.status_code != 200:
        raise HTTPException(status_code=401, detail="Your session has ended. Log in again.")
    me = res.json()
    return Caller(id=str(me["id"]), full_name=me["full_name"], email=me["email"], role=me.get("role", "user"), token=token)


def own_student(student_id: str, caller: Caller) -> str:
    """A student id from a URL: the caller's own, or anyone's for an admin."""
    if student_id != caller.id and caller.role != "admin":
        raise HTTPException(status_code=403, detail="You can only see your own learning progress.")
    return student_id


async def readiness_analysis(analysis_id: str, caller: Caller) -> dict:
    """C03's learning payload for one analysis (GET /readiness/analyses/{id}/c04), as the caller."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            res = await client.get(f"{settings.READINESS_URL.rstrip('/')}/readiness/analyses/{analysis_id}/c04",
                                   headers={"Authorization": f"Bearer {caller.token}"})
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="The readiness service is unreachable. Try again shortly.")
    if res.status_code == 200:
        return res.json()
    detail = None
    try:
        detail = res.json().get("detail")
    except ValueError:
        pass
    if res.status_code in (401, 403, 404):
        raise HTTPException(status_code=404, detail="That readiness analysis wasn't found.")
    if res.status_code == 400:      # C03: the analysis hasn't completed
        raise HTTPException(status_code=409, detail=detail if isinstance(detail, str) else "That analysis hasn't finished yet.")
    raise HTTPException(status_code=502, detail="The readiness service couldn't answer. Try again shortly.")
