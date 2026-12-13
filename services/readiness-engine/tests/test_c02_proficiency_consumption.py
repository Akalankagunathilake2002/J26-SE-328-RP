"""C03 compatibility tests for C02-persisted student proficiency versions."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import uuid

from app.repositories.readiness_repo import ReadinessSnapshotRepository
from app.repositories.upstream_c02_repo import (
    C02ProfileAvailability,
    UpstreamC02Repository,
    profile_skills_table,
    student_profiles_table,
)
from tests.mock_db import (
    SqliteAsyncSessionMaker,
    SyncSqliteAsyncSession,
    make_sqlite_session_factory,
    run_coro,
)


def test_c03_consumes_c02_proficiency_sources_and_preserves_evidence_confidence():
    factory = make_sqlite_session_factory()
    user_id = uuid.uuid4()
    profile_id = uuid.uuid4()
    now = datetime.now(UTC)

    with factory() as s:
        s.execute(
            student_profiles_table.insert().values(
                profile_id=profile_id,
                user_id=user_id,
                profile_version="v2",
                domain_id="DOM-IT",
                completeness_score=Decimal("0.8500"),
                created_at=now,
            )
        )
        s.execute(
            profile_skills_table.insert().values(
                [
                    {
                        "profile_skill_id": uuid.uuid4(),
                        "student_profile_id": profile_id,
                        "skill_id": "SK-000001",
                        "candidate_skill_id": None,
                        "standard_name": "Python",
                        "primary_observed_term": "Python",
                        "observed_terms": ["Python"],
                        "mapping_status": "VERIFIED",
                        "skill_type": "TECHNICAL",
                        "evidence_confidence": Decimal("0.9200"),
                        "proficiency_score": Decimal("0.6667"),
                        "proficiency_level": "INTERMEDIATE",
                        "proficiency_source": "SELF_REPORTED",
                        "created_at": now,
                    },
                    {
                        "profile_skill_id": uuid.uuid4(),
                        "student_profile_id": profile_id,
                        "skill_id": "SK-000002",
                        "candidate_skill_id": None,
                        "standard_name": "SQL",
                        "primary_observed_term": "SQL",
                        "observed_terms": ["SQL"],
                        "mapping_status": "VERIFIED",
                        "skill_type": "TECHNICAL",
                        "evidence_confidence": Decimal("0.7500"),
                        "proficiency_score": None,
                        "proficiency_level": None,
                        "proficiency_source": "NOT_ASSESSED",
                        "created_at": now,
                    },
                    {
                        "profile_skill_id": uuid.uuid4(),
                        "student_profile_id": profile_id,
                        "skill_id": "SK-000003",
                        "candidate_skill_id": None,
                        "standard_name": "Docker",
                        "primary_observed_term": "Docker",
                        "observed_terms": ["Docker"],
                        "mapping_status": "VERIFIED",
                        "skill_type": "TECHNICAL",
                        "evidence_confidence": Decimal("0.6000"),
                        "proficiency_score": None,
                        "proficiency_level": None,
                        "proficiency_source": None,
                        "created_at": now,
                    },
                ]
            )
        )
        s.commit()

    c02_repo = UpstreamC02Repository()
    readiness_repo = ReadinessSnapshotRepository()

    async def _verify():
        async with SyncSqliteAsyncSession(factory()) as session:
            lookup = await c02_repo.get_latest_profile_for_user(session, user_id)
            assert lookup.status == C02ProfileAvailability.AVAILABLE
            assert lookup.profile is not None
            assert lookup.profile.header.profile_version == "v2"

            ingested = await readiness_repo.ingest_student_profile_snapshot(session, lookup)
            assert ingested.snapshot is not None
            by_id = {sk.skill_id: sk for sk in ingested.snapshot.skills}

            assert by_id["SK-000001"].proficiency_level == "INTERMEDIATE"
            assert by_id["SK-000001"].proficiency_score == Decimal("0.6667")
            assert by_id["SK-000001"].proficiency_source == "SELF_REPORTED"
            assert by_id["SK-000001"].evidence_confidence == Decimal("0.9200")

            assert by_id["SK-000002"].proficiency_level is None
            assert by_id["SK-000002"].proficiency_score is None
            assert by_id["SK-000002"].proficiency_source == "NOT_ASSESSED"
            assert by_id["SK-000002"].evidence_confidence == Decimal("0.7500")

            assert by_id["SK-000003"].proficiency_level is None
            assert by_id["SK-000003"].proficiency_score is None
            assert by_id["SK-000003"].proficiency_source is None
            assert by_id["SK-000003"].evidence_confidence == Decimal("0.6000")

    run_coro(_verify())
