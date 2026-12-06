"""Read-only SQLAlchemy Core repository for C02 structured tables (`skill_profile.*`).

C03 reads only the structured v2 tables (`student_profiles`, `profile_skills`,
`profile_evidence`, `education_records`, `experience_records`) and never queries
the legacy `skill_profile.user_profiles` JSONB table.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    Uuid,
    desc,
    select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.common import UpstreamQueryError

# Separate Core metadata for skill_profile; never registered on readiness Base.metadata.
skill_profile_metadata = MetaData(schema="skill_profile")


def _text_array():
    return ARRAY(Text).with_variant(JSON(), "sqlite")


student_profiles_table = Table(
    "student_profiles",
    skill_profile_metadata,
    Column("profile_id", Uuid(as_uuid=True), primary_key=True),
    Column("user_id", Uuid(as_uuid=True), nullable=False),
    Column("profile_version", String(40), nullable=False),
    Column("domain_id", String(50)),
    Column("completeness_score", Numeric(5, 4)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

profile_skills_table = Table(
    "profile_skills",
    skill_profile_metadata,
    Column("profile_skill_id", Uuid(as_uuid=True), primary_key=True),
    Column("student_profile_id", Uuid(as_uuid=True), nullable=False),
    Column("skill_id", String(50)),
    Column("candidate_skill_id", Uuid(as_uuid=True)),
    Column("standard_name", String(255), nullable=False),
    Column("primary_observed_term", Text),
    Column("observed_terms", _text_array(), nullable=False),
    Column("mapping_status", String(50), nullable=False),
    Column("skill_type", String(50), nullable=False),
    Column("evidence_confidence", Numeric(5, 4), nullable=True),
    Column("proficiency_score", Numeric(5, 4)),
    Column("proficiency_level", String(20)),
    Column("proficiency_source", String(30)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

profile_evidence_table = Table(
    "profile_evidence",
    skill_profile_metadata,
    Column("evidence_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_skill_id", Uuid(as_uuid=True), nullable=False),
    Column("source_type", String(30)),
    Column("source_name", Text),
    Column("evidence_type", String(40)),
    Column("excerpt", Text),
    Column("verified", Boolean, nullable=False),
)

education_records_table = Table(
    "education_records",
    skill_profile_metadata,
    Column("education_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_id", Uuid(as_uuid=True), nullable=False),
    Column("qualification_level", String(40)),
    Column("field_of_study", Text),
    Column("completion_status", String(20)),
    Column("institution", Text),
    Column("start_date", Date),
    Column("end_date", Date),
)

experience_records_table = Table(
    "experience_records",
    skill_profile_metadata,
    Column("experience_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_id", Uuid(as_uuid=True), nullable=False),
    Column("position", Text),
    Column("role_id", String(50)),
    Column("candidate_role_id", Uuid(as_uuid=True)),
    Column("mapping_status", String(50)),
    Column("experience_type", String(40)),
    Column("organisation", Text),
    Column("start_date", Date),
    Column("end_date", Date),
    Column("is_current", Boolean),
    Column("description", Text),
)


class C02ProfileAvailability(str, Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class C02StudentProfileHeader:
    profile_id: uuid.UUID
    user_id: uuid.UUID
    profile_version: str
    domain_id: str | None
    completeness_score: Decimal | None
    created_at: datetime


@dataclass(frozen=True)
class C02ProfileSkillRecord:
    profile_skill_id: uuid.UUID
    student_profile_id: uuid.UUID
    skill_id: str | None
    candidate_skill_id: uuid.UUID | None
    standard_name: str
    primary_observed_term: str | None
    observed_terms: tuple[str, ...]
    mapping_status: str
    skill_type: str
    evidence_confidence: Decimal | None
    proficiency_score: Decimal | None
    proficiency_level: str | None
    proficiency_source: str | None
    created_at: datetime


@dataclass(frozen=True)
class C02ProfileEvidenceRecord:
    evidence_id: uuid.UUID
    profile_skill_id: uuid.UUID
    source_type: str | None
    source_name: str | None
    evidence_type: str | None
    excerpt: str | None
    verified: bool


@dataclass(frozen=True)
class C02EducationRecord:
    education_id: uuid.UUID
    profile_id: uuid.UUID
    qualification_level: str | None
    field_of_study: str | None
    completion_status: str | None
    institution: str | None
    start_date: date | None
    end_date: date | None


@dataclass(frozen=True)
class C02ExperienceRecord:
    experience_id: uuid.UUID
    profile_id: uuid.UUID
    position: str | None
    role_id: str | None
    candidate_role_id: uuid.UUID | None
    mapping_status: str | None
    experience_type: str | None
    organisation: str | None
    start_date: date | None
    end_date: date | None
    is_current: bool | None
    description: str | None


@dataclass(frozen=True)
class C02StudentProfileBundle:
    header: C02StudentProfileHeader
    skills: tuple[C02ProfileSkillRecord, ...]
    evidence: tuple[C02ProfileEvidenceRecord, ...]
    education_records: tuple[C02EducationRecord, ...]
    experience_records: tuple[C02ExperienceRecord, ...]


@dataclass(frozen=True)
class C02StudentProfileLookupResult:
    """Distinguishes an existing structured profile (even with empty children) from unavailable source data."""

    status: C02ProfileAvailability
    profile: C02StudentProfileBundle | None = None
    reason: str | None = None


def _as_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _to_header(row: Any) -> C02StudentProfileHeader:
    return C02StudentProfileHeader(
        profile_id=_as_uuid(row.profile_id),  # type: ignore[arg-type]
        user_id=_as_uuid(row.user_id),  # type: ignore[arg-type]
        profile_version=row.profile_version,
        domain_id=row.domain_id,
        completeness_score=_as_decimal(row.completeness_score),
        created_at=row.created_at,
    )


class UpstreamC02Repository:
    """Read-only access to C02 structured `skill_profile` tables."""

    async def list_profile_versions(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> list[C02StudentProfileHeader]:
        t = student_profiles_table.c
        stmt = (
            select(student_profiles_table)
            .where(t.user_id == user_id)
            .order_by(desc(t.created_at), desc(t.profile_id))
            .limit(limit)
            .offset(offset)
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "skill_profile",
                f"Failed to list structured profile versions for user {user_id}",
                exc,
            ) from exc
        return [_to_header(row) for row in rows]

    async def get_latest_profile_for_user(
        self, session: AsyncSession, user_id: uuid.UUID
    ) -> C02StudentProfileLookupResult:
        t = student_profiles_table.c
        stmt = (
            select(student_profiles_table)
            .where(t.user_id == user_id)
            .order_by(desc(t.created_at), desc(t.profile_id))
            .limit(1)
        )
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "skill_profile",
                f"Failed to query latest structured profile for user {user_id}",
                exc,
            ) from exc

        if row is None:
            return C02StudentProfileLookupResult(
                status=C02ProfileAvailability.UNAVAILABLE,
                profile=None,
                reason=(
                    f"No structured student profile found in skill_profile.student_profiles "
                    f"for user_id={user_id}"
                ),
            )
        bundle = await self._load_bundle_for_header(session, _to_header(row))
        return C02StudentProfileLookupResult(
            status=C02ProfileAvailability.AVAILABLE, profile=bundle
        )

    async def get_profile_by_id(
        self, session: AsyncSession, source_profile_id: uuid.UUID
    ) -> C02StudentProfileLookupResult:
        stmt = select(student_profiles_table).where(
            student_profiles_table.c.profile_id == source_profile_id
        )
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "skill_profile",
                f"Failed to query structured profile {source_profile_id}",
                exc,
            ) from exc

        if row is None:
            return C02StudentProfileLookupResult(
                status=C02ProfileAvailability.UNAVAILABLE,
                profile=None,
                reason=(
                    f"No structured student profile found in skill_profile.student_profiles "
                    f"for profile_id={source_profile_id}"
                ),
            )
        bundle = await self._load_bundle_for_header(session, _to_header(row))
        return C02StudentProfileLookupResult(
            status=C02ProfileAvailability.AVAILABLE, profile=bundle
        )

    async def get_profile_by_version(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        profile_version: str,
    ) -> C02StudentProfileLookupResult:
        t = student_profiles_table.c
        stmt = select(student_profiles_table).where(
            t.user_id == user_id,
            t.profile_version == profile_version,
        )
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "skill_profile",
                f"Failed to query structured profile for user {user_id} version {profile_version}",
                exc,
            ) from exc

        if row is None:
            return C02StudentProfileLookupResult(
                status=C02ProfileAvailability.UNAVAILABLE,
                profile=None,
                reason=(
                    f"No structured student profile found in skill_profile.student_profiles "
                    f"for user_id={user_id}, profile_version={profile_version}"
                ),
            )
        bundle = await self._load_bundle_for_header(session, _to_header(row))
        return C02StudentProfileLookupResult(
            status=C02ProfileAvailability.AVAILABLE, profile=bundle
        )

    async def _load_bundle_for_header(
        self, session: AsyncSession, header: C02StudentProfileHeader
    ) -> C02StudentProfileBundle:
        pid = header.profile_id
        try:
            skill_rows = (
                await session.execute(
                    select(profile_skills_table)
                    .where(profile_skills_table.c.student_profile_id == pid)
                    .order_by(
                        profile_skills_table.c.standard_name,
                        profile_skills_table.c.profile_skill_id,
                    )
                )
            ).all()

            skill_ids = [_as_uuid(r.profile_skill_id) for r in skill_rows]
            ev_rows: list[Any] = []
            if skill_ids:
                ev_rows = (
                    await session.execute(
                        select(profile_evidence_table)
                        .where(profile_evidence_table.c.profile_skill_id.in_(skill_ids))
                        .order_by(
                            profile_evidence_table.c.profile_skill_id,
                            profile_evidence_table.c.evidence_id,
                        )
                    )
                ).all()

            edu_rows = (
                await session.execute(
                    select(education_records_table)
                    .where(education_records_table.c.profile_id == pid)
                    .order_by(education_records_table.c.education_id)
                )
            ).all()

            exp_rows = (
                await session.execute(
                    select(experience_records_table)
                    .where(experience_records_table.c.profile_id == pid)
                    .order_by(experience_records_table.c.experience_id)
                )
            ).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "skill_profile",
                f"Failed to load structured child records for C02 profile {pid}",
                exc,
            ) from exc

        skills = tuple(
            C02ProfileSkillRecord(
                profile_skill_id=_as_uuid(r.profile_skill_id),  # type: ignore[arg-type]
                student_profile_id=_as_uuid(r.student_profile_id),  # type: ignore[arg-type]
                skill_id=r.skill_id,
                candidate_skill_id=_as_uuid(r.candidate_skill_id),
                standard_name=r.standard_name,
                primary_observed_term=r.primary_observed_term,
                observed_terms=tuple(r.observed_terms or ()),
                mapping_status=r.mapping_status,
                skill_type=r.skill_type,
                evidence_confidence=_as_decimal(r.evidence_confidence),  # type: ignore[arg-type]
                proficiency_score=_as_decimal(r.proficiency_score),
                proficiency_level=r.proficiency_level,
                proficiency_source=r.proficiency_source,
                created_at=r.created_at,
            )
            for r in skill_rows
        )

        evidence = tuple(
            C02ProfileEvidenceRecord(
                evidence_id=_as_uuid(ev.evidence_id),  # type: ignore[arg-type]
                profile_skill_id=_as_uuid(ev.profile_skill_id),  # type: ignore[arg-type]
                source_type=ev.source_type,
                source_name=ev.source_name,
                evidence_type=ev.evidence_type,
                excerpt=ev.excerpt,
                verified=bool(ev.verified),
            )
            for ev in ev_rows
        )

        education_records = tuple(
            C02EducationRecord(
                education_id=_as_uuid(edu.education_id),  # type: ignore[arg-type]
                profile_id=_as_uuid(edu.profile_id),  # type: ignore[arg-type]
                qualification_level=edu.qualification_level,
                field_of_study=edu.field_of_study,
                completion_status=edu.completion_status,
                institution=edu.institution,
                start_date=edu.start_date,
                end_date=edu.end_date,
            )
            for edu in edu_rows
        )

        experience_records = tuple(
            C02ExperienceRecord(
                experience_id=_as_uuid(exp.experience_id),  # type: ignore[arg-type]
                profile_id=_as_uuid(exp.profile_id),  # type: ignore[arg-type]
                position=exp.position,
                role_id=exp.role_id,
                candidate_role_id=_as_uuid(exp.candidate_role_id),
                mapping_status=exp.mapping_status,
                experience_type=exp.experience_type,
                organisation=exp.organisation,
                start_date=exp.start_date,
                end_date=exp.end_date,
                is_current=exp.is_current,
                description=exp.description,
            )
            for exp in exp_rows
        )

        return C02StudentProfileBundle(
            header=header,
            skills=skills,
            evidence=evidence,
            education_records=education_records,
            experience_records=experience_records,
        )
