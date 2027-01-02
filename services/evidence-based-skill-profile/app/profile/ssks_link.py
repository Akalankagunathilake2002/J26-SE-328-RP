"""Link a built profile to the shared SSKS skill list (TAF task 9).

Runs after the profile is built and before it is shown or saved, so the Skills Profile page and the
rows C03 reads show the same skills:

1. Phrases GLiNER found but the dictionary could not link (`unlinked`) are filtered (below) and
   looked up in SSKS. A phrase SSKS knows, or now holds as a candidate, becomes a skill of the
   profile like any other: its evidence is fused into one confidence (app/evidence/fusion.py).
2. Skills C02 only guessed (every mention a spelling fix or a match by meaning, F-05) are checked
   the same way: SSKS is asked about the student's own words ("Pyhton", "made neural networks").
   A word SSKS knows moves its evidence to SSKS's skill (VERIFIED). Otherwise the words are
   proposed with C02's guess as a note for the reviewer ("C02 matched these words to Deep Learning
   (SK-...) by meaning"), and the skill keeps C02's name on the page but is saved as SSKS answered:
   CANDIDATE while the words wait for review, UNMAPPED when SSKS gave no answer. C02's guess is
   never saved as VERIFIED on its own.
3. Every skill gets its SSKS mapping: SK- skills found by name or alias are VERIFIED; C02's own
   skills and the new phrase skills take SSKS's answer (app/integrations/ssks.py).

Which phrases are sent (checked by C02 first, so SSKS reviewers are not flooded and nothing
personal leaves C02):

| Rule | Why |
|---|---|
| At most SSKS_PHRASE_MAX_WORDS words, SSKS's name rules | A skill name, not a sentence |
| GLiNER certainty at least SSKS_PHRASE_MIN_SCORE | Only confident phrases |
| Not in the CV header, no "@", web address or many digits | Names, e-mails, links and phone numbers stay in C02 |
| Only the phrase is sent | A student's sentence can hold personal details |

Two skills that SSKS says are the same skill (a C02 skill SSKS knows under an SK- ID that the
profile also has, or two skills waiting as the same candidate) become one skill, their evidence
fused together, so C03 never gets the same skill twice. Phrases are matched however they are
written ("Docker", "docker"). A skill SSKS knows is shown and saved under SSKS's preferred name.

With SSKS switched off or unreachable the profile is returned as it was built.
"""
import logging
import re
from collections import defaultdict

from app.config.settings import get_settings
from app.extraction.pipeline import GENERIC_WORDS, NEURAL_METHOD
from app.integrations.ssks import (
    CANDIDATE, SSKS_PREFIX, UNMAPPED, VERIFIED, SkillMapping, SsksResolver, name_key,
)
from app.profile.builder import fuse_skills
from app.profile.structured import only_guessed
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


def term_is_sendable(mention: SkillMention, max_words: int) -> bool:
    """The same checks as for phrases: the student's words only, never personal details."""
    text = mention.matched_text.strip()
    return (
        mention.section != SectionType.HEADER
        and 0 < len(text.split()) <= max_words
        and sum(ch.isalpha() for ch in text) >= 2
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


def _mapping_of(skill_id: str, own: dict[str, SkillMapping],
                phrases: dict[str, SkillMapping]) -> SkillMapping:
    if skill_id in own:  # C02's own skills, and guessed skills (they may have an SK- ID)
        return own[skill_id]
    if skill_id.startswith(SSKS_PREFIX):
        return SkillMapping(VERIFIED, skill_id=skill_id)
    if skill_id.startswith(CANDIDATE_PREFIX):
        return phrases[skill_id]
    return own.get(skill_id, SkillMapping(UNMAPPED))


def _canonical_id(skill_id: str, mapping: SkillMapping) -> str:
    """The ID SSKS knows the skill by: its SK- ID, its candidate, or (unmapped) its own ID."""
    if mapping.status == VERIFIED and mapping.skill_id:
        return mapping.skill_id
    if mapping.status == CANDIDATE and mapping.candidate_id:
        return f"{CANDIDATE_PREFIX}{mapping.candidate_id}"
    return skill_id


def merge_same_canonical(skills: list[ProfileSkill], own: dict[str, SkillMapping],
                         phrases: dict[str, SkillMapping]) -> list[ProfileSkill]:
    """One skill per canonical SSKS skill: skills SSKS maps to the same ID are fused into one."""
    groups: dict[str, list[ProfileSkill]] = defaultdict(list)
    for skill in skills:
        mapping = _mapping_of(skill.skill_id, own, phrases)
        canonical = _canonical_id(skill.skill_id, mapping)
        groups[canonical].append(skill)
        if canonical.startswith(CANDIDATE_PREFIX):
            phrases.setdefault(canonical, mapping)
    if all(len(group) == 1 for group in groups.values()):
        return skills
    found = []
    for canonical, group in groups.items():
        if len(group) == 1:
            found += [(m.document, m.source_type, m) for m in group[0].mentions]
            continue
        # The skill already under the canonical ID gives the name (SSKS's preferred name).
        group.sort(key=lambda s: s.skill_id != canonical)
        name = group[0].name
        found += [(m.document, m.source_type,
                   m.model_copy(update={"skill_id": canonical, "name": name}))
                  for skill in group for m in skill.mentions]
    return fuse_skills(found)


def _with_mapping(skill: ProfileSkill, own: dict[str, SkillMapping],
                  phrases: dict[str, SkillMapping], names: dict[str, str]) -> ProfileSkill:
    """The skill with its SSKS mapping; `names` holds SSKS's preferred name per SK- ID."""
    mapping = _mapping_of(skill.skill_id, own, phrases)
    return skill.model_copy(update={
        "name": names.get(mapping.skill_id, skill.name),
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


def guess_note(skill: ProfileSkill, mention: SkillMention) -> str:
    """C02's guess, told to the SSKS reviewer with a proposal of the student's words."""
    how = "by meaning" if mention.match_method == MatchMethod.SEMANTIC else "as a spelling fix"
    label = f"{skill.name} ({skill.skill_id})" if skill.skill_id.startswith(SSKS_PREFIX) else skill.name
    return f"C02 matched these words to {label} {how}. Please confirm."


def _confirmed(mention: SkillMention, answers: dict[str, SkillMapping],
               max_words: int) -> SkillMapping | None:
    """SSKS's answer about the student's words of a guessed mention; None without one."""
    if not term_is_sendable(mention, max_words):
        return None
    return answers.get(name_key(mention.matched_text))


def _check_guesses(skills: list[ProfileSkill], answers: dict[str, SkillMapping],
                   max_words: int) -> tuple[list[tuple], bool]:
    """Every mention as (document, source type, mention); a guessed mention whose words SSKS
    knows moves to SSKS's skill. Also tells whether any mention moved."""
    found, moved = [], False
    for skill in skills:
        guessed = only_guessed(skill)
        for m in skill.mentions:
            mapping = _confirmed(m, answers, max_words) if guessed else None
            if mapping is not None and mapping.status == VERIFIED and mapping.skill_id:
                m = m.model_copy(update={"skill_id": mapping.skill_id,
                                         "name": mapping.name or m.name,
                                         "match_method": MatchMethod.SSKS})
                moved = True
            found.append((m.document, m.source_type, m))
    return found, moved


def _guess_mappings(skills: list[ProfileSkill], answers: dict[str, SkillMapping],
                    max_words: int) -> dict[str, SkillMapping]:
    """Skill ID -> mapping of the skills that are still only guessed: CANDIDATE when SSKS holds
    their words for review, otherwise UNMAPPED."""
    mappings = {}
    for skill in skills:
        if not only_guessed(skill):
            continue
        waiting = [mapping for m in skill.mentions
                   if (mapping := _confirmed(m, answers, max_words)) is not None
                   and mapping.status == CANDIDATE and mapping.candidate_id]
        mappings[skill.skill_id] = waiting[0] if waiting else SkillMapping(UNMAPPED)
    return mappings


async def _link(profile: SkillProfile, ssks: SsksResolver) -> SkillProfile:
    settings = get_settings()
    max_words = settings.ssks_phrase_max_words
    sendable = [span for span in profile.unlinked if phrase_is_sendable(
        span, max_words, settings.ssks_phrase_min_score)]
    notes = {m.matched_text: guess_note(skill, m)
             for skill in profile.skills if only_guessed(skill)
             for m in skill.mentions if term_is_sendable(m, max_words)}
    answers = {name_key(name): mapping for name, mapping in (await ssks.link_phrases(
        [span.text for span in sendable] + list(notes), notes)).items()}

    new_mentions, still_unlinked = [], []
    linked_ids: dict[str, SkillMapping] = {}
    for span in profile.unlinked:
        mapping = answers.get(name_key(span.text)) if span in sendable else None
        if mapping is None or mapping.status == UNMAPPED:
            still_unlinked.append(span)
            continue
        mention = _mention(span, mapping)
        new_mentions.append(mention)
        if mention.skill_id.startswith(CANDIDATE_PREFIX):
            linked_ids[mention.skill_id] = mapping

    skills = profile.skills
    found, moved = _check_guesses(profile.skills, answers, max_words)
    if new_mentions or moved:
        found += [(m.document, m.source_type, m) for m in new_mentions]
        skills = fuse_skills(found)
    own = await ssks.mappings(skill.skill_id for skill in skills)
    own.update(_guess_mappings(skills, answers, max_words))
    skills = merge_same_canonical(skills, own, linked_ids)
    names = {mapping.skill_id: mapping.name for mapping in (*answers.values(), *own.values())
             if mapping.status == VERIFIED and mapping.skill_id and mapping.name}
    return profile.model_copy(update={
        "skills": [_with_mapping(skill, own, linked_ids, names) for skill in skills],
        "unlinked": still_unlinked,
    })
