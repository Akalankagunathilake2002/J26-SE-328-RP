"""The level of a skill that job ads ask for: BEGINNER, INTERMEDIATE or ADVANCED (agreed with C03, 7 Dec 2026).

1. In one ad (``ProficiencyCues.stated_level``): a level word before the skill, in the same part of the
   sentence ("Working knowledge of C#", "Strong leadership, communication and problem-solving skills"), at
   the start of the skill's own words ("Advanced Excel"), or years stated for the skill ("3 years of
   experience in Java"). The words are in
   config/proficiency_cues.yaml. When words follow each other ("strong proficiency in"), the first gives the
   level; of several, the one nearest the skill counts. "No experience in X" states nothing.
2. For one ad and skill (``ad_observation``): the level its mentions state. An ad that states two different
   levels for one skill is ambiguous and counts for neither.
3. For a role profile (``required_level``): a level needs at least ``min_supporting_ads`` (2) independent
   ads stating that same level; ads of one company count once, an ad without a company name counts on its
   own. Conflicting levels are never averaged: the level with the most support wins, a tie leaves it NULL,
   and so does too little support. Its score is the level's score on the shared scale.

The text is the one the skills were found in (``skill_text``), so the stored positions of the skill mentions
(job_ad_skills.start_char / end_char) point into it; a mention whose text isn't at its position is skipped.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.collectors.config import SERVICE_ROOT
from app.integrations.ssks import normalize_key

DEFAULT_CUES = SERVICE_ROOT / "config" / "proficiency_cues.yaml"
LEVELS = ("BEGINNER", "INTERMEDIATE", "ADVANCED")
LOOK_BACK = 160  # characters before a skill searched for its level word
EXCERPT_MAX = 400  # longest evidence excerpt (characters)

# A part of a sentence ends at . ; : ! ? followed by a space, at a line break, or after "skills" (and the like)
# when a new item follows ("Strong organisational skills and the ability to work independently").
CLAUSE_END = re.compile(r"[.;:!?](?=\s|$)|\n|\b(?:skills|abilities|capabilities)\b(?=\s*(?:,|\band\b))",
                        re.IGNORECASE)
SENTENCE_END = re.compile(r"[.!?](?=\s|$)|\n")
NEGATION = re.compile(r"\b(?:no|not|without)\s*$", re.IGNORECASE)
# Level words that are part of a name, not a level: "G.C.E. Advanced Level", "Advanced Diploma".
NOT_A_LEVEL = re.compile(r"\badvanced\s+(?:level|diploma|certificate)\b", re.IGNORECASE)
YEARS = re.compile(
    r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b(?:\s+of)?"
    r"(?:\s+(?:hands-on|practical|proven|relevant|working|industry|professional))*\s+experience\s+"
    r"(?:in|with|using|of)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class StatedLevel:
    level: str
    cue: str  # the words that state it, as written ("working knowledge of")
    excerpt: str  # the sentence with the cue and the skill


@dataclass(frozen=True)
class Observation:
    """One ad's stated level for one skill."""

    site: str
    job_id: str
    source: str  # who stated it: the company (normalised), else the ad itself
    level: str
    cue: str
    excerpt: str


@dataclass(frozen=True)
class RequiredLevel:
    """A role profile's level for one skill, and the ads behind it."""

    level: str | None
    score: float | None
    supporting: tuple[Observation, ...] = ()  # one ad per independent source, of the chosen level only
    support: dict[str, int] = field(default_factory=dict)  # independent ads per stated level
    contested: bool = False  # another level also had enough support (a tie leaves the level NULL)


NO_LEVEL = RequiredLevel(None, None)


@dataclass(frozen=True)
class _Cue:
    start: int
    end: int
    level: str


class ProficiencyCues:
    def __init__(self, scale: dict[str, float], cues: dict[str, Sequence[str]], years: dict[str, int],
                 min_supporting_ads: int = 2) -> None:
        if set(scale) != set(LEVELS) or set(cues) - set(LEVELS):
            raise ValueError(f"proficiency levels must be {', '.join(LEVELS)}")
        if not all(0 < score <= 1 for score in scale.values()):
            raise ValueError("proficiency scores must be above 0 and at most 1")
        self.scale = {level: float(score) for level, score in scale.items()}
        self.min_supporting_ads = max(1, int(min_supporting_ads))
        self.years = years
        self._patterns = [
            (level, re.compile(r"\b(?:" + "|".join(_phrase(p) for p in sorted(phrases, key=len, reverse=True))
                               + r")\b", re.IGNORECASE))
            for level, phrases in cues.items() if phrases
        ]

    @classmethod
    def load(cls, path: Path = DEFAULT_CUES) -> ProficiencyCues:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(data["scale"], data.get("cues") or {}, data.get("years") or {},
                   data.get("min_supporting_ads", 2))

    def years_level(self, years: int) -> str:
        if years <= self.years.get("BEGINNER", 1):
            return "BEGINNER"
        if years <= self.years.get("INTERMEDIATE", 3):
            return "INTERMEDIATE"
        return "ADVANCED"

    def stated_level(self, text: str, start: int, end: int,
                     other_skills: Iterable[tuple[int, int]] = ()) -> StatedLevel | None:
        """The level the text states for the skill at ``text[start:end]``, or None. ``other_skills``: where
        the ad's other skills are; a level word inside one ("deep learning") isn't a level."""
        own = _groups(self._matches(text[start:end]))
        if own and own[0][0].start == 0 and not NOT_A_LEVEL.match(text, start):  # "Advanced Excel"
            return StatedLevel(own[0][0].level, _squash(text[start:start + own[0][-1].end]), excerpt(text, start, end))
        window_start = max(0, start - LOOK_BACK)
        window = text[window_start:start]
        clause_from = max((m.end() for m in CLAUSE_END.finditer(window)), default=0)
        clause = window[clause_from:]
        offset = window_start + clause_from
        taken = [(s - offset, e - offset) for s, e in other_skills if s < start and e > offset]
        taken += [(m.start(), m.end()) for m in NOT_A_LEVEL.finditer(clause)]
        groups = _groups([c for c in self._matches(clause)
                          if not any(c.start < e and s < c.end for s, e in taken)])
        if not groups:
            return None
        first, last = groups[-1][0], groups[-1][-1]
        if NEGATION.search(clause[:first.start]):
            return None
        cue_start, cue_end = offset + first.start, offset + last.end
        return StatedLevel(first.level, _squash(text[cue_start:cue_end]), excerpt(text, cue_start, end))

    def _matches(self, clause: str) -> list[_Cue]:
        found = [_Cue(m.start(), m.end(), level) for level, pattern in self._patterns for m in pattern.finditer(clause)]
        found += [_Cue(m.start(), m.end(), self.years_level(int(m.group(1)))) for m in YEARS.finditer(clause)]
        # A match inside a longer one ("experience in" inside "3 years of experience in") is part of it.
        return sorted((c for c in found
                       if not any(o is not c and o.start <= c.start and c.end <= o.end
                                  and (o.end - o.start) > (c.end - c.start) for o in found)),
                      key=lambda c: (c.start, -c.end))


def _phrase(phrase: str) -> str:
    words = [re.escape(word) for word in re.split(r"[\s-]+", phrase.strip()) if word]
    return r"[\s-]*".join(words)


def _groups(matches: list[_Cue]) -> list[list[_Cue]]:
    """Level words next to each other (only spaces or hyphens between) form one group."""
    groups: list[list[_Cue]] = []
    for cue in matches:
        if groups and cue.start <= groups[-1][-1].end + 1:
            groups[-1].append(cue)
        else:
            groups.append([cue])
    return groups


def _squash(text: str) -> str:
    return " ".join(text.split())


def excerpt(text: str, start: int, end: int) -> str:
    """The sentence around ``text[start:end]`` (at most EXCERPT_MAX characters), on one line."""
    sentence_start = max((m.end() for m in SENTENCE_END.finditer(text, 0, start)), default=0)
    after = SENTENCE_END.search(text, end)
    sentence_end = after.end() if after else len(text)
    if sentence_end - sentence_start > EXCERPT_MAX:  # keep the cue and the skill, cut the rest
        sentence_start = max(sentence_start, start - 100)
        sentence_end = min(sentence_end, max(end + 150, sentence_start + EXCERPT_MAX))
    return _squash(text[sentence_start:sentence_end])


def source_of(site: str, job_id: str, company: str | None) -> str:
    """Who stated a level: ads of one company are one source; an ad without a company name is its own."""
    return f"company:{normalize_key(company)}" if company and company.strip() else f"ad:{site}:{job_id}"


def ad_observation(
    cues: ProficiencyCues, text: str, mentions: Iterable[tuple[str, int, int]], site: str, job_id: str,
    company: str | None, other_skills: Sequence[tuple[int, int]] = (),
) -> tuple[Observation | None, bool]:
    """The level one ad states for one skill, from its mentions (text, start, end), and whether it is
    ambiguous (two different levels: then None). ``other_skills``: where the ad's other skills are."""
    stated: dict[str, StatedLevel] = {}
    for raw, start, end in mentions:
        if text[start:end].lower() != (raw or "").lower():
            continue  # the stored position doesn't match this text
        level = cues.stated_level(text, start, end, other_skills)
        if level is not None:
            stated.setdefault(level.level, level)
    if len(stated) != 1:
        return None, len(stated) > 1
    level = next(iter(stated.values()))
    return Observation(site, job_id, source_of(site, job_id, company), level.level, level.cue, level.excerpt), False


def required_level(observations: Iterable[Observation], cues: ProficiencyCues) -> RequiredLevel:
    """A profile's level for one skill from its ads' observations (see the module docs)."""
    by_level: dict[str, dict[str, Observation]] = defaultdict(dict)
    for obs in sorted(observations, key=lambda o: (o.site, o.job_id)):
        by_level[obs.level].setdefault(obs.source, obs)
    support = {level: len(sources) for level, sources in sorted(by_level.items(), key=lambda p: LEVELS.index(p[0]))}
    enough = sorted((level for level, n in support.items() if n >= cues.min_supporting_ads),
                    key=lambda level: -support[level])
    if not enough:
        return RequiredLevel(None, None, (), support, False)
    if len(enough) > 1 and support[enough[0]] == support[enough[1]]:
        return RequiredLevel(None, None, (), support, True)
    level = enough[0]
    return RequiredLevel(level, cues.scale[level], tuple(by_level[level].values()), support, len(enough) > 1)
