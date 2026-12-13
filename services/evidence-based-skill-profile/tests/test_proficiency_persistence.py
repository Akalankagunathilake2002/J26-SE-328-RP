"""Tests for Stage 3.2 C02 student skill proficiency persistence, versioning, and auth."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
import os
import importlib.util
from pathlib import Path
import sys
import types
import uuid

from fastapi import APIRouter, FastAPI, HTTPException, status
from httpx import ASGITransport, AsyncClient
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

SERVICE_DIR = Path(__file__).resolve().parents[1]
if str(SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICE_DIR))

if importlib.util.find_spec("spacy") is None:
    routers_pkg = types.ModuleType("app.api.routers")
    routers_pkg.__path__ = [str(SERVICE_DIR / "app" / "api" / "routers")]  # type: ignore[attr-defined]
    sys.modules.setdefault("app.api.routers", routers_pkg)

from app.api.dependencies import AuthenticatedUser, require_authenticated_user  # noqa: E402
from app.api.routers.proficiency import router as proficiency_router  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.models.profile import (  # noqa: E402
    EducationRecord,
    ExperienceRecord,
    ProfileEvidenceRecord,
    ProfileSkillRecord,
    SavedProfile,
    StudentProfile,
)
from app.profile.proficiency_store import ProficiencyStore, default_proficiency_store  # noqa: E402


def _build_test_app(store: ProficiencyStore) -> FastAPI:
    app = FastAPI()
    api_router = APIRouter(prefix="/api/v1/profile")
    api_router.include_router(proficiency_router)
    app.include_router(api_router)
    app.dependency_overrides[default_proficiency_store] = lambda: store
    return app


async def _make_db_sessionmaker(tmp_path: Path) -> async_sessionmaker[AsyncSession]:
    db_path = tmp_path / "c02_proficiency_test.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path.as_posix()}", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _seed_student_v1(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
) -> dict[str, uuid.UUID]:
    now = datetime(2026, 12, 10, tzinfo=UTC)
    v1_id = uuid.uuid4()
    sk_py_id = uuid.uuid4()
    sk_sql_id = uuid.uuid4()
    sk_unmapped_id = uuid.uuid4()
    ev_py_id = uuid.uuid4()
    edu_id = uuid.uuid4()
    exp_id = uuid.uuid4()

    async with session_factory() as s:
        s.add(
            SavedProfile(
                user_id=str(user_id),
                profile={"skills": [{"name": "Python"}], "documents": []},
                updated_at=now,
            )
        )
        s.add(
            StudentProfile(
                profile_id=v1_id,
                user_id=user_id,
                profile_version="v1",
                domain_id="DOM-IT",
                completeness_score=Decimal("0.8000"),
                created_at=now,
            )
        )
        await s.flush()

        s.add_all(
            [
                ProfileSkillRecord(
                    profile_skill_id=sk_py_id,
                    student_profile_id=v1_id,
                    skill_id="SK-000001",
                    candidate_skill_id=None,
                    standard_name="Python",
                    primary_observed_term="Python",
                    observed_terms=["Python"],
                    mapping_status="VERIFIED",
                    skill_type="TECHNICAL",
                    evidence_confidence=Decimal("0.9200"),
                    proficiency_score=None,
                    proficiency_level=None,
                    proficiency_source=None,
                    created_at=now,
                ),
                ProfileSkillRecord(
                    profile_skill_id=sk_sql_id,
                    student_profile_id=v1_id,
                    skill_id="SK-000002",
                    candidate_skill_id=None,
                    standard_name="SQL",
                    primary_observed_term="SQL",
                    observed_terms=["SQL"],
                    mapping_status="VERIFIED",
                    skill_type="TECHNICAL",
                    evidence_confidence=Decimal("0.7500"),
                    proficiency_score=None,
                    proficiency_level=None,
                    proficiency_source=None,
                    created_at=now,
                ),
                ProfileSkillRecord(
                    profile_skill_id=sk_unmapped_id,
                    student_profile_id=v1_id,
                    skill_id=None,
                    candidate_skill_id=None,
                    standard_name="Internal Tooling",
                    primary_observed_term="Internal Tooling",
                    observed_terms=["Internal Tooling"],
                    mapping_status="UNMAPPED",
                    skill_type="TECHNICAL",
                    evidence_confidence=Decimal("0.5000"),
                    proficiency_score=None,
                    proficiency_level=None,
                    proficiency_source=None,
                    created_at=now,
                ),
                EducationRecord(
                    education_id=edu_id,
                    profile_id=v1_id,
                    qualification_level="SLQF_5",
                    field_of_study="Computer Science",
                    completion_status="COMPLETED",
                    institution="University of Colombo",
                    start_date=date(2020, 1, 1),
                    end_date=date(2024, 1, 1),
                ),
                ExperienceRecord(
                    experience_id=exp_id,
                    profile_id=v1_id,
                    position="Software Engineering Intern",
                    role_id=None,
                    candidate_role_id=None,
                    mapping_status="UNMAPPED",
                    experience_type="INTERNSHIP",
                    organisation="Acme Tech",
                    start_date=date(2023, 6, 1),
                    end_date=date(2023, 12, 1),
                    is_current=False,
                    description="Built backend services",
                ),
            ]
        )
        await s.flush()

        s.add(
            ProfileEvidenceRecord(
                evidence_id=ev_py_id,
                profile_skill_id=sk_py_id,
                source_type="CV",
                source_name="cv.pdf",
                evidence_type="PROJECT_DEMONSTRATED",
                excerpt="Built REST APIs in Python",
                verified=True,
            )
        )
        await s.commit()

    return {"v1_id": v1_id, "sk_py_id": sk_py_id, "sk_sql_id": sk_sql_id}


@pytest.mark.anyio
async def test_proficiency_auth_ownership_and_validation(tmp_path: Path):
    factory = await _make_db_sessionmaker(tmp_path)
    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    await _seed_student_v1(factory, owner_id)

    store = ProficiencyStore(session_factory=factory)
    app = _build_test_app(store)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Unauthenticated request rejected with 401.
        unauth = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "SELF_REPORTED",
                    }
                ]
            },
        )
        assert unauth.status_code == 401

        # Authenticated as another user -> 403 Forbidden.
        app.dependency_overrides[require_authenticated_user] = lambda: AuthenticatedUser(
            user_id=other_id, role="user"
        )
        forbidden = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "SELF_REPORTED",
                    }
                ]
            },
        )
        assert forbidden.status_code == 403

        # Authenticated as owner -> test validation errors.
        app.dependency_overrides[require_authenticated_user] = lambda: AuthenticatedUser(
            user_id=owner_id, role="user"
        )

        # Invalid proficiency level.
        bad_level = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "EXPERT",
                        "proficiency_source": "SELF_REPORTED",
                    }
                ]
            },
        )
        assert bad_level.status_code == 422

        # Invalid proficiency source.
        bad_source = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "INFERRED",
                    }
                ]
            },
        )
        assert bad_source.status_code == 422

        # Invalid score for level.
        bad_score = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_score": 0.9,
                        "proficiency_source": "SELF_REPORTED",
                    }
                ]
            },
        )
        assert bad_score.status_code == 422

        # NOT_ASSESSED with a level -> 422.
        bad_not_assessed = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "NOT_ASSESSED",
                    }
                ]
            },
        )
        assert bad_not_assessed.status_code == 422

        # Duplicate skill_ids -> 422.
        dup_skills = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "SELF_REPORTED",
                    },
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "ADVANCED",
                        "proficiency_source": "SELF_REPORTED",
                    },
                ]
            },
        )
        assert dup_skills.status_code == 422

        # Unknown skill_id not in student profile -> 422.
        unknown_skill = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-999999",
                        "proficiency_level": "INTERMEDIATE",
                        "proficiency_source": "SELF_REPORTED",
                    }
                ]
            },
        )
        assert unknown_skill.status_code == 422

        # Empty skills list -> 422.
        empty_payload = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={"skills": []},
        )
        assert empty_payload.status_code == 422


@pytest.mark.anyio
async def test_proficiency_versioning_preserves_history_and_is_idempotent(tmp_path: Path):
    factory = await _make_db_sessionmaker(tmp_path)
    owner_id = uuid.uuid4()
    seeded = await _seed_student_v1(factory, owner_id)

    store = ProficiencyStore(session_factory=factory)
    app = _build_test_app(store)
    app.dependency_overrides[require_authenticated_user] = lambda: AuthenticatedUser(
        user_id=owner_id, role="user"
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Update SK-000001 -> INTERMEDIATE, SK-000002 -> NOT_ASSESSED.
        res1 = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "INTERMEDIATE",
                        "proficiency_source": "SELF_REPORTED",
                    },
                    {
                        "skill_id": "SK-000002",
                        "proficiency_source": "NOT_ASSESSED",
                    },
                ]
            },
        )
        assert res1.status_code == 200
        body1 = res1.json()
        assert body1["profile_version"] == "v2"
        assert body1["previous_profile_version"] == "v1"
        assert body1["version_created"] is True
        assert body1["updated_count"] == 2

        by_id = {s["skill_id"]: s for s in body1["skills"]}
        assert by_id["SK-000001"]["proficiency_level"] == "INTERMEDIATE"
        assert by_id["SK-000001"]["proficiency_score"] == pytest.approx(0.6667, abs=1e-4)
        assert by_id["SK-000001"]["proficiency_source"] == "SELF_REPORTED"
        assert by_id["SK-000001"]["evidence_confidence"] == pytest.approx(0.92, abs=1e-4)

        assert by_id["SK-000002"]["proficiency_level"] is None
        assert by_id["SK-000002"]["proficiency_score"] is None
        assert by_id["SK-000002"]["proficiency_source"] == "NOT_ASSESSED"
        assert by_id["SK-000002"]["evidence_confidence"] == pytest.approx(0.75, abs=1e-4)

        # 2. Repeated identical update must NOT create v3.
        res_dup = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "INTERMEDIATE",
                        "proficiency_source": "SELF_REPORTED",
                    },
                    {
                        "skill_id": "SK-000002",
                        "proficiency_source": "NOT_ASSESSED",
                    },
                ]
            },
        )
        assert res_dup.status_code == 200
        body_dup = res_dup.json()
        assert body_dup["profile_version"] == "v2"
        assert body_dup["version_created"] is False
        assert body_dup["updated_count"] == 0

        # 3. Update SK-000001 -> ADVANCED and SK-000002 -> BEGINNER creates v3.
        res3 = await client.put(
            f"/api/v1/profile/users/{owner_id}/proficiency",
            json={
                "skills": [
                    {
                        "skill_id": "SK-000001",
                        "proficiency_level": "ADVANCED",
                        "proficiency_source": "SELF_REPORTED",
                    },
                    {
                        "skill_id": "SK-000002",
                        "proficiency_level": "BEGINNER",
                        "proficiency_source": "SELF_REPORTED",
                    },
                ]
            },
        )
        assert res3.status_code == 200
        body3 = res3.json()
        assert body3["profile_version"] == "v3"
        assert body3["previous_profile_version"] == "v2"
        assert body3["version_created"] is True

    # Verify database state: v1 untouched, v3 has all skills, evidence, education, experience, and user_profiles untouched.
    async with factory() as s:
        v1_skills = list(
            (
                await s.scalars(
                    select(ProfileSkillRecord).where(
                        ProfileSkillRecord.student_profile_id == seeded["v1_id"]
                    )
                )
            ).all()
        )
        assert all(sk.proficiency_level is None and sk.proficiency_source is None for sk in v1_skills)

        v3_id = uuid.UUID(body3["profile_id"])
        v3_header = await s.get(StudentProfile, v3_id)
        assert v3_header is not None
        assert v3_header.domain_id == "DOM-IT"
        assert v3_header.completeness_score == Decimal("0.8000")

        v3_skills = list(
            (
                await s.scalars(
                    select(ProfileSkillRecord).where(
                        ProfileSkillRecord.student_profile_id == v3_id
                    )
                )
            ).all()
        )
        assert len(v3_skills) == 3  # includes UNMAPPED skill preserved!
        v3_ev = list(
            (
                await s.scalars(
                    select(ProfileEvidenceRecord).where(
                        ProfileEvidenceRecord.profile_skill_id.in_(
                            [sk.profile_skill_id for sk in v3_skills]
                        )
                    )
                )
            ).all()
        )
        assert len(v3_ev) == 1 and v3_ev[0].verified is True

        v3_edu = list(
            (
                await s.scalars(
                    select(EducationRecord).where(EducationRecord.profile_id == v3_id)
                )
            ).all()
        )
        v3_exp = list(
            (
                await s.scalars(
                    select(ExperienceRecord).where(ExperienceRecord.profile_id == v3_id)
                )
            ).all()
        )
        assert len(v3_edu) == 1 and v3_edu[0].institution == "University of Colombo"
        assert len(v3_exp) == 1 and v3_exp[0].organisation == "Acme Tech"

        saved_json = await s.get(SavedProfile, str(owner_id))
        assert saved_json is not None
        assert saved_json.profile == {"skills": [{"name": "Python"}], "documents": []}

    # --- GET /users/{user_id}/proficiency returns latest version (v3) with auth/ownership ---
    other_id = uuid.uuid4()
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://testserver",
    ) as client:
        # 1. Owner retrieves latest v3 proficiencies.
        get_ok = await client.get(f"/api/v1/profile/users/{owner_id}/proficiency")
        assert get_ok.status_code == 200
        get_body = get_ok.json()
        assert get_body["profile_id"] == str(v3_id)
        assert get_body["profile_version"] == "v3"
        by_skill = {sk["skill_id"]: sk for sk in get_body["skills"]}
        assert by_skill["SK-000001"]["proficiency_level"] == "ADVANCED"
        assert by_skill["SK-000001"]["proficiency_source"] == "SELF_REPORTED"
        assert by_skill["SK-000001"]["evidence_confidence"] == pytest.approx(0.92, abs=1e-4)
        assert by_skill["SK-000002"]["proficiency_level"] == "BEGINNER"
        assert by_skill["SK-000002"]["proficiency_source"] == "SELF_REPORTED"
        assert by_skill["SK-000002"]["evidence_confidence"] == pytest.approx(0.75, abs=1e-4)

        # 2. Another user cannot read owner's proficiency (403).
        get_forbidden = await client.get(f"/api/v1/profile/users/{other_id}/proficiency")
        assert get_forbidden.status_code == 403

        # 3. Missing structured profile -> 404 for authenticated owner without profile.
        app.dependency_overrides[require_authenticated_user] = lambda: AuthenticatedUser(
            user_id=other_id, role="user"
        )
        get_missing = await client.get(f"/api/v1/profile/users/{other_id}/proficiency")
        assert get_missing.status_code == 404

        # 4. Unauthenticated request -> 401.
        app.dependency_overrides.pop(require_authenticated_user, None)
        get_unauth = await client.get(f"/api/v1/profile/users/{owner_id}/proficiency")
        assert get_unauth.status_code == 401
