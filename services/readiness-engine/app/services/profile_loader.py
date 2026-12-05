import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profiles import IndustryProfile, UserSkillProfile
from app.repositories.readiness_repo import (
    IngestionStatus,
    ReadinessSnapshotRepository,
)
from app.repositories.upstream_c01_repo import UpstreamC01Repository
from app.repositories.upstream_c02_repo import (
    C02ProfileAvailability,
    UpstreamC02Repository,
)


class ProfileNotFoundError(ValueError):
    """Raised when a required student or industry profile is unavailable."""

    def __init__(
        self,
        message: str,
        profile_type: str | None = None,
        identifier: Any = None,
    ):
        super().__init__(message)
        self.profile_type = profile_type
        self.identifier = identifier


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


async def resolve_user_profile(
    session: AsyncSession,
    profile_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    *,
    readiness_repo: ReadinessSnapshotRepository | None = None,
    c02_repo: UpstreamC02Repository | None = None,
) -> UserSkillProfile:
    """Resolve a student profile snapshot or ingest it from structured C02 tables."""
    if profile_id is None and user_id is None:
        raise ProfileNotFoundError(
            "Ambiguous profile selection: either 'profile_id' or 'user_id' must be specified",
            profile_type="user_skill_profile",
        )

    readiness = readiness_repo or ReadinessSnapshotRepository()
    c02 = c02_repo or UpstreamC02Repository()

    if profile_id is not None:
        existing = await readiness.get_user_snapshot_by_id(session, profile_id)
        if existing is not None:
            return existing

        by_source = await readiness.get_user_snapshot_by_source_profile_id(
            session, profile_id
        )
        if by_source is not None:
            return by_source

        lookup = await c02.get_profile_by_id(session, profile_id)
        target = f"profile_id={profile_id}"
    else:
        assert user_id is not None
        # Always query C02 for user_id lookups so newer structured profile versions are ingested.
        lookup = await c02.get_latest_profile_for_user(session, user_id)
        target = f"user_id={user_id}"

    if lookup.status == C02ProfileAvailability.UNAVAILABLE or lookup.profile is None:
        reason = f": {lookup.reason}" if lookup.reason else ""
        raise ProfileNotFoundError(
            f"User skill profile could not be resolved from database ({target}){reason}",
            profile_type="user_skill_profile",
            identifier=str(profile_id or user_id),
        )

    ingestion = await readiness.ingest_student_profile_snapshot(session, lookup)
    if ingestion.status == IngestionStatus.UNAVAILABLE or ingestion.snapshot is None:
        reason = f": {ingestion.reason}" if ingestion.reason else ""
        raise ProfileNotFoundError(
            f"User skill profile could not be resolved from database ({target}){reason}",
            profile_type="user_skill_profile",
            identifier=str(profile_id or user_id),
        )
    return ingestion.snapshot


async def resolve_industry_profile(
    session: AsyncSession,
    profile_id: uuid.UUID | None = None,
    role_id: str | None = None,
    *,
    readiness_repo: ReadinessSnapshotRepository | None = None,
    c01_repo: UpstreamC01Repository | None = None,
) -> IndustryProfile:
    """Resolve an industry snapshot or ingest a published C01 profile without fallback."""
    if profile_id is None and role_id is None:
        raise ProfileNotFoundError(
            "Ambiguous profile selection: either 'profile_id' or 'role_id' must be specified",
            profile_type="industry_profile",
        )

    readiness = readiness_repo or ReadinessSnapshotRepository()
    c01 = c01_repo or UpstreamC01Repository()

    if profile_id is not None:
        existing = await readiness.get_industry_snapshot_by_id(session, profile_id)
        if existing is not None:
            return existing

        by_source = await readiness.get_industry_snapshot_by_source_profile_id(
            session, profile_id
        )
        if by_source is not None:
            return by_source

        bundle = await c01.get_profile_bundle_by_id(
            session, profile_id, published_only=True
        )
        if bundle is None:
            raise ProfileNotFoundError(
                f"Industry role profile could not be resolved from database (profile_id={profile_id})",
                profile_type="industry_profile",
                identifier=str(profile_id),
            )
        ingestion = await readiness.ingest_industry_profile_snapshot(session, bundle)
        assert ingestion.snapshot is not None
        return ingestion.snapshot

    assert role_id is not None
    target = role_id.strip()
    if not target:
        raise ProfileNotFoundError(
            "Industry role profile identifier cannot be empty",
            profile_type="industry_profile",
            identifier=role_id,
        )

    parsed_uuid = _parse_uuid(target)
    if parsed_uuid is not None:
        headers = await c01.list_published_profiles(
            session, candidate_role_id=parsed_uuid, limit=1
        )
        if not headers:
            headers = await c01.list_published_profiles(
                session, vacancy_id=parsed_uuid, limit=1
            )
    else:
        headers = await c01.list_published_profiles(
            session, role_id=target, limit=1
        )

    if not headers:
        raise ProfileNotFoundError(
            f"Industry role profile could not be resolved from database (role_id={target})",
            profile_type="industry_profile",
            identifier=target,
        )

    bundle = await c01.get_profile_bundle_by_id(
        session, headers[0].profile_id, published_only=True
    )
    if bundle is None:
        raise ProfileNotFoundError(
            f"Industry role profile could not be resolved from database (role_id={target})",
            profile_type="industry_profile",
            identifier=target,
        )

    ingestion = await readiness.ingest_industry_profile_snapshot(session, bundle)
    assert ingestion.snapshot is not None
    return ingestion.snapshot


async def list_industry_profiles(
    session: AsyncSession,
    domain_id: str | None = None,
    career_level: str | None = None,
    status: str | None = "PUBLISHED",
    latest_only: bool = True,
) -> list[IndustryProfile]:
    """Query C03 industry profile snapshots filtered by v1.2 status and metadata columns."""
    stmt = select(IndustryProfile)

    if domain_id:
        stmt = stmt.where(IndustryProfile.domain_id == domain_id)
    if career_level:
        stmt = stmt.where(IndustryProfile.career_level == career_level)
    if status:
        stmt = stmt.where(IndustryProfile.profile_status == status)

    stmt = stmt.order_by(
        IndustryProfile.primary_observed_title.asc(),
        IndustryProfile.career_level.asc(),
        IndustryProfile.published_at.desc(),
        IndustryProfile.received_at.desc(),
    )

    result = await session.execute(stmt)
    records = list(result.scalars().all())

    if not latest_only:
        return records

    seen: set[tuple[str, str]] = set()
    deduped: list[IndustryProfile] = []
    for record in records:
        role_key = (
            record.role_id
            or (str(record.candidate_role_id) if record.candidate_role_id else None)
            or record.primary_observed_title
            or str(record.id)
        ).strip().lower()
        level_key = (record.career_level or "").strip().lower()
        key = (role_key, level_key)
        if key not in seen:
            seen.add(key)
            deduped.append(record)

    return deduped


async def get_industry_profile_by_id(
    session: AsyncSession,
    profile_id: uuid.UUID,
    *,
    readiness_repo: ReadinessSnapshotRepository | None = None,
) -> IndustryProfile | None:
    """Query a single stored C03 industry snapshot by its UUID."""
    readiness = readiness_repo or ReadinessSnapshotRepository()
    return await readiness.get_industry_snapshot_by_id(session, profile_id)
