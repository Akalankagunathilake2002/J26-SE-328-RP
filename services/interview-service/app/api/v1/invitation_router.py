"""Scheduled interviews: a company invites an applicant to a Skillaro AI interview at a set time, with a
Google Meet link for a live follow-up (one Skillaro Google account creates the events). The company sees the
AI interview's report when it is done.

Access: every route needs a login (checked with the auth service). A company acts only on applications C01
says are to its own jobs; a candidate only on invitations addressed to their account."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

import os
import tempfile

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.integrations import google_calendar, google_drive
from app.integrations.callers import Caller, c01_get, current_caller
from app.integrations.mailer import send_email
from app.models.interview import InterviewInvitation, InterviewSession
from app.services import company_interview, invitation_emails, live_monitor

router = APIRouter(prefix="/interview/invitations", tags=["Scheduled interviews"])

OPENS_BEFORE = timedelta(minutes=15)       # the candidate can start this early
CLOSES_AFTER = timedelta(hours=24)         # and this late


class ScheduleRequest(BaseModel):
    application_id: uuid.UUID
    scheduled_at: datetime                 # with a timezone offset
    duration_minutes: int = Field(25, ge=10, le=60)
    target_role: str = Field(..., min_length=2, max_length=100)
    experience_level: Literal["Entry Level", "Mid Level", "Senior Level"] = "Entry Level"
    note: Optional[str] = Field(None, max_length=1000)


class InvitationOut(BaseModel):
    id: str
    application_id: str
    company_name: str
    candidate_name: str
    candidate_email: str
    job_title: str
    target_role: str
    experience_level: str
    duration_minutes: int
    scheduled_at: str
    note: Optional[str] = None
    meet_link: Optional[str] = None
    # scheduled, open (can be started now), in_progress, completed, missed, cancelled
    status: str
    session_id: Optional[str] = None
    interview_url: str
    company_email: Optional[str] = None
    has_recording: bool = False
    recording_seconds: Optional[int] = None


def _status(inv: InterviewInvitation, session: Optional[InterviewSession], now: datetime) -> str:
    if inv.status == "cancelled":
        return "cancelled"
    if session is not None:
        return "completed" if session.status == "completed" else "in_progress"
    if now > inv.scheduled_at + CLOSES_AFTER:
        return "missed"
    return "open" if now >= inv.scheduled_at - OPENS_BEFORE else "scheduled"


def _out(inv: InterviewInvitation, session: Optional[InterviewSession]) -> InvitationOut:
    return InvitationOut(
        id=str(inv.id), application_id=str(inv.application_id), company_name=inv.company_name,
        candidate_name=inv.candidate_name, candidate_email=inv.candidate_email, job_title=inv.job_title,
        target_role=inv.target_role, experience_level=inv.experience_level, duration_minutes=inv.duration_minutes,
        scheduled_at=inv.scheduled_at.isoformat(), note=inv.note, meet_link=inv.meet_link,
        status=_status(inv, session, datetime.now(timezone.utc)), session_id=str(inv.session_id) if inv.session_id else None,
        interview_url=invitation_emails.interview_link(inv.id), company_email=inv.company_email,
        has_recording=bool(getattr(inv, "recording_file_id", None)), recording_seconds=getattr(inv, "recording_seconds", None))


async def _with_sessions(db: AsyncSession, invitations: List[InterviewInvitation]) -> List[InvitationOut]:
    ids = [i.session_id for i in invitations if i.session_id]
    sessions = {s.id: s for s in (await db.execute(select(InterviewSession).where(InterviewSession.id.in_(ids)))).scalars()} if ids else {}
    return [_out(i, sessions.get(i.session_id)) for i in invitations]


async def _invitation(db: AsyncSession, invitation_id: str) -> InterviewInvitation:
    try:
        inv = await db.get(InterviewInvitation, uuid.UUID(invitation_id))
    except ValueError:
        inv = None
    if inv is None:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    return inv


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@router.post("", response_model=InvitationOut, status_code=201)
async def schedule(request: ScheduleRequest, background: BackgroundTasks, caller: Caller = Depends(current_caller),
                   db: AsyncSession = Depends(get_db)):
    if caller.role != "hr":
        raise HTTPException(status_code=403, detail="Only company accounts can schedule interviews.")
    start = _aware(request.scheduled_at)
    if start < datetime.now(timezone.utc) + timedelta(minutes=5):
        raise HTTPException(status_code=422, detail="Choose a time at least 5 minutes from now.")
    # C01 confirms the application is to this company's job, and says who applied
    application = await c01_get(f"/company/applications/{request.application_id}", caller)
    company = await c01_get("/company", caller)
    if not application.get("student_user_id"):
        raise HTTPException(status_code=409, detail="This application has no Skillaro account to invite.")

    inv = InterviewInvitation(
        id=uuid.uuid4(), application_id=request.application_id, company_user_id=uuid.UUID(caller.id),
        # The company user who schedules gets the calendar invite and confirmation on their login email
        company_name=company["name"], company_email=caller.email,
        candidate_student_id=str(application["student_user_id"]), candidate_name=application["full_name"],
        candidate_email=application["email"], job_title=application["job_title"], target_role=request.target_role,
        experience_level=request.experience_level, duration_minutes=request.duration_minutes, scheduled_at=start,
        note=(request.note or "").strip() or None, status="scheduled")

    if google_calendar.enabled():
        try:
            event = await google_calendar.create_meeting(
                summary=f"Interview: {inv.job_title} at {inv.company_name}",
                description=(f"{inv.company_name} interviews {inv.candidate_name} for {inv.job_title}.\n\n"
                             f"Candidate: start the Skillaro AI interview here: {invitation_emails.interview_link(inv.id)}\n"
                             "Use this Google Meet for any live conversation with the company."),
                start=start, minutes=inv.duration_minutes, attendees=[inv.candidate_email, inv.company_email])
            inv.calendar_event_id, inv.meet_link = event["event_id"], event["meet_link"]
        except google_calendar.CalendarError as e:
            print(f"[interview-service] Google Calendar: {e}")   # the invitation still goes out, without Meet
    db.add(inv)
    await db.commit()

    subject, text, html = invitation_emails.invited(inv)
    background.add_task(send_email, inv.candidate_email, subject, text, html,
                        None if inv.calendar_event_id else invitation_emails.ics(inv))
    subject, text, html = invitation_emails.scheduled_for_company(inv, caller.full_name)
    background.add_task(send_email, inv.company_email, subject, text, html,
                        None if inv.calendar_event_id else invitation_emails.ics(inv))
    return _out(inv, None)


@router.get("", response_model=List[InvitationOut])
async def company_invitations(application_id: Optional[uuid.UUID] = None, caller: Caller = Depends(current_caller),
                              db: AsyncSession = Depends(get_db)):
    """The invitations this company account scheduled (for one application, or all)."""
    if caller.role not in ("hr", "admin"):
        raise HTTPException(status_code=403, detail="Only company accounts can see scheduled interviews.")
    query = select(InterviewInvitation).order_by(InterviewInvitation.scheduled_at.desc())
    if caller.role == "hr":
        query = query.where(InterviewInvitation.company_user_id == uuid.UUID(caller.id))
    if application_id:
        query = query.where(InterviewInvitation.application_id == application_id)
    return await _with_sessions(db, list((await db.execute(query.limit(200))).scalars()))


@router.get("/mine", response_model=List[InvitationOut])
async def my_invitations(caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """Interviews companies scheduled for the logged-in student."""
    rows = (await db.execute(select(InterviewInvitation)
                             .where(InterviewInvitation.candidate_student_id == caller.id,
                                    InterviewInvitation.status != "cancelled")
                             .order_by(InterviewInvitation.scheduled_at.asc()))).scalars()
    return await _with_sessions(db, list(rows))


def _may_see(inv: InterviewInvitation, caller: Caller) -> bool:
    return (caller.role == "admin" or str(inv.company_user_id) == caller.id
            or str(inv.candidate_student_id) == caller.id)


@router.get("/{invitation_id}", response_model=InvitationOut)
async def get_invitation(invitation_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    inv = await _invitation(db, invitation_id)
    if not _may_see(inv, caller):
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    return (await _with_sessions(db, [inv]))[0]


@router.post("/{invitation_id}/cancel", response_model=InvitationOut)
async def cancel(invitation_id: str, background: BackgroundTasks, caller: Caller = Depends(current_caller),
                 db: AsyncSession = Depends(get_db)):
    inv = await _invitation(db, invitation_id)
    if str(inv.company_user_id) != caller.id:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    if inv.status == "cancelled":
        return (await _with_sessions(db, [inv]))[0]
    if inv.session_id:
        raise HTTPException(status_code=409, detail="The candidate has already started this interview.")
    try:
        await google_calendar.cancel_meeting(inv.calendar_event_id)
    except google_calendar.CalendarError as e:
        print(f"[interview-service] Google Calendar: {e}")
    inv.status = "cancelled"
    await db.commit()
    subject, text, html = invitation_emails.cancelled(inv)
    background.add_task(send_email, inv.candidate_email, subject, text, html,
                        None if inv.calendar_event_id else invitation_emails.ics(inv, "CANCEL"))
    if inv.company_email:
        subject, text, html = invitation_emails.cancelled_for_company(inv)
        background.add_task(send_email, inv.company_email, subject, text, html)
    return _out(inv, None)


class StartResponse(BaseModel):
    session_id: str
    student_id: str
    target_role: str
    experience_level: str
    duration_minutes: int
    invitation: InvitationOut


@router.post("/{invitation_id}/start", response_model=StartResponse)
async def start(invitation_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """The candidate starts (or resumes) the AI interview of their invitation."""
    inv = await _invitation(db, invitation_id)
    if str(inv.candidate_student_id) != caller.id:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    session = await db.get(InterviewSession, inv.session_id) if inv.session_id else None
    status = _status(inv, session, datetime.now(timezone.utc))
    if status == "cancelled":
        raise HTTPException(status_code=409, detail="The company cancelled this interview.")
    if status == "completed":
        raise HTTPException(status_code=409, detail="You've already done this interview.")
    if status == "scheduled":
        raise HTTPException(status_code=409, detail=f"This interview opens 15 minutes before {invitation_emails.when(inv.scheduled_at)}.")
    if status == "missed":
        raise HTTPException(status_code=409, detail="This interview's time has passed. Contact the company for a new one.")
    if session is None:
        session = InterviewSession(student_id=caller.id, target_role=inv.target_role,
                                   experience_level=inv.experience_level, candidate_name=inv.candidate_name,
                                   duration_minutes=inv.duration_minutes)
        db.add(session)
        await db.flush()
        inv.session_id = session.id
        await db.commit()
    return StartResponse(session_id=str(session.id), student_id=caller.id, target_role=inv.target_role,
                         experience_level=inv.experience_level, duration_minutes=inv.duration_minutes,
                         invitation=_out(inv, session))


@router.get("/{invitation_id}/report")
async def report(invitation_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """The AI interview's report, for the company that scheduled it. The only place its scores appear."""
    inv = await _invitation(db, invitation_id)
    if not (caller.role == "admin" or str(inv.company_user_id) == caller.id):
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    if not inv.session_id:
        raise HTTPException(status_code=409, detail="The candidate hasn't started this interview yet.")
    from app.api.v1.interview_router import build_report
    scoring = await company_interview.score_unscored(db, inv.session_id, inv.candidate_student_id)
    result = await build_report(str(inv.session_id), db)
    # Time since the start only means something while it runs; afterwards the recording says how long it was
    out = (await _with_sessions(db, [inv]))[0]
    if out.status == "completed":
        result["elapsed_minutes"] = round(inv.recording_seconds / 60, 1) if inv.recording_seconds else None
    return {"invitation": out, "report": result, "answers_being_scored": scoring}


# ---------------------------------------------------------------- the interview recording
MAX_RECORDING_BYTES = 500 * 1024 * 1024
VIDEO_TYPES = {"video/mp4": "mp4", "video/webm": "webm"}


@router.post("/{invitation_id}/recording", response_model=InvitationOut)
async def upload_recording(invitation_id: str, request: Request, seconds: int = 0,
                           caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """The candidate's browser sends the interview recording; it is stored in the Skillaro Google account's
    Drive and only the company that scheduled the interview can watch it. Sending again replaces it."""
    inv = await _invitation(db, invitation_id)
    if str(inv.candidate_student_id) != caller.id:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    if not inv.session_id:
        raise HTTPException(status_code=409, detail="Start the interview before sending its recording.")
    if not google_drive.enabled():
        raise HTTPException(status_code=503, detail="Recording storage isn't set up yet (Skillaro's Google account).")
    mime = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if mime not in VIDEO_TYPES:
        raise HTTPException(status_code=415, detail="The recording must be an MP4 or WebM video.")

    fd, path = tempfile.mkstemp(suffix="." + VIDEO_TYPES[mime])
    size = 0
    try:
        with os.fdopen(fd, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_RECORDING_BYTES:
                    raise HTTPException(status_code=413, detail="The recording is too large (over 500 MB).")
                out.write(chunk)
        if size < 1024:
            raise HTTPException(status_code=422, detail="The recording is empty.")
        stamp = inv.scheduled_at.strftime("%Y-%m-%d %H-%M")
        name = f"{inv.company_name} - {inv.job_title} - {inv.candidate_name} - {stamp}.{VIDEO_TYPES[mime]}"
        try:
            file_id = await google_drive.upload(path, name, mime,
                                                f"Skillaro AI interview. Invitation {inv.id}, session {inv.session_id}.")
        except google_drive.GoogleError as e:
            print(f"[interview-service] Drive: {e}")
            raise HTTPException(status_code=502, detail="The recording couldn't be stored. Please try again.")
    finally:
        if os.path.exists(path):
            os.remove(path)

    old = inv.recording_file_id
    inv.recording_file_id, inv.recording_mime, inv.recording_bytes = file_id, mime, size
    inv.recording_seconds = max(0, min(seconds, 24 * 3600)) or None
    inv.recording_uploaded_at = datetime.now(timezone.utc)
    await db.commit()
    if old and old != file_id:
        try:
            await google_drive.delete(old)
        except Exception as e:  # an orphaned file is not worth failing the upload for
            print(f"[interview-service] Drive: couldn't delete the replaced recording: {e}")
    return (await _with_sessions(db, [inv]))[0]


@router.get("/{invitation_id}/recording")
async def stream_recording(invitation_id: str, request: Request, caller: Caller = Depends(current_caller),
                           db: AsyncSession = Depends(get_db)):
    """Streams the recording to the company that scheduled the interview (byte ranges, so the video can seek)."""
    inv = await _invitation(db, invitation_id)
    if not (caller.role == "admin" or str(inv.company_user_id) == caller.id):
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    if not inv.recording_file_id:
        raise HTTPException(status_code=404, detail="This interview has no recording.")
    try:
        status, headers, body = await google_drive.open_stream(inv.recording_file_id, request.headers.get("range"))
    except google_drive.GoogleError as e:
        print(f"[interview-service] Drive: {e}")
        raise HTTPException(status_code=502, detail="The recording can't be loaded right now.")
    headers.update({"Accept-Ranges": "bytes", "Cache-Control": "private, no-store",
                    "Content-Type": inv.recording_mime or headers.get("content-type", "video/mp4")})
    return StreamingResponse(body, status_code=status, headers=headers)


# ---------------------------------------------------------------- watching live (WebRTC, services/live_monitor.py)
MAX_SDP = 100_000


class HostPoll(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict, max_length=20)   # viewer id -> session description
    ended: bool = False


class WatchRequest(BaseModel):
    sdp: str = Field(..., min_length=10, max_length=MAX_SDP)


async def _for_company(db: AsyncSession, invitation_id: str, caller: Caller) -> InterviewInvitation:
    inv = await _invitation(db, invitation_id)
    if str(inv.company_user_id) != caller.id:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    return inv


@router.post("/{invitation_id}/live/host")
async def live_host(invitation_id: str, body: HostPoll, caller: Caller = Depends(current_caller),
                    db: AsyncSession = Depends(get_db)):
    """The candidate's browser, every few seconds during the interview: hands over waiting viewers."""
    inv = await _invitation(db, invitation_id)
    if str(inv.candidate_student_id) != caller.id or not inv.session_id:
        raise HTTPException(status_code=404, detail="No such interview invitation.")
    if body.ended:
        live_monitor.host_left(inv.id)
        return {"offers": [], "ice_servers": []}
    if any(len(sdp) > MAX_SDP for sdp in body.answers.values()):
        raise HTTPException(status_code=422, detail="Invalid session description.")
    return {"offers": live_monitor.host_poll(inv.id, body.answers), "ice_servers": live_monitor.ice_servers()}


@router.get("/{invitation_id}/live")
async def live_status(invitation_id: str, caller: Caller = Depends(current_caller), db: AsyncSession = Depends(get_db)):
    """Whether the company can watch now. Only the company user who scheduled the interview."""
    inv = await _for_company(db, invitation_id, caller)
    session = await db.get(InterviewSession, inv.session_id) if inv.session_id else None
    return {"live": live_monitor.is_live(inv.id), "status": _status(inv, session, datetime.now(timezone.utc)),
            "ice_servers": live_monitor.ice_servers()}


@router.post("/{invitation_id}/live/watch")
async def live_watch(invitation_id: str, body: WatchRequest, caller: Caller = Depends(current_caller),
                     db: AsyncSession = Depends(get_db)):
    inv = await _for_company(db, invitation_id, caller)
    viewer_id = live_monitor.watch(inv.id, body.sdp)
    if viewer_id is None:
        raise HTTPException(status_code=409, detail="The interview isn't live right now.")
    return {"viewer_id": viewer_id}


@router.get("/{invitation_id}/live/watch/{viewer_id}")
async def live_answer(invitation_id: str, viewer_id: str, caller: Caller = Depends(current_caller),
                      db: AsyncSession = Depends(get_db)):
    inv = await _for_company(db, invitation_id, caller)
    return {"sdp": live_monitor.answer_for(inv.id, viewer_id)}
