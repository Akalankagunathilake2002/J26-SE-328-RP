"""Job titles → canonical roles and seniority, using config/role_taxonomy.yaml.

A title often names more than one job ("HR Executive / HR Assistant", "Talent Acquisition
Specialist | Senior Executive - Talent Acquisition"). The first part of the title that matches a
role decides, so each ad counts once, under the job it names first. A title that matches no role
keeps its own cleaned title (its first part that names a job, not only a level) and is marked as
unmapped, so the taxonomy can be extended.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.collectors.config import SERVICE_ROOT

DEFAULT_TAXONOMY = SERVICE_ROOT / "config" / "role_taxonomy.yaml"
UNKNOWN_TITLE = "Unknown title"

# Between two job titles in one ad title. " / " needs the spaces, so "UI/UX Designer" stays whole.
TITLE_SEPARATOR = re.compile(r"\s+/\s+|\s*\|\s*|\s*,\s*|\s+or\s+", re.IGNORECASE)
# Words in a title that say nothing about the job itself: "URGENT", "(Female)", "Vacancy".
TITLE_NOISE = re.compile(
    r"\((?:fe)?male\)|[-–—]\s*(?:fe)?male\b|\b(?:fe)?male\b"
    r"|\b(?:urgent(?:ly)?|immediate(?:ly)?|vacanc(?:y|ies)|wanted|required|hiring)\b",
    re.IGNORECASE,
)
# For SSKS, which matches base roles only (its contract: seniority is the caller's business).
# Also an unclosed bracket: "Executive - Regulatory Affairs (Surgical | Pharmaceutical)" is split at "|".
BRACKETS = re.compile(r"\s*[(\[][^)\]]*(?:[)\]]|$)")
AFTER_DASH = re.compile(r"\s+[-–—]\s+.*$")  # a place or team: "Branch Manager - Colombo South"
# "Manager - Compensation & Benefits": a level, then the job after a dash (spaces on at least one side).
LEVEL_THEN_JOB = re.compile(r"^(?P<level>.+?)(?:\s+[-–—]\s*|\s*[-–—]\s+)(?P<job>.+)$")
# Words that name a line of work, so the part after the dash is a job, not a place ("- Valaichchenai").
JOB_AREA = re.compile(
    r"\b(?:accounts?|admin\w*|aml|analytics|asset|audit|benefits|brand|business|channel|commerce|compensation"
    r"|complian\w*|contact|content|controls?|credit|culture|customer|cyber|data|dealer|design|develop\w*|digital"
    r"|engineering|environment\w*|experience|facilit\w*|finance|financial|fraud|growth|health|hr|human|info|insights?"
    r"|it|lean|legal|logistics|management|market\w*|media|mis|monitoring|network|ohs|operations?|operational"
    r"|people|planning|procurement|process|product|projects?|quality|regulatory|relations|research|resources|risk"
    r"|safety|sales|security|services?|software|strategy|supply|support|sustainability|talent|tech\w*|tendering"
    r"|trading|training|transformation|treasury)\b",
    re.IGNORECASE,
)
SPLIT_LETTER = re.compile(r"\b([a-z])\s+[-–—]\s+(?=[a-z])", re.IGNORECASE)  # OCR: "E - Commerce" → "E-Commerce"
SENIORITY_PREFIX = re.compile(r"^(?:(?:senior|sr\.?|junior|jr\.?|principal|trainee|graduate)\s+)+", re.IGNORECASE)
LEVEL_SUFFIX = re.compile(r"\s+(?:level\s+)?(?:i{1,3}|iv|[1-4])$", re.IGNORECASE)
# Words that only say how senior someone is: a role made of nothing else names no job ("Executive").
VAGUE_WORDS = frozenset({
    "executive", "manager", "assistant", "officer", "consultant", "analyst", "associate", "specialist",
    "coordinator", "supervisor", "lead", "head", "director", "deputy", "senior", "junior", "sr", "jr", "staff",
    "member", "team", "trainee", "intern", "interns", "internship", "internships", "graduate", "employee", "worker",
    "position", "vacancy",
})


@dataclass(frozen=True)
class Role:
    name: str
    patterns: tuple[re.Pattern[str], ...]
    sectors: frozenset[str] = field(default_factory=frozenset)  # empty: ads from any sector
    ssks_role_id: str | None = None  # canonical SSKS role (RL-xxxxxx), set by hand in the taxonomy

    def matches(self, title: str, sectors: Iterable[str]) -> bool:
        if self.sectors and not self.sectors.intersection(sectors):
            return False
        return any(pattern.search(title) for pattern in self.patterns)


@dataclass(frozen=True)
class RoleMatch:
    role: str
    mapped: bool  # False: the title matched no role in the taxonomy
    seniority: str


class RoleTaxonomy:
    def __init__(
        self,
        roles: list[Role],
        seniority: list[tuple[str, tuple[re.Pattern[str], ...]]],
        default_seniority: str,
    ) -> None:
        self.roles = roles
        self.seniority = seniority
        self.default_seniority = default_seniority

    @classmethod
    def load(cls, path: Path = DEFAULT_TAXONOMY) -> RoleTaxonomy:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        roles = [
            Role(
                name=item["role"],
                patterns=_compile(item["patterns"]),
                sectors=frozenset(item.get("sectors") or ()),
                ssks_role_id=item.get("ssks_role_id"),
            )
            for item in data["roles"]
        ]
        seniority = [(item["level"], _compile(item["patterns"])) for item in data["seniority"]]
        return cls(roles, seniority, data["default_seniority"])

    def classify(self, title: str | None, sectors: Iterable[str]) -> RoleMatch:
        if not title or not title.strip():
            return RoleMatch(UNKNOWN_TITLE, mapped=False, seniority=self.default_seniority)
        sectors = list(sectors)
        parts = title_parts(title)
        for part in parts:
            role = next((role for role in self.roles if role.matches(part, sectors)), None)
            if role:
                related = self._related_parts(parts, role, sectors)
                return RoleMatch(role.name, mapped=True, seniority=self._seniority_of_any(related))
        # Unmapped: the first part that names a job ("Senior Executive / Assistant Manager – Audit" → the second).
        named = next((part for part in parts if not is_vague(base_role(clean_title(part)))), parts[0])
        related = [p for p in parts if p == named or is_vague(base_role(clean_title(p)))]
        return RoleMatch(clean_title(named), mapped=False, seniority=self._seniority_of_any(related))

    def seniority_of(self, title: str) -> str:
        for level, patterns in self.seniority:
            if any(pattern.search(title) for pattern in patterns):
                return level
        return self.default_seniority

    def _related_parts(self, parts: list[str], role: Role, sectors: list[str]) -> list[str]:
        """The parts of a multi-title ad that describe the same job as ``role``, so a level stated in one
        of them is safe to use ("Talent Acquisition Specialist | Senior Executive - Talent Acquisition":
        the second part also names the same role). A part that names a different, specific job (an
        unrelated "Senior Software Engineer" next to a "Marketing Executive") is excluded, so its level is
        never borrowed; a part with no job name of its own, only a level word, is always included, since
        it can only be qualifying the job already named, not introducing a different one."""
        return [p for p in parts if role.matches(p, sectors) or is_vague(base_role(clean_title(p)))]

    def _seniority_of_any(self, parts: list[str]) -> str:
        """The seniority stated in any of these parts: the first that states one, not only the part that
        named the role, so a title that names the job in one segment and its level in another keeps both."""
        return next((s for p in parts if (s := self.seniority_of(p)) != self.default_seniority), self.default_seniority)


def title_parts(title: str) -> list[str]:
    """The job titles named in one ad title, in order."""
    parts = [part.strip() for part in TITLE_SEPARATOR.split(title)]
    return [part for part in parts if part] or [title.strip()]


def clean_title(title: str) -> str:
    """A readable role name for an unmapped title: "URGENT - BARISTA (Female)" → "Barista"."""
    cleaned = " ".join(TITLE_NOISE.sub(" ", title).split()).strip(" -–—/|,:")
    if cleaned.isupper():
        cleaned = cleaned.title()
    return cleaned or title.strip()


def base_role(name: str) -> str:
    """The role a title names, as sent to SSKS: without brackets, a place or team after " - ", seniority words
    (kept as the career level) or a level number. "Senior Compliance Officer - Head Office" → "Compliance Officer".
    A title that is only a level before the dash names its job after it: "Manager - Compensation & Benefits" →
    "Compensation & Benefits Manager" (it used to become "Manager", a vague name that is never published)."""
    text = SPLIT_LETTER.sub(r"\1-", BRACKETS.sub("", name).strip())
    level_first = LEVEL_THEN_JOB.match(text)
    if level_first and is_vague(level_first["level"]) and JOB_AREA.search(level_first["job"]):
        level = SENIORITY_PREFIX.sub("", level_first["level"].strip()) or level_first["level"]
        text = f"{level_first['job'].strip(' -–—/|,:')} {level.strip()}"
    else:
        text = AFTER_DASH.sub("", text)
    text = LEVEL_SUFFIX.sub("", SENIORITY_PREFIX.sub("", text.strip()))
    text = " ".join(text.split()).strip(" -–—/|,:")
    if not text or SENIORITY_PREFIX.fullmatch(text + " "):  # nothing but seniority: "Graduate Trainee"
        return " ".join(name.split())
    return text


def is_vague(name: str) -> bool:
    """True for a role that only names a level, not a job ("Executive", "Assistant Manager"): such names are
    never proposed to SSKS. A plain plural ("Trainees", "Officers") is vague too, on the same grounds as its
    singular, even where it isn't spelled out in VAGUE_WORDS."""
    words = re.findall(r"[a-z]+", name.lower())
    return not words or all(_is_vague_word(word) for word in words)


def _is_vague_word(word: str) -> bool:
    return word in VAGUE_WORDS or (len(word) > 4 and word.endswith("s") and word[:-1] in VAGUE_WORDS)


def _compile(patterns: list[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in patterns)
