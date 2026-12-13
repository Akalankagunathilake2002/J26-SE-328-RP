"""Signalling for watching a company's interview live over WebRTC.

The video goes straight from the candidate's browser to the company's; this only passes the two session
descriptions between them. Each side gathers its network candidates before sending, so one offer (from the
viewer) and one answer (from the candidate's browser) are enough and plain polling works through any proxy.

  viewer     POST offer  -> viewer id, then polls for the answer
  candidate  polls every few seconds: collects waiting offers, posts answers (this is also its heartbeat)

Kept in memory: descriptions are useless after a minute, and the interview service runs as one process."""
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.core.config import settings

HOST_ALIVE_S = 15          # no poll from the candidate's browser for this long: not live
WATCH_TTL_S = 60           # an offer or answer nobody collected
MAX_WAITING = 10           # per interview

DEFAULT_ICE = [{"urls": "stun:stun.l.google.com:19302"}]


@dataclass
class Watch:
    offer: str
    created: float
    delivered: bool = False
    answer: Optional[str] = None


@dataclass
class Room:
    host_seen: float = 0.0
    watches: Dict[str, Watch] = field(default_factory=dict)


_rooms: Dict[uuid.UUID, Room] = {}


def ice_servers() -> List[dict]:
    """STUN finds each browser's public address. Networks that block direct connections also need a TURN
    relay: set LIVE_ICE_SERVERS to a JSON list of RTCIceServer objects."""
    try:
        configured = json.loads(settings.LIVE_ICE_SERVERS) if settings.LIVE_ICE_SERVERS else None
        return configured if isinstance(configured, list) and configured else DEFAULT_ICE
    except ValueError:
        print("[interview-service] LIVE_ICE_SERVERS isn't valid JSON; using the default STUN server")
        return DEFAULT_ICE


def _clean(now: float) -> None:
    for key, room in list(_rooms.items()):
        for vid, w in list(room.watches.items()):
            if now - w.created > WATCH_TTL_S:
                del room.watches[vid]
        if not room.watches and now - room.host_seen > WATCH_TTL_S:
            del _rooms[key]


def is_live(invitation_id: uuid.UUID) -> bool:
    room = _rooms.get(invitation_id)
    return bool(room and time.monotonic() - room.host_seen < HOST_ALIVE_S)


def host_poll(invitation_id: uuid.UUID, answers: Dict[str, str]) -> List[dict]:
    """The candidate's browser: stores its answers and returns the offers it hasn't seen."""
    now = time.monotonic()
    _clean(now)
    room = _rooms.setdefault(invitation_id, Room())
    room.host_seen = now
    for vid, sdp in answers.items():
        if vid in room.watches:
            room.watches[vid].answer = sdp
    waiting = [(vid, w) for vid, w in room.watches.items() if not w.delivered]
    for _, w in waiting:
        w.delivered = True
    return [{"viewer_id": vid, "sdp": w.offer} for vid, w in waiting]


def host_left(invitation_id: uuid.UUID) -> None:
    _rooms.pop(invitation_id, None)


def watch(invitation_id: uuid.UUID, offer: str) -> Optional[str]:
    """A viewer's offer; None when the interview isn't live or too many viewers are waiting."""
    _clean(time.monotonic())
    if not is_live(invitation_id) or len(_rooms[invitation_id].watches) >= MAX_WAITING:
        return None
    vid = uuid.uuid4().hex
    _rooms[invitation_id].watches[vid] = Watch(offer=offer, created=time.monotonic())
    return vid


def answer_for(invitation_id: uuid.UUID, viewer_id: str) -> Optional[str]:
    room = _rooms.get(invitation_id)
    w = room.watches.get(viewer_id) if room else None
    return w.answer if w else None
