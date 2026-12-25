"""Improvement plans from C03 readiness analyses (app/api/v1/plan_router.py, app/services/improvement_plan.py)."""
import asyncio
import os
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import importlib
from app.core.database import get_db
from app.integrations.callers import Caller, current_caller
from app.main import app
from app.services import improvement_plan as ip

plan_router = importlib.import_module("app.api.v1.plan_router")   # the package re-exports the router object under this name

STUDENT = str(uuid.uuid4())
ANALYSIS = uuid.uuid4()


def payload(user_id=STUDENT, **extra):
    return {
        "analysisId": str(ANALYSIS), "user_id": user_id, "roleId": "R1", "roleName": "Backend Developer",
        "readinessScore": 0.62, "analysisType": "ROLE", "careerLevel": "Entry Level",
        "prioritySkills": [
            {"skillId": "SK_2", "skillName": "Docker", "priorityRank": 2, "learningPriority": 0.7, "gap": 0.4,
             "gapLevel": "MODERATE", "currentProficiencyLevel": "Beginner", "requiredProficiencyLevel": "Intermediate"},
            {"skillId": "SK_1", "skillName": "SQL", "priorityRank": 1, "learningPriority": 0.9, "gap": 0.6, "internal": "x"},
            {"skillId": "SK_3", "skillName": "Kubernetes", "priorityRank": 3},
        ],
        **extra,
    }


def test_skills_in_c03_priority_order_with_only_contract_fields():
    skills = ip.plan_skills(payload(), None)
    assert [s["skillId"] for s in skills] == ["SK_1", "SK_2", "SK_3"]
    assert "internal" not in skills[0] and skills[1]["gapLevel"] == "MODERATE"


def test_selection_is_a_subset_of_the_analysis():
    assert [s["skillName"] for s in ip.plan_skills(payload(), ["SK_3", "SK_1"])] == ["SQL", "Kubernetes"]
    with pytest.raises(HTTPException) as e:
        ip.plan_skills(payload(), ["SK_1", "SK_999"])
    assert e.value.status_code == 422 and "SK_999" in e.value.detail
    with pytest.raises(HTTPException) as e:
        ip.plan_skills(payload(prioritySkills=[]), None)
    assert e.value.status_code == 422


@pytest.fixture
def client(monkeypatch):
    calls = []

    async def c03(analysis_id, caller):
        calls.append((analysis_id, caller.token))
        return payload()
    monkeypatch.setattr(plan_router, "readiness_analysis", c03)

    def make(user_id=STUDENT, role="user"):
        app.dependency_overrides[current_caller] = lambda: Caller(id=user_id, full_name="S", email="s@example.com", role=role, token="tok")
        app.dependency_overrides[get_db] = lambda: None          # these cases stop before the database
        return TestClient(app)
    make.calls = calls
    yield make
    app.dependency_overrides.clear()


def test_needs_a_login():
    assert TestClient(app).post("/api/v1/learning/improvement-plans", json={"analysis_id": str(ANALYSIS)}).status_code == 401


def test_only_the_analysed_student_gets_a_plan(client):
    other = client(user_id=str(uuid.uuid4()), role="admin")          # C03 lets admins read; C04 still refuses
    assert other.post("/api/v1/learning/improvement-plans", json={"analysis_id": str(ANALYSIS)}).status_code == 404
    assert client.calls[-1] == (str(ANALYSIS), "tok")                 # fetched from C03 with the caller's token


def test_unknown_selected_skill(client):
    res = client().post("/api/v1/learning/improvement-plans", json={"analysis_id": str(ANALYSIS), "selected_skill_ids": ["SK_1", "nope"]})
    assert res.status_code == 422


def test_c03_answers(monkeypatch):
    import httpx
    from app.integrations import callers

    real = httpx.AsyncClient

    def run(status, body):
        transport = httpx.MockTransport(lambda req: httpx.Response(status, json=body))
        monkeypatch.setattr(callers.httpx, "AsyncClient", lambda *a, **k: real(*a, **{**k, "transport": transport}))
        caller = Caller(id=STUDENT, full_name="S", email="s", role="user", token="t")
        return asyncio.run(callers.readiness_analysis(str(ANALYSIS), caller))

    assert run(200, {"analysisId": "a"}) == {"analysisId": "a"}
    for status, expected in ((403, 404), (404, 404), (400, 409), (500, 502)):
        with pytest.raises(HTTPException) as e:
            run(status, {"detail": "Analysis has not completed successfully"})
        assert e.value.status_code == expected


# ---------------------------------------------------------------- against a real Postgres (TEST_DATABASE_URL)
@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL (an empty Postgres database)")
def test_plan_in_the_database():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.database import Base
    from app.models.learning import (EduMastery, EduReviewItem, StudentLearningQuery, StudentLearningSession,
                                     StudentTopicProgress)

    async def run():
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        tables = [m.__table__ for m in (StudentLearningSession, StudentLearningQuery, StudentTopicProgress,
                                        EduMastery, EduReviewItem)]
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables))
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        Session = async_sessionmaker(engine, expire_on_commit=False)
        async with Session() as db:
            plan, resumed = await ip.create_or_resume(db, STUDENT, ANALYSIS, payload(), ["SK_1", "SK_2"])
            assert not resumed and plan.analysis_id == ANALYSIS and plan.target_role == "Backend Developer"
            assert plan.analysis_context["selected_skill_ids"] == ["SK_1", "SK_2"]
            assert plan.analysis_context["analysis"]["analysisType"] == "ROLE"

            # Quiz results recorded by the Edu Assistant count as plan progress (topic = skill name)
            for level, correct in (("beginner", 4), ("intermediate", 3), ("advanced", 3)):
                db.add(EduMastery(student_id=STUDENT, topic="SQL", level=level, mcq_correct=correct, mcq_total=4))
            db.add(EduMastery(student_id=STUDENT, topic="docker", level="beginner", mcq_correct=1, mcq_total=4))
            await db.commit()
            d = await ip.describe(db, plan)
            sql, docker = d["skills"]
            assert sql["completed"] and sql["stages"]["advanced"]["best_percent"] == 75 and sql["next_stage"] is None
            assert not docker["completed"] and docker["next_stage"] == "beginner" and docker["stages"]["beginner"]["best_percent"] == 25
            assert d["skills_completed"] == 1

            # Resuming: same plan, new selection, one progress row per skill linked to the analysis
            again, resumed = await ip.create_or_resume(db, STUDENT, ANALYSIS, payload(), ["SK_3"])
            assert resumed and again.id == plan.id and [s["skillId"] for s in (await ip.describe(db, again))["skills"]] == ["SK_3"]
            from sqlalchemy import select
            rows = {r.topic: r for r in (await db.execute(select(StudentTopicProgress))).scalars()}
            assert set(rows) == {"SQL", "Docker", "Kubernetes"} and rows["SQL"].status == "completed"
            assert all(r.analysis_id == ANALYSIS for r in rows.values()) and rows["Kubernetes"].skill_id == "SK_3"
            with pytest.raises(HTTPException):
                await ip.get_plan(db, str(plan.id), str(uuid.uuid4()))       # someone else's plan
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables))
        await engine.dispose()

    asyncio.run(run())


# ---------------------------------------------------------------- the student comes from the login (audit item 3)
def test_learning_endpoints_need_a_login():
    c = TestClient(app)
    other = str(uuid.uuid4())
    for method, path in (("post", "/api/v1/learning/edu/lesson"), ("post", "/api/v1/learning/edu/chat"),
                         ("post", "/api/v1/learning/edu/chat/stream"), ("post", "/api/v1/learning/edu/quiz"),
                         ("post", "/api/v1/learning/edu/grade"), ("post", "/api/v1/learning/edu/mastery"),
                         ("get", f"/api/v1/learning/edu/mastery/{other}"), ("get", f"/api/v1/learning/edu/reviews/{other}"),
                         ("post", f"/api/v1/learning/edu/reviews/{other}/answer"), ("get", f"/api/v1/progress/{other}"),
                         ("get", f"/api/v1/analytics/student-progress/{other}"), ("post", "/api/v1/analytics/export-summary")):
        res = getattr(c, method)(path, json={}) if method == "post" else c.get(path)
        assert res.status_code == 401, (path, res.status_code)


def test_only_your_own_progress(client):
    c = client()
    other = str(uuid.uuid4())
    for path in (f"/api/v1/learning/edu/mastery/{other}", f"/api/v1/learning/edu/reviews/{other}",
                 f"/api/v1/progress/{other}", f"/api/v1/analytics/student-progress/{other}"):
        assert c.get(path).status_code == 403, path


def test_a_student_id_in_the_body_is_replaced(client, monkeypatch):
    er = importlib.import_module("app.api.v1.edu_router")
    seen = {}

    async def record(db, req):
        seen["student"] = req.student_id
        return {"student_id": req.student_id, "entries": [], "reviews_due": 0}
    monkeypatch.setattr(er.edu_assistant, "record_mastery", record)
    res = client().post("/api/v1/learning/edu/mastery", json={
        "student_id": str(uuid.uuid4()), "topic": "SQL", "level": "beginner", "mcq_correct": 1, "mcq_total": 2,
        "missed_mcqs": []})
    assert res.status_code == 200 and seen["student"] == STUDENT


def test_sql_file_split_keeps_do_blocks_whole():
    from app.main import sql_statements
    statements = sql_statements(os.path.join(os.path.dirname(ip.__file__), "..", "core", "plan_keys.sql"))
    assert len(statements) == 7 and all(s.rstrip().endswith(";") for s in statements)
    assert any(s.startswith("DO $$") and s.rstrip().endswith("END $$;") for s in statements)


# ---------------------------------------------------------------- database: keys, plan progress, migration
@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="needs TEST_DATABASE_URL (an empty Postgres database)")
def test_plan_keys_in_the_database():
    from sqlalchemy import select, text
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.core.database import Base
    from app.main import sql_statements
    from app.models.learning import (EduMastery, EduReviewItem, LearningDocument, StudentLearningQuery,
                                     StudentLearningSession, StudentTopicProgress)
    from app.services import vector_store

    tables = [m.__table__ for m in (StudentLearningSession, StudentLearningQuery, StudentTopicProgress, EduMastery,
                                    EduReviewItem)]
    keys_sql = sql_statements(os.path.join(os.path.dirname(ip.__file__), "..", "core", "plan_keys.sql"))

    async def run():
        engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables))
            await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
        Session = async_sessionmaker(engine, expire_on_commit=False)

        # 1. Two requests starting the same plan at once: one plan, both get it
        async def start():
            async with Session() as db:
                plan, resumed = await ip.create_or_resume(db, STUDENT, ANALYSIS, payload(), ["SK_1", "SK_2"])
                return plan.id, resumed
        results = await asyncio.gather(*(start() for _ in range(6)))
        assert len({pid for pid, _ in results}) == 1 and sum(not r for _, r in results) == 1
        async with Session() as db:
            assert await db.scalar(select(func_count()).select_from(StudentLearningSession)) == 1

            # 2. A second analysis for the same role and skill: its own progress rows, nothing shared
            second = uuid.uuid4()
            plan2, _ = await ip.create_or_resume(db, STUDENT, second, payload(analysisId=str(second)), ["SK_1"])
            plan1 = await ip.find_plan(db, STUDENT, ANALYSIS)
            rows = (await db.execute(select(StudentTopicProgress).where(StudentTopicProgress.skill_id == "SK_1"))).scalars().all()
            assert sorted(str(r.analysis_id) for r in rows) == sorted([str(ANALYSIS), str(second)])

            # General learning on the same topic and role keeps its own row too
            from app.services.progress_service import progress_service
            await progress_service.record_query_progress(db, STUDENT, "Backend Developer", "q", "a", "SQL")
            assert await db.scalar(select(func_count()).select_from(StudentTopicProgress).where(
                StudentTopicProgress.topic == "SQL")) == 3

            # A lesson studied in plan 2 counts for plan 2 only; another student's plan id is ignored
            await ip.record_study(db, str(plan2.id), STUDENT, "sql")
            await ip.record_study(db, str(plan2.id), str(uuid.uuid4()), "SQL")
            d1, d2 = await ip.describe(db, plan1), await ip.describe(db, plan2)
            assert d2["skills"][0]["lessons_studied"] == 1 and d2["skills"][0]["last_studied_at"]
            assert d1["skills"][0]["lessons_studied"] == 0

            # Completion is marked on the plan's own row
            for level in ("beginner", "intermediate", "advanced"):
                db.add(EduMastery(student_id=STUDENT, topic="SQL", level=level, mcq_correct=4, mcq_total=4))
            await db.commit()
            await ip.describe(db, plan2)
            row2 = (await ip.plan_rows(db, plan2))["SK_1"]
            general = (await db.execute(select(StudentTopicProgress).where(
                StudentTopicProgress.topic == "SQL", StudentTopicProgress.analysis_id.is_(None)))).scalar_one()
            assert row2.status == "completed" and general.status == "in_progress"

        # 3. The migration on an older database: duplicate plans and the old full topic key
        async with engine.begin() as conn:
            await conn.execute(text("DROP INDEX uq_learning_session_plan"))
            await conn.execute(text("DROP INDEX uq_topic_progress_plan_skill"))
            await conn.execute(text("DROP INDEX idx_student_topic_unique"))
            # An old database's progress: one row per student, topic and role (a plan row among them)
            await conn.execute(text("DELETE FROM student_topic_progress"))
            await conn.execute(text("CREATE UNIQUE INDEX idx_student_topic_unique ON student_topic_progress "
                                    "(student_id, topic, target_role)"))
            await conn.execute(text("INSERT INTO student_topic_progress (id, student_id, topic, target_role, analysis_id, "
                                    "skill_id) VALUES (:i, :s, 'SQL', 'R', :a, 'SK_1'), (:j, :s, 'Git', 'R', NULL, NULL)"),
                               {"i": uuid.uuid4(), "j": uuid.uuid4(), "s": STUDENT, "a": ANALYSIS})
            dup = uuid.uuid4()
            older, newer = uuid.uuid4(), uuid.uuid4()
            from datetime import datetime, timezone
            for pid, when in ((older, datetime(2026, 12, 1, tzinfo=timezone.utc)), (newer, datetime(2026, 12, 2, tzinfo=timezone.utc))):
                await conn.execute(text("INSERT INTO student_learning_sessions (id, student_id, target_role, analysis_id, "
                                        "created_at) VALUES (:i, :s, 'R', :a, :w)"),
                                   {"i": pid, "s": STUDENT, "a": dup, "w": when})
            query_id = uuid.uuid4()
            await conn.execute(text("INSERT INTO student_learning_queries (id, session_id, student_id, question, answer) "
                                    "VALUES (:i, :p, :s, 'q', 'a')"), {"i": query_id, "p": older, "s": STUDENT})
        for _ in range(2):                                     # safe to run again
            async with engine.begin() as conn:
                for statement in keys_sql:
                    await conn.execute(text(statement))
        async with engine.connect() as conn:
            ids = (await conn.execute(text("SELECT id FROM student_learning_sessions WHERE analysis_id = :a"),
                                      {"a": dup})).scalars().all()
            assert ids == [newer]
            assert (await conn.execute(text("SELECT session_id FROM student_learning_queries WHERE id = :i"),
                                       {"i": query_id})).scalar() == newer
            defs = dict((await conn.execute(text("SELECT indexname, indexdef FROM pg_indexes WHERE tablename IN "
                                                 "('student_learning_sessions', 'student_topic_progress')"))).all())
            assert "WHERE (analysis_id IS NULL)" in defs["idx_student_topic_unique"]
            assert (await conn.execute(text("SELECT count(*) FROM student_topic_progress"))).scalar() == 2
            assert "WHERE (analysis_id IS NOT NULL)" in defs["uq_topic_progress_plan_skill"]
            assert "WHERE (analysis_id IS NOT NULL)" in defs["uq_learning_session_plan"]

        # 4. A role the curriculum doesn't name: retrieval and topics use all material instead of nothing
        async with engine.begin() as conn:
            await conn.run_sync(lambda c: LearningDocument.__table__.create(c, checkfirst=True))
            await conn.execute(text("DELETE FROM learning_documents"))
            await conn.execute(text("INSERT INTO learning_documents (id, title, source, topic, target_role) VALUES "
                                    "(:a, 'x', 's', 'SQL', 'Backend Developer'), (:b, 'y', 's', 'Git', 'All Roles')"),
                               {"a": uuid.uuid4(), "b": uuid.uuid4()})
        vector_store._role_cache.clear()
        async with Session() as db:
            assert await vector_store.curriculum_role(db, "Backend Developer") == "Backend Developer"
            assert await vector_store.curriculum_role(db, "Junior Platform Reliability Engineer") is None
            from app.services.edu_assistant import role_topics
            assert set(await role_topics(db, "Junior Platform Reliability Engineer")) == {"SQL", "Git"}

        async with engine.begin() as conn:
            await conn.run_sync(lambda c: Base.metadata.drop_all(c, tables=tables + [LearningDocument.__table__]))
        await engine.dispose()

    def func_count():
        from sqlalchemy import func
        return func.count()

    asyncio.run(run())
