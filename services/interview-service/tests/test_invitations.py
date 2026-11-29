"""Scheduled interviews (app/api/v1/invitation_router.py): status rules, emails, and access checks."""
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import invitation_router as r
from app.core.database import get_db
from app.integrations.callers import Caller, current_caller
from app.main import app
from app.services import invitation_emails

NOW = datetime.now(timezone.utc)


def inv(**kw):
    base = dict(id=uuid.uuid4(), status="scheduled", scheduled_at=NOW + timedelta(hours=2), session_id=None,
                candidate_name="Nimal Perera", company_name="IT test company", job_title="Test Eng",
                target_role="Backend Developer", experience_level="Entry Level", duration_minutes=25,
                note="Bring examples.", meet_link="https://meet.google.com/abc-defg-hij", candidate_email="n@example.com")
    base.update(kw)
    return SimpleNamespace(**base)


def test_status_through_the_day():
    assert r._status(inv(), None, NOW) == "scheduled"
    assert r._status(inv(scheduled_at=NOW + timedelta(minutes=10)), None, NOW) == "open"      # opens 15 min before
    assert r._status(inv(scheduled_at=NOW - timedelta(hours=3)), None, NOW) == "open"         # late is fine
    assert r._status(inv(scheduled_at=NOW - timedelta(hours=25)), None, NOW) == "missed"
    assert r._status(inv(), SimpleNamespace(status="active"), NOW) == "in_progress"
    assert r._status(inv(), SimpleNamespace(status="completed"), NOW) == "completed"
    assert r._status(inv(status="cancelled"), None, NOW) == "cancelled"


def test_invitation_email_has_the_interview_link_and_meet():
    i = inv()
    subject, text, html = invitation_emails.invited(i)
    assert subject == "Interview invitation: Test Eng at IT test company"
    assert f"/mock-interview?invitation={i.id}" in text and f"/mock-interview?invitation={i.id}" in html
    assert "meet.google.com/abc-defg-hij" in text and "Bring examples." in html
    assert "Sri Lanka time" in text
    no_meet = invitation_emails.invited(inv(meet_link=None, note=None))[1]
    assert "Google Meet" not in no_meet


def test_calendar_file():
    i = inv()
    ics = invitation_emails.ics(i)
    assert "BEGIN:VEVENT" in ics and f"UID:{i.id}@skillaro" in ics and "STATUS:CONFIRMED" in ics
    assert "STATUS:CANCELLED" in invitation_emails.ics(i, "CANCEL")


@pytest.fixture
def client_as():
    def make(role: str):
        app.dependency_overrides[current_caller] = lambda: Caller(id=str(uuid.uuid4()), full_name="X Y", email="x@example.com", role=role, token="t")
        app.dependency_overrides[get_db] = lambda: None
        return TestClient(app)
    yield make
    app.dependency_overrides.clear()


def body(**kw):
    b = {"application_id": str(uuid.uuid4()), "scheduled_at": (NOW + timedelta(days=1)).isoformat(),
         "duration_minutes": 25, "target_role": "Backend Developer", "experience_level": "Entry Level"}
    b.update(kw)
    return b


def test_only_companies_schedule(client_as):
    assert client_as("user").post("/api/v1/interview/invitations", json=body()).status_code == 403
    assert client_as("user").get("/api/v1/interview/invitations").status_code == 403


def test_time_must_be_in_the_future(client_as):
    res = client_as("hr").post("/api/v1/interview/invitations", json=body(scheduled_at=(NOW - timedelta(hours=1)).isoformat()))
    assert res.status_code == 422 and "at least 5 minutes from now" in res.json()["detail"]


def test_bad_input(client_as):
    c = client_as("hr")
    assert c.post("/api/v1/interview/invitations", json=body(duration_minutes=200)).status_code == 422
    assert c.post("/api/v1/interview/invitations", json=body(experience_level="Wizard")).status_code == 422


def test_application_must_belong_to_the_company(client_as, monkeypatch):
    from fastapi import HTTPException

    async def c01_says_no(path, caller):
        raise HTTPException(status_code=404, detail="That application wasn't found in your company's applicants.")
    monkeypatch.setattr(r, "c01_get", c01_says_no)
    res = client_as("hr").post("/api/v1/interview/invitations", json=body())
    assert res.status_code == 404


def test_login_required():
    c = TestClient(app)
    assert c.get("/api/v1/interview/invitations/mine").status_code == 401


# ---------------------------------------------------------------- recordings
COMPANY_ID, CANDIDATE_ID = str(uuid.uuid4()), str(uuid.uuid4())


class FakeDB:
    def __init__(self, invitation):
        self.invitation, self.commits = invitation, 0

    async def get(self, model, key):
        return self.invitation if key == self.invitation.id else None

    async def commit(self):
        self.commits += 1

    async def execute(self, *_):
        raise AssertionError("not expected")


def recorded_inv(**kw):
    base = dict(company_user_id=uuid.UUID(COMPANY_ID), candidate_student_id=CANDIDATE_ID, application_id=uuid.uuid4(),
                company_email="hr@example.com", session_id=uuid.uuid4(), recording_file_id=None, recording_mime=None,
                recording_seconds=None, recording_bytes=None, recording_uploaded_at=None)
    base.update(kw)
    return inv(**base)


@pytest.fixture
def as_user(monkeypatch):
    async def no_sessions(db, invitations):
        return [r._out(i, None) for i in invitations]
    monkeypatch.setattr(r, "_with_sessions", no_sessions)

    def make(user_id, role, invitation):
        db = FakeDB(invitation)
        app.dependency_overrides[current_caller] = lambda: Caller(id=user_id, full_name="X Y", email="x@example.com", role=role, token="t")
        app.dependency_overrides[get_db] = lambda: db
        return TestClient(app), db
    yield make
    app.dependency_overrides.clear()


VIDEO = b"\x00" * 4096


def test_only_the_candidate_uploads(as_user, monkeypatch):
    monkeypatch.setattr(r.google_drive, "enabled", lambda: True)
    i = recorded_inv()
    client, _ = as_user(COMPANY_ID, "hr", i)
    assert client.post(f"/api/v1/interview/invitations/{i.id}/recording", content=VIDEO, headers={"Content-Type": "video/mp4"}).status_code == 404


def test_upload_needs_a_started_interview_and_a_video(as_user, monkeypatch):
    monkeypatch.setattr(r.google_drive, "enabled", lambda: True)
    i = recorded_inv()
    i.session_id = None
    client, _ = as_user(CANDIDATE_ID, "user", i)
    assert client.post(f"/api/v1/interview/invitations/{i.id}/recording", content=VIDEO, headers={"Content-Type": "video/mp4"}).status_code == 409
    i.session_id = uuid.uuid4()
    assert client.post(f"/api/v1/interview/invitations/{i.id}/recording", content=VIDEO, headers={"Content-Type": "text/plain"}).status_code == 415


def test_upload_without_storage_set_up(as_user, monkeypatch):
    monkeypatch.setattr(r.google_drive, "enabled", lambda: False)
    i = recorded_inv()
    client, _ = as_user(CANDIDATE_ID, "user", i)
    res = client.post(f"/api/v1/interview/invitations/{i.id}/recording", content=VIDEO, headers={"Content-Type": "video/mp4"})
    assert res.status_code == 503 and "storage" in res.json()["detail"]


def test_upload_stores_in_drive_and_replaces_the_old_one(as_user, monkeypatch):
    monkeypatch.setattr(r.google_drive, "enabled", lambda: True)
    uploaded, deleted = [], []

    async def fake_upload(path, name, mime, description):
        uploaded.append((open(path, "rb").read(), name, mime))
        return "drive-file-2"

    async def fake_delete(file_id):
        deleted.append(file_id)
    monkeypatch.setattr(r.google_drive, "upload", fake_upload)
    monkeypatch.setattr(r.google_drive, "delete", fake_delete)
    i = recorded_inv(recording_file_id="drive-file-1")
    client, db = as_user(CANDIDATE_ID, "user", i)
    res = client.post(f"/api/v1/interview/invitations/{i.id}/recording?seconds=1500", content=VIDEO, headers={"Content-Type": "video/webm"})
    assert res.status_code == 200 and res.json()["has_recording"] is True and res.json()["recording_seconds"] == 1500
    assert uploaded[0][0] == VIDEO and uploaded[0][1].endswith("Nimal Perera - " + i.scheduled_at.strftime("%Y-%m-%d %H-%M") + ".webm")
    assert i.recording_file_id == "drive-file-2" and i.recording_bytes == len(VIDEO) and deleted == ["drive-file-1"]


def test_only_the_company_watches(as_user, monkeypatch):
    i = recorded_inv(recording_file_id="drive-file-1", recording_mime="video/mp4")

    async def fake_stream(file_id, rng):
        async def body():
            yield b"video-bytes"
        return 206, {"content-range": "bytes 0-10/11", "content-length": "11"}, body()
    monkeypatch.setattr(r.google_drive, "open_stream", fake_stream)
    client, _ = as_user(CANDIDATE_ID, "user", i)            # the candidate can't watch it here
    assert client.get(f"/api/v1/interview/invitations/{i.id}/recording").status_code == 404
    client, _ = as_user(COMPANY_ID, "hr", i)
    res = client.get(f"/api/v1/interview/invitations/{i.id}/recording", headers={"Range": "bytes=0-"})
    assert res.status_code == 206 and res.content == b"video-bytes" and res.headers["content-type"] == "video/mp4"
    assert res.headers["accept-ranges"] == "bytes"
    client, _ = as_user(str(uuid.uuid4()), "hr", i)          # another company
    assert client.get(f"/api/v1/interview/invitations/{i.id}/recording").status_code == 404


def test_company_confirmation_email():
    i = inv(application_id=uuid.uuid4())
    subject, text, html = invitation_emails.scheduled_for_company(i, "Hana HR")
    assert subject == "Interview scheduled: Nimal Perera for Test Eng"
    assert "Hi Hana HR" in text and f"/company/applicants?id={i.application_id}" in html
    assert "meet.google.com/abc-defg-hij" in text
    assert "cancelled" in invitation_emails.cancelled_for_company(i)[0]


def test_invites_go_to_the_scheduling_users_login_email(client_as, monkeypatch):
    sent, invited = [], []

    async def c01(path, caller):
        if path == "/company":
            return {"name": "IT test company", "contact_email": "support@company.example"}
        return {"student_user_id": str(uuid.uuid4()), "full_name": "Nimal Perera", "email": "nimal@example.com", "job_title": "Test Eng"}

    async def fake_meeting(summary, description, start, minutes, attendees):
        invited.extend(attendees)
        return {"event_id": "ev1", "meet_link": "https://meet.google.com/x", "html_link": None}

    async def fake_send(to, subject, text, html, ics=None):
        sent.append(to)

    class DB:
        def add(self, obj): pass
        async def commit(self): pass

    monkeypatch.setattr(r, "c01_get", c01)
    monkeypatch.setattr(r.google_calendar, "enabled", lambda: True)
    monkeypatch.setattr(r.google_calendar, "create_meeting", fake_meeting)
    monkeypatch.setattr(r, "send_email", fake_send)
    app.dependency_overrides[current_caller] = lambda: Caller(id=str(uuid.uuid4()), full_name="Hana HR", email="hana@company.example", role="hr", token="t")
    app.dependency_overrides[get_db] = lambda: DB()
    res = TestClient(app).post("/api/v1/interview/invitations", json=body())
    assert res.status_code == 201 and res.json()["company_email"] == "hana@company.example"
    assert invited == ["nimal@example.com", "hana@company.example"]         # the Google invite
    assert sent == ["nimal@example.com", "hana@company.example"]            # Skillaro's emails
