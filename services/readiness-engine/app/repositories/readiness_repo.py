"""C03-owned Readiness repository for insert-only, idempotent snapshot ingestion and reads."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.governance import SyncStatus
from app.models.profiles import (
    IndustryProfile,
    IndustryProfileEducation,
    IndustryProfileExperience,
    IndustryProfileRequirement,
    IndustrySkillEvidence,
    SkillEvidence,
    UserProfileEducation,
    UserProfileExperience,
    UserSkillProfile,
    UserSkillProfileSkill,
)
from app.repositories.common import (
    IngestionStatus,
    SkippedRecord,
    SnapshotConflictError,
    SnapshotIntegrityError,
    SyncStorageUnavailableError,
)
from app.repositories.upstream_c01_repo import (
    C01IndustryProfileBundle,
    C01IndustryProfileHeader,
    evaluate_c01_profile_eligibility,
    is_c01_profile_eligible,
    live_eligible_c01_clause,
    role_profiles_table,
)
from app.repositories.upstream_c02_repo import (
    C02EducationRecord,
    C02ExperienceRecord,
    C02ProfileAvailability,
    C02StudentProfileBundle,
    C02StudentProfileLookupResult,
)

_VALID_MAPPING_STATUSES = frozenset({"VERIFIED", "CANDIDATE", "UNMAPPED"})
_VALID_SKILL_TYPES = frozenset({"TECHNICAL", "BEHAVIOURAL"})
_VALID_PROFICIENCY_LEVELS = frozenset({"BEGINNER", "INTERMEDIATE", "ADVANCED"})
_VALID_PROFICIENCY_SOURCES = frozenset(
    {"SELF_REPORTED", "ASSESSMENT", "INFERRED", "NOT_ASSESSED"}
)
_VALID_EDU_COMPLETION = frozenset({"COMPLETED", "IN_PROGRESS", "NOT_COMPLETED"})
_VALID_IND_EDU_COMPLETION = frozenset({"COMPLETED", "IN_PROGRESS", "EITHER"})
_VALID_PROFILE_STATUSES = frozenset({"DRAFT", "PUBLISHED", "ARCHIVED"})
_VALID_CAREER_LEVELS = frozenset(
    {
        "INTERN",
        "TRAINEE",
        "JUNIOR",
        "MID_LEVEL",
        "SENIOR",
        "LEAD",
        "PRINCIPAL",
        "EXECUTIVE",
    }
)


@dataclass(frozen=True)
class StudentSnapshotIngestionResult:
    status: IngestionStatus
    snapshot: UserSkillProfile | None
    source_profile_id: uuid.UUID | None = None
    skill_id_map: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    skipped_records: tuple[SkippedRecord, ...] = ()
    reason: str | None = None


@dataclass(frozen=True)
class IndustrySnapshotIngestionResult:
    status: IngestionStatus
    snapshot: IndustryProfile | None
    source_profile_id: uuid.UUID | None = None
    requirement_id_map: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    skipped_records: tuple[SkippedRecord, ...] = ()
    reason: str | None = None


@dataclass(frozen=True)
class SynchronizedCatalogueEntry:
    snapshot: IndustryProfile
    live_profile_status: str
    live_published_at: datetime | None
    is_eligible_for_readiness: bool


def logical_profile_identity(profile: IndustryProfile) -> tuple[str, str, str]:
    """Return the stable logical profile identity tuple for ROLE or VACANCY deduplication."""
    if profile.profile_type == "VACANCY":
        vac_ident = str(profile.vacancy_id or profile.id).strip().lower()
        return ("VACANCY", vac_ident, "")
    role_ident = str(
        profile.role_id or profile.candidate_role_id or profile.id
    ).strip().lower()
    level_ident = (profile.career_level or "").strip().lower()
    return ("ROLE", role_ident, level_ident)


@asynccontextmanager
async def _atomic_write_tx(session: AsyncSession):
    """Use a savepoint if already inside a transaction, else manage a top-level transaction."""
    if session.in_transaction():
        async with session.begin_nested():
            yield
    else:
        async with session.begin():
            yield


def _validate_mapping_pair(
    mapping_status: str,
    canonical_id: str | None,
    candidate_id: uuid.UUID | None,
    *,
    allow_unmapped: bool = True,
    context: str,
) -> None:
    if mapping_status not in _VALID_MAPPING_STATUSES:
        raise SnapshotIntegrityError(
            f"{context}: invalid mapping_status {mapping_status!r}"
        )
    if mapping_status == "VERIFIED":
        if not canonical_id or candidate_id is not None:
            raise SnapshotIntegrityError(
                f"{context}: VERIFIED mapping requires canonical_id and NULL candidate_id"
            )
    elif mapping_status == "CANDIDATE":
        if canonical_id is not None or candidate_id is None:
            raise SnapshotIntegrityError(
                f"{context}: CANDIDATE mapping requires NULL canonical_id and candidate_id"
            )
    elif mapping_status == "UNMAPPED":
        if not allow_unmapped:
            raise SnapshotIntegrityError(
                f"{context}: UNMAPPED mapping is not permitted"
            )
        if canonical_id is not None or candidate_id is not None:
            raise SnapshotIntegrityError(
                f"{context}: UNMAPPED mapping requires both IDs to be NULL"
            )


def _norm_decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return dec.normalize()


def _existing_industry_signature(profile: IndustryProfile) -> tuple[Any, ...]:
    header_sig = (
        profile.profile_type,
        profile.vacancy_id,
        profile.role_id,
        profile.candidate_role_id,
        profile.primary_observed_title,
        tuple(profile.observed_titles or ()),
        profile.mapping_status,
        profile.career_level,
        profile.domain_id,
        profile.sector,
        profile.job_posting_count,
        profile.ads_with_text,
        profile.observation_period_from,
        profile.observation_period_to,
    )
    reqs_sig = tuple(
        sorted(
            (
                (
                    r.source_requirement_id,
                    r.skill_id,
                    r.candidate_skill_id,
                    r.standard_name,
                    r.primary_observed_term,
                    tuple(r.observed_terms or ()),
                    r.mapping_status,
                    r.skill_type,
                    r.importance,
                    _norm_decimal(r.demand_weight),
                    _norm_decimal(r.demand_frequency),
                    r.job_ads_containing_skill,
                    r.required_proficiency_level,
                    _norm_decimal(r.required_proficiency_score),
                )
                for r in profile.requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    edu_sig = tuple(
        sorted(
            (
                (
                    e.source_education_req_id,
                    e.qualification_level,
                    tuple(e.accepted_fields or ()),
                    e.completion_requirement,
                    bool(e.is_mandatory) if e.is_mandatory is not None else None,
                    e.job_ads_count,
                )
                for e in profile.education_requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    exp_sig = tuple(
        sorted(
            (
                (
                    x.source_experience_req_id,
                    _norm_decimal(x.minimum_years),
                    bool(x.relevant_experience_required)
                    if x.relevant_experience_required is not None
                    else None,
                    tuple(x.accepted_experience_types or ()),
                    x.job_ads_count,
                )
                for x in profile.experience_requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    return (header_sig, reqs_sig, edu_sig, exp_sig)


def _bundle_industry_signature(bundle: C01IndustryProfileBundle) -> tuple[Any, ...]:
    hdr = bundle.header
    header_sig = (
        hdr.profile_type,
        hdr.vacancy_id,
        hdr.role_id,
        hdr.candidate_role_id,
        hdr.primary_observed_title,
        tuple(hdr.observed_titles or ()),
        hdr.mapping_status,
        hdr.career_level,
        hdr.domain_id,
        hdr.sector,
        hdr.job_posting_count,
        hdr.ads_with_text,
        hdr.observation_period_from,
        hdr.observation_period_to,
    )
    reqs_sig = tuple(
        sorted(
            (
                (
                    r.requirement_id,
                    r.skill_id,
                    r.candidate_skill_id,
                    r.standard_name,
                    r.primary_observed_term,
                    tuple(r.observed_terms or ()),
                    r.mapping_status,
                    r.skill_type,
                    r.importance,
                    _norm_decimal(r.demand_weight),
                    _norm_decimal(r.demand_frequency),
                    r.job_ads_containing_skill,
                    r.required_proficiency_level,
                    _norm_decimal(r.required_proficiency_score),
                )
                for r in bundle.requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    edu_sig = tuple(
        sorted(
            (
                (
                    e.education_req_id,
                    e.qualification_level,
                    tuple(e.accepted_fields or ()),
                    e.completion_requirement or "EITHER",
                    bool(e.is_mandatory) if e.is_mandatory is not None else None,
                    e.job_ads_count,
                )
                for e in bundle.education_requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    exp_sig = tuple(
        sorted(
            (
                (
                    x.experience_req_id,
                    _norm_decimal(x.minimum_years),
                    (
                        bool(x.relevant_experience_required)
                        if x.relevant_experience_required is not None
                        else None
                    ),
                    tuple(x.accepted_experience_types or ()),
                    x.job_ads_count,
                )
                for x in bundle.experience_requirements
            ),
            key=lambda item: str(item[0]),
        )
    )
    return (header_sig, reqs_sig, edu_sig, exp_sig)


def _validate_unit_interval(value: Decimal | None, *, field_name: str, context: str) -> None:
    if value is None:
        return
    if value < Decimal("0") or value > Decimal("1"):
        raise SnapshotIntegrityError(
            f"{context}: {field_name} must be between 0 and 1, got {value}"
        )


def _normalize_c02_education(
    edu: C02EducationRecord,
) -> tuple[dict[str, Any] | None, SkippedRecord | None]:
    """Validate a C02 education record without fabricating qualification or completion data."""
    source_id = str(edu.education_id)
    qual = edu.qualification_level.strip() if edu.qualification_level else ""
    if not qual:
        return None, SkippedRecord(
            record_type="user_profile_education",
            source_id=source_id,
            reason="missing_qualification_level",
        )

    comp = edu.completion_status.strip().upper() if edu.completion_status else ""
    if comp not in _VALID_EDU_COMPLETION:
        return None, SkippedRecord(
            record_type="user_profile_education",
            source_id=source_id,
            reason="invalid_or_missing_completion_status",
        )

    if edu.start_date is not None and edu.end_date is not None and edu.end_date < edu.start_date:
        return None, SkippedRecord(
            record_type="user_profile_education",
            source_id=source_id,
            reason="invalid_date_range",
        )

    return {
        "source_education_id": edu.education_id,
        "qualification_level": qual,
        "field_of_study": edu.field_of_study,
        "completion_status": comp,
        "institution": edu.institution,
        "start_date": edu.start_date,
        "end_date": edu.end_date,
    }, None


def _normalize_c02_experience(
    exp: C02ExperienceRecord,
) -> tuple[dict[str, Any] | None, SkippedRecord | None]:
    """Validate a C02 experience record without fabricating role or employment fields."""
    source_id = str(exp.experience_id)
    position = exp.position.strip() if exp.position else ""
    if not position:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="missing_position",
        )

    exp_type = exp.experience_type.strip() if exp.experience_type else ""
    if not exp_type:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="missing_experience_type",
        )

    if exp.role_id is not None and exp.candidate_role_id is not None:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="ambiguous_role_mapping",
        )

    if exp.mapping_status is not None:
        mapping_status = exp.mapping_status.strip().upper()
    elif exp.role_id is not None:
        mapping_status = "VERIFIED"
    elif exp.candidate_role_id is not None:
        mapping_status = "CANDIDATE"
    else:
        mapping_status = "UNMAPPED"

    try:
        _validate_mapping_pair(
            mapping_status,
            exp.role_id,
            exp.candidate_role_id,
            context=f"user_profile_experience({source_id})",
        )
    except SnapshotIntegrityError:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="inconsistent_mapping_status",
        )

    is_current = bool(exp.is_current) if exp.is_current is not None else False
    if is_current and exp.end_date is not None:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="current_experience_with_end_date",
        )

    if exp.start_date is not None and exp.end_date is not None and exp.end_date < exp.start_date:
        return None, SkippedRecord(
            record_type="user_profile_experience",
            source_id=source_id,
            reason="invalid_date_range",
        )

    return {
        "source_experience_id": exp.experience_id,
        "position": position,
        "role_id": exp.role_id,
        "candidate_role_id": exp.candidate_role_id,
        "mapping_status": mapping_status,
        "experience_type": exp_type,
        "organisation": exp.organisation,
        "start_date": exp.start_date,
        "end_date": exp.end_date,
        "is_current": is_current,
        "description": exp.description,
    }, None


class ReadinessSnapshotRepository:
    """Insert-only repository for immutable C03 student and industry snapshots."""

    async def get_user_snapshot_by_id(
        self, session: AsyncSession, snapshot_id: uuid.UUID
    ) -> UserSkillProfile | None:
        stmt = (
            select(UserSkillProfile)
            .where(UserSkillProfile.id == snapshot_id)
            .options(
                selectinload(UserSkillProfile.skills).selectinload(
                    UserSkillProfileSkill.evidence
                ),
                selectinload(UserSkillProfile.education_records),
                selectinload(UserSkillProfile.experience_records),
            )
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def get_user_snapshot_by_source_profile_id(
        self, session: AsyncSession, source_profile_id: uuid.UUID
    ) -> UserSkillProfile | None:
        stmt = (
            select(UserSkillProfile)
            .where(UserSkillProfile.source_profile_id == source_profile_id)
            .options(
                selectinload(UserSkillProfile.skills).selectinload(
                    UserSkillProfileSkill.evidence
                ),
                selectinload(UserSkillProfile.education_records),
                selectinload(UserSkillProfile.experience_records),
            )
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def get_industry_snapshot_by_id(
        self, session: AsyncSession, snapshot_id: uuid.UUID
    ) -> IndustryProfile | None:
        stmt = (
            select(IndustryProfile)
            .where(IndustryProfile.id == snapshot_id)
            .options(
                selectinload(IndustryProfile.requirements).selectinload(
                    IndustryProfileRequirement.sample_evidence
                ),
                selectinload(IndustryProfile.education_requirements),
                selectinload(IndustryProfile.experience_requirements),
            )
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def get_industry_snapshot_by_source_profile_id(
        self, session: AsyncSession, source_profile_id: uuid.UUID
    ) -> IndustryProfile | None:
        stmt = (
            select(IndustryProfile)
            .where(IndustryProfile.source_profile_id == source_profile_id)
            .options(
                selectinload(IndustryProfile.requirements).selectinload(
                    IndustryProfileRequirement.sample_evidence
                ),
                selectinload(IndustryProfile.education_requirements),
                selectinload(IndustryProfile.experience_requirements),
            )
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def list_all_industry_snapshots(
        self, session: AsyncSession
    ) -> list[IndustryProfile]:
        """Return all immutable C03 industry profile snapshots ordered newest first."""
        stmt = (
            select(IndustryProfile)
            .options(
                selectinload(IndustryProfile.requirements),
                selectinload(IndustryProfile.education_requirements),
                selectinload(IndustryProfile.experience_requirements),
            )
            .order_by(IndustryProfile.received_at.desc(), IndustryProfile.id.asc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def list_synchronized_catalogue_entries(
        self,
        session: AsyncSession,
        *,
        domain_id: str | None = None,
        career_level: str | None = None,
        profile_type: str | None = None,
        status_filter: str | None = "PUBLISHED",
        latest_only: bool = True,
    ) -> list[SynchronizedCatalogueEntry]:
        """Query synchronized C03 snapshots intersecting C01's live status and eligibility."""
        c01 = role_profiles_table.c
        stmt = (
            select(
                IndustryProfile,
                c01.profile_status.label("live_profile_status"),
                c01.published_at.label("live_published_at"),
                c01.profile_type.label("live_profile_type"),
                c01.mapping_status.label("live_mapping_status"),
                c01.role_id.label("live_role_id"),
                c01.candidate_role_id.label("live_candidate_role_id"),
                c01.vacancy_id.label("live_vacancy_id"),
                c01.career_level.label("live_career_level"),
                c01.primary_observed_title.label("live_primary_title"),
                c01.profile_version.label("live_profile_version"),
                c01.created_at.label("live_created_at"),
            )
            .join(
                role_profiles_table,
                IndustryProfile.source_profile_id == c01.profile_id,
            )
            .options(selectinload(IndustryProfile.requirements))
        )

        normalized_type = profile_type.strip().upper() if profile_type else None
        if normalized_type in ("ROLE", "VACANCY"):
            stmt = stmt.where(IndustryProfile.profile_type == normalized_type)

        normalized_status = status_filter.strip().upper() if status_filter else None
        if normalized_status == "ALL":
            normalized_status = None
        if not latest_only:
            if normalized_status == "PUBLISHED":
                stmt = stmt.where(live_eligible_c01_clause())
            elif normalized_status == "UNPUBLISHED":
                stmt = stmt.where(c01.profile_status != "PUBLISHED")
            elif normalized_status is not None:
                stmt = stmt.where(c01.profile_status == normalized_status)

        if domain_id:
            stmt = stmt.where(IndustryProfile.domain_id == domain_id)
        if career_level:
            stmt = stmt.where(
                IndustryProfile.career_level == career_level.strip().upper()
            )

        # Sort newest version first BEFORE deduplicating so title changes cannot select an older version.
        stmt = stmt.order_by(
            desc(c01.published_at),
            desc(c01.created_at),
            desc(IndustryProfile.received_at),
            IndustryProfile.id.asc(),
        )
        rows = (await session.execute(stmt)).all()

        entries: list[SynchronizedCatalogueEntry] = []
        for row in rows:
            snap: IndustryProfile = row[0]
            hdr = C01IndustryProfileHeader(
                profile_id=snap.source_profile_id,
                profile_type=row.live_profile_type,
                vacancy_id=row.live_vacancy_id,
                role_id=row.live_role_id,
                candidate_role_id=row.live_candidate_role_id,
                primary_observed_title=row.live_primary_title,
                observed_titles=tuple(snap.observed_titles or ()),
                mapping_status=row.live_mapping_status,
                profile_status=row.live_profile_status,
                profile_version=row.live_profile_version,
                career_level=row.live_career_level,
                domain_id=snap.domain_id,
                sector=snap.sector,
                job_posting_count=snap.job_posting_count,
                ads_with_text=snap.ads_with_text,
                observation_period_from=snap.observation_period_from,
                observation_period_to=snap.observation_period_to,
                published_at=row.live_published_at,
                created_at=row.live_created_at,
            )
            eligible = is_c01_profile_eligible(hdr)
            entries.append(
                SynchronizedCatalogueEntry(
                    snapshot=snap,
                    live_profile_status=row.live_profile_status,
                    live_published_at=row.live_published_at,
                    is_eligible_for_readiness=eligible,
                )
            )

        if latest_only:
            if normalized_status == "PUBLISHED":
                # Filter PUBLISHED + eligible before deduplicating so a newer ARCHIVED version
                # does not hide an older eligible PUBLISHED version.
                entries = [
                    e
                    for e in entries
                    if e.live_profile_status == "PUBLISHED" and e.is_eligible_for_readiness
                ]
                seen: set[tuple[str, str, str]] = set()
                deduped: list[SynchronizedCatalogueEntry] = []
                for entry in entries:
                    key = logical_profile_identity(entry.snapshot)
                    if key not in seen:
                        seen.add(key)
                        deduped.append(entry)
                entries = deduped
            else:
                seen = set()
                deduped = []
                for entry in entries:
                    key = logical_profile_identity(entry.snapshot)
                    if key not in seen:
                        seen.add(key)
                        deduped.append(entry)
                entries = deduped
                if normalized_status == "UNPUBLISHED":
                    entries = [
                        e
                        for e in entries
                        if not (e.live_profile_status == "PUBLISHED" and e.is_eligible_for_readiness)
                    ]
                elif normalized_status is not None:
                    entries = [e for e in entries if e.live_profile_status == normalized_status]

        entries.sort(
            key=lambda e: (
                (e.snapshot.primary_observed_title or "").strip().lower(),
                (e.snapshot.career_level or "").strip().lower(),
                str(e.snapshot.id),
            )
        )
        return entries

    async def list_synchronized_industry_catalogue(
        self,
        session: AsyncSession,
        *,
        domain_id: str | None = None,
        career_level: str | None = None,
        profile_type: str | None = None,
        status_filter: str | None = "PUBLISHED",
        latest_only: bool = True,
    ) -> list[IndustryProfile]:
        """Query synchronized C03 snapshots intersecting C01's current live status and eligibility."""
        entries = await self.list_synchronized_catalogue_entries(
            session,
            domain_id=domain_id,
            career_level=career_level,
            profile_type=profile_type,
            status_filter=status_filter,
            latest_only=latest_only,
        )
        return [entry.snapshot for entry in entries]

    async def list_profile_version_history(
        self,
        session: AsyncSession,
        snapshot: IndustryProfile,
    ) -> list[IndustryProfile]:
        """Return all C03 snapshot versions belonging to the same logical role or vacancy profile."""
        stmt = select(IndustryProfile).where(
            IndustryProfile.profile_type == snapshot.profile_type
        )
        if snapshot.profile_type == "VACANCY":
            stmt = stmt.where(IndustryProfile.vacancy_id == snapshot.vacancy_id)
        else:
            stmt = stmt.where(IndustryProfile.career_level == snapshot.career_level)
            if snapshot.role_id is not None:
                stmt = stmt.where(IndustryProfile.role_id == snapshot.role_id)
            else:
                stmt = stmt.where(
                    IndustryProfile.candidate_role_id == snapshot.candidate_role_id
                )

        stmt = stmt.order_by(
            desc(IndustryProfile.published_at),
            desc(IndustryProfile.source_created_at),
            desc(IndustryProfile.received_at),
            IndustryProfile.id.asc(),
        )
        return list((await session.execute(stmt)).scalars().all())

    async def get_sync_status(self, session: AsyncSession) -> SyncStatus | None:
        """Return persisted last successful synchronisation state, or raise if storage is unmigrated."""
        try:
            return (
                await session.execute(
                    select(SyncStatus).where(SyncStatus.sync_key == "industry_profiles")
                )
            ).scalar_one_or_none()
        except SQLAlchemyError as exc:
            msg = str(exc).lower()
            if "no such table" in msg or "undefinedtable" in msg or (
                "relation" in msg and "does not exist" in msg
            ):
                raise SyncStorageUnavailableError(
                    "Synchronisation checkpoint storage is not initialized (migration 005 pending)."
                ) from exc
            raise

    async def record_successful_sync(
        self,
        session: AsyncSession,
        *,
        synchronized_at: datetime,
        triggered_by: str | None,
        active_catalogue_count: int,
    ) -> bool:
        """Persist the timestamp of a fully successful synchronisation run."""
        try:
            row = (
                await session.execute(
                    select(SyncStatus).where(SyncStatus.sync_key == "industry_profiles")
                )
            ).scalar_one_or_none()
            if row is None:
                session.add(
                    SyncStatus(
                        sync_key="industry_profiles",
                        last_successful_sync_at=synchronized_at,
                        last_successful_sync_by=triggered_by,
                        last_active_catalogue_count=active_catalogue_count,
                        updated_at=synchronized_at,
                    )
                )
            else:
                row.last_successful_sync_at = synchronized_at
                row.last_successful_sync_by = triggered_by
                row.last_active_catalogue_count = active_catalogue_count
                row.updated_at = synchronized_at
            await session.flush()
            return True
        except SQLAlchemyError as exc:
            msg = str(exc).lower()
            if "no such table" in msg or "undefinedtable" in msg or (
                "relation" in msg and "does not exist" in msg
            ):
                return False
            raise

    async def ingest_student_profile_snapshot(
        self,
        session: AsyncSession,
        source: C02StudentProfileBundle | C02StudentProfileLookupResult,
        *,
        source_message_id: str | None = None,
        raw_payload: dict[str, Any] | None = None,
    ) -> StudentSnapshotIngestionResult:
        """Idempotently copy a structured C02 profile version into C03 immutable tables."""
        if isinstance(source, C02StudentProfileLookupResult):
            if (
                source.status == C02ProfileAvailability.UNAVAILABLE
                or source.profile is None
            ):
                return StudentSnapshotIngestionResult(
                    status=IngestionStatus.UNAVAILABLE,
                    snapshot=None,
                    source_profile_id=None,
                    reason=source.reason
                    or "No structured student profile available in C02",
                )
            bundle = source.profile
        else:
            bundle = source

        hdr = bundle.header
        existing = await self.get_user_snapshot_by_source_profile_id(
            session, hdr.profile_id
        )
        if existing is not None:
            return StudentSnapshotIngestionResult(
                status=IngestionStatus.EXISTING,
                snapshot=existing,
                source_profile_id=hdr.profile_id,
            )

        version_conflict = (
            await session.execute(
                select(UserSkillProfile.id, UserSkillProfile.source_profile_id).where(
                    UserSkillProfile.user_id == hdr.user_id,
                    UserSkillProfile.profile_version == hdr.profile_version,
                )
            )
        ).first()
        if version_conflict is not None:
            raise SnapshotConflictError(
                f"Immutable snapshot already exists for user_id={hdr.user_id}, "
                f"profile_version={hdr.profile_version} with different source_profile_id="
                f"{version_conflict.source_profile_id}"
            )

        _validate_unit_interval(
            hdr.completeness_score,
            field_name="completeness_score",
            context=f"user_skill_profiles({hdr.profile_id})",
        )

        now = datetime.now(UTC)
        local_profile_id = uuid.uuid4()
        skill_id_map: dict[uuid.UUID, uuid.UUID] = {}
        seen_canonical_skills: set[str] = set()
        seen_candidate_skills: set[uuid.UUID] = set()
        skipped: list[SkippedRecord] = []

        skill_rows: list[UserSkillProfileSkill] = []
        for sk in bundle.skills:
            ctx = f"user_skill_profile_skills({sk.profile_skill_id})"
            _validate_mapping_pair(
                sk.mapping_status,
                sk.skill_id,
                sk.candidate_skill_id,
                context=ctx,
            )
            if sk.skill_type not in _VALID_SKILL_TYPES:
                raise SnapshotIntegrityError(f"{ctx}: invalid skill_type {sk.skill_type!r}")
            _validate_unit_interval(
                sk.evidence_confidence, field_name="evidence_confidence", context=ctx
            )
            _validate_unit_interval(
                sk.proficiency_score, field_name="proficiency_score", context=ctx
            )
            if (
                sk.proficiency_level is not None
                and sk.proficiency_level not in _VALID_PROFICIENCY_LEVELS
            ):
                raise SnapshotIntegrityError(
                    f"{ctx}: invalid proficiency_level {sk.proficiency_level!r}"
                )
            if (
                sk.proficiency_source is not None
                and sk.proficiency_source not in _VALID_PROFICIENCY_SOURCES
            ):
                raise SnapshotIntegrityError(
                    f"{ctx}: invalid proficiency_source {sk.proficiency_source!r}"
                )
            if sk.skill_id is not None:
                if sk.skill_id in seen_canonical_skills:
                    raise SnapshotIntegrityError(
                        f"{ctx}: duplicate canonical skill_id {sk.skill_id!r} in profile"
                    )
                seen_canonical_skills.add(sk.skill_id)
            if sk.candidate_skill_id is not None:
                if sk.candidate_skill_id in seen_candidate_skills:
                    raise SnapshotIntegrityError(
                        f"{ctx}: duplicate candidate_skill_id {sk.candidate_skill_id} in profile"
                    )
                seen_candidate_skills.add(sk.candidate_skill_id)

            local_skill_id = uuid.uuid4()
            skill_id_map[sk.profile_skill_id] = local_skill_id
            skill_rows.append(
                UserSkillProfileSkill(
                    id=local_skill_id,
                    user_skill_profile_id=local_profile_id,
                    skill_id=sk.skill_id,
                    candidate_skill_id=sk.candidate_skill_id,
                    standard_name=sk.standard_name,
                    primary_observed_term=sk.primary_observed_term,
                    observed_terms=list(sk.observed_terms or ()),
                    mapping_status=sk.mapping_status,
                    skill_type=sk.skill_type,
                    evidence_confidence=sk.evidence_confidence,
                    proficiency_score=sk.proficiency_score,
                    proficiency_level=sk.proficiency_level,
                    proficiency_source=sk.proficiency_source,
                    created_at=now,
                )
            )

        evidence_rows: list[SkillEvidence] = []
        seen_evidence_pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
        for ev in bundle.evidence:
            local_skill_id = skill_id_map.get(ev.profile_skill_id)
            if local_skill_id is None:
                raise SnapshotIntegrityError(
                    f"skill_evidence({ev.evidence_id}): references unknown profile_skill_id "
                    f"{ev.profile_skill_id}"
                )
            pair = (local_skill_id, ev.evidence_id)
            if pair in seen_evidence_pairs:
                raise SnapshotIntegrityError(
                    f"skill_evidence({ev.evidence_id}): duplicate evidence_id for skill "
                    f"{ev.profile_skill_id}"
                )
            seen_evidence_pairs.add(pair)
            evidence_rows.append(
                SkillEvidence(
                    id=uuid.uuid4(),
                    user_skill_profile_skill_id=local_skill_id,
                    evidence_id=ev.evidence_id,
                    source_type=ev.source_type,
                    source_name=ev.source_name,
                    evidence_type=ev.evidence_type,
                    excerpt=ev.excerpt,
                    verified=bool(ev.verified),
                    created_at=now,
                )
            )

        edu_rows: list[UserProfileEducation] = []
        for edu in bundle.education_records:
            normalized_edu, skip = _normalize_c02_education(edu)
            if skip is not None:
                skipped.append(skip)
                continue
            assert normalized_edu is not None
            edu_rows.append(
                UserProfileEducation(
                    id=uuid.uuid4(),
                    user_skill_profile_id=local_profile_id,
                    created_at=now,
                    **normalized_edu,
                )
            )

        exp_rows: list[UserProfileExperience] = []
        for exp in bundle.experience_records:
            normalized_exp, skip = _normalize_c02_experience(exp)
            if skip is not None:
                skipped.append(skip)
                continue
            assert normalized_exp is not None
            exp_rows.append(
                UserProfileExperience(
                    id=uuid.uuid4(),
                    user_skill_profile_id=local_profile_id,
                    created_at=now,
                    **normalized_exp,
                )
            )

        profile = UserSkillProfile(
            id=local_profile_id,
            source_profile_id=hdr.profile_id,
            user_id=hdr.user_id,
            profile_version=hdr.profile_version,
            domain_id=hdr.domain_id,
            completeness_score=hdr.completeness_score,
            source_message_id=source_message_id,
            raw_payload=raw_payload,
            source_created_at=hdr.created_at,
            received_at=now,
            created_at=now,
        )

        async with _atomic_write_tx(session):
            session.add(profile)
            await session.flush()
            if skill_rows:
                session.add_all(skill_rows)
                await session.flush()
            if evidence_rows:
                session.add_all(evidence_rows)
                await session.flush()
            if edu_rows:
                session.add_all(edu_rows)
                await session.flush()
            if exp_rows:
                session.add_all(exp_rows)
                await session.flush()

        stored = await self.get_user_snapshot_by_id(session, local_profile_id)
        return StudentSnapshotIngestionResult(
            status=IngestionStatus.CREATED,
            snapshot=stored or profile,
            source_profile_id=hdr.profile_id,
            skill_id_map=skill_id_map,
            skipped_records=tuple(skipped),
        )

    async def ingest_industry_profile_snapshot(
        self,
        session: AsyncSession,
        bundle: C01IndustryProfileBundle,
        *,
        source_message_id: str | None = None,
        raw_payload: dict[str, Any] | None = None,
    ) -> IndustrySnapshotIngestionResult:
        """Idempotently copy a C01 ROLE or VACANCY profile bundle into C03 immutable tables."""
        hdr = bundle.header
        existing = await self.get_industry_snapshot_by_source_profile_id(
            session, hdr.profile_id
        )
        if existing is not None:
            if existing.profile_version != hdr.profile_version:
                raise SnapshotConflictError(
                    f"Source profile {hdr.profile_id} already snapshotted with version "
                    f"{existing.profile_version!r}, conflicting with incoming version "
                    f"{hdr.profile_version!r}"
                )
            if _existing_industry_signature(existing) != _bundle_industry_signature(bundle):
                raise SnapshotConflictError(
                    f"Source profile {hdr.profile_id} payload differs from immutable C03 snapshot "
                    f"{existing.id} for version {hdr.profile_version!r}"
                )
            return IndustrySnapshotIngestionResult(
                status=IngestionStatus.EXISTING,
                snapshot=existing,
                source_profile_id=hdr.profile_id,
            )

        ctx = f"industry_profiles({hdr.profile_id})"
        if hdr.profile_type not in ("ROLE", "VACANCY"):
            raise SnapshotIntegrityError(f"{ctx}: invalid profile_type {hdr.profile_type!r}")
        if hdr.profile_status not in _VALID_PROFILE_STATUSES:
            raise SnapshotIntegrityError(
                f"{ctx}: invalid profile_status {hdr.profile_status!r}"
            )
        if hdr.career_level is not None and hdr.career_level not in _VALID_CAREER_LEVELS:
            raise SnapshotIntegrityError(
                f"{ctx}: invalid career_level {hdr.career_level!r}"
            )

        if hdr.profile_type == "ROLE":
            if hdr.vacancy_id is not None or hdr.career_level is None:
                raise SnapshotIntegrityError(
                    f"{ctx}: ROLE profile requires NULL vacancy_id and non-NULL career_level"
                )
            _validate_mapping_pair(
                hdr.mapping_status,
                hdr.role_id,
                hdr.candidate_role_id,
                allow_unmapped=False,
                context=ctx,
            )
            conflict_stmt = select(
                IndustryProfile.id, IndustryProfile.source_profile_id
            ).where(
                IndustryProfile.profile_type == "ROLE",
                IndustryProfile.career_level == hdr.career_level,
                IndustryProfile.profile_version == hdr.profile_version,
                IndustryProfile.role_id == hdr.role_id
                if hdr.role_id is not None
                else IndustryProfile.candidate_role_id == hdr.candidate_role_id,
            )
        else:
            if hdr.vacancy_id is None:
                raise SnapshotIntegrityError(
                    f"{ctx}: VACANCY profile requires non-NULL vacancy_id"
                )
            _validate_mapping_pair(
                hdr.mapping_status,
                hdr.role_id,
                hdr.candidate_role_id,
                allow_unmapped=True,
                context=ctx,
            )
            conflict_stmt = select(
                IndustryProfile.id, IndustryProfile.source_profile_id
            ).where(
                IndustryProfile.profile_type == "VACANCY",
                IndustryProfile.vacancy_id == hdr.vacancy_id,
                IndustryProfile.profile_version == hdr.profile_version,
            )

        version_conflict = (await session.execute(conflict_stmt)).first()
        if version_conflict is not None:
            raise SnapshotConflictError(
                f"Immutable industry snapshot already exists for target version "
                f"{hdr.profile_version!r} with different source_profile_id="
                f"{version_conflict.source_profile_id}"
            )

        now = datetime.now(UTC)
        local_profile_id = uuid.uuid4()
        req_id_map: dict[uuid.UUID, uuid.UUID] = {}
        seen_canonical_skills: set[str] = set()
        seen_candidate_skills: set[uuid.UUID] = set()

        req_rows: list[IndustryProfileRequirement] = []
        for req in bundle.requirements:
            rctx = f"industry_profile_requirements({req.requirement_id})"
            _validate_mapping_pair(
                req.mapping_status,
                req.skill_id,
                req.candidate_skill_id,
                context=rctx,
            )
            if req.skill_type not in _VALID_SKILL_TYPES:
                raise SnapshotIntegrityError(f"{rctx}: invalid skill_type {req.skill_type!r}")
            _validate_unit_interval(req.demand_weight, field_name="demand_weight", context=rctx)
            _validate_unit_interval(
                req.demand_frequency, field_name="demand_frequency", context=rctx
            )
            _validate_unit_interval(
                req.required_proficiency_score,
                field_name="required_proficiency_score",
                context=rctx,
            )
            if (
                req.required_proficiency_level is not None
                and req.required_proficiency_level not in _VALID_PROFICIENCY_LEVELS
            ):
                raise SnapshotIntegrityError(
                    f"{rctx}: invalid required_proficiency_level "
                    f"{req.required_proficiency_level!r}"
                )

            if hdr.profile_type == "ROLE":
                if req.importance is not None:
                    raise SnapshotIntegrityError(
                        f"{rctx}: ROLE requirement must have NULL importance"
                    )
                if req.demand_frequency is None or req.demand_weight != req.demand_frequency:
                    raise SnapshotIntegrityError(
                        f"{rctx}: ROLE requirement demand_weight must equal demand_frequency"
                    )
            else:
                if req.importance not in ("REQUIRED", "PREFERRED"):
                    raise SnapshotIntegrityError(
                        f"{rctx}: VACANCY requirement must have importance REQUIRED or PREFERRED"
                    )
                if req.importance == "REQUIRED" and req.demand_weight != Decimal("1.0000"):
                    raise SnapshotIntegrityError(
                        f"{rctx}: VACANCY REQUIRED requirement must have demand_weight 1.0000"
                    )
                if req.importance == "PREFERRED" and req.demand_weight != Decimal("0.5000"):
                    raise SnapshotIntegrityError(
                        f"{rctx}: VACANCY PREFERRED requirement must have demand_weight 0.5000"
                    )

            if req.skill_id is not None:
                if req.skill_id in seen_canonical_skills:
                    raise SnapshotIntegrityError(
                        f"{rctx}: duplicate canonical skill_id {req.skill_id!r} in profile"
                    )
                seen_canonical_skills.add(req.skill_id)
            if req.candidate_skill_id is not None:
                if req.candidate_skill_id in seen_candidate_skills:
                    raise SnapshotIntegrityError(
                        f"{rctx}: duplicate candidate_skill_id {req.candidate_skill_id} in profile"
                    )
                seen_candidate_skills.add(req.candidate_skill_id)

            local_req_id = uuid.uuid4()
            req_id_map[req.requirement_id] = local_req_id
            req_rows.append(
                IndustryProfileRequirement(
                    id=local_req_id,
                    industry_profile_id=local_profile_id,
                    source_requirement_id=req.requirement_id,
                    skill_id=req.skill_id,
                    candidate_skill_id=req.candidate_skill_id,
                    standard_name=req.standard_name,
                    primary_observed_term=req.primary_observed_term,
                    observed_terms=list(req.observed_terms or ()),
                    mapping_status=req.mapping_status,
                    skill_type=req.skill_type,
                    importance=req.importance,
                    demand_weight=req.demand_weight,
                    demand_frequency=req.demand_frequency,
                    job_ads_containing_skill=req.job_ads_containing_skill,
                    # Preserve C01 NULL proficiency verbatim; never invent or default to zero.
                    required_proficiency_level=req.required_proficiency_level,
                    required_proficiency_score=req.required_proficiency_score,
                    required_count=None,
                    preferred_count=None,
                    mentioned_count=None,
                    created_at=now,
                )
            )

        ev_rows: list[IndustrySkillEvidence] = []
        seen_ev_keys: set[tuple[uuid.UUID, str, str]] = set()
        for ev in bundle.evidence:
            local_req_id = req_id_map.get(ev.requirement_id)
            if local_req_id is None:
                raise SnapshotIntegrityError(
                    f"industry_skill_evidence: references unknown requirement_id {ev.requirement_id}"
                )
            ev_key = (local_req_id, ev.site, ev.job_id)
            if ev_key in seen_ev_keys:
                raise SnapshotIntegrityError(
                    f"industry_skill_evidence: duplicate (requirement_id, site, job_id) {ev_key}"
                )
            seen_ev_keys.add(ev_key)
            ev_rows.append(
                IndustrySkillEvidence(
                    id=uuid.uuid4(),
                    requirement_id=local_req_id,
                    site=ev.site,
                    job_id=ev.job_id,
                    company=None,
                    job_title=None,
                    source_date=None,
                    text_excerpt=ev.text_excerpt if ev.text_excerpt is not None else "",
                    created_at=now,
                )
            )

        edu_rows: list[IndustryProfileEducation] = []
        for edu in bundle.education_requirements:
            comp = edu.completion_requirement or "EITHER"
            if comp not in _VALID_IND_EDU_COMPLETION:
                raise SnapshotIntegrityError(
                    f"industry_profile_education({edu.education_req_id}): invalid "
                    f"completion_requirement {comp!r}"
                )
            edu_rows.append(
                IndustryProfileEducation(
                    id=uuid.uuid4(),
                    industry_profile_id=local_profile_id,
                    source_education_req_id=edu.education_req_id,
                    qualification_level=edu.qualification_level,
                    accepted_fields=list(edu.accepted_fields or ()),
                    completion_requirement=comp,
                    is_mandatory=(
                        bool(edu.is_mandatory) if edu.is_mandatory is not None else None
                    ),
                    job_ads_count=edu.job_ads_count,
                    created_at=now,
                )
            )

        exp_rows: list[IndustryProfileExperience] = []
        for exp in bundle.experience_requirements:
            if exp.minimum_years is not None and exp.minimum_years < Decimal("0"):
                raise SnapshotIntegrityError(
                    f"industry_profile_experience({exp.experience_req_id}): negative minimum_years"
                )
            exp_rows.append(
                IndustryProfileExperience(
                    id=uuid.uuid4(),
                    industry_profile_id=local_profile_id,
                    source_experience_req_id=exp.experience_req_id,
                    minimum_years=exp.minimum_years,
                    relevant_experience_required=(
                        bool(exp.relevant_experience_required)
                        if exp.relevant_experience_required is not None
                        else None
                    ),
                    accepted_experience_types=list(
                        exp.accepted_experience_types or ()
                    ),
                    job_ads_count=exp.job_ads_count,
                    created_at=now,
                )
            )

        profile = IndustryProfile(
            id=local_profile_id,
            source_profile_id=hdr.profile_id,
            source_message_id=source_message_id,
            raw_payload=raw_payload,
            profile_type=hdr.profile_type,
            vacancy_id=hdr.vacancy_id,
            role_id=hdr.role_id,
            candidate_role_id=hdr.candidate_role_id,
            primary_observed_title=hdr.primary_observed_title,
            observed_titles=list(hdr.observed_titles or ()),
            mapping_status=hdr.mapping_status,
            profile_status=hdr.profile_status,
            profile_version=hdr.profile_version,
            career_level=hdr.career_level,
            domain_id=hdr.domain_id,
            sector=hdr.sector,
            job_posting_count=hdr.job_posting_count,
            ads_with_text=hdr.ads_with_text,
            observation_period_from=hdr.observation_period_from,
            observation_period_to=hdr.observation_period_to,
            published_at=hdr.published_at,
            source_created_at=hdr.created_at,
            received_at=now,
            created_at=now,
        )

        async with _atomic_write_tx(session):
            session.add(profile)
            await session.flush()
            if req_rows:
                session.add_all(req_rows)
                await session.flush()
            if ev_rows:
                session.add_all(ev_rows)
                await session.flush()
            if edu_rows:
                session.add_all(edu_rows)
                await session.flush()
            if exp_rows:
                session.add_all(exp_rows)
                await session.flush()

        stored = await self.get_industry_snapshot_by_id(session, local_profile_id)
        return IndustrySnapshotIngestionResult(
            status=IngestionStatus.CREATED,
            snapshot=stored or profile,
            source_profile_id=hdr.profile_id,
            requirement_id_map=req_id_map,
        )
