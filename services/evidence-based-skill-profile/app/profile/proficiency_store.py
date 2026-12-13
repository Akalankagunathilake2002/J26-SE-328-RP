"""Immutable structured profile versioning for student skill proficiency updates."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import get_sessionmaker
from app.models.profile import (
    EducationRecord,
    ExperienceRecord,
    ProfileEvidenceRecord,
    ProfileSkillRecord,
    StudentProfile,
)
from app.profile.structured import version_label, version_number
from app.schemas.proficiency import (
    LatestProficiencyResponse,
    ProficiencyUpdateResponse,
    SkillProficiencyOut,
    SkillProficiencyUpdateItem,
)


class StructuredProfileNotFoundError(Exception):
    """Raised when the student has no structured profile version in skill_profile."""


class UnknownSkillIdsError(Exception):
    """Raised when requested skill_ids do not exist in the student's latest structured profile."""

    def __init__(self, unknown_skill_ids: list[str]) -> None:
        self.unknown_skill_ids = unknown_skill_ids
        super().__init__(
            f"Skills not found in student's structured profile: {', '.join(unknown_skill_ids)}"
        )


def _scores_equal(a: Decimal | None, b: Decimal | None) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(Decimal(str(a)) - Decimal(str(b))) <= Decimal("0.0001")


def _to_proficiency_out(skills: list[ProfileSkillRecord]) -> list[SkillProficiencyOut]:
    return [
        SkillProficiencyOut(
            skill_id=sk.skill_id,
            standard_name=sk.standard_name,
            proficiency_level=sk.proficiency_level,
            proficiency_score=(
                float(sk.proficiency_score) if sk.proficiency_score is not None else None
            ),
            proficiency_source=sk.proficiency_source,
            evidence_confidence=float(sk.evidence_confidence),
        )
        for sk in skills
        if sk.skill_id is not None
    ]


class ProficiencyStore:
    """Persists self-reported or NOT_ASSESSED skill proficiencies as new profile versions."""

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession] | None = None
    ) -> None:
        self._session_factory = session_factory

    def _get_sessionmaker(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory or get_sessionmaker()

    async def get_latest_proficiency(
        self,
        user_id: uuid.UUID,
    ) -> LatestProficiencyResponse:
        """Return the latest structured profile version's skill proficiencies for a student."""
        factory = self._get_sessionmaker()
        async with factory() as session:
            latest = (
                await session.scalars(
                    select(StudentProfile)
                    .where(StudentProfile.user_id == user_id)
                    .order_by(desc(StudentProfile.created_at), desc(StudentProfile.profile_id))
                    .limit(1)
                )
            ).first()
            if latest is None:
                raise StructuredProfileNotFoundError(
                    f"No structured student profile found for user {user_id}"
                )

            existing_skills = list(
                (
                    await session.scalars(
                        select(ProfileSkillRecord)
                        .where(ProfileSkillRecord.student_profile_id == latest.profile_id)
                        .order_by(ProfileSkillRecord.skill_id)
                    )
                ).all()
            )

            return LatestProficiencyResponse(
                user_id=user_id,
                profile_id=latest.profile_id,
                profile_version=latest.profile_version,
                skills=_to_proficiency_out(existing_skills),
            )

    async def update_proficiency(
        self,
        user_id: uuid.UUID,
        items: list[SkillProficiencyUpdateItem],
    ) -> ProficiencyUpdateResponse:
        factory = self._get_sessionmaker()
        async with factory() as session:
            latest = (
                await session.scalars(
                    select(StudentProfile)
                    .where(StudentProfile.user_id == user_id)
                    .order_by(desc(StudentProfile.created_at), desc(StudentProfile.profile_id))
                    .limit(1)
                )
            ).first()
            if latest is None:
                raise StructuredProfileNotFoundError(
                    f"No structured student profile found for user {user_id}"
                )

            existing_skills = list(
                (
                    await session.scalars(
                        select(ProfileSkillRecord).where(
                            ProfileSkillRecord.student_profile_id == latest.profile_id
                        )
                    )
                ).all()
            )
            skills_by_canonical = {
                sk.skill_id: sk for sk in existing_skills if sk.skill_id is not None
            }

            unknown_ids = [
                item.skill_id for item in items if item.skill_id not in skills_by_canonical
            ]
            if unknown_ids:
                raise UnknownSkillIdsError(unknown_ids)

            updates_by_id = {item.skill_id: item for item in items}

            # Idempotency: avoid creating duplicate versions for identical repeated submissions.
            changed_count = 0
            for sid, item in updates_by_id.items():
                cur = skills_by_canonical[sid]
                if (
                    cur.proficiency_level != item.proficiency_level
                    or cur.proficiency_source != item.proficiency_source
                    or not _scores_equal(cur.proficiency_score, item.proficiency_score)
                ):
                    changed_count += 1

            if changed_count == 0:
                return ProficiencyUpdateResponse(
                    user_id=user_id,
                    profile_id=latest.profile_id,
                    profile_version=latest.profile_version,
                    previous_profile_version=latest.profile_version,
                    version_created=False,
                    updated_count=0,
                    skills=_to_proficiency_out(existing_skills),
                )

            existing_skill_ids = [sk.profile_skill_id for sk in existing_skills]
            existing_evidence = (
                list(
                    (
                        await session.scalars(
                            select(ProfileEvidenceRecord).where(
                                ProfileEvidenceRecord.profile_skill_id.in_(existing_skill_ids)
                            )
                        )
                    ).all()
                )
                if existing_skill_ids
                else []
            )
            existing_education = list(
                (
                    await session.scalars(
                        select(EducationRecord).where(
                            EducationRecord.profile_id == latest.profile_id
                        )
                    )
                ).all()
            )
            existing_experience = list(
                (
                    await session.scalars(
                        select(ExperienceRecord).where(
                            ExperienceRecord.profile_id == latest.profile_id
                        )
                    )
                ).all()
            )

            all_versions = (
                await session.scalars(
                    select(StudentProfile.profile_version).where(
                        StudentProfile.user_id == user_id
                    )
                )
            ).all()
            next_version = version_label(max(map(version_number, all_versions), default=0) + 1)

            now = datetime.now(UTC)
            new_profile_id = uuid.uuid4()
            new_header = StudentProfile(
                profile_id=new_profile_id,
                user_id=user_id,
                profile_version=next_version,
                domain_id=latest.domain_id,
                completeness_score=latest.completeness_score,
                created_at=now,
            )

            skill_id_map: dict[uuid.UUID, uuid.UUID] = {}
            new_skills: list[ProfileSkillRecord] = []
            for sk in existing_skills:
                new_sk_id = uuid.uuid4()
                skill_id_map[sk.profile_skill_id] = new_sk_id
                upd = updates_by_id.get(sk.skill_id) if sk.skill_id else None
                new_skills.append(
                    ProfileSkillRecord(
                        profile_skill_id=new_sk_id,
                        student_profile_id=new_profile_id,
                        skill_id=sk.skill_id,
                        candidate_skill_id=sk.candidate_skill_id,
                        standard_name=sk.standard_name,
                        primary_observed_term=sk.primary_observed_term,
                        observed_terms=list(sk.observed_terms or []),
                        mapping_status=sk.mapping_status,
                        skill_type=sk.skill_type,
                        evidence_confidence=sk.evidence_confidence,
                        proficiency_score=(
                            upd.proficiency_score if upd is not None else sk.proficiency_score
                        ),
                        proficiency_level=(
                            upd.proficiency_level if upd is not None else sk.proficiency_level
                        ),
                        proficiency_source=(
                            upd.proficiency_source if upd is not None else sk.proficiency_source
                        ),
                        created_at=now,
                    )
                )

            new_evidence = [
                ProfileEvidenceRecord(
                    evidence_id=uuid.uuid4(),
                    profile_skill_id=skill_id_map[ev.profile_skill_id],
                    source_type=ev.source_type,
                    source_name=ev.source_name,
                    evidence_type=ev.evidence_type,
                    excerpt=ev.excerpt,
                    verified=ev.verified,
                )
                for ev in existing_evidence
                if ev.profile_skill_id in skill_id_map
            ]

            new_education = [
                EducationRecord(
                    education_id=uuid.uuid4(),
                    profile_id=new_profile_id,
                    qualification_level=edu.qualification_level,
                    field_of_study=edu.field_of_study,
                    completion_status=edu.completion_status,
                    institution=edu.institution,
                    start_date=edu.start_date,
                    end_date=edu.end_date,
                )
                for edu in existing_education
            ]

            new_experience = [
                ExperienceRecord(
                    experience_id=uuid.uuid4(),
                    profile_id=new_profile_id,
                    position=exp.position,
                    role_id=exp.role_id,
                    candidate_role_id=exp.candidate_role_id,
                    mapping_status=exp.mapping_status,
                    experience_type=exp.experience_type,
                    organisation=exp.organisation,
                    start_date=exp.start_date,
                    end_date=exp.end_date,
                    is_current=exp.is_current,
                    description=exp.description,
                )
                for exp in existing_experience
            ]

            session.add(new_header)
            await session.flush()
            session.add_all(new_skills + new_education + new_experience)
            await session.flush()
            if new_evidence:
                session.add_all(new_evidence)
            await session.commit()

            return ProficiencyUpdateResponse(
                user_id=user_id,
                profile_id=new_profile_id,
                profile_version=next_version,
                previous_profile_version=latest.profile_version,
                version_created=True,
                updated_count=changed_count,
                skills=_to_proficiency_out(new_skills),
            )


def default_proficiency_store() -> ProficiencyStore:
    return ProficiencyStore()
