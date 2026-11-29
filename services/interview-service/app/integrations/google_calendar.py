"""Google Calendar events with a Google Meet link, created by one Skillaro Google account (a refresh token
made once with scripts/google/authorize_calendar.py). Google emails the invitations to the attendees."""
import uuid
from datetime import datetime, timedelta
from typing import List, Optional

import httpx

from app.core.config import settings
from app.integrations.google_auth import GoogleError, access_token as _token, enabled

_API = "https://www.googleapis.com/calendar/v3"

CalendarError = GoogleError


async def create_meeting(summary: str, description: str, start: datetime, minutes: int,
                         attendees: List[str]) -> dict:
    """Creates the event with a Meet link and invites the attendees. Returns {event_id, meet_link, html_link}."""
    body = {
        "summary": summary,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": settings.INTERVIEW_TIMEZONE},
        "end": {"dateTime": (start + timedelta(minutes=minutes)).isoformat(), "timeZone": settings.INTERVIEW_TIMEZONE},
        "attendees": [{"email": a} for a in dict.fromkeys(a for a in attendees if a)],
        "conferenceData": {"createRequest": {"requestId": uuid.uuid4().hex,
                                             "conferenceSolutionKey": {"type": "hangoutsMeet"}}},
        "guestsCanInviteOthers": False,
        "reminders": {"useDefault": True},
    }
    async with httpx.AsyncClient(timeout=20) as client:
        token = await _token(client)
        res = await client.post(f"{_API}/calendars/{settings.GOOGLE_CALENDAR_ID}/events",
                                params={"conferenceDataVersion": 1, "sendUpdates": "all"},
                                headers={"Authorization": f"Bearer {token}"}, json=body)
    if res.status_code not in (200, 201):
        raise CalendarError(f"Google Calendar refused the event ({res.status_code}): {res.text[:300]}")
    event = res.json()
    meet = event.get("hangoutLink") or next(
        (e.get("uri") for e in (event.get("conferenceData") or {}).get("entryPoints", []) if e.get("entryPointType") == "video"),
        None)
    return {"event_id": event["id"], "meet_link": meet, "html_link": event.get("htmlLink")}


async def cancel_meeting(event_id: Optional[str]) -> None:
    """Deletes the event; Google tells the attendees it was cancelled."""
    if not (event_id and enabled()):
        return
    async with httpx.AsyncClient(timeout=20) as client:
        token = await _token(client)
        res = await client.delete(f"{_API}/calendars/{settings.GOOGLE_CALENDAR_ID}/events/{event_id}",
                                  params={"sendUpdates": "all"}, headers={"Authorization": f"Bearer {token}"})
    if res.status_code not in (200, 204, 404, 410):
        raise CalendarError(f"Google Calendar couldn't cancel the event ({res.status_code}): {res.text[:200]}")
