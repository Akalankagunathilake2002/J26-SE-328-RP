"""End-to-end on a real, throwaway PostgreSQL (TAF task 9): build -> SSKS linking -> save -> review.

Checks what C03 relies on, with the real table definitions of infrastructure/neon/setup.sql (so the
real constraints apply), not SQLite:
- every build or review adds a version and earlier versions stay unchanged;
- all five tables of a version are written together;
- only confirmed education and experience reach the tables; unknown values stay NULL;
- a version never has the same skill twice; proficiency stays NULL.

SSKS is a fake (tests/test_ssks.py), so no other service runs. Skipped unless
C02_TEST_DATABASE_URL names an empty test database; it refuses Neon. At home:

    docker run --rm -d --name c02-test-db -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16
    set C02_TEST_DATABASE_URL=postgresql+asyncpg://postgres:test@localhost:55432/postgres
    .venv/Scripts/python -m pytest tests/test_postgres_integration.py -v
    docker stop c02-test-db
"""
import os
import re
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import SERVICE_DIR
from app.integrations.ssks import default_ssks_resolver
from app.main import app
from app.profile import store as store_module
from app.profile.builder import default_type_detector
from app.profile.store import DatabaseProfileStore, default_profile_store
from tests.conftest import name_based_detector
from tests.test_ssks import FakeSsks, resolver


def candidate_per_name(body):
    """Like SSKS: each new name waits for review under its own candidate ID."""
    return 201, {"candidate_entity_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, body["submitted_name"])),
                 "review_status": "PENDING"}

URL = os.environ.get("C02_TEST_DATABASE_URL", "")
SETUP_SQL = SERVICE_DIR.parents[1] / "infrastructure" / "neon" / "setup.sql"
USER = str(uuid.uuid4())

pytestmark = [
    pytest.mark.skipif(not URL, reason="set C02_TEST_DATABASE_URL to a throwaway PostgreSQL"),
    pytest.mark.anyio,
]

CV = b"""Nimal Perera
Skills
Python, SQL, Docker, Teamwork
Education
BSc (Hons) in Information Technology
Sri Lanka Institute of Information Technology (SLIIT) | 2023 - Present
Experience
Software Engineering Intern, ABC Technologies (Pvt) Ltd
Jun 2025 - Dec 2025
- Built REST APIs in Python and Docker.
"""


def _skill_profile_tables() -> list[str]:
    """The CREATE statements of the skill_profile schema, as on Neon."""
    sql = SETUP_SQL.read_text(encoding="utf-8")
    return re.findall(r"CREATE (?:TABLE|INDEX) IF NOT EXISTS [^;]*skill_profile\.[^;]*;", sql)


@pytest.fixture
async def database(monkeypatch):
    if "neon" in URL.lower():
        pytest.fail("C02_TEST_DATABASE_URL must be a throwaway database, never Neon")
    engine = create_async_engine(URL, connect_args={"server_settings": {"search_path": "skill_profile"}})
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA IF EXISTS skill_profile CASCADE"))
        await connection.execute(text("CREATE SCHEMA skill_profile"))
        for statement in _skill_profile_tables():
            await connection.execute(text(statement))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store_module, "get_sessionmaker", lambda: sessions)
    monkeypatch.setattr(DatabaseProfileStore, "_tables_ready", True)
    yield engine
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA IF EXISTS skill_profile CASCADE"))
    await engine.dispose()


@pytest.fixture
async def client(database):
    ssks = resolver(FakeSsks(propose=candidate_per_name))
    app.dependency_overrides[default_type_detector] = lambda: name_based_detector
    app.dependency_overrides[default_profile_store] = DatabaseProfileStore
    app.dependency_overrides[default_ssks_resolver] = lambda: ssks
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    for dependency in (default_type_detector, default_profile_store, default_ssks_resolver):
        app.dependency_overrides.pop(dependency, None)


async def rows(engine, sql: str) -> list:
    async with engine.connect() as connection:
        return (await connection.execute(text(sql), {"user": USER})).all()


async def test_build_review_and_rebuild_on_postgres(client, database):
    def build():
        return client.post("/api/v1/profile/build", data={"user_id": USER},
                           files=[("files", ("cv.txt", CV, "text/plain"))])

    built = (await build()).json()
    assert built["profile_version"] == "v1"
    assert [e["confirmed"] for e in built["education"] + built["experience"]] == [False, False]

    # The student chose the SSKS role of the internship (F-07); SSKS is off here, so it is kept.
    reviewed = {"education": [{**built["education"][0], "end_date": "2027-06-01"}],
                "experience": [{**built["experience"][0], "role_id": "RL-000045",
                                "role_name": "Software Engineer"}]}
    saved = await client.put(f"/api/v1/profile/users/{USER}/background", json=reviewed)
    assert saved.status_code == 200 and saved.json()["profile_version"] == "v2"
    assert (await build()).json()["profile_version"] == "v3"

    # What C03 reads: the versions, then each version's rows.
    versions = await rows(database, """
        SELECT p.profile_version,
               (SELECT count(*) FROM profile_skills s WHERE s.student_profile_id = p.profile_id),
               (SELECT count(*) FROM education_records e WHERE e.profile_id = p.profile_id),
               (SELECT count(*) FROM experience_records x WHERE x.profile_id = p.profile_id)
        FROM student_profiles p WHERE p.user_id = CAST(:user AS uuid) ORDER BY p.created_at""")
    assert [v[0] for v in versions] == ["v1", "v2", "v3"]
    skill_counts = {v[1] for v in versions}
    assert len(skill_counts) == 1 and skill_counts.pop() > 0      # skills kept in every version
    # v1 had only suggestions: nothing saved until the student reviewed them.
    assert [(v[2], v[3]) for v in versions] == [(0, 0), (1, 1), (1, 1)]

    education = await rows(database, """
        SELECT e.qualification_level, e.field_of_study, e.completion_status, e.start_date, e.end_date
        FROM education_records e JOIN student_profiles p ON p.profile_id = e.profile_id
        WHERE p.profile_version = 'v3' AND p.user_id = CAST(:user AS uuid)""")
    assert [(e[0], e[1], e[2], str(e[3]), str(e[4])) for e in education] == [
        ("SLQF_6", "Information Technology", "IN_PROGRESS", "2023-01-01", "2027-06-01")]

    experience = await rows(database, """
        SELECT x.position, x.experience_type, x.mapping_status, x.role_id, x.is_current
        FROM experience_records x JOIN student_profiles p ON p.profile_id = x.profile_id
        WHERE p.profile_version = 'v3' AND p.user_id = CAST(:user AS uuid)""")
    assert [tuple(x) for x in experience] == [
        ("Software Engineering Intern", "INTERNSHIP", "VERIFIED", "RL-000045", False)]

    duplicates = await rows(database, """
        SELECT s.student_profile_id, coalesce(s.skill_id, s.standard_name), count(*)
        FROM profile_skills s GROUP BY 1, 2 HAVING count(*) > 1""")
    assert duplicates == []
    proficiency = await rows(database, """
        SELECT count(*) FROM profile_skills
        WHERE proficiency_score IS NOT NULL OR proficiency_level IS NOT NULL""")
    assert proficiency[0][0] == 0
