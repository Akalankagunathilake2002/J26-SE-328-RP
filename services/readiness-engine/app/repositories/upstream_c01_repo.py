"""Read-only SQLAlchemy Core repository for C01 Job Market Intelligence (`job_market.*`)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    Uuid,
    and_,
    desc,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.common import UpstreamQueryError

# Separate Core metadata for job_market; never registered on readiness Base.metadata.
job_market_metadata = MetaData(schema="job_market")


def _text_array():
    return ARRAY(Text).with_variant(JSON(), "sqlite")


role_profiles_table = Table(
    "role_profiles",
    job_market_metadata,
    Column("profile_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_type", String(10), nullable=False),
    Column("vacancy_id", Uuid(as_uuid=True)),
    Column("role_id", String(50)),
    Column("candidate_role_id", Uuid(as_uuid=True)),
    Column("primary_observed_title", Text, nullable=False),
    Column("observed_titles", _text_array()),
    Column("mapping_status", String(50), nullable=False),
    Column("profile_status", String(20), nullable=False),
    Column("profile_version", String(40), nullable=False),
    Column("career_level", String(30)),
    Column("domain_id", String(50)),
    Column("sector", String(50)),
    Column("job_posting_count", Integer),
    Column("ads_with_text", Integer),
    Column("observation_period_from", Date),
    Column("observation_period_to", Date),
    Column("published_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

role_profile_requirements_table = Table(
    "role_profile_requirements",
    job_market_metadata,
    Column("requirement_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_id", Uuid(as_uuid=True), nullable=False),
    Column("skill_id", String(50)),
    Column("candidate_skill_id", Uuid(as_uuid=True)),
    Column("standard_name", Text, nullable=False),
    Column("primary_observed_term", Text),
    Column("observed_terms", _text_array()),
    Column("mapping_status", String(50), nullable=False),
    Column("skill_type", String(50), nullable=False),
    Column("importance", String(20)),
    Column("demand_weight", Numeric(5, 4), nullable=False),
    Column("demand_frequency", Numeric(5, 4)),
    Column("job_ads_containing_skill", Integer),
    Column("required_proficiency_level", String(20)),
    Column("required_proficiency_score", Numeric(5, 4)),
)

requirement_evidence_table = Table(
    "requirement_evidence",
    job_market_metadata,
    Column("requirement_id", Uuid(as_uuid=True), primary_key=True),
    Column("site", String(50), primary_key=True),
    Column("job_id", String(50), primary_key=True),
    Column("text_excerpt", Text),
)

role_profile_education_table = Table(
    "role_profile_education",
    job_market_metadata,
    Column("education_req_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_id", Uuid(as_uuid=True), nullable=False),
    Column("qualification_level", String(40), nullable=False),
    Column("accepted_fields", _text_array()),
    Column("completion_requirement", String(30)),
    Column("is_mandatory", Boolean),
    Column("job_ads_count", Integer),
)

role_profile_experience_table = Table(
    "role_profile_experience",
    job_market_metadata,
    Column("experience_req_id", Uuid(as_uuid=True), primary_key=True),
    Column("profile_id", Uuid(as_uuid=True), nullable=False),
    Column("minimum_years", Numeric(4, 1)),
    Column("relevant_experience_required", Boolean),
    Column("accepted_experience_types", _text_array()),
    Column("job_ads_count", Integer),
)


@dataclass(frozen=True)
class C01IndustryProfileHeader:
    profile_id: uuid.UUID
    profile_type: str
    vacancy_id: uuid.UUID | None
    role_id: str | None
    candidate_role_id: uuid.UUID | None
    primary_observed_title: str
    observed_titles: tuple[str, ...]
    mapping_status: str
    profile_status: str
    profile_version: str
    career_level: str | None
    domain_id: str | None
    sector: str | None
    job_posting_count: int | None
    ads_with_text: int | None
    observation_period_from: date | None
    observation_period_to: date | None
    published_at: datetime | None
    created_at: datetime


@dataclass(frozen=True)
class C01RequirementRecord:
    requirement_id: uuid.UUID
    profile_id: uuid.UUID
    skill_id: str | None
    candidate_skill_id: uuid.UUID | None
    standard_name: str
    primary_observed_term: str | None
    observed_terms: tuple[str, ...]
    mapping_status: str
    skill_type: str
    importance: str | None
    demand_weight: Decimal
    demand_frequency: Decimal | None
    job_ads_containing_skill: int | None
    # Preserved verbatim from C01 (typically NULL by design).
    required_proficiency_level: str | None
    required_proficiency_score: Decimal | None


@dataclass(frozen=True)
class C01RequirementEvidenceRecord:
    requirement_id: uuid.UUID
    site: str
    job_id: str
    text_excerpt: str | None


@dataclass(frozen=True)
class C01EducationRequirementRecord:
    education_req_id: uuid.UUID
    profile_id: uuid.UUID
    qualification_level: str
    accepted_fields: tuple[str, ...] | None
    completion_requirement: str | None
    is_mandatory: bool | None
    job_ads_count: int | None


@dataclass(frozen=True)
class C01ExperienceRequirementRecord:
    experience_req_id: uuid.UUID
    profile_id: uuid.UUID
    minimum_years: Decimal | None
    relevant_experience_required: bool | None
    accepted_experience_types: tuple[str, ...] | None
    job_ads_count: int | None


@dataclass(frozen=True)
class C01IndustryProfileBundle:
    header: C01IndustryProfileHeader
    requirements: tuple[C01RequirementRecord, ...]
    evidence: tuple[C01RequirementEvidenceRecord, ...]
    education_requirements: tuple[C01EducationRequirementRecord, ...]
    experience_requirements: tuple[C01ExperienceRequirementRecord, ...]


def _as_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def _as_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _as_tuple(value: Any) -> tuple[str, ...] | None:
    if value is None:
        return None
    return tuple(str(item) for item in value)


def _to_header(row: Any) -> C01IndustryProfileHeader:
    return C01IndustryProfileHeader(
        profile_id=_as_uuid(row.profile_id),  # type: ignore[arg-type]
        profile_type=row.profile_type,
        vacancy_id=_as_uuid(row.vacancy_id),
        role_id=row.role_id,
        candidate_role_id=_as_uuid(row.candidate_role_id),
        primary_observed_title=row.primary_observed_title,
        observed_titles=tuple(row.observed_titles or ()),
        mapping_status=row.mapping_status,
        profile_status=row.profile_status,
        profile_version=row.profile_version,
        career_level=row.career_level,
        domain_id=row.domain_id,
        sector=row.sector,
        job_posting_count=row.job_posting_count,
        ads_with_text=row.ads_with_text,
        observation_period_from=row.observation_period_from,
        observation_period_to=row.observation_period_to,
        published_at=row.published_at,
        created_at=row.created_at,
    )


def evaluate_c01_profile_eligibility(
    header: C01IndustryProfileHeader,
) -> tuple[bool, str | None]:
    """Validate whether a C01 profile is currently published and eligible for the C03 catalogue."""
    if header.profile_status != "PUBLISHED":
        return False, f"PROFILE_STATUS_{header.profile_status}"

    if header.profile_type == "ROLE":
        if (
            header.mapping_status != "VERIFIED"
            or not header.role_id
            or header.candidate_role_id is not None
        ):
            return False, "ROLE_REQUIRES_VERIFIED_MAPPING"
        if header.vacancy_id is not None or not header.career_level:
            return False, "INVALID_ROLE_TARGET"
        return True, None

    if header.profile_type == "VACANCY":
        if header.vacancy_id is None:
            return False, "VACANCY_REQUIRES_VACANCY_ID"
        if header.mapping_status == "VERIFIED" and (
            not header.role_id or header.candidate_role_id is not None
        ):
            return False, "INVALID_VACANCY_MAPPING"
        if header.mapping_status == "CANDIDATE" and (
            header.role_id is not None or header.candidate_role_id is None
        ):
            return False, "INVALID_VACANCY_MAPPING"
        if header.mapping_status == "UNMAPPED" and (
            header.role_id is not None or header.candidate_role_id is not None
        ):
            return False, "INVALID_VACANCY_MAPPING"
        if header.mapping_status not in ("VERIFIED", "CANDIDATE", "UNMAPPED"):
            return False, "INVALID_VACANCY_MAPPING"
        return True, None

    return False, f"UNSUPPORTED_PROFILE_TYPE_{header.profile_type}"


def is_c01_profile_eligible(header: C01IndustryProfileHeader) -> bool:
    """Return True when a C01 profile is currently published and passes ROLE/VACANCY rules."""
    eligible, _reason = evaluate_c01_profile_eligibility(header)
    return eligible


def live_eligible_c01_clause():
    """SQL predicate matching currently published C01 profiles eligible for the C03 catalogue."""
    t = role_profiles_table.c
    role_eligible = and_(
        t.profile_type == "ROLE",
        t.mapping_status == "VERIFIED",
        t.role_id.is_not(None),
        t.candidate_role_id.is_(None),
        t.vacancy_id.is_(None),
        t.career_level.is_not(None),
    )
    vacancy_eligible = and_(
        t.profile_type == "VACANCY",
        t.vacancy_id.is_not(None),
        or_(
            and_(
                t.mapping_status == "VERIFIED",
                t.role_id.is_not(None),
                t.candidate_role_id.is_(None),
            ),
            and_(
                t.mapping_status == "CANDIDATE",
                t.role_id.is_(None),
                t.candidate_role_id.is_not(None),
            ),
            and_(
                t.mapping_status == "UNMAPPED",
                t.role_id.is_(None),
                t.candidate_role_id.is_(None),
            ),
        ),
    )
    return and_(t.profile_status == "PUBLISHED", or_(role_eligible, vacancy_eligible))


class UpstreamC01Repository:
    """Read-only access to C01 `job_market` role and vacancy profiles."""

    async def list_published_profiles(
        self,
        session: AsyncSession,
        *,
        profile_type: str | None = None,
        role_id: str | None = None,
        candidate_role_id: uuid.UUID | None = None,
        vacancy_id: uuid.UUID | None = None,
        career_level: str | None = None,
        domain_id: str | None = None,
        sector: str | None = None,
        eligible_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[C01IndustryProfileHeader]:
        t = role_profiles_table.c
        stmt = select(role_profiles_table).where(
            live_eligible_c01_clause() if eligible_only else (t.profile_status == "PUBLISHED")
        )
        if profile_type is not None:
            stmt = stmt.where(t.profile_type == profile_type)
        if role_id is not None:
            stmt = stmt.where(t.role_id == role_id)
        if candidate_role_id is not None:
            stmt = stmt.where(t.candidate_role_id == candidate_role_id)
        if vacancy_id is not None:
            stmt = stmt.where(t.vacancy_id == vacancy_id)
        if career_level is not None:
            stmt = stmt.where(t.career_level == career_level)
        if domain_id is not None:
            stmt = stmt.where(t.domain_id == domain_id)
        if sector is not None:
            stmt = stmt.where(t.sector == sector)

        stmt = (
            stmt.order_by(
                desc(t.published_at),
                desc(t.created_at),
                t.profile_id,
            )
            .limit(limit)
            .offset(offset)
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market", "Failed to list published industry profiles", exc
            ) from exc
        return [_to_header(row) for row in rows]

    async def list_all_profile_headers(
        self,
        session: AsyncSession,
        *,
        profile_status: str | None = None,
        profile_type: str | None = None,
    ) -> list[C01IndustryProfileHeader]:
        """Return all C01 source profile headers matching optional status/type filters."""
        t = role_profiles_table.c
        stmt = select(role_profiles_table)
        if profile_status is not None:
            stmt = stmt.where(t.profile_status == profile_status)
        if profile_type is not None:
            stmt = stmt.where(t.profile_type == profile_type)
        stmt = stmt.order_by(desc(t.published_at), desc(t.created_at), t.profile_id)
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market", "Failed to list C01 source profile headers", exc
            ) from exc
        return [_to_header(row) for row in rows]

    async def get_profile_headers_by_ids(
        self,
        session: AsyncSession,
        source_profile_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, C01IndustryProfileHeader]:
        """Fetch live C01 headers keyed by profile_id for stored snapshot comparison."""
        clean_ids = [pid for pid in source_profile_ids if pid is not None]
        if not clean_ids:
            return {}
        t = role_profiles_table.c
        stmt = select(role_profiles_table).where(t.profile_id.in_(clean_ids))
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market", "Failed to fetch C01 profile headers by IDs", exc
            ) from exc
        headers = [_to_header(row) for row in rows]
        return {hdr.profile_id: hdr for hdr in headers}

    async def get_profile_header(
        self,
        session: AsyncSession,
        source_profile_id: uuid.UUID,
        *,
        published_only: bool = True,
    ) -> C01IndustryProfileHeader | None:
        t = role_profiles_table.c
        stmt = select(role_profiles_table).where(t.profile_id == source_profile_id)
        if published_only:
            stmt = stmt.where(t.profile_status == "PUBLISHED")
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market",
                f"Failed to load profile header {source_profile_id}",
                exc,
            ) from exc
        return _to_header(row) if row is not None else None

    async def get_latest_published_role_profile(
        self,
        session: AsyncSession,
        *,
        career_level: str,
        role_id: str | None = None,
        candidate_role_id: uuid.UUID | None = None,
    ) -> C01IndustryProfileBundle | None:
        if (role_id is None) == (candidate_role_id is None):
            raise ValueError(
                "Provide exactly one of role_id or candidate_role_id for ROLE profile lookup"
            )
        t = role_profiles_table.c
        stmt = (
            select(role_profiles_table)
            .where(
                t.profile_type == "ROLE",
                t.profile_status == "PUBLISHED",
                t.career_level == career_level,
                t.role_id == role_id
                if role_id is not None
                else t.candidate_role_id == candidate_role_id,
            )
            .order_by(desc(t.published_at), desc(t.created_at), t.profile_id)
            .limit(1)
        )
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market",
                "Failed to query latest published ROLE profile",
                exc,
            ) from exc
        if row is None:
            return None
        return await self._load_bundle_for_header(session, _to_header(row))

    async def get_latest_published_vacancy_profile(
        self,
        session: AsyncSession,
        *,
        vacancy_id: uuid.UUID,
    ) -> C01IndustryProfileBundle | None:
        t = role_profiles_table.c
        stmt = (
            select(role_profiles_table)
            .where(
                t.profile_type == "VACANCY",
                t.profile_status == "PUBLISHED",
                t.vacancy_id == vacancy_id,
            )
            .order_by(desc(t.published_at), desc(t.created_at), t.profile_id)
            .limit(1)
        )
        try:
            row = (await session.execute(stmt)).first()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market",
                f"Failed to query latest published VACANCY profile for {vacancy_id}",
                exc,
            ) from exc
        if row is None:
            return None
        return await self._load_bundle_for_header(session, _to_header(row))

    async def get_profile_bundle_by_id(
        self,
        session: AsyncSession,
        source_profile_id: uuid.UUID,
        *,
        published_only: bool = True,
    ) -> C01IndustryProfileBundle | None:
        header = await self.get_profile_header(
            session, source_profile_id, published_only=published_only
        )
        if header is None:
            return None
        return await self._load_bundle_for_header(session, header)

    async def _load_bundle_for_header(
        self, session: AsyncSession, header: C01IndustryProfileHeader
    ) -> C01IndustryProfileBundle:
        pid = header.profile_id
        try:
            req_rows = (
                await session.execute(
                    select(role_profile_requirements_table)
                    .where(role_profile_requirements_table.c.profile_id == pid)
                    .order_by(
                        desc(role_profile_requirements_table.c.demand_weight),
                        role_profile_requirements_table.c.standard_name,
                        role_profile_requirements_table.c.requirement_id,
                    )
                )
            ).all()

            req_ids = [_as_uuid(r.requirement_id) for r in req_rows]
            ev_rows: list[Any] = []
            if req_ids:
                ev_rows = (
                    await session.execute(
                        select(requirement_evidence_table)
                        .where(requirement_evidence_table.c.requirement_id.in_(req_ids))
                        .order_by(
                            requirement_evidence_table.c.requirement_id,
                            requirement_evidence_table.c.site,
                            requirement_evidence_table.c.job_id,
                        )
                    )
                ).all()

            edu_rows = (
                await session.execute(
                    select(role_profile_education_table)
                    .where(role_profile_education_table.c.profile_id == pid)
                    .order_by(
                        role_profile_education_table.c.qualification_level,
                        role_profile_education_table.c.education_req_id,
                    )
                )
            ).all()

            exp_rows = (
                await session.execute(
                    select(role_profile_experience_table)
                    .where(role_profile_experience_table.c.profile_id == pid)
                    .order_by(role_profile_experience_table.c.experience_req_id)
                )
            ).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "job_market",
                f"Failed to load child records for C01 profile {pid}",
                exc,
            ) from exc

        requirements = tuple(
            C01RequirementRecord(
                requirement_id=_as_uuid(r.requirement_id),  # type: ignore[arg-type]
                profile_id=_as_uuid(r.profile_id),  # type: ignore[arg-type]
                skill_id=r.skill_id,
                candidate_skill_id=_as_uuid(r.candidate_skill_id),
                standard_name=r.standard_name,
                primary_observed_term=r.primary_observed_term,
                observed_terms=tuple(r.observed_terms or ()),
                mapping_status=r.mapping_status,
                skill_type=r.skill_type,
                importance=r.importance,
                demand_weight=_as_decimal(r.demand_weight),  # type: ignore[arg-type]
                demand_frequency=_as_decimal(r.demand_frequency),
                job_ads_containing_skill=r.job_ads_containing_skill,
                required_proficiency_level=r.required_proficiency_level,
                required_proficiency_score=_as_decimal(r.required_proficiency_score),
            )
            for r in req_rows
        )

        evidence = tuple(
            C01RequirementEvidenceRecord(
                requirement_id=_as_uuid(ev.requirement_id),  # type: ignore[arg-type]
                site=ev.site,
                job_id=ev.job_id,
                text_excerpt=ev.text_excerpt,
            )
            for ev in ev_rows
        )

        education = tuple(
            C01EducationRequirementRecord(
                education_req_id=_as_uuid(edu.education_req_id),  # type: ignore[arg-type]
                profile_id=_as_uuid(edu.profile_id),  # type: ignore[arg-type]
                qualification_level=edu.qualification_level,
                accepted_fields=_as_tuple(edu.accepted_fields),
                completion_requirement=edu.completion_requirement,
                is_mandatory=edu.is_mandatory,
                job_ads_count=edu.job_ads_count,
            )
            for edu in edu_rows
        )

        experience = tuple(
            C01ExperienceRequirementRecord(
                experience_req_id=_as_uuid(exp.experience_req_id),  # type: ignore[arg-type]
                profile_id=_as_uuid(exp.profile_id),  # type: ignore[arg-type]
                minimum_years=_as_decimal(exp.minimum_years),
                relevant_experience_required=exp.relevant_experience_required,
                accepted_experience_types=_as_tuple(exp.accepted_experience_types),
                job_ads_count=exp.job_ads_count,
            )
            for exp in exp_rows
        )

        return C01IndustryProfileBundle(
            header=header,
            requirements=requirements,
            evidence=evidence,
            education_requirements=education,
            experience_requirements=experience,
        )
