"""Live link to the Shared Skill Knowledge service (SSKS) (TAF task 9).

C01 and C02 share SSKS as the one list of skills. For every skill C02 finds, the rule is:

    SSKS has it        -> use its SK- ID                      (VERIFIED)
    SSKS does not      -> propose it to SSKS as a candidate   (CANDIDATE until an admin decides)

C02's dictionary is built from the SSKS seed, so most skills already carry an SK- ID. SSKS is asked
live about the rest, the same way C01 does it:

- C02's own skills (data/dictionary/custom_skills_supplement.csv, `C02-` IDs): proposed directly.
- Phrases GLiNER found but the dictionary could not link (`unlinked`): looked up first
  (`POST /normalize/skills`: SSKS's names and verified aliases, which may be newer than C02's copy
  of the seed), and proposed only when SSKS does not know them. Only the phrase is sent, never the
  student's sentence: a sentence from a CV can hold personal details.

    POST {SSKS_URL}/normalize/skills             does SSKS know these names?
    POST {SSKS_URL}/candidates/entities          propose a skill (X-Internal-Service-Key)
    POST {SSKS_URL}/candidates/entities/status   what an admin decided about proposed skills

| SSKS says                                         | Mapping                                 |
|---------------------------------------------------|-----------------------------------------|
| it has the name or a verified alias, or approved  | VERIFIED, with the SSKS SK- ID          |
| the skill waits for review                        | CANDIDATE, with SSKS's candidate ID     |
| an admin rejected it, or it refused the name      | UNMAPPED                                |
| nothing (switched off, unreachable, error)        | no answer; asked again with the next build |
| an answer C02 cannot read (no results, a bad ID)  | no answer for that skill only; the others keep theirs |

C02 keeps no table for this; answers are remembered in memory, and pending candidates are checked
again after SSKS_RECHECK_MINUTES. SSKS merges repeated proposals of a name, so a restart only asks
again.
"""
import csv
import logging
import re
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import httpx

from app.config.settings import get_settings

logger = logging.getLogger(__name__)

SOURCE_COMPONENT = "C02"
SSKS_PREFIX = "SK-"
VERIFIED, CANDIDATE, UNMAPPED = "VERIFIED", "CANDIDATE", "UNMAPPED"
# SSKS's SkillType values; the dictionary's concept_kind column uses the same names.
SKILL_TYPES = {"PROGRAMMING_LANGUAGE", "PROGRAMMING_SKILL", "PROGRAMMING_PARADIGM",
               "SOFTWARE_OR_TOOL", "KNOWLEDGE", "OTHER_SKILL"}
SKILL_NATURES = {"TECHNICAL", "BEHAVIOURAL", "OTHER"}
# 409 answers from SSKS that still tell us where the name stands.
CANONICAL_CODES = {"CANONICAL_ENTITY_EXISTS", "APPROVED_CANDIDATE_EXISTS", "VERIFIED_ALIAS_EXISTS"}
PENDING_CODE = "PENDING_CANDIDATE_EXISTS"
# SSKS accepts at most 500 items per request. Names go in smaller groups: SSKS compares every unknown
# name with its whole list (about 0.06 s each, measured by C01), and a request must fit the timeout.
NORMALIZE_BATCH = 50
STATUS_BATCH = 500
# SSKS's rules for a candidate name (its app/schemas/candidates.py), checked first so no request
# is wasted, as C01 does.
SSKS_MAX_WORDS = 12
SENTENCE_BREAK = re.compile(r"\.\s+[A-Za-z]")


@dataclass(frozen=True)
class SkillMapping:
    """Where a skill stands in SSKS: the contract's mapping_status and its IDs."""

    status: str
    skill_id: str | None = None            # SSKS SK- ID, when VERIFIED
    candidate_id: uuid.UUID | None = None  # SSKS candidate ID, when CANDIDATE
    name: str | None = None                # SSKS's preferred name, when VERIFIED


@dataclass(frozen=True)
class ProposedSkill:
    """A skill as it is proposed to SSKS."""

    reference: str  # C02- ID, or "phrase" for a phrase from student documents
    name: str
    description: str = ""
    skill_type: str = ""
    skill_nature: str = ""
    context: str = ("Skill found in student documents by C02 (Student Skill Profile); "
                    "not in SSKS yet.")
    normalization_context: dict | None = None

    def payload(self) -> dict:
        data = {
            "entity_type": "SKILL",
            "submitted_name": self.name,
            "description": self.description[:2000] or None,
            "proposed_skill_type": self.skill_type if self.skill_type in SKILL_TYPES else None,
            "proposed_skill_nature": self.skill_nature if self.skill_nature in SKILL_NATURES else None,
            "source_component": SOURCE_COMPONENT,
            "source_reference": self.reference[:255],
            "submission_context": self.context[:1000],
            "submission_method": "SERVICE",
            "normalization_context": self.normalization_context,
        }
        return {key: value for key, value in data.items() if value is not None}


def load_proposable_skills(dictionary_path: Path) -> dict[str, ProposedSkill]:
    """C02 ID -> skill, for the dictionary skills that have no SSKS ID."""
    with dictionary_path.open(encoding="utf-8", newline="") as f:
        return {
            row["skill_id"]: ProposedSkill(
                reference=row["skill_id"], name=row["name"],
                description=row.get("description", ""),
                skill_type=row.get("concept_kind", ""), skill_nature=row.get("skill_nature", ""))
            for row in csv.DictReader(f) if not row["skill_id"].startswith(SSKS_PREFIX)
        }


def name_key(name: str) -> str:
    """One key per name however it is written ("Power BI", "power  bi")."""
    return " ".join(name.lower().split())


def acceptable_name(name: str) -> bool:
    """SSKS's rules for a candidate name: short, not a sentence."""
    text = name.strip()
    return (
        0 < len(text) <= 255
        and any(ch.isalnum() for ch in text)
        and len(text.split()) <= SSKS_MAX_WORDS
        and not any(unicodedata.category(ch) == "Cc" for ch in text)
        and not text.endswith(("?", "!", "."))
        and ";" not in text
        and not SENTENCE_BREAK.search(text)
    )


@dataclass(frozen=True)
class Lookup:
    """SSKS's normalization answer for one name."""

    mapping: SkillMapping | None          # VERIFIED when SSKS has the name or a verified alias
    normalization_context: dict | None    # its suggestions, passed on with a proposal


class SsksClient:
    """The SSKS calls C02 makes.

    SSKS's answers are checked before use: an item C02 cannot read counts as not answered and is
    left out, so it never affects the other items.
    """

    def __init__(self, base_url: str, service_key: str, timeout: float = 5.0,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Internal-Service-Key": service_key} if service_key else {}
        self.timeout = timeout
        self.transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, headers=self.headers,
                                 timeout=self.timeout, transport=self.transport)

    async def _post(self, path: str, body: dict) -> httpx.Response | None:
        try:
            async with self._client() as client:
                return await client.post(path, json=body)
        except httpx.HTTPError as error:
            logger.warning("SSKS could not be reached (%s): %s", path, error)
            return None

    async def normalize(self, names: list[str]) -> dict[str, Lookup]:
        """Name -> SSKS's answer, asked in groups of NORMALIZE_BATCH.

        Names without an answer (their group failed, or their item was malformed) are left out and
        asked again with the next build; the other groups keep their answers.
        """
        answers: dict[str, Lookup] = {}
        for batch in _batches(names, NORMALIZE_BATCH):
            answers.update(await self._normalize_batch(batch))
        return answers

    async def _normalize_batch(self, names: list[str]) -> dict[str, Lookup]:
        body = _results_body(await self._post("/normalize/skills", {"items": names}), "normalize")
        answers = {}
        for item in _dicts(body.get("results")):
            name, lookup = _text(item.get("input_name")), _lookup(item)
            if name and lookup:
                answers[name] = lookup
        _log_unanswered("normalize", len(names), len(answers))
        return answers

    async def propose(self, skill: ProposedSkill) -> SkillMapping | None:
        """SSKS's mapping for a proposed skill; None when it gave no usable answer."""
        response = await self._post("/candidates/entities", skill.payload())
        if response is None:
            return None
        body = _json(response)
        mapping = None
        if response.status_code == 201:
            mapping = _from_candidate(body)
        elif response.status_code == 409:
            code = _text(body.get("error_code"))
            if code in CANONICAL_CODES:
                mapping = _verified(body.get("canonical_id"), body.get("canonical_preferred_name"))
            elif code == PENDING_CODE:
                mapping = _pending(body.get("candidate_entity_id"))
        if mapping is not None:
            return mapping
        if response.status_code == 422:
            # SSKS refused the name itself; asking again would get the same answer.
            logger.warning("SSKS refused %s (%s): %s", skill.reference, skill.name, body)
            return SkillMapping(UNMAPPED)
        logger.warning("SSKS answered %s for %s: %s", response.status_code, skill.reference, body)
        return None

    async def statuses(self, candidate_ids: list[uuid.UUID]) -> dict[uuid.UUID, SkillMapping | None]:
        """Candidate ID -> its current mapping, or None when SSKS says it no longer knows it.

        Asked in groups of STATUS_BATCH. A candidate without an answer (its group failed, or its
        item was malformed) is left out, so it never looks like one SSKS no longer knows; the
        other candidates keep their answers.
        """
        answers: dict[uuid.UUID, SkillMapping | None] = {}
        for batch in _batches(candidate_ids, STATUS_BATCH):
            answers.update(await self._status_batch(batch))
        return answers

    async def _status_batch(
            self, candidate_ids: list[uuid.UUID]) -> dict[uuid.UUID, SkillMapping | None]:
        body = _results_body(await self._post(
            "/candidates/entities/status",
            {"candidate_entity_ids": [str(i) for i in candidate_ids]}), "candidate status")
        asked, answers = set(candidate_ids), {}
        not_found = body.get("not_found_ids")
        for value in not_found if isinstance(not_found, list) else []:
            if (candidate_id := _uuid(value)) in asked:
                answers[candidate_id] = None
        for item in _dicts(body.get("results")):
            candidate_id, mapping = _uuid(item.get("candidate_entity_id")), _from_candidate(item)
            if candidate_id in asked and mapping:
                answers[candidate_id] = mapping
        _log_unanswered("candidate status", len(candidate_ids), len(answers))
        return answers


def _batches(items: list, size: int) -> list[list]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _results_body(response: httpx.Response | None, call: str) -> dict:
    """The body of a 200 answer with a `results` list; {} for any other answer."""
    if response is None:
        return {}
    if response.status_code != 200:
        logger.warning("SSKS answered %s to %s", response.status_code, call)
        return {}
    body = _json(response)
    if not isinstance(body.get("results"), list):
        logger.warning("SSKS answered 200 to %s without a list of results", call)
        return {}
    return body


def _log_unanswered(call: str, asked: int, answered: int) -> None:
    if answered < asked:
        logger.warning("SSKS gave no usable answer to %s for %d of %d items; asked again later",
                       call, asked - answered, asked)


def _dicts(value: object) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _verified(canonical_id: object, name: object) -> SkillMapping | None:
    skill_id = _text(canonical_id)
    return SkillMapping(VERIFIED, skill_id=skill_id, name=_text(name)) if skill_id else None


def _pending(candidate_id: object) -> SkillMapping | None:
    found = _uuid(candidate_id)
    return SkillMapping(CANDIDATE, candidate_id=found) if found else None


def _from_candidate(item: dict) -> SkillMapping | None:
    """The mapping of a candidate as SSKS describes it; None when the item is malformed."""
    status = item.get("review_status")
    if status == "APPROVED":
        return _verified(item.get("canonical_id"), item.get("canonical_preferred_name"))
    if status == "PENDING":
        return _pending(item.get("candidate_entity_id"))
    return SkillMapping(UNMAPPED) if status == "REJECTED" else None


def _lookup(item: dict) -> Lookup | None:
    """SSKS's normalization answer for one name; None when the item is malformed."""
    status = item.get("status")
    if status == "MATCHED":
        mapping = _verified(item.get("canonical_id"), item.get("preferred_name"))
        return Lookup(mapping, None) if mapping else None
    if status not in ("SUGGESTED", "UNMATCHED"):
        return None
    suggestions = [s for s in _dicts(item.get("suggestions"))
                   if _text(s.get("canonical_id")) and _text(s.get("preferred_name"))]
    if suggestions:
        return Lookup(None, {"status": "SUGGESTED", "matching_method": "FUZZY_SUGGESTION",
                             "suggestions": suggestions[:10]})
    return Lookup(None, {"status": "UNMATCHED", "matching_method": None, "suggestions": []})


class SsksResolver:
    """Decides the SSKS mapping of skills, asking SSKS as little as possible.

    Answers are remembered by key ("C02-…" for C02 skills, "phrase:<name>" for phrases). VERIFIED
    and UNMAPPED answers are kept; a pending CANDIDATE is checked again (status call, no new
    proposal) once it is older than `recheck`. Without a client nothing is asked.
    """

    def __init__(self, client: SsksClient | None, skills: dict[str, ProposedSkill],
                 recheck: timedelta = timedelta(hours=1),
                 now: Callable[[], datetime] = lambda: datetime.now(UTC),
                 max_proposals: int = 20):
        self.client, self.skills, self.recheck, self.now = client, skills, recheck, now
        self.max_proposals = max_proposals
        self._known: dict[str, tuple[SkillMapping, datetime]] = {}

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def _remember(self, key: str, mapping: SkillMapping | None) -> None:
        if mapping is not None:
            self._known[key] = (mapping, self.now())

    async def mappings(self, skill_ids: Iterable[str]) -> dict[str, SkillMapping]:
        """SSKS mapping of C02's own skills (C02- IDs); other IDs are ignored."""
        wanted = [i for i in dict.fromkeys(skill_ids) if i in self.skills]
        if self.client is None or not wanted:
            return {}
        await self._recheck_pending(wanted)
        for skill_id in wanted:
            if skill_id not in self._known:
                self._remember(skill_id, await self.client.propose(self.skills[skill_id]))
        return {i: self._known[i][0] for i in wanted if i in self._known}

    async def link_phrases(self, names: Iterable[str],
                           notes: dict[str, str] | None = None) -> dict[str, SkillMapping]:
        """Phrase -> SSKS mapping: looked up first, proposed when SSKS does not know it.

        `notes` (phrase -> text) go with a proposal for the reviewer, such as C02's guess of the
        skill the words mean. At most `max_proposals` new proposals per call; the rest wait for
        the next build.
        """
        note_of = {name_key(name): text for name, text in (notes or {}).items()}
        by_key = {}
        for name in names:
            if acceptable_name(name):
                by_key.setdefault("phrase:" + name_key(name), name.strip())
        if self.client is None or not by_key:
            return {}
        await self._recheck_pending(list(by_key))
        unknown = [key for key in by_key if key not in self._known]
        if unknown:
            lookups = await self.client.normalize([by_key[key] for key in unknown])
            proposals = 0
            for key in unknown:
                lookup = lookups.get(by_key[key])
                if lookup is None:
                    continue  # no answer: ask again with the next build
                if lookup.mapping is not None:
                    self._remember(key, lookup.mapping)
                elif proposals < self.max_proposals:
                    proposals += 1
                    note = note_of.get(name_key(by_key[key]))
                    proposed = ProposedSkill(reference="phrase", name=by_key[key],
                                             normalization_context=lookup.normalization_context)
                    if note:
                        proposed = replace(proposed, context=f"{proposed.context} {note}")
                    self._remember(key, await self.client.propose(proposed))
        return {by_key[key]: self._known[key][0] for key in by_key if key in self._known}

    async def _recheck_pending(self, keys: list[str]) -> None:
        due = {self._known[k][0].candidate_id: k for k in keys
               if k in self._known and self._known[k][0].status == CANDIDATE
               and self.now() - self._known[k][1] >= self.recheck}
        if not due:
            return
        answers = await self.client.statuses(list(due))
        for candidate_id, key in due.items():
            if candidate_id not in answers:
                continue  # no answer: keep it pending, still due with the next build
            if answers[candidate_id] is None:
                del self._known[key]  # SSKS lost it: propose again
            else:
                self._remember(key, answers[candidate_id])


@lru_cache
def get_ssks_resolver() -> SsksResolver:
    """One resolver for the service, so its answers are remembered between requests."""
    settings = get_settings()
    client = (SsksClient(settings.ssks_url, settings.ssks_service_key,
                         settings.ssks_timeout_seconds) if settings.ssks_url else None)
    return SsksResolver(client, load_proposable_skills(settings.dictionary_path),
                        timedelta(minutes=settings.ssks_recheck_minutes),
                        max_proposals=settings.ssks_max_proposals_per_build)


def default_ssks_resolver() -> SsksResolver:
    """The resolver the service uses (a FastAPI dependency, so tests can replace it)."""
    return get_ssks_resolver()
