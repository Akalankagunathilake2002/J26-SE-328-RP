"""Structured, versioned profiles for C03 (TAF task 9): student_profiles, profile_skills and
profile_evidence rows, written together with the JSON profile."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.base import Base
from app.models.profile import ProfileEvidenceRecord, ProfileSkillRecord, StudentProfile
from app.profile import store as store_module
from app.profile.builder import fuse_skills
from app.profile.store import DatabaseProfileStore
from app.profile.structured import structured_rows, version_number
from app.schemas.evidence import EvidenceType, SourceType
from app.schemas.extraction import SectionType, SkillMention
from app.schemas.normalisation import MatchMethod
from app.schemas.profile import SkillProfile

USER = "6f1c2a3e-8d4b-4c5a-9e7f-0a1b2c3d4e5f"
NATURES = {"SK-000899": "TECHNICAL", "SK-000025": "OTHER", "SK-000035": "BEHAVIOURAL",
           "C02-000001": "TECHNICAL"}
NOW = datetime(2026, 12, 7, tzinfo=UTC)


def mention(skill_id, name, text, sentence, evidence=EvidenceType.CV_SELF_REPORTED):
    return SkillMention(skill_id=skill_id, name=name, matched_text=text, start=0, end=len(text),
                        section=SectionType.SKILLS, sentence=sentence, method="dictionary",
                        evidence_type=evidence)


def sample_profile() -> SkillProfile:
    cv, report = ("cv.pdf", SourceType.CV), ("report.pdf", SourceType.PROJECT_DESCRIPTION)
    found = [
        (*cv, mention("SK-000899", "Python", "Python", "Python, Java")),
        (*cv, mention("SK-000899", "Python", "python", "Python, Java")),  # same sentence again
        (*report, mention("SK-000899", "Python", "Python", "Built the API in Python",
                          EvidenceType.PROJECT_DEMONSTRATED)),
        (*report, mention("SK-000899", "Python", "Python", "Tested it in Python",
                          EvidenceType.PROJECT_DEMONSTRATED)),
        (*cv, mention("SK-000025", "labour legislation", "labour law", "Knowledge of labour law")),
        (*cv, mention("SK-000035", "coach employees", "coached staff", "Coached new staff")),
        (*cv, mention("C02-000001", "Deep Learning", "deep learning", "Deep learning")),
    ]
    return SkillProfile(documents=[], skills=fuse_skills(found))


def rows_by_name(profile=None):
    header, skills, evidence, *_ = structured_rows(profile or sample_profile(), uuid.UUID(USER),
                                                   "v1", NOW, NATURES)
    return header, {s.standard_name: s for s in skills}, evidence


def test_a_profile_version_row_leaves_unknown_values_empty():
    header, _, _ = rows_by_name()
    assert header.profile_version == "v1" and header.user_id == uuid.UUID(USER)
    assert header.completeness_score is None and header.domain_id is None


def test_ssks_skills_are_verified_and_c02_skills_unmapped():
    _, skills, _ = rows_by_name()
    assert skills["Python"].mapping_status == "VERIFIED"
    assert skills["Python"].skill_id == "SK-000899"
    # A C02- skill is not in SSKS yet: no SSKS ID, and no SSKS candidate ID either.
    assert skills["Deep Learning"].mapping_status == "UNMAPPED"
    assert skills["Deep Learning"].skill_id is None
    assert skills["Deep Learning"].candidate_skill_id is None


def guessed(skill_id, name, text, method=MatchMethod.FUZZY, section=SectionType.SKILLS):
    """A mention C02 only guessed: a spelling fix (fuzzy) or a match by meaning (semantic)."""
    return SkillMention(skill_id=skill_id, name=name, matched_text=text, start=0, end=len(text),
                        section=section, sentence=f"Used {text}", method="gliner",
                        match_method=method, match_score=0.8,
                        evidence_type=EvidenceType.CV_SELF_REPORTED)


def with_guesses(*mentions) -> SkillProfile:
    """The sample profile plus skills found only by the given guessed mentions."""
    cv = ("cv.pdf", SourceType.CV)
    found = [(m.document, m.source_type, m) for s in sample_profile().skills for m in s.mentions]
    return SkillProfile(documents=[], skills=fuse_skills(found + [(*cv, m) for m in mentions]))


def test_without_ssks_a_guessed_skill_is_not_saved_as_verified():
    # F-05: a spelling fix or a match by meaning is C02's guess, not SSKS's confirmation.
    profile = with_guesses(
        guessed("SK-000777", "JavaScript", "Javascrpit"),
        guessed("SK-000888", "Machine Learning", "trained neural models", MatchMethod.SEMANTIC))
    _, skills, _ = rows_by_name(profile)
    for name in ("JavaScript", "Machine Learning"):
        assert (skills[name].mapping_status, skills[name].skill_id) == ("UNMAPPED", None)
    assert skills["Python"].mapping_status == "VERIFIED"  # found by its name: unchanged


def test_a_skill_also_found_by_its_name_stays_verified():
    profile = with_guesses(guessed("SK-000899", "Python", "Pyhton"))
    _, skills, _ = rows_by_name(profile)
    assert (skills["Python"].mapping_status, skills["Python"].skill_id) == ("VERIFIED", "SK-000899")


def test_confidence_is_saved_and_proficiency_stays_empty():
    profile = sample_profile()
    _, skills, _ = rows_by_name(profile)
    python = next(s for s in profile.skills if s.name == "Python")
    assert skills["Python"].evidence_confidence == Decimal(str(round(python.confidence, 4)))
    for row in skills.values():
        assert (row.proficiency_score, row.proficiency_level, row.proficiency_source) == (
            None, None, None)


def test_skill_types_fit_the_two_allowed_values():
    _, skills, _ = rows_by_name()
    assert skills["coach employees"].skill_type == "BEHAVIOURAL"
    assert skills["labour legislation"].skill_type == "TECHNICAL"  # OTHER -> TECHNICAL
    assert {row.skill_type for row in skills.values()} <= {"TECHNICAL", "BEHAVIOURAL"}


def test_observed_terms_keep_the_words_the_student_used():
    _, skills, _ = rows_by_name()
    assert skills["Python"].observed_terms == ["Python", "python"]
    assert skills["Python"].primary_observed_term == "Python"
    assert skills["labour legislation"].observed_terms == ["labour law"]


def test_each_piece_of_evidence_names_its_document_and_kind():
    _, skills, evidence = rows_by_name()
    python = [e for e in evidence if e.profile_skill_id == skills["Python"].profile_skill_id]
    # The repeated CV sentence is one row; the two report sentences are two.
    assert sorted((e.source_name, e.source_type, e.evidence_type, e.excerpt) for e in python) == [
        ("cv.pdf", "cv", "cv_self_reported", "Python, Java"),
        ("report.pdf", "project_description", "project_demonstrated", "Built the API in Python"),
        ("report.pdf", "project_description", "project_demonstrated", "Tested it in Python"),
    ]
    assert not any(e.verified for e in evidence)


def test_version_numbers():
    assert [version_number(v) for v in ["v1", "v12", "draft", "v"]] == [1, 12, 0, 0]


# The real store, on an SQLite file instead of PostgreSQL.

@pytest.fixture
async def database(tmp_path, monkeypatch):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'profile.db'}")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(store_module, "get_sessionmaker", lambda: sessions)
    monkeypatch.setattr(DatabaseProfileStore, "_tables_ready", True)
    yield sessions
    await engine.dispose()


async def count(sessions, model) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model))


@pytest.mark.anyio
async def test_each_save_adds_a_version_next_to_the_json_profile(database):
    store = DatabaseProfileStore()
    first = await store.save(USER, sample_profile())
    second = await store.save(USER, sample_profile())

    assert (first.profile_version, second.profile_version) == ("v1", "v2")
    assert await count(database, StudentProfile) == 2
    assert await count(database, ProfileSkillRecord) == 2 * 4
    assert await count(database, ProfileEvidenceRecord) == 2 * 6
    loaded = await store.load(USER)
    assert loaded.profile_version == "v2" and len(loaded.skills) == 4


@pytest.mark.anyio
async def test_a_user_id_that_is_not_a_uuid_only_saves_the_json_profile(database):
    store = DatabaseProfileStore()
    result = await store.save("user-1", sample_profile())

    assert result.profile_version is None
    assert (await store.load("user-1")).skills
    assert await count(database, StudentProfile) == 0


@pytest.mark.anyio
async def test_clearing_removes_every_version(database):
    store = DatabaseProfileStore()
    await store.save(USER, sample_profile())
    await store.save(USER, sample_profile())

    assert await store.delete(USER) is True
    for model in (StudentProfile, ProfileSkillRecord, ProfileEvidenceRecord):
        assert await count(database, model) == 0
    assert await store.load(USER) is None
    assert await store.delete(USER) is False
    # Building again starts at v1.
    assert (await store.save(USER, sample_profile())).profile_version == "v1"


CANDIDATE_ID = uuid.UUID("0b5f0e8e-2a3c-4d1e-9f00-123456789abc")


def with_ssks_answer(profile: SkillProfile, name: str, **answer) -> SkillProfile:
    """The profile with SSKS's answer for one skill, as app/profile/ssks_link.py sets it."""
    return profile.model_copy(update={"skills": [
        s.model_copy(update=answer) if s.name == name else s for s in profile.skills]})


def test_ssks_answers_decide_how_skills_are_saved():
    profile = with_ssks_answer(sample_profile(), "Deep Learning",
                               mapping_status="CANDIDATE", candidate_skill_id=CANDIDATE_ID)
    _, skills, _ = rows_by_name(profile)
    deep = skills["Deep Learning"]
    assert (deep.mapping_status, deep.skill_id, deep.candidate_skill_id) == (
        "CANDIDATE", None, CANDIDATE_ID)

    profile = with_ssks_answer(sample_profile(), "Deep Learning",
                               mapping_status="VERIFIED", ssks_skill_id="SK-009999")
    _, skills, _ = rows_by_name(profile)
    assert (skills["Deep Learning"].mapping_status, skills["Deep Learning"].skill_id) == (
        "VERIFIED", "SK-009999")

    profile = with_ssks_answer(sample_profile(), "Python", mapping_status="UNMAPPED")
    _, skills, _ = rows_by_name(profile)
    assert (skills["Python"].mapping_status, skills["Python"].skill_id) == ("UNMAPPED", None)


@pytest.mark.anyio
async def test_a_candidate_is_saved_with_the_version(database):
    profile = with_ssks_answer(sample_profile(), "Deep Learning",
                               mapping_status="CANDIDATE", candidate_skill_id=CANDIDATE_ID)
    await DatabaseProfileStore().save(USER, profile)

    async with database() as session:
        row = await session.scalar(select(ProfileSkillRecord).where(
            ProfileSkillRecord.standard_name == "Deep Learning"))
    assert (row.mapping_status, row.skill_id, row.candidate_skill_id) == (
        "CANDIDATE", None, CANDIDATE_ID)


@pytest.mark.anyio
async def test_the_build_endpoint_returns_the_saved_version(client: AsyncClient):
    cv = [("files", ("cv.txt", b"Skills\nPython, Java\n", "text/plain"))]
    first = await client.post("/api/v1/profile/build", files=cv, data={"user_id": USER})
    second = await client.post("/api/v1/profile/build", files=cv, data={"user_id": USER})

    assert first.json()["profile_version"] == "v1"
    assert second.json()["profile_version"] == "v2"
    mention_ = first.json()["skills"][0]["mentions"][0]
    assert (mention_["document"], mention_["source_type"]) == ("cv.txt", "cv")
