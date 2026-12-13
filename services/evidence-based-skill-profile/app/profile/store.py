"""Saving each user's profile in profile_db (TAF tasks 8 and 9).

Two forms are saved together, in one transaction, so they always agree:

- user_profiles: the latest profile as JSON, shown again on the Skills Profile page after a refresh.
- student_profiles + profile_skills + profile_evidence + education_records + experience_records:
  a new structured version for C03, which reads these tables directly
  (app/profile/structured.py). Written only when the user ID is a UUID, as auth-service IDs are.
  Earlier versions are kept; all five tables are written in the same transaction, so a version is
  saved whole or not at all.
"""
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.config.settings import get_settings
from app.db.session import create_tables, get_sessionmaker
from app.models.profile import (
    EducationRecord, ExperienceRecord, ProfileEvidenceRecord, ProfileSkillRecord, SavedProfile,
    StudentProfile,
)
from app.profile.structured import (
    as_user_uuid, skill_natures, structured_rows, version_label, version_number,
)
from app.schemas.profile import SkillProfile

# What a missing or unreachable database raises.
STORE_ERRORS = (SQLAlchemyError, OSError)


@dataclass(frozen=True)
class SaveResult:
    saved_at: datetime
    # The structured version written for C03; None when the user ID is not a UUID.
    profile_version: str | None


class ProfileStore(Protocol):
    async def save(self, user_id: str, profile: SkillProfile) -> SaveResult: ...

    async def load(self, user_id: str) -> SkillProfile | None: ...

    async def delete(self, user_id: str) -> bool: ...


class DatabaseProfileStore:
    """Keeps the latest profile per user, plus every structured version for C03."""

    _tables_ready = False

    async def _ensure_tables(self) -> None:
        # Created on first use, so the service also starts when the database is not up yet.
        # On Neon the tables already exist (infrastructure/neon/setup.sql) and are left alone.
        if not DatabaseProfileStore._tables_ready:
            await create_tables()
            DatabaseProfileStore._tables_ready = True

    async def save(self, user_id: str, profile: SkillProfile) -> SaveResult:
        await self._ensure_tables()
        saved_at = datetime.now(UTC)
        structured_user = as_user_uuid(user_id)
        async with get_sessionmaker()() as session:
            version = None
            if structured_user is not None:
                labels = (await session.scalars(
                    select(StudentProfile.profile_version)
                    .where(StudentProfile.user_id == structured_user))).all()
                version = version_label(max(map(version_number, labels), default=0) + 1)
            data = profile.model_dump(mode="json", exclude={"saved_at"})
            data["profile_version"] = version
            row = await session.get(SavedProfile, user_id)
            if row is None:
                session.add(SavedProfile(user_id=user_id, profile=data, updated_at=saved_at))
            else:
                row.profile, row.updated_at = data, saved_at
            if structured_user is not None:
                header, skills, evidence, education, experience = structured_rows(
                    profile, structured_user, version, saved_at,
                    skill_natures(get_settings().dictionary_path))
                # Parents first, so the foreign keys hold at every step.
                session.add(header)
                await session.flush()
                session.add_all(skills + education + experience)
                await session.flush()
                session.add_all(evidence)
            await session.commit()
        return SaveResult(saved_at, version)

    async def load(self, user_id: str) -> SkillProfile | None:
        await self._ensure_tables()
        async with get_sessionmaker()() as session:
            row = await session.get(SavedProfile, user_id)
        if row is None:
            return None
        return SkillProfile.model_validate({**row.profile, "saved_at": row.updated_at})

    async def delete(self, user_id: str) -> bool:
        """Remove everything saved for the user, every version included; False if nothing was."""
        await self._ensure_tables()
        async with get_sessionmaker()() as session:
            row = await session.get(SavedProfile, user_id)
            found = row is not None
            if row is not None:
                await session.delete(row)
            structured_user = as_user_uuid(user_id)
            if structured_user is not None:
                found = await _delete_versions(session, structured_user) or found
            await session.commit()
        return found


async def _delete_versions(session, user_id) -> bool:
    """Delete the user's structured versions, children first (works with or without CASCADE)."""
    profiles = select(StudentProfile.profile_id).where(StudentProfile.user_id == user_id)
    if not (await session.scalars(profiles)).first():
        return False
    skills = select(ProfileSkillRecord.profile_skill_id).where(
        ProfileSkillRecord.student_profile_id.in_(profiles))
    await session.execute(delete(ProfileEvidenceRecord).where(
        ProfileEvidenceRecord.profile_skill_id.in_(skills)))
    await session.execute(delete(ProfileSkillRecord).where(
        ProfileSkillRecord.student_profile_id.in_(profiles)))
    await session.execute(delete(EducationRecord).where(EducationRecord.profile_id.in_(profiles)))
    await session.execute(delete(ExperienceRecord).where(
        ExperienceRecord.profile_id.in_(profiles)))
    await session.execute(delete(StudentProfile).where(StudentProfile.user_id == user_id))
    return True


def default_profile_store() -> ProfileStore:
    return DatabaseProfileStore()
