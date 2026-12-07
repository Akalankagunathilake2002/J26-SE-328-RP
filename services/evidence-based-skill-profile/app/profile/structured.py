"""Turn a built profile into the structured, versioned rows C03 reads (TAF task 9).

C03 (readiness engine) reads skill_profile.student_profiles, profile_skills, profile_evidence,
education_records and experience_records directly from the shared database and takes its own
snapshot of the version it uses. The rules agreed with C03:

- Every build is a new version (v1, v2, ...) of the user's profile; old versions are never changed.
- Skills are linked to canonical SSKS IDs where possible. A C02-only skill (C02- ID, not in SSKS
  yet) is saved as UNMAPPED with no skill_id, because a CANDIDATE needs an SSKS candidate ID.
- Evidence confidence and proficiency are kept apart. Proficiency is not measured yet, so its
  columns stay NULL; unknown values are never filled in (domain, completeness score too).
- Education and experience records are not extracted yet (next step), so none are written.
"""
import csv
import uuid
from collections import Counter
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from app.models.profile import ProfileEvidenceRecord, ProfileSkillRecord, StudentProfile
from app.schemas.profile import ProfileSkill, SkillProfile

SSKS_PREFIX = "SK-"
VERIFIED, UNMAPPED = "VERIFIED", "UNMAPPED"
TECHNICAL = "TECHNICAL"
# profile_skills.skill_type allows only TECHNICAL and BEHAVIOURAL. The dictionary's OTHER skills
# are ESCO business and domain skills ("plan marketing strategy", "labour legislation"): hard
# skills, not behavioural ones, so they are saved as TECHNICAL. To be confirmed with C03.
SKILL_TYPES = {"TECHNICAL": TECHNICAL, "BEHAVIOURAL": "BEHAVIOURAL", "OTHER": TECHNICAL}


@lru_cache
def skill_natures(dictionary_path: Path) -> dict[str, str]:
    """Skill ID -> skill_nature (TECHNICAL, BEHAVIOURAL or OTHER) from clean_skills.csv."""
    with dictionary_path.open(encoding="utf-8", newline="") as f:
        return {row["skill_id"]: row.get("skill_nature", "") for row in csv.DictReader(f)}


def as_user_uuid(user_id: str) -> uuid.UUID | None:
    """The auth-service user ID as a UUID; None when it is not one (then no rows are written)."""
    try:
        return uuid.UUID(user_id)
    except (ValueError, AttributeError, TypeError):
        return None


def version_label(number: int) -> str:
    return f"v{number}"


def version_number(label: str) -> int:
    """v3 -> 3; anything else -> 0, so it never blocks the next version."""
    digits = label[1:] if label.startswith("v") else ""
    return int(digits) if digits.isdigit() else 0


def _unit(value: float) -> Decimal:
    """A 0-1 value rounded to the column's 4 decimal places."""
    return Decimal(str(round(min(max(value, 0.0), 1.0), 4)))


def _skill_row(skill: ProfileSkill, profile_id: uuid.UUID, natures: dict[str, str],
               created_at: datetime) -> ProfileSkillRecord:
    in_ssks = skill.skill_id.startswith(SSKS_PREFIX)
    terms = [m.matched_text for m in skill.mentions if m.matched_text]
    return ProfileSkillRecord(
        profile_skill_id=uuid.uuid4(),
        student_profile_id=profile_id,
        skill_id=skill.skill_id if in_ssks else None,
        candidate_skill_id=None,
        standard_name=skill.name[:255],
        primary_observed_term=Counter(terms).most_common(1)[0][0] if terms else None,
        observed_terms=list(dict.fromkeys(terms)),
        mapping_status=VERIFIED if in_ssks else UNMAPPED,
        skill_type=SKILL_TYPES.get(natures.get(skill.skill_id, ""), TECHNICAL),
        evidence_confidence=_unit(skill.confidence),
        proficiency_score=None,
        proficiency_level=None,
        proficiency_source=None,
        created_at=created_at,
    )


def _evidence_rows(skill: ProfileSkill, profile_skill_id: uuid.UUID) -> list[ProfileEvidenceRecord]:
    """One row per document, evidence type and sentence (the same sentence twice is one row)."""
    rows, seen = [], set()
    for mention in skill.mentions:
        key = (mention.document, mention.source_type, mention.evidence_type, mention.sentence)
        if key in seen:
            continue
        seen.add(key)
        rows.append(ProfileEvidenceRecord(
            evidence_id=uuid.uuid4(),
            profile_skill_id=profile_skill_id,
            source_type=mention.source_type.value if mention.source_type else None,
            source_name=mention.document,
            evidence_type=mention.evidence_type.value,
            excerpt=mention.sentence or None,
            verified=False,
        ))
    return rows


def structured_rows(profile: SkillProfile, user_id: uuid.UUID, version: str,
                    created_at: datetime, natures: dict[str, str]):
    """The rows of one profile version: (student_profiles row, profile_skills, profile_evidence)."""
    header = StudentProfile(
        profile_id=uuid.uuid4(),
        user_id=user_id,
        profile_version=version,
        domain_id=None,
        completeness_score=None,
        created_at=created_at,
    )
    skills, evidence = [], []
    for skill in profile.skills:
        row = _skill_row(skill, header.profile_id, natures, created_at)
        skills.append(row)
        evidence.extend(_evidence_rows(skill, row.profile_skill_id))
    return header, skills, evidence
