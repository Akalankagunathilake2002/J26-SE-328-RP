"""A company's interview: the candidate gets no scores, feedback or rubric from any endpoint, Elena stays
neutral, the answer is scored for the company in the background, and only the company can watch live."""
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import interview_router as ir
from app.api.v1 import invitation_router as r
from app.core.database import get_db
from app.integrations.callers import Caller, current_caller
from app.main import app
from app.models.interview import InterviewInvitation, InterviewSession, InterviewTurn
from app.schemas.interview import InterviewQuestionResponse
from app.services import company_interview as ci
from app.services import interview_flow, live_monitor

COMPANY, CANDIDATE, SESSION, TURN, INV = (uuid.uuid4() for _ in range(5))


class DB:
    """Answers db.get from fixed rows; the invitation lookup is patched separately."""
    def __init__(self, phase="core"):
        self.rows = {
            (InterviewInvitation, INV): SimpleNamespace(id=INV, company_user_id=COMPANY, candidate_student_id=str(CANDIDATE),
                                                        session_id=SESSION, company_name="IT test company", job_title="Test Eng",
                                                        status="scheduled"),
            (InterviewSession, SESSION): SimpleNamespace(id=SESSION, status="active", candidate_name="Nimal Perera",
                                                         experience_level="Entry Level", target_role="HR Manager", candidate_intro=None),
            (InterviewTurn, TURN): SimpleNamespace(id=TURN, session_id=SESSION, phase=phase, question="How do you hire?", transcript=None),
        }

    async def get(self, model, key):
        return self.rows.get((model, key))

    async def commit(self):
        pass


@pytest.fixture
def api(monkeypatch):
    def make(company_interview=True, caller=None, role="user", phase="core"):
        db = DB(phase)

        async def invitation_of(_db, session_id):
            return db.rows[(InterviewInvitation, INV)] if company_interview else None
        monkeypatch.setattr(ci, "invitation_of", invitation_of)
        monkeypatch.setattr(type(ir.local_avatar_service), "enabled", property(lambda self: False))
        app.dependency_overrides[get_db] = lambda: db
        if caller:
            app.dependency_overrides[current_caller] = lambda: Caller(id=str(caller), full_name="X", email="x@example.com", role=role, token="t")
        return TestClient(app), db
    yield make
    app.dependency_overrides.clear()
    live_monitor._rooms.clear()


@pytest.mark.parametrize("text", ["Great answer, thank you.", "You missed the main point there.", "That's correct, thanks.",
                                  "Thanks, a clear explanation.", "Your background sounds really relevant.", "What else did you do?", "", None])
def test_judging_replies_become_neutral(text):
    assert ci.neutral(text) in ci.ACKNOWLEDGEMENTS


def test_neutral_replies_are_kept():
    assert ci.neutral("Thanks for telling me about the onboarding project.") == "Thanks for telling me about the onboarding project."
    assert all(ci.neutral(a) == a for a in ci.ACKNOWLEDGEMENTS)


def test_role_answer_is_acknowledged_and_scored_for_the_company(api, monkeypatch):
    scored = []
    monkeypatch.setattr(ci, "score_in_background", scored.append)

    async def complete(*a, **k):
        return "Excellent answer, you covered everything!"           # the model slips: must not get through
    monkeypatch.setattr(ci.interview_rag_service, "complete", complete)
    client, db = api()
    res = client.post("/api/v1/interview/respond", json={"turn_id": str(TURN), "transcript": " I post the job. ", "student_id": "s",
                                                         "words_per_minute": 130, "pause_ratio": 0.1})
    body = res.json()
    assert res.status_code == 200 and body["reply"] in ci.ACKNOWLEDGEMENTS and body["interview_complete"] is False
    assert set(body) == {"turn_id", "phase", "reply", "avatar_job_ids", "interview_complete"}      # no scores
    assert db.rows[(InterviewTurn, TURN)].transcript == "I post the job."
    assert scored[0].transcript == "I post the job." and scored[0].words_per_minute == 130


def test_introduction_is_acknowledged_neutrally_too(api, monkeypatch):
    async def complete(*a, **k): return "That background is ideal for this role."
    monkeypatch.setattr(ci.interview_rag_service, "complete", complete)
    client, db = api(phase="intro")
    body = client.post("/api/v1/interview/respond", json={"turn_id": str(TURN), "transcript": "I studied HR.", "student_id": "s"}).json()
    assert body["reply"] in ci.ACKNOWLEDGEMENTS
    assert db.rows[(InterviewSession, SESSION)].candidate_intro == "I studied HR."


def test_scores_and_report_are_refused(api):
    client, _ = api()
    for res in (client.post("/api/v1/interview/evaluate", json={"turn_id": str(TURN), "transcript": "x", "student_id": "s"}),
                client.get(f"/api/v1/interview/report/{SESSION}")):
        assert res.status_code == 403 and res.json()["detail"] == ci.CANDIDATE_MESSAGE
    assert client.post(f"/api/v1/interview/{SESSION}/end").json() == {"session_id": str(SESSION), "completed": True}


def test_question_hides_the_rubric(api, monkeypatch):
    async def plan(*a): return "core"

    async def follow_up(*a):
        return InterviewQuestionResponse(turn_id="t", session_id=str(SESSION), question="Q?", topic="T", difficulty="D",
                                         context_or_reason="Follow-up: your last answer didn't cover X.", rubric_criteria=["Names X"], follow_up=True)
    monkeypatch.setattr(interview_flow, "plan", plan)
    monkeypatch.setattr(interview_flow, "follow_up", follow_up)
    ask = {"session_id": str(SESSION), "student_id": "s", "target_role": "HR Manager"}
    q = api()[0].post("/api/v1/interview/question", json=ask).json()
    assert (q["rubric_criteria"], q["context_or_reason"], q["follow_up"]) == ([], "", False)
    q = api(company_interview=False)[0].post("/api/v1/interview/question", json=ask).json()
    assert q["rubric_criteria"] == ["Names X"]                                                    # practice keeps it


def test_practice_role_answers_still_use_evaluate(api):
    res = api(company_interview=False)[0].post("/api/v1/interview/respond", json={"turn_id": str(TURN), "transcript": "x", "student_id": "s"})
    assert res.status_code == 409


def test_goodbye_promises_no_report(api, monkeypatch):
    async def complete(*a, **k): return "The company can answer that."
    monkeypatch.setattr(interview_flow.interview_rag_service, "complete", complete)
    client, db = api(phase="closing")
    body = client.post("/api/v1/interview/respond", json={"turn_id": str(TURN), "transcript": "What is the pay?", "student_id": "s"}).json()
    assert body["interview_complete"] is True and "IT test company will review" in body["reply"]
    assert "report" not in body["reply"] and "practice" not in body["reply"]


# ---------------------------------------------------------------- live view
SDP = "v=0 test description"
BASE = f"/api/v1/interview/invitations/{INV}/live"


def test_live_handshake(api):
    assert api(caller=COMPANY, role="hr")[0].get(BASE + "/watch/x").json() == {"sdp": None}
    assert api(caller=COMPANY, role="hr")[0].post(BASE + "/watch", json={"sdp": SDP}).status_code == 409   # not live yet
    host = api(caller=CANDIDATE)[0].post(BASE + "/host", json={}).json()
    assert host["offers"] == [] and host["ice_servers"]
    vid = api(caller=COMPANY, role="hr")[0].post(BASE + "/watch", json={"sdp": SDP}).json()["viewer_id"]
    assert api(caller=CANDIDATE)[0].post(BASE + "/host", json={}).json()["offers"] == [{"viewer_id": vid, "sdp": SDP}]
    again = api(caller=CANDIDATE)[0].post(BASE + "/host", json={"answers": {vid: "the answer"}}).json()
    assert again["offers"] == []                                                                  # handed over once
    assert api(caller=COMPANY, role="hr")[0].get(f"{BASE}/watch/{vid}").json() == {"sdp": "the answer"}
    api(caller=CANDIDATE)[0].post(BASE + "/host", json={"ended": True})
    assert not live_monitor.is_live(INV)


def test_only_the_company_watches_and_only_the_candidate_hosts(api):
    api(caller=CANDIDATE)[0].post(BASE + "/host", json={})
    for other, role in ((uuid.uuid4(), "hr"), (CANDIDATE, "user"), (uuid.uuid4(), "admin")):
        client, _ = api(caller=other, role=role)
        assert client.post(BASE + "/watch", json={"sdp": SDP}).status_code == 404
        assert client.get(BASE).status_code == 404
    assert api(caller=COMPANY, role="hr")[0].post(BASE + "/host", json={}).status_code == 404


def test_ice_servers_setting(monkeypatch):
    monkeypatch.setattr(live_monitor.settings, "LIVE_ICE_SERVERS", '[{"urls": "turn:t.example", "username": "u", "credential": "c"}]')
    assert live_monitor.ice_servers()[0]["urls"] == "turn:t.example"
    monkeypatch.setattr(live_monitor.settings, "LIVE_ICE_SERVERS", "not json")
    assert live_monitor.ice_servers() == live_monitor.DEFAULT_ICE
