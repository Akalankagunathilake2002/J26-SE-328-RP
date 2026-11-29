"""Access tokens for the one Skillaro Google account (GOOGLE_* settings; the refresh token comes from
scripts/google/authorize_calendar.py and covers Calendar events and Drive files the app creates)."""
import time

import httpx

from app.core.config import settings

_TOKEN_URL = "https://oauth2.googleapis.com/token"
_access: dict = {"token": None, "expires": 0.0}


class GoogleError(Exception):
    pass


def enabled() -> bool:
    return bool(settings.GOOGLE_CLIENT_ID and settings.GOOGLE_CLIENT_SECRET and settings.GOOGLE_CALENDAR_REFRESH_TOKEN)


async def access_token(client: httpx.AsyncClient) -> str:
    if _access["token"] and _access["expires"] - time.time() > 60:
        return _access["token"]
    res = await client.post(_TOKEN_URL, data={
        "client_id": settings.GOOGLE_CLIENT_ID, "client_secret": settings.GOOGLE_CLIENT_SECRET,
        "refresh_token": settings.GOOGLE_CALENDAR_REFRESH_TOKEN, "grant_type": "refresh_token"})
    if res.status_code != 200:
        raise GoogleError(f"Google sign-in for the Skillaro account failed ({res.status_code}): {res.text[:200]}")
    data = res.json()
    _access.update(token=data["access_token"], expires=time.time() + int(data.get("expires_in", 3600)))
    return _access["token"]
