"""Proposes the skills and roles SSKS doesn't know as candidates, and follows what SSKS's admins decide.

    python -m app.processing.ssks_candidates               # list C01's candidates and their status
    python -m app.processing.ssks_candidates --dry-run     # what C01 would propose now (asks SSKS, sends nothing)
    python -m app.processing.ssks_candidates --reconcile   # what the job-market-sync container does every hour

Needs SKILLBRIDGE_DATABASE_URL, SKILLBRIDGE_SSKS_URL and SKILLBRIDGE_SSKS_SERVICE_KEY, and the table
job_market.ssks_candidates (app/database/candidates.py). SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES=false stops new
proposals; reconciliation still runs.

Proposals, made after every sync while role profiles are published (app/database/role_profiles.py):
- skills: lexicon skills (not qualifications) without an SSKS id, in at least SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS
  readable ads of the role profiles' 90-day window (default 2);
- roles: role names without an SSKS id (the taxonomy's name, or a title without seniority, place and notes in
  brackets, see ``base_role``), in at least as many of those ads;
- company jobs (app/companies/store.py): the job title's role and the skills of a live job of a verified company.
A name SSKS only suggests a match for (fuzzy) is proposed too, with SSKS's suggestions, so the reviewer can map
it to the existing skill; C01 never maps it by itself. A name is proposed once: rejected or invalid names never
again. Each proposal says where it comes from (source_component "C01", source_reference, the ads as evidence,
a one-line context and SSKS's own normalization answer).

Reconciliation (``reconcile``): sends what couldn't be sent before (SSKS was down), then asks SSKS about every
candidate still waiting (POST /candidates/entities/status). Approved: C01 keeps the canonical SK-/RL- id next to
the candidate id. Rejected: marked rejected, no id. When anything changed, ``sync`` publishes the role profiles
again and writes new versions of the company job profiles whose ids changed, so C03 sees the new ids. Later,
RabbitMQ events from SSKS can replace this polling.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import unicodedata
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.collectors.config import load_sector_domains
from app.database.candidates import (
    APPROVED,
    INVALID,
    NOT_FOUND,
    PENDING,
    REJECTED,
    ROLE,
    SKILL,
    TO_SEND,
    UNSENT,
    ALREADY_IN_SSKS,
    Known,
    Mapping,
    save,
)
from app.integrations.ssks import PENDING as NOT_LOOKED_UP
from app.integrations.ssks import SSKSClient, SSKSMatch, SSKSUnavailable, Submission, normalize_key
from app.processing.roles import UNKNOWN_TITLE, is_vague
from app.processing.skills import AnalysedAd, SkillLexicon

log = logging.getLogger(__name__)

SOURCE_COMPONENT = "C01"
FROM_ADS = "job_market.job_ads"
QUALIFICATION = "Qualification"  # not skills: education and certificates (see role_profiles.py)
# Suggested SSKS skill type / nature; the reviewer can change them when approving.
LEXICON_TYPES = {
    "Technical": ("OTHER_SKILL", "TECHNICAL"),
    "Tool": ("SOFTWARE_OR_TOOL", "TECHNICAL"),
    "Domain knowledge": ("KNOWLEDGE", "OTHER"),
    "Soft skill": ("OTHER_SKILL", "BEHAVIOURAL"),
    "Language": ("KNOWLEDGE", "OTHER"),
}
MAX_WORDS = 12  # SSKS's rules for a candidate name (app/schemas/candidates.py there)
SENTENCE_BREAK = re.compile(r"\.\s+[A-Za-z]")
TOP = 3  # sectors, roles and titles named in a proposal's context


@dataclass
class Proposal:
    entity_type: str  # SKILL | ROLE
    name: str
    source_reference: str  # where C01 saw it: job_market.job_ads or job_market.company_vacancies:<id>
    context: str  # one line for the reviewer
    evidence: list[str] = field(default_factory=list)  # "site:job_id" of the ads, or the vacancy id
    match: SSKSMatch | None = None  # SSKS's normalization answer for the name
    skill_type: str | None = None
    skill_nature: str | None = None
    # Suggested SSKS domain(s), from the sector(s) of the ads or job this came from (most likely first; see
    # ``_domains``). A suggestion only, for the reviewer to confirm or change; C01 never writes it as fact.
    domain_ids: tuple[str, ...] = ()

    def payload(self) -> dict:
        data = {
            "entity_type": self.entity_type,
            "submitted_name": self.name,
            "source_component": SOURCE_COMPONENT,
            "source_reference": self.source_reference[:255],
            "submission_context": self.context[:1000],
            "submission_method": "SERVICE",
            "evidence_reference": _join(self.evidence, 500),
            "normalization_context": self.match.normalization_context() if self.match else None,
        }
        if self.entity_type == SKILL:
            data["proposed_skill_type"], data["proposed_skill_nature"] = self.skill_type, self.skill_nature
            if self.domain_ids:
                data["proposed_domain_ids"] = list(self.domain_ids)
        elif self.domain_ids:  # ROLE: at most one domain (SSKS's rule)
            data["proposed_domain_id"] = self.domain_ids[0]
        return {key: value for key, value in data.items() if value is not None and value != ""}


def acceptable_name(name: str) -> bool:
    """SSKS's rules for a candidate name, checked first so no request is wasted: a short name, not a sentence."""
    text = name.strip()
    return (
        0 < len(text) <= 255
        and any(ch.isalnum() for ch in text)
        and len(text.split()) <= MAX_WORDS
        and not any(unicodedata.category(ch) == "Cc" for ch in text)
        and not text.endswith(("?", "!", "."))
        and ";" not in text
        and not SENTENCE_BREAK.search(text)
    )


# --- what to propose --------------------------------------------------------------------------------


def skill_proposals(
    analysed: Iterable[AnalysedAd], lexicon: SkillLexicon, skill_ids: dict[str, tuple[str, ...]],
    matches: dict[str, SSKSMatch], min_ads: int, sector_domains: dict[str, str] | None = None,
) -> list[Proposal]:
    """Lexicon skills (not qualifications) without an SSKS id, in at least ``min_ads`` readable ads."""
    sector_domains = load_sector_domains() if sector_domains is None else sector_domains
    by_name = {skill.name: skill for skill in lexicon.skills}
    ads: dict[str, list[AnalysedAd]] = defaultdict(list)
    for item in analysed:
        if not item.has_text:
            continue
        for skill in item.skills:
            lexicon_skill = by_name.get(skill.name)
            if (skill.source == "lexicon" and lexicon_skill is not None and lexicon_skill.category != QUALIFICATION
                    and not skill_ids.get(skill.name)):
                ads[skill.name].append(item)
    proposals = []
    for name, items in sorted(ads.items()):
        match = matches.get(name, NOT_LOOKED_UP)
        if len(items) < min_ads or match.match_type == NOT_LOOKED_UP.match_type or match.counted:
            continue  # too rare, SSKS wasn't asked (down), or SSKS knows it after all
        skill_type, nature = LEXICON_TYPES.get(by_name[name].category, ("OTHER_SKILL", None))
        sectors = [s for item in items for s in item.ad.sectors]
        context = (f"Skill asked for in {len(items)} job ads on Sri Lankan job sites in the last 90 days. "
                   f"Sectors: {_top(sectors)}. "
                   f"Roles: {_top(item.role.role for item in items)}.")
        proposals.append(Proposal(SKILL, name, FROM_ADS, context, _ad_ids(items), match, skill_type, nature,
                                  _domains(sectors, sector_domains)))
    return proposals


def role_proposals(
    groups: dict[str, list[AnalysedAd]], mappings: dict[str, Mapping], matches: dict[str, SSKSMatch], min_ads: int,
    sector_domains: dict[str, str] | None = None,
) -> list[Proposal]:
    """Roles without an SSKS id (UNMAPPED), in at least ``min_ads`` ads. Not vague names ("Executive")."""
    sector_domains = load_sector_domains() if sector_domains is None else sector_domains
    proposals = []
    for name, items in sorted(groups.items()):
        match = matches.get(name, NOT_LOOKED_UP)
        if (mappings[name].status != "UNMAPPED" or name == UNKNOWN_TITLE or is_vague(name) or len(items) < min_ads
                or match.match_type == NOT_LOOKED_UP.match_type):
            continue
        sectors = [s for item in items for s in item.ad.sectors]
        context = (f"Job role in {len(items)} job ads on Sri Lankan job sites in the last 90 days. "
                   f"Sectors: {_top(sectors)}. "
                   f"Titles: {_top(item.ad.job_title or '' for item in items)}. "
                   "C01 keeps the seniority (Senior, Junior …) apart, as the career level.")
        proposals.append(Proposal(ROLE, name, FROM_ADS, context, _ad_ids(items), match,
                                  domain_ids=_domains(sectors, sector_domains)))
    return proposals


# --- sending ----------------------------------------------------------------------------------------


def submit_proposals(engine, client: SSKSClient, proposals: Iterable[Proposal], known: Known,
                     now: datetime) -> Counter:
    """Send each new proposal once and keep SSKS's answer. Returns the count of each outcome.

    More than one proposal can share a name: a skill asked for in several ads is one proposal already
    (``skill_proposals``/``role_proposals`` group by name), but each company job with that same unknown
    skill makes its own (``vacancy_proposals``). Only the first one's context and evidence are sent, as
    before; every one's suggested domain(s) are merged in first (fixed 11 Dec 2026, Salma's review: the
    others' domains used to be silently dropped, since only the first proposal for a name was kept at all).
    """
    first: dict[tuple[str, str], Proposal] = {}
    domain_groups: dict[tuple[str, str], list[tuple[str, ...]]] = defaultdict(list)
    for proposal in proposals:
        if known.blocks(proposal.entity_type, proposal.name) or not acceptable_name(proposal.name):
            continue
        key = (proposal.entity_type, normalize_key(proposal.name))
        first.setdefault(key, proposal)
        if proposal.domain_ids:
            domain_groups[key].append(proposal.domain_ids)
    items = []
    for key, proposal in first.items():
        proposal.domain_ids = _merge_domain_ids(proposal.entity_type, domain_groups.get(key, ()))
        items.append((proposal.entity_type, proposal.name, proposal.payload()))
    if not known.available:
        if items:
            log.warning("%d SSKS candidates not sent: %s", len(items), known.reason)
        return Counter()
    return _send(engine, client, items, now)


def _merge_domain_ids(entity_type: str, domain_groups: Iterable[tuple[str, ...]]) -> tuple[str, ...]:
    """The domain(s) across several proposals of the same name, ranked by how often each appears, deduped.
    A ROLE keeps only the most common (SSKS allows it just one); a SKILL keeps them all, most common first."""
    ranked = tuple(domain_id for domain_id, _ in Counter(d for group in domain_groups for d in group).most_common())
    return ranked[:1] if entity_type == ROLE else ranked


def _send(engine, client: SSKSClient, items: list[tuple[str, str, dict]], now: datetime) -> Counter:
    """Send (entity type, name, payload) items. Once SSKS is down or refuses, the rest wait as UNSENT."""
    counts: Counter = Counter()
    stopped: str | None = None
    for entity_type, name, payload in items:
        answer = None
        if stopped is None:
            try:
                answer = client.submit_candidate(payload)
            except SSKSUnavailable as exc:
                stopped = str(exc)
                log.warning("SSKS candidates: %s; the rest are sent at the next reconciliation", stopped)
        with engine.begin() as conn:
            if answer is None:
                save(conn, entity_type, name, now, status=UNSENT, payload=payload, last_error=stopped)
                counts["unsent"] += 1
            else:
                _record(conn, entity_type, name, answer, payload, now)
                counts[answer.outcome] += 1
    return counts


def _record(conn, entity_type: str, name: str, answer: Submission, payload: dict, now: datetime) -> None:
    common = dict(payload=payload, submitted_at=now, checked_at=now, last_error=None,
                  candidate_entity_id=uuid.UUID(answer.candidate_id) if answer.candidate_id else None)
    if answer.outcome in ("created", "pending"):
        save(conn, entity_type, name, now, status=PENDING, canonical_id=None, canonical_name=None,
             resolution_outcome=None, resolved_at=None, **common)
    elif answer.outcome in ("approved", "exists"):
        outcome = (answer.resolution_outcome or "MAPPED_EXISTING") if answer.outcome == "approved" else ALREADY_IN_SSKS
        save(conn, entity_type, name, now, status=APPROVED, canonical_id=answer.canonical_id,
             canonical_name=answer.canonical_name, resolution_outcome=outcome, resolved_at=now, **common)
    else:  # invalid: SSKS's rules refuse the name
        save(conn, entity_type, name, now, status=INVALID, **{**common, "last_error": answer.detail})


# --- reconciliation -------------------------------------------------------------------------------


@dataclass
class ReconcileResult:
    sent: Counter = field(default_factory=Counter)  # outcomes of names sent (again)
    approved: int = 0
    rejected: int = 0
    not_found: int = 0
    still_pending: int = 0
    error: str | None = None  # SSKS couldn't be asked

    @property
    def changed(self) -> bool:
        """Whether any id changed, so profiles must be written again."""
        return bool(self.approved or self.rejected or self.not_found
                    or sum(n for outcome, n in self.sent.items() if outcome != "unsent"))


def reconcile(engine, client: SSKSClient, now: datetime) -> ReconcileResult:
    """Send queued names, then ask SSKS about every candidate still waiting for review."""
    result = ReconcileResult()
    known = Known.load_from(engine)
    if not known.available:
        result.error = known.reason
        return result
    queued = [(row.entity_type, row.submitted_name, row.payload) for row in known.rows.values()
              if row.status in TO_SEND and row.payload]
    if queued:
        result.sent = _send(engine, client, queued, now)
    waiting = {str(row.candidate_entity_id): row for row in Known.load_from(engine).rows.values()
               if row.status == PENDING and row.candidate_entity_id}
    if not waiting:
        return result
    try:
        statuses, missing = client.candidate_statuses(waiting)
    except SSKSUnavailable as exc:
        result.error = str(exc)
        log.warning("SSKS candidate status not checked (%s); trying again at the next reconciliation", exc)
        return result
    with engine.begin() as conn:
        for candidate_id, status in statuses.items():
            row = waiting.get(candidate_id)
            if row is None:
                continue
            if status.review_status == "APPROVED" and status.canonical_id:
                save(conn, row.entity_type, row.submitted_name, now, status=APPROVED, canonical_id=status.canonical_id,
                     canonical_name=status.canonical_name, resolution_outcome=status.resolution_outcome,
                     resolved_at=now, checked_at=now, last_error=None)
                result.approved += 1
            elif status.review_status == "REJECTED":
                save(conn, row.entity_type, row.submitted_name, now, status=REJECTED, canonical_id=None,
                     canonical_name=None, resolution_outcome="REJECTED", resolved_at=now, checked_at=now,
                     last_error=None)
                result.rejected += 1
            else:
                save(conn, row.entity_type, row.submitted_name, now, checked_at=now)
                result.still_pending += 1
        for candidate_id in missing:
            row = waiting[candidate_id]
            save(conn, row.entity_type, row.submitted_name, now, status=NOT_FOUND, checked_at=now,
                 last_error="SSKS no longer knows this candidate: it is proposed again")
            result.not_found += 1
    return result


@dataclass
class SyncResult:
    reconcile: ReconcileResult
    vacancy_proposals: Counter = field(default_factory=Counter)
    republished: bool = False
    vacancy_profiles: int = 0  # company job profiles written again with new ids


def sync(settings, engine=None, client: SSKSClient | None = None, sites: Sequence[str] | None = None,
         now: datetime | None = None) -> SyncResult:
    """Reconcile, propose the live company jobs' unknown skills and roles, and write new profile versions
    where ids changed. Run every hour by the job-market-sync container."""
    from app.collectors.config import load_sites
    from app.collectors.storage import Storage
    from app.companies import store
    from app.database.loader import connect
    from app.database.role_profiles import publish_role_profiles, summary

    engine = engine or connect(settings.database_url)
    cache = Storage(settings.data_dir).processed_dir / "ssks_cache.json"
    client = client or SSKSClient(settings.ssks_url, cache_path=cache)
    now = now or datetime.now(timezone.utc)
    result = SyncResult(reconcile(engine, client, now))
    if settings.ssks_submit_candidates:
        result.vacancy_proposals = store.propose_vacancy_candidates(engine, client, now)
    new_ids = sum(n for outcome, n in result.vacancy_proposals.items() if outcome != "unsent")
    if result.reconcile.changed or new_ids:
        sites = sites or [name for name, site in load_sites().items() if site.enabled]
        log.info(summary(publish_role_profiles(engine, sites, settings.ssks_url, client=client, now=now)))
        result.republished = True
        result.vacancy_profiles = store.refresh_vacancy_profiles(engine, now, client)
    return result


def planned(settings, engine, client: SSKSClient, sites: Sequence[str] | None = None) -> list[Proposal]:
    """What the next sync and reconciliation would propose: the ads' and the live company jobs' unknown skills
    and roles. Only asks SSKS (normalize), sends nothing and writes nothing."""
    from app.collectors.config import load_sites
    from app.companies import store
    from app.database.role_profiles import ad_proposals, read_inputs
    from app.processing.roles import RoleTaxonomy

    sites = sites or [name for name, site in load_sites().items() if site.enabled]
    known = Known.load_from(engine)
    lexicon = SkillLexicon.load()
    inputs = read_inputs(engine, sites, client, lexicon)
    proposals = ad_proposals(inputs, RoleTaxonomy.load(), lexicon, known, settings.ssks_candidate_min_ads) if inputs else []
    if known.available:
        with engine.connect() as conn:
            proposals += store.vacancy_proposals(conn, known, client)
    unique: dict[tuple[str, str], Proposal] = {}
    for p in proposals:
        if not known.blocks(p.entity_type, p.name) and acceptable_name(p.name):
            unique.setdefault((p.entity_type, normalize_key(p.name)), p)
    return list(unique.values())


def describe(result: SyncResult) -> str:
    r = result.reconcile
    sent = ", ".join(f"{n} {outcome}" for outcome, n in sorted(r.sent.items())) or "none"
    proposed = ", ".join(f"{n} {o}" for o, n in sorted(result.vacancy_proposals.items())) or "none"
    text = (f"SSKS candidates: queued names sent: {sent}; {r.approved} approved, {r.rejected} rejected, "
            f"{r.not_found} no longer in SSKS, {r.still_pending} still waiting; company jobs proposed: {proposed}")
    if r.error:
        text += f"; not checked: {r.error}"
    if result.republished:
        text += f"; role profiles published again, {result.vacancy_profiles} company job profiles updated"
    return text


# --- helpers --------------------------------------------------------------------------------------


def _ad_ids(items: Iterable[AnalysedAd]) -> list[str]:
    return sorted({f"{item.ad.site}:{item.ad.job_id}" for item in items})


def _top(values: Iterable[str]) -> str:
    """The most common values with their counts: "HR (9); IT (2)". Long values are shortened."""
    counts = Counter(" ".join(v.split()) for v in values if v and v.strip())
    return "; ".join(f"{_short(value)} ({n})" for value, n in counts.most_common(TOP)) or "none"


def _domains(sectors: Iterable[str], sector_domains: dict[str, str]) -> tuple[str, ...]:
    """The SSKS domain(s) of these sectors (C01's own choice: a suggestion for the reviewer, not a fact):
    the most common sector first, sectors with no confirmed domain (Agriculture today) skipped, no
    duplicates. A role proposal uses only the first; a skill proposal can keep more than one."""
    ranked = (sector for sector, _ in Counter(s for s in sectors if s).most_common())
    return tuple(dict.fromkeys(domain_id for sector in ranked if (domain_id := sector_domains.get(sector))))


def _short(text: str, limit: int = 60) -> str:
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _join(values: list[str], limit: int) -> str:
    """Comma-separated, cut at a whole value to fit ``limit`` characters."""
    text = ""
    for value in values:
        candidate = f"{text}, {value}" if text else value
        if len(candidate) > limit:
            break
        text = candidate
    return text


# --- command line ---------------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="C01's SSKS candidates (see the module docs).")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true",
                       help="list what would be proposed to SSKS now; nothing is sent or written")
    group.add_argument("--reconcile", action="store_true",
                       help="send queued names, check SSKS's decisions and republish changed profiles")
    args = parser.parse_args(argv)

    from app.collectors.config import load_settings
    from app.database.loader import connect

    settings = load_settings()
    if not settings.database_url:
        print("error: set SKILLBRIDGE_DATABASE_URL", file=sys.stderr)
        return 2
    engine = connect(settings.database_url)
    if (args.reconcile or args.dry_run) and not settings.ssks_url:
        print("error: set SKILLBRIDGE_SSKS_URL", file=sys.stderr)
        return 2
    if args.dry_run:
        from app.collectors.storage import Storage

        # Dry-run may inspect any existing cache, but must not write to read-only mounts or disk.
        client = SSKSClient(
            settings.ssks_url,
            cache_path=Storage(settings.data_dir).processed_dir / "ssks_cache.json",
            persist_cache=False,
        )
        proposals = planned(settings, engine, client)
        if client.reachable is False:
            print("error: SSKS could not be asked (see the warning above); nothing to list", file=sys.stderr)
            return 1
        for p in sorted(proposals, key=lambda p: (p.entity_type, p.name.casefold())):
            hint = f"  (SSKS suggests: {p.match.suggestion})" if p.match and p.match.suggestion else ""
            domain = f"  (domain: {', '.join(p.domain_ids)})" if p.domain_ids else ""
            print(f"  {p.entity_type:<5} {p.name}  [{len(p.evidence)} × {p.source_reference.split(':')[0]}]"
                  f"{domain}{hint}")
        kinds = Counter(p.entity_type for p in proposals)
        print(f"Would propose {kinds['SKILL']} skills and {kinds['ROLE']} roles (min. {settings.ssks_candidate_min_ads} "
              "ads each; company jobs always). Nothing was sent.")
        return 0
    if args.reconcile:
        result = sync(settings, engine)
        print(describe(result))
        return 1 if result.reconcile.error else 0

    known = Known.load_from(engine)
    if not known.available:
        print(f"error: {known.reason}", file=sys.stderr)
        return 2
    rows = sorted(known.rows.values(), key=lambda r: (r.entity_type, r.status, r.normalized_name))
    for row in rows:
        target = row.canonical_id or (str(row.candidate_entity_id) if row.candidate_entity_id else "")
        print(f"  {row.entity_type:<5} {row.status:<9} {row.submitted_name}  {target}")
    counts = Counter((row.entity_type, row.status) for row in rows)
    print(", ".join(f"{n} {kind.lower()} {status.lower()}" for (kind, status), n in sorted(counts.items()))
          or "No candidates yet.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
