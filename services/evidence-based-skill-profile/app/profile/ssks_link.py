"""Link a built profile to the shared SSKS skill list (TAF task 9).

Runs after the profile is built and before it is shown or saved, so the Skills Profile page and the
rows C03 reads show the same skills:

1. Phrases GLiNER found but the dictionary could not link (`unlinked`) are filtered (below) and
   looked up in SSKS. A phrase SSKS knows, or now holds as a candidate, becomes a skill of the
   profile like any other: its evidence is fused into one confidence (app/evidence/fusion.py).
2. Every skill gets its SSKS mapping: SK- skills are VERIFIED; C02's own skills and the new
   phrase skills take SSKS's answer (app/integrations/ssks.py).

Which phrases are sent (checked by C02 first, so SSKS reviewers are not flooded and nothing
personal leaves C02):

| Rule | Why |
|---|---|
| At most SSKS_PHRASE_MAX_WORDS words, SSKS's name rules | A skill name, not a sentence |
| GLiNER certainty at least SSKS_PHRASE_MIN_SCORE | Only confident phrases |
| Not in the CV header, no "@", web address or many digits | Names, e-mails, links and phone numbers stay in C02 |
| Only the phrase is sent | A student's sentence can hold personal details |

With SSKS switched off or unreachable the profile is returned as it was built.
"""
import logging
import re

from app.config.settings import get_settings
from app.extraction.pipeline import GENERIC_WORDS, NEURAL_METHOD
from app.integrations.ssks import (
    CANDIDATE, SSKS_PREFIX, UNMAPPED, VERIFIED, SkillMapping, SsksResolver,
)
from app.profile.builder import fuse_skills
from app.schemas.evidence import EvidenceType
from app.schemas.extraction import SectionType, SkillMention, UnlinkedSpan
from app.schemas.normalisation import MatchMethod
from app.schemas.profile import ProfileSkill, SkillProfile

logger = logging.getLogger(__name__)

# Skill ID of a phrase skill that waits for review in SSKS (it has no SK- ID yet).
CANDIDATE_PREFIX = "SSKS-CANDIDATE-"
PERSONAL = re.compile(r"@|https?://|www\.|\.com\b", re.IGNORECASE)


def phrase_is_sendable(span: UnlinkedSpan, max_words: int, min_score: float) -> bool:
    text = span.text.strip()
    letters = sum(ch.isalpha() for ch in text)
    digits = sum(ch.isdigit() for ch in text)
    return (
        span.section != SectionType.HEADER
        and span.detection_score >= min_score
        and 0 < len(text.split()) <= max_words
        and letters >= 2
        and digits * 3 <= len(text)
        and text.lower() not in GENERIC_WORDS
        and not PERSONAL.search(text)
    )


def _mention(span: UnlinkedSpan, mapping: SkillMapping) -> SkillMention:
    if mapping.status == VERIFIED:
        skill_id, name = mapping.skill_id, mapping.name or span.text.strip()
    else:
        skill_id, name = f"{CANDIDATE_PREFIX}{mapping.candidate_id}", span.text.strip()
    return SkillMention(
        skill_id=skill_id, name=name, matched_text=span.text,
        start=span.start or 0, end=span.end or 0, section=span.section, sentence=span.sentence,
        method=NEURAL_METHOD, match_method=MatchMethod.SSKS, match_score=span.detection_score,
        evidence_type=span.evidence_type or EvidenceType.CV_SELF_REPORTED,
        document=span.document, source_type=span.source_type)


def _with_mapping(skill: ProfileSkill, own: dict[str, SkillMapping],
                  phrases: dict[str, SkillMapping]) -> ProfileSkill:
    if skill.skill_id.startswith(SSKS_PREFIX):
        mapping = SkillMapping(VERIFIED, skill_id=skill.skill_id)
    elif skill.skill_id.startswith(CANDIDATE_PREFIX):
        mapping = phrases[skill.skill_id]
    else:
        mapping = own.get(skill.skill_id, SkillMapping(UNMAPPED))
    return skill.model_copy(update={
        "mapping_status": mapping.status,
        "ssks_skill_id": mapping.skill_id if mapping.status == VERIFIED else None,
        "candidate_skill_id": mapping.candidate_id if mapping.status == CANDIDATE else None,
    })


async def link_profile(profile: SkillProfile, ssks: SsksResolver) -> SkillProfile:
    """The profile with phrases SSKS knows turned into skills and every skill's SSKS mapping."""
    if not ssks.enabled:
        return profile
    try:
        return await _link(profile, ssks)
    except Exception:  # SSKS must never stop a profile from being built
        logger.exception("Linking the profile to SSKS failed; it is kept as built")
        return profile


async def _link(profile: SkillProfile, ssks: SsksResolver) -> SkillProfile:
    settings = get_settings()
    sendable = [span for span in profile.unlinked if phrase_is_sendable(
        span, settings.ssks_phrase_max_words, settings.ssks_phrase_min_score)]
    answers = await ssks.link_phrases(span.text for span in sendable)

    new_mentions, still_unlinked = [], []
    linked_ids: dict[str, SkillMapping] = {}
    for span in profile.unlinked:
        mapping = answers.get(span.text.strip()) if span in sendable else None
        if mapping is None or mapping.status == UNMAPPED:
            still_unlinked.append(span)
            continue
        mention = _mention(span, mapping)
        new_mentions.append(mention)
        if mention.skill_id.startswith(CANDIDATE_PREFIX):
            linked_ids[mention.skill_id] = mapping

    skills = profile.skills
    if new_mentions:
        found = [(m.document, m.source_type, m) for skill in profile.skills
                 for m in skill.mentions]
        found += [(m.document, m.source_type, m) for m in new_mentions]
        skills = fuse_skills(found)
    own = await ssks.mappings(skill.skill_id for skill in skills)
    return profile.model_copy(update={
        "skills": [_with_mapping(skill, own, linked_ids) for skill in skills],
        "unlinked": still_unlinked,
    })
