"""Role profiles for C03 (the Readiness Engine): what each job role needs, per career level.

    python -m app.database.role_profiles      # needs SKILLBRIDGE_DATABASE_URL (and SKILLBRIDGE_SSKS_URL for skill ids)

Reads the ads of the last WINDOW_DAYS (90) days from the database (the loader fills it) and writes the
C01 → C03 contract tables of
Skillaro_DB_Contract_v2: role_profiles, role_profile_requirements, role_profile_education,
role_profile_experience, role_profile_certifications and requirement_evidence. Every sync run does this
after loading the ads.

Rules (agreed in the contract unless marked "C01 choice"):
- One ROLE profile per SSKS role and career level. A role name is the taxonomy's name, or for other titles
  the title without seniority, place and notes in brackets (`base_role`). Its id, in order: `ssks_role_id` set
  by hand in config/role_taxonomy.yaml, SSKS's match of the name (POST /normalize/roles), a candidate SSKS
  approved, or a candidate waiting for review (mapping CANDIDATE, with SSKS's candidate id). Names with the
  same id are one role (the profile is titled with the name of most of its ads). Roles without an id are not
  published: the contract needs a canonical or candidate role id.
- domain_id: the SSKS domain of the role (GET /ssks/roles/{id}/domains). For roles SSKS doesn't know yet
  (candidates), or if SSKS can't say, the domain of the ads' main sector, but only for the sectors SSKS
  confirmed have one (`ssks_domains` in config/sector_mapping.yaml, C01 choice; checked with Salma, 9 Dec
  2026, so for example Agriculture has none yet: C01 never writes a domain SSKS hasn't confirmed, even if
  a domain row of that name exists in SSKS). The industry sector (IT, HR, Management, Agriculture: C01's own
  classification) and the SSKS domain are kept separate: a profile's `sector` and `domain_id` columns, never
  one derived from the other beyond this agreed fallback.
- Career level from the title's seniority (C01 choice): Trainee / Intern → INTERN, Assistant / Junior →
  JUNIOR, Executive / Officer → MID_LEVEL, Senior / Lead → SENIOR, Manager / Head → LEAD.
- A skill's demand_weight = demand_frequency = ads asking for it ÷ ads with readable text, for that
  role and level.
- Required proficiency (agreed with C03, corrected 9 Dec 2026; only with SKILLBRIDGE_REQUIRED_PROFICIENCY
  on, off by default until C03 has reviewed the evaluation): one qualifying detection per independent ad
  (app/processing/proficiency.py; ads of one company count once). With at least 2 detections in total, the
  score is their mean on the shared scale (BEGINNER 0.3333, INTERMEDIATE 0.6667, ADVANCED 1.0), and the
  level is the one nearest that score, a tie going to the lower level; fewer detections leave both fields
  NULL. The requirement's evidence is then every detection that went into the mean, each with the sentence
  that states its level. Without a level the evidence is the first EVIDENCE_PER_REQUIREMENT ads, each with
  the sentence around the skill. With the switch off: no levels, and the evidence keeps only the skill's
  words.
- Skill ids: the lexicon's own id, or the SSKS match of the skill's name or verified alias (exact or
  alias only), or a candidate SSKS approved; else a candidate waiting for review (CANDIDATE). Nothing:
  UNMAPPED, which C03 never treats as a canonical skill.
- Before publishing, skills and roles without an id are proposed to SSKS as candidates
  (app/processing/ssks_candidates.py). When SSKS approves one, the next publish writes a new version with the
  canonical id; profiles written under a role's candidate id are then archived.
- Qualifications are not skills: degrees go to role_profile_education (SLQF levels, C01 choice of codes
  SLQF_1…SLQF_12), professional qualifications and licences to role_profile_certifications.
- Experience: the minimum years each ad states ("2–3 years" → 2); the profile keeps their median.
- The ads of a profile: every ad seen on its site in the last WINDOW_DAYS (90) days, still open or closed
  since (C01 choice). An ad that closed last week still shows what employers ask for, and profiles don't
  jump with every ad that closes. An ad leaves the profiles 90 days after it was last seen.
- Profiles from fewer than MIN_ADS_WITH_TEXT readable ads are DRAFT, so C03 can ignore them.
- Versions never change once written (profile_version = the date of the newest sync). A new version is
  only written when the profile's content changed; the previous published version is then ARCHIVED.
- Only the newest version of a role and level that still has ads in the window stays current; every other
  ROLE profile is ARCHIVED, drafts too (C01 choice). So a role with fewer than MIN_ADS_WITH_TEXT ads in the
  last 90 days, or none, has no PUBLISHED profile, and C03 never reads one built from old ads. This is done only when SSKS answered every role name and the candidate table could be read: otherwise
  roles would lose their id for one run only, and their profiles would disappear until the next.
"""

from __future__ import annotations

import argparse
import logging
import re
import statistics
import sys
import uuid
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import cached_property
from pathlib import Path

from sqlalchemy import select, tuple_, update
from sqlalchemy.engine import Connection, Engine

from app.collectors.base import utc_now
from app.collectors.config import load_sector_domains, load_settings, load_sites
from app.collectors.models import JobAd
from app.database.candidates import ROLE, SKILL, UNMAPPED, Known, Mapping, resolve, verified
from app.database.contract import (
    metadata,
    requirement_evidence,
    role_profile_certifications,
    role_profile_education,
    role_profile_experience,
    role_profile_requirements,
    role_profiles,
)
from app.database.market_pulse import load_analysed
from app.database.schema import job_ads
from app.integrations.ssks import SSKSClient, SSKSMatch, normalize_key
from app.integrations.ssks import PENDING as NOT_LOOKED_UP
from app.processing.proficiency import (
    NO_LEVEL,
    Observation,
    ProficiencyCues,
    RequiredLevel,
    ad_observation,
    excerpt,
    required_level,
)
from app.processing.roles import RoleTaxonomy, base_role
from app.processing.skills import VERIFIED_CATEGORY, AnalysedAd, SkillLexicon, _lexicon_ids, skill_text
from app.processing.ssks_candidates import role_proposals, skill_proposals, submit_proposals

log = logging.getLogger(__name__)

MIN_ADS_WITH_TEXT = 3  # fewer readable ads: the profile is DRAFT
WINDOW_DAYS = 90  # a profile counts the ads seen on their site in this many days before publishing
EVIDENCE_PER_REQUIREMENT = 5  # ads kept as evidence for each requirement

CAREER_LEVEL = {
    "Trainee / Intern": "INTERN",
    "Assistant / Junior": "JUNIOR",
    "Executive / Officer": "MID_LEVEL",
    "Senior / Lead": "SENIOR",
    "Manager / Head": "LEAD",
}
SKILL_TYPE = {
    "Technical": "TECHNICAL", "Tool": "TECHNICAL", "Domain knowledge": "TECHNICAL",
    VERIFIED_CATEGORY: "TECHNICAL", "Soft skill": "BEHAVIOURAL", "Language": "BEHAVIOURAL",
}
QUALIFICATION = "Qualification"
# Lexicon qualification → (SLQF level, completion requirement)
EDUCATION = {
    "G.C.E. O/L": ("SLQF_1", "COMPLETED"),
    "G.C.E. A/L": ("SLQF_2", "COMPLETED"),
    "Diploma / HND": ("SLQF_3", "COMPLETED"),
    "Bachelor's degree": ("SLQF_5", "COMPLETED"),
    "Undergraduate (studying)": ("SLQF_5", "IN_PROGRESS"),
    "Master's degree": ("SLQF_9", "COMPLETED"),
}
ISSUERS = {"Driving licence": "Department of Motor Traffic"}
YEARS = re.compile(r"(\d+)")


@dataclass
class PublishResult:
    published: int = 0  # new PUBLISHED versions
    drafts: int = 0  # new DRAFT versions
    unchanged: int = 0  # same content as the latest version: nothing written
    archived: int = 0
    requirements: int = 0
    unmapped_roles: Counter = field(default_factory=Counter)  # role → ads, roles without an SSKS id
    skills_without_id: int = 0  # requirements written as UNMAPPED
    skills_as_candidates: int = 0  # requirements written with an SSKS candidate id
    with_level: int = 0  # requirements written with a required proficiency level
    candidate_roles: int = 0  # new versions written under an SSKS candidate role id
    without_domain: int = 0  # new versions written without a domain_id
    retired_published: int = 0  # PUBLISHED profiles archived: their role and level has too few ads in the window
    nothing_retired: bool = False  # SSKS didn't answer every role name: old profiles were kept
    candidates: Counter = field(default_factory=Counter)  # proposals sent to SSKS: outcome → count


@dataclass
class Profile:
    role: str
    mapping: Mapping  # VERIFIED (a canonical role id) or CANDIDATE (an SSKS candidate id)
    career_level: str
    items: list[AnalysedAd]
    version: str
    skill_map: dict[str, Mapping]  # skill name → its SSKS id or candidate id
    replaces: tuple[uuid.UUID, ...] = ()  # approved candidate ids of the role's names: profiles under them are archived
    domain_id: str | None = None  # SSKS domain (DOM-…)
    cues: ProficiencyCues | None = None  # set (with texts): required proficiency levels are worked out
    texts: dict[tuple[str, str], str] | None = None  # (site, job_id) → the text its skills were found in

    @property
    def role_id(self) -> str | None:
        return self.mapping.canonical_id

    @property
    def candidate_role_id(self) -> uuid.UUID | None:
        return self.mapping.candidate_id

    @property
    def with_text(self) -> list[AnalysedAd]:
        return [item for item in self.items if item.has_text]

    @property
    def sector(self) -> str | None:
        sectors = Counter(s for item in self.items for s in item.ad.sectors)
        return sectors.most_common(1)[0][0] if sectors else None

    @cached_property
    def _tally(self) -> dict:
        """Per skill: ads asking for it, its words, evidence ads, category and the ads' stated levels."""
        counts: Counter = Counter()
        terms: dict[str, Counter] = defaultdict(Counter)
        ads: dict[str, list] = defaultdict(list)
        categories: dict[str, str] = {}
        observed: dict[str, list[Observation]] = defaultdict(list)
        ambiguous = 0
        levels_on = self.cues is not None and self.texts is not None
        for item in self.with_text:
            site, job_id = item.ad.site, item.ad.job_id
            text = self.texts.get((site, job_id)) if levels_on else None
            for skill in item.skills:
                if skill.category == QUALIFICATION:
                    continue
                counts[skill.name] += 1
                categories[skill.name] = skill.category
                found = [f for f in item.found if (f.lexicon_skill or f.ssks.preferred_name) == skill.name]
                for f in found:
                    terms[skill.name][f.text] += 1
                shown = found[0].text if found else None
                if text and found:
                    own = {(f.start, f.end) for f in found}
                    others = [(f.start, f.end) for f in item.found if (f.start, f.end) not in own]
                    obs, unclear = ad_observation(self.cues, text, [(f.text, f.start, f.end) for f in found],
                                                  site, job_id, item.ad.company, others)
                    ambiguous += unclear
                    if obs is not None:
                        observed[skill.name].append(obs)
                    if text[found[0].start:found[0].end].lower() == found[0].text.lower():
                        shown = excerpt(text, found[0].start, found[0].end)
                ads[skill.name].append((site, job_id, shown))
        return {"counts": counts, "terms": terms, "ads": ads, "categories": categories,
                "observed": observed, "ambiguous": ambiguous}

    @cached_property
    def required_levels(self) -> dict[str, RequiredLevel]:
        """Each skill's required proficiency (NO_LEVEL unless the levels are worked out)."""
        tally = self._tally
        if self.cues is None or self.texts is None:
            return {name: NO_LEVEL for name in tally["counts"]}
        return {name: required_level(tally["observed"].get(name, ()), self.cues) for name in tally["counts"]}

    @property
    def ambiguous_ads(self) -> int:
        """Ads that state two different levels for one skill (they count for neither)."""
        return self._tally["ambiguous"]

    def requirements(self) -> list[dict]:
        tally = self._tally
        counts, terms, ads, categories = tally["counts"], tally["terms"], tally["ads"], tally["categories"]
        n = len(self.with_text)
        rows = []
        for name, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])):
            mapping = self.skill_map.get(name, UNMAPPED)
            share = round(count / n, 4)
            level = self.required_levels[name]
            evidence = ([(o.site, o.job_id, o.excerpt) for o in level.supporting] if level.level
                        else ads[name][:EVIDENCE_PER_REQUIREMENT])
            rows.append({
                "standard_name": name,
                "skill_id": mapping.canonical_id,
                "candidate_skill_id": mapping.candidate_id,
                "mapping_status": mapping.status,
                "skill_type": SKILL_TYPE.get(categories[name], "TECHNICAL"),
                "primary_observed_term": terms[name].most_common(1)[0][0] if terms[name] else None,
                "observed_terms": [t for t, _ in terms[name].most_common(10)],
                "demand_frequency": share,
                "demand_weight": share,
                "job_ads_containing_skill": count,
                "required_proficiency_level": level.level,
                "required_proficiency_score": level.score,
                "evidence": evidence,
            })
        return rows

    def qualifications(self) -> tuple[list[dict], list[dict]]:
        counts: Counter = Counter(
            skill.name for item in self.with_text for skill in item.skills if skill.category == QUALIFICATION
        )
        education = [
            {"qualification_level": EDUCATION[name][0], "completion_requirement": EDUCATION[name][1],
             "job_ads_count": count}
            for name, count in sorted(counts.items()) if name in EDUCATION
        ]
        certifications = [
            {"certification_name": name, "issuing_organization": ISSUERS.get(name), "job_ads_count": count}
            for name, count in sorted(counts.items()) if name not in EDUCATION
        ]
        return education, certifications

    def experience(self) -> dict | None:
        years = [int(m.group(1)) for item in self.items
                 if item.ad.experience_level and (m := YEARS.search(item.ad.experience_level))]
        if not years:
            return None
        return {"minimum_years": statistics.median(years), "job_ads_count": len(years)}

    def fingerprint(self) -> tuple:
        """What makes two versions the same: the counts and the requirements. Fixed 11 Dec 2026 (Salma's
        review): ``required_proficiency_score`` wasn't compared, only its level, so a profile whose mean
        score moved (more or fewer ads stating a level, without the nearest level itself changing) was
        wrongly seen as unchanged and kept its stale score forever. The level is kept too: it is what a
        reader sees first, and worth a clearer version bump on its own."""
        reqs = tuple((r["standard_name"], r["job_ads_containing_skill"], r["skill_id"], r["candidate_skill_id"],
                      r["required_proficiency_level"], r["required_proficiency_score"])
                     for r in self.requirements())
        education, certifications = self.qualifications()
        return (len(self.items), len(self.with_text), reqs,
                tuple(sorted((e["qualification_level"], e["job_ads_count"]) for e in education)),
                tuple(sorted((c["certification_name"], c["job_ads_count"]) for c in certifications)),
                tuple(sorted((self.experience() or {}).items())), self.domain_id)


def role_name(item: AnalysedAd) -> str:
    """The role of an ad: the taxonomy's name, or the title without seniority, place and brackets."""
    return item.role.role if item.role.mapped else base_role(item.role.role)


def role_groups(analysed: list[AnalysedAd]) -> dict[str, list[AnalysedAd]]:
    """The ads of each role; names that differ only in case or spacing are one role (its most used spelling)."""
    groups: dict[str, list[AnalysedAd]] = defaultdict(list)
    spellings: dict[str, Counter] = defaultdict(Counter)
    for item in analysed:
        name = role_name(item)
        groups[normalize_key(name)].append(item)
        spellings[normalize_key(name)][name] += 1
    return {spellings[key].most_common(1)[0][0]: items for key, items in groups.items()}


def role_mappings(names, taxonomy: RoleTaxonomy, matches: dict[str, SSKSMatch], known: Known) -> dict[str, Mapping]:
    """Each role's SSKS id: set by hand in the taxonomy, SSKS's match, or C01's candidate record."""
    by_hand = {normalize_key(role.name): role.ssks_role_id for role in taxonomy.roles if role.ssks_role_id}
    mappings = {}
    for name in names:
        hand, match = by_hand.get(normalize_key(name)), matches.get(name, NOT_LOOKED_UP)
        if hand and match.counted and match.ssk_id != hand:
            log.warning("role %r: SSKS matches %s, the taxonomy says %s (the taxonomy's id is used)",
                        name, match.ssk_id, hand)
        mappings[name] = resolve([hand] if hand else [match.ssk_id] if match.counted else [], known, ROLE, name)
    return mappings


def skill_mappings(analysed: list[AnalysedAd], lexicon_ids: dict[str, tuple[str, ...]], known: Known) -> dict[str, Mapping]:
    """Each counted skill's SSKS id: the lexicon's (by hand or SSKS's match), the one stored with the ad, or
    C01's candidate record."""
    mappings: dict[str, Mapping] = {}
    for item in analysed:
        for skill in item.skills:
            if skill.name not in mappings:
                ids = lexicon_ids.get(skill.name) or skill.ssk_ids
                mappings[skill.name] = resolve(ids, known, SKILL, skill.name)
    return mappings


def domain_of(role_id: str | None, sector: str | None, role_domains: dict[str, str | None],
              sector_domains: dict[str, str]) -> str | None:
    """A profile's SSKS domain: its role's, else its sector's (roles SSKS doesn't know yet)."""
    return (role_domains.get(role_id) if role_id else None) or sector_domains.get(sector or "")


def build_profiles(
    analysed: list[AnalysedAd], taxonomy: RoleTaxonomy, version: str, lexicon_ids: dict[str, tuple[str, ...]],
    role_matches: dict[str, SSKSMatch] | None = None, known: Known | None = None,
    role_domains: dict[str, str | None] | None = None, sector_domains: dict[str, str] | None = None,
    mappings: dict[str, Mapping] | None = None,
    cues: ProficiencyCues | None = None, texts: dict[tuple[str, str], str] | None = None,
) -> tuple[list[Profile], Counter]:
    """One profile per (SSKS role id or candidate id, career level): role names with the same id are one role.
    Also the ads of roles without one. ``role_domains``: SSKS role id → domain (SSKSClient.role_domains).
    ``cues`` and ``texts`` (load_skill_texts): work out each skill's required proficiency."""
    known = known or Known(available=False)
    role_domains = role_domains or {}
    sector_domains = load_sector_domains() if sector_domains is None else sector_domains
    by_role = role_groups(analysed)
    if mappings is None:
        mappings = role_mappings(by_role, taxonomy, role_matches or {}, known)
    skill_map = skill_mappings(analysed, lexicon_ids, known)
    groups: dict[tuple[str, str, str], list[AnalysedAd]] = defaultdict(list)
    names: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    unmapped: Counter = Counter()
    for role, items in by_role.items():
        mapping = mappings[role]
        if mapping.status == UNMAPPED.status:
            unmapped[role] += len(items)
            continue
        role_key = mapping.canonical_id or str(mapping.candidate_id)
        for item in items:
            key = (mapping.status, role_key, CAREER_LEVEL.get(item.role.seniority, "MID_LEVEL"))
            groups[key].append(item)
            names[key][role] += 1
    profiles = []
    for key, items in sorted(groups.items()):
        role = min(names[key].items(), key=lambda pair: (-pair[1], pair[0]))[0]  # the name of most ads
        mapping = mappings[role]
        replaces = tuple(dict.fromkeys(
            c for name in sorted(names[key]) if (c := known.approved_candidate(ROLE, name)) is not None
        )) if mapping.status == "VERIFIED" else ()
        profile = Profile(role, mapping, key[2], items, version, skill_map, replaces, cues=cues, texts=texts)
        profile.domain_id = domain_of(mapping.canonical_id, profile.sector, role_domains, sector_domains)
        profiles.append(profile)
    return profiles, unmapped


def publish(conn: Connection, profiles: list[Profile], now: datetime, retire: bool = False) -> PublishResult:
    """Write a new version of each changed profile. ``retire``: then archive every other ROLE profile (see
    ``_retire``); only for runs in which every role got its id."""
    result = PublishResult()
    current = []  # the version of each profile that stays current
    for profile in profiles:
        latest = conn.execute(
            select(role_profiles.c.profile_id, role_profiles.c.profile_version)
            .where(_same_role(profile)).order_by(role_profiles.c.created_at.desc()).limit(1)
        ).first()
        if latest is not None and _stored_fingerprint(conn, latest.profile_id) == profile.fingerprint():
            result.unchanged += 1
            current.append(latest.profile_id)
            continue
        version = _free_version(conn, profile)
        status = "PUBLISHED" if len(profile.with_text) >= MIN_ADS_WITH_TEXT else "DRAFT"
        if status == "PUBLISHED":
            result.archived += conn.execute(
                update(role_profiles)
                .where(_same_role(profile), role_profiles.c.profile_status == "PUBLISHED")
                .values(profile_status="ARCHIVED")
            ).rowcount
        if profile.replaces:  # the candidate was approved: its profiles give way to this one
            result.archived += conn.execute(
                update(role_profiles)
                .where(role_profiles.c.profile_type == "ROLE",
                       role_profiles.c.candidate_role_id.in_(profile.replaces),
                       role_profiles.c.career_level == profile.career_level,
                       role_profiles.c.profile_status != "ARCHIVED")
                .values(profile_status="ARCHIVED")
            ).rowcount
        current.append(_insert(conn, profile, version, status, now, result))
        result.candidate_roles += profile.mapping.status == "CANDIDATE"
        result.without_domain += profile.domain_id is None
        if status == "PUBLISHED":
            result.published += 1
        else:
            result.drafts += 1
    if retire and profiles:  # no profile at all: more likely a broken run than an empty market
        _retire(conn, current, result)
    return result


def _retire(conn: Connection, current: list, result: PublishResult) -> None:
    """Archive every ROLE profile that isn't the current version of a role and level built in this run: older
    versions (drafts too), and roles and levels without ads in the window now."""
    t = role_profiles.c
    stale = conn.execute(select(t.profile_id, t.profile_status).where(
        t.profile_type == "ROLE", t.profile_status != "ARCHIVED", t.profile_id.not_in(current))).all()
    if stale:
        conn.execute(update(role_profiles).where(t.profile_id.in_([row.profile_id for row in stale]))
                     .values(profile_status="ARCHIVED"))
    result.archived += len(stale)
    result.retired_published += sum(row.profile_status == "PUBLISHED" for row in stale)


def _insert(conn: Connection, profile: Profile, version: str, status: str, now: datetime, result: PublishResult):
    items = profile.items
    dates = sorted(d for item in items if (d := _date(item.ad.collected_at)))
    profile_id = uuid.uuid4()
    conn.execute(role_profiles.insert().values(
        profile_id=profile_id, profile_type="ROLE", vacancy_id=None, role_id=profile.role_id,
        candidate_role_id=profile.candidate_role_id, primary_observed_title=profile.role,
        observed_titles=sorted({item.ad.job_title for item in items if item.ad.job_title})[:50],
        mapping_status=profile.mapping.status, profile_status=status, profile_version=version,
        career_level=profile.career_level, domain_id=profile.domain_id, sector=profile.sector,
        job_posting_count=len(items), ads_with_text=len(profile.with_text),
        observation_period_from=dates[0] if dates else None, observation_period_to=dates[-1] if dates else None,
        published_at=now if status == "PUBLISHED" else None, created_at=now,
    ))
    for req in profile.requirements():
        requirement_id = uuid.uuid4()
        evidence = req.pop("evidence")
        conn.execute(role_profile_requirements.insert().values(
            requirement_id=requirement_id, profile_id=profile_id, importance=None, **req,
        ))
        result.requirements += 1
        result.with_level += req["required_proficiency_level"] is not None
        result.skills_without_id += req["mapping_status"] == "UNMAPPED"
        result.skills_as_candidates += req["mapping_status"] == "CANDIDATE"
        if evidence:
            conn.execute(requirement_evidence.insert(), [
                {"requirement_id": requirement_id, "site": site, "job_id": job_id, "text_excerpt": text}
                for site, job_id, text in dict.fromkeys(evidence)
            ])
    education, certifications = profile.qualifications()
    for row in education:
        conn.execute(role_profile_education.insert().values(
            education_req_id=uuid.uuid4(), profile_id=profile_id, accepted_fields=None, is_mandatory=None, **row))
    for row in certifications:
        conn.execute(role_profile_certifications.insert().values(
            certification_req_id=uuid.uuid4(), profile_id=profile_id, is_mandatory=None, created_at=now, **row))
    experience = profile.experience()
    if experience:
        conn.execute(role_profile_experience.insert().values(
            experience_req_id=uuid.uuid4(), profile_id=profile_id, relevant_experience_required=None,
            accepted_experience_types=None, **experience))
    return profile_id


def _stored_fingerprint(conn: Connection, profile_id) -> tuple:
    p = conn.execute(select(role_profiles.c.job_posting_count, role_profiles.c.ads_with_text,
                            role_profiles.c.domain_id)
                     .where(role_profiles.c.profile_id == profile_id)).one()
    r = role_profile_requirements.c
    reqs = conn.execute(select(r.standard_name, r.job_ads_containing_skill, r.skill_id, r.candidate_skill_id,
                               r.required_proficiency_level, r.required_proficiency_score)
                        .where(r.profile_id == profile_id)).all()
    # required_proficiency_score is NUMERIC: cast the driver's Decimal to float, matching the in-memory
    # fingerprint's plain float, or every stored row would miscompare as "changed" against itself.
    reqs = tuple(sorted(
        ((name, count, skill_id, cand_id, level, float(score) if score is not None else None)
         for name, count, skill_id, cand_id, level, score in reqs),
        key=lambda x: (-x[1], x[0])))
    e = role_profile_education.c
    education = tuple(sorted(conn.execute(select(e.qualification_level, e.job_ads_count)
                                          .where(e.profile_id == profile_id)).all()))
    c = role_profile_certifications.c
    certifications = tuple(sorted(conn.execute(select(c.certification_name, c.job_ads_count)
                                               .where(c.profile_id == profile_id)).all()))
    x = role_profile_experience.c
    exp = conn.execute(select(x.job_ads_count, x.minimum_years).where(x.profile_id == profile_id)).first()
    experience = tuple(sorted({"job_ads_count": exp.job_ads_count, "minimum_years": float(exp.minimum_years)}.items())) if exp else ()
    return (p.job_posting_count, p.ads_with_text, reqs, tuple(map(tuple, education)),
            tuple(map(tuple, certifications)), experience, p.domain_id)


def _free_version(conn: Connection, profile: Profile) -> str:
    """The sync date, or date.2, date.3 … if that version of this role and level exists already."""
    taken = set(conn.execute(select(role_profiles.c.profile_version).where(_same_role(profile))).scalars())
    version, n = profile.version, 1
    while version in taken:
        n += 1
        version = f"{profile.version}.{n}"
    return version


def _same_role(profile: Profile):
    """The ROLE profiles of the same role (by its canonical or candidate id) and career level."""
    c = role_profiles.c
    target = (c.role_id == profile.role_id) if profile.mapping.status == "VERIFIED" else (
        c.candidate_role_id == profile.candidate_role_id)
    return (c.profile_type == "ROLE") & target & (c.career_level == profile.career_level)


def _date(value: str | None) -> date | None:
    return datetime.fromisoformat(value).date() if value else None


def lexicon_links(lexicon: SkillLexicon, client: SSKSClient | None) -> tuple[dict[str, tuple[str, ...]], dict]:
    """SSKS ids of each lexicon skill (set by hand in the lexicon, or the SSKS match of its name or a verified
    alias), and SSKS's answer for every name and alias. Without SSKS only the hand-set ids."""
    matches = {}
    if client is not None:
        matches = client.lookup([n for skill in lexicon.skills for n in (skill.name, *skill.aliases)])
        if client.reachable is False:
            log.warning("SSKS not reachable: skills without a hand-set id or candidate are published as UNMAPPED")
    return {skill.name: _lexicon_ids(skill, matches) for skill in lexicon.skills}, matches


def lexicon_skill_ids(lexicon: SkillLexicon, ssks_url: str | None = None, cache_dir=None,
                      client: SSKSClient | None = None) -> dict[str, tuple[str, ...]]:
    if client is None and ssks_url:
        client = SSKSClient(ssks_url, cache_path=(cache_dir / "ssks_cache.json") if cache_dir else None)
    return lexicon_links(lexicon, client)[0]


@dataclass
class Inputs:
    """The ads of the window and their SSKS answers, as publishing and proposing need them."""

    analysed: list[AnalysedAd]
    version: str  # the date of the newest sync
    lexicon_ids: dict[str, tuple[str, ...]]
    lexicon_matches: dict[str, SSKSMatch]
    groups: dict[str, list[AnalysedAd]]  # role → its ads
    role_matches: dict[str, SSKSMatch]
    texts: dict[tuple[str, str], str] | None = None  # the ads' texts (load_skill_texts), for required levels


def load_skill_texts(engine: Engine, analysed: Sequence[AnalysedAd]) -> dict[tuple[str, str], str]:
    """The text each ad's skills were found in (``skill_text``), rebuilt from the stored ad: the positions in
    job_ad_skills point into it. Read only for the ads of the window."""
    keys = sorted({(item.ad.site, item.ad.job_id) for item in analysed if item.has_text})
    a = job_ads.c
    texts = {}
    with engine.connect() as conn:
        for i in range(0, len(keys), 500):
            rows = conn.execute(
                select(a.site, a.job_id, a.company, a.description_text, a.requirements_text)
                .where(tuple_(a.site, a.job_id).in_(keys[i:i + 500]))
            ).mappings()
            for row in rows:
                ad = JobAd(site=row["site"], job_id=row["job_id"], url="", company=row["company"],
                           description_text=row["description_text"], requirements_text=row["requirements_text"])
                texts[(row["site"], row["job_id"])] = skill_text(ad)
    return texts


def read_inputs(engine: Engine, sites: Sequence[str], client: SSKSClient | None, lexicon: SkillLexicon,
                now: datetime | None = None, with_texts: bool = False) -> Inputs | None:
    """The ads seen in the WINDOW_DAYS before ``now`` (default: now); ``with_texts``: their texts too."""
    since = (now or datetime.now(timezone.utc)) - timedelta(days=WINDOW_DAYS)
    loaded = load_analysed(engine, sites, False, lexicon, seen_since=since)
    if loaded is None:
        return None
    analysed, last_sync, loaded_at = loaded
    newest = max((t for t in last_sync.values() if t), default=None) or loaded_at or utc_now()
    lexicon_ids, lexicon_matches = lexicon_links(lexicon, client)
    groups = role_groups(analysed)
    role_matches = client.lookup_roles(list(groups)) if client else {}
    texts = load_skill_texts(engine, analysed) if with_texts else None
    return Inputs(analysed, newest[:10], lexicon_ids, lexicon_matches, groups, role_matches, texts)


def ad_proposals(inputs: Inputs, taxonomy: RoleTaxonomy, lexicon: SkillLexicon, known: Known, min_ads: int) -> list:
    """The skills and roles of the ads to propose to SSKS (app/processing/ssks_candidates.py), each with a
    suggested SSKS domain from its ads' sector (same fallback table as a published profile's domain_id)."""
    mappings = role_mappings(inputs.groups, taxonomy, inputs.role_matches, known)
    sector_domains = load_sector_domains()
    return (skill_proposals(inputs.analysed, lexicon, inputs.lexicon_ids, inputs.lexicon_matches, min_ads,
                            sector_domains)
            + role_proposals(inputs.groups, mappings, inputs.role_matches, min_ads, sector_domains))


def publish_role_profiles(
    engine: Engine,
    sites: Sequence[str],
    ssks_url: str | None = None,
    cache_dir=None,
    taxonomy: RoleTaxonomy | None = None,
    lexicon: SkillLexicon | None = None,
    now: datetime | None = None,
    client: SSKSClient | None = None,
    submit: bool | None = None,
    min_ads: int | None = None,
    levels: bool | None = None,
) -> PublishResult:
    """Publish the role profiles. With SSKS (``ssks_url`` or ``client``), roles are looked up in SSKS and the
    skills and roles it doesn't know are proposed first (``submit``, default SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES;
    ``min_ads``, default SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS). ``levels``: work out required proficiency levels
    (default SKILLBRIDGE_REQUIRED_PROFICIENCY, off)."""
    settings = load_settings()
    submit = settings.ssks_submit_candidates if submit is None else submit
    levels = settings.required_proficiency if levels is None else levels
    min_ads = min_ads or settings.ssks_candidate_min_ads
    lexicon = lexicon or SkillLexicon.load()
    taxonomy = taxonomy or RoleTaxonomy.load()
    now = now or datetime.now(timezone.utc)
    if client is None and ssks_url:
        client = SSKSClient(ssks_url, cache_path=(cache_dir / "ssks_cache.json") if cache_dir else None)
    inputs = read_inputs(engine, sites, client, lexicon, now, with_texts=levels)
    if inputs is None:
        return PublishResult()
    known = Known.load_from(engine)
    sent: Counter = Counter()
    if client is not None and submit:
        sent = submit_proposals(engine, client, ad_proposals(inputs, taxonomy, lexicon, known, min_ads), known, now)
        if sent:
            known = Known.load_from(engine)
    mappings = role_mappings(inputs.groups, taxonomy, inputs.role_matches, known)
    role_ids = sorted({m.canonical_id for m in mappings.values() if m.canonical_id})
    domains = client.role_domains(role_ids) if client is not None else {}
    profiles, unmapped = build_profiles(inputs.analysed, taxonomy, inputs.version, inputs.lexicon_ids,
                                        inputs.role_matches, known, domains, mappings=mappings,
                                        cues=ProficiencyCues.load() if levels else None, texts=inputs.texts)
    # Without SSKS's answer for every role name, some roles have no id in this run only: retire nothing.
    complete = (client is not None and known.available
                and all(match.match_type != NOT_LOOKED_UP.match_type for match in inputs.role_matches.values()))
    with engine.begin() as conn:
        result = publish(conn, profiles, now, retire=complete)
    result.nothing_retired = not complete
    result.unmapped_roles = unmapped
    result.candidates = sent
    return result


def preview_levels(engine: Engine, sites: Sequence[str], client: SSKSClient | None,
                   lexicon: SkillLexicon | None = None, taxonomy: RoleTaxonomy | None = None,
                   now: datetime | None = None) -> list[Profile]:
    """Read only: the profiles a publish with required proficiency levels would build. Nothing is written:
    no profiles, no SSKS candidates (pass a client without a cache path to leave the SSKS cache alone)."""
    lexicon = lexicon or SkillLexicon.load()
    taxonomy = taxonomy or RoleTaxonomy.load()
    inputs = read_inputs(engine, sites, client, lexicon, now, with_texts=True)
    if inputs is None:
        return []
    known = Known.load_from(engine)
    mappings = role_mappings(inputs.groups, taxonomy, inputs.role_matches, known)
    role_ids = sorted({m.canonical_id for m in mappings.values() if m.canonical_id})
    domains = client.role_domains(role_ids) if client is not None else {}
    profiles, _ = build_profiles(inputs.analysed, taxonomy, inputs.version, inputs.lexicon_ids, inputs.role_matches,
                                 known, domains, mappings=mappings, cues=ProficiencyCues.load(), texts=inputs.texts)
    return profiles


PREVIEW_COLUMNS = ["role", "career_level", "status", "skill", "skill_type", "mapping_status", "skill_id",
                   "demand_weight", "ads_with_skill", "required_level", "required_score", "support_by_level",
                   "contested", "supporting_ads", "excerpts"]


def level_report(profiles: Sequence[Profile], csv_path=None) -> str:
    """What the levels would be: a summary, and (``csv_path``) one row per requirement of every profile that
    would be PUBLISHED, with the supporting ads and their sentences."""
    import csv

    published = [p for p in profiles if len(p.with_text) >= MIN_ADS_WITH_TEXT]
    rows, mentions, mismatched = [], 0, 0
    for profile in published:
        for item in profile.with_text:
            text = (profile.texts or {}).get((item.ad.site, item.ad.job_id))
            for f in item.found:
                if f.extractor == "lexicon" and text is not None:
                    mentions += 1
                    mismatched += text[f.start:f.end].lower() != f.text.lower()
        for req in profile.requirements():
            level = profile.required_levels[req["standard_name"]]
            rows.append({
                "role": profile.role, "career_level": profile.career_level, "status": "PUBLISHED",
                "skill": req["standard_name"], "skill_type": req["skill_type"],
                "mapping_status": req["mapping_status"], "skill_id": req["skill_id"] or "",
                "demand_weight": req["demand_weight"], "ads_with_skill": req["job_ads_containing_skill"],
                "required_level": level.level or "", "required_score": level.score if level.score else "",
                "support_by_level": "; ".join(f"{k}:{v}" for k, v in level.support.items()),
                "contested": "yes" if level.contested else "",
                "supporting_ads": " ".join(f"{o.site}:{o.job_id}" for o in level.supporting),
                "excerpts": " || ".join(o.excerpt for o in level.supporting),
            })
    if csv_path is not None:
        with open(csv_path, "w", newline="", encoding="utf-8") as out:
            writer = csv.DictWriter(out, fieldnames=PREVIEW_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)

    def share(part, whole):
        return f"{part} of {whole} ({part / whole:.0%})" if whole else "0"

    with_level = [r for r in rows if r["required_level"]]
    weight = sum(r["demand_weight"] for r in rows)
    lines = [
        f"profiles that would be PUBLISHED: {len(published)} ({len(profiles) - len(published)} drafts not counted)",
        f"requirements with a level: {share(len(with_level), len(rows))}; demand weight with a level: "
        f"{sum(r['demand_weight'] for r in with_level) / weight:.0%}" if weight else "requirements: 0",
    ]
    for skill_type in ("TECHNICAL", "BEHAVIOURAL"):
        of_type = [r for r in rows if r["skill_type"] == skill_type]
        lines.append(f"  {skill_type}: {share(sum(bool(r['required_level']) for r in of_type), len(of_type))}")
    by_level = Counter(r["required_level"] for r in with_level)
    lines.append("  by level: " + ", ".join(f"{lvl} {by_level[lvl]}" for lvl in ("BEGINNER", "INTERMEDIATE", "ADVANCED")))
    verified_rows = [r for r in rows if r["mapping_status"] == "VERIFIED"]
    lines.append(f"  VERIFIED requirements (the ones C03 scores) with a level: "
                 f"{share(sum(bool(r['required_level']) for r in verified_rows), len(verified_rows))}")
    too_few = sum(1 for r in rows if not r["required_level"] and r["support_by_level"])
    lines += [
        f"  contested (the mean score was an exact tie between two levels, resolved to the lower one): "
        f"{sum(1 for r in with_level if r['contested'])} of {len(with_level)} with a level",
        f"  NULL because fewer than 2 ads stated a level in total: {too_few}",
        f"  ads stating two levels for one skill (counted for neither): {sum(p.ambiguous_ads for p in published)}",
        f"  skill positions that didn't match the ad text (skipped): {mismatched} of {mentions}",
    ]
    return "\n".join(lines)


def summary(result: PublishResult) -> str:
    skipped = sum(result.unmapped_roles.values())
    sent = ", ".join(f"{n} {outcome}" for outcome, n in sorted(result.candidates.items()))
    return (f"role profiles: {result.published} published, {result.drafts} draft, {result.unchanged} unchanged, "
            f"{result.archived} archived ({result.retired_published} published ones because their role and level "
            f"has too few ads in the last {WINDOW_DAYS} days; {result.candidate_roles} new under an SSKS candidate role id, "
            f"{result.without_domain} without a domain); "
            f"{result.requirements} requirements written ({result.skills_without_id} without an SSKS skill id, "
            f"{result.skills_as_candidates} with a candidate id"
            + (f", {result.with_level} with a required proficiency level" if result.with_level else "")
            + f"); {skipped} ads of "
            f"{len(result.unmapped_roles)} roles skipped (no SSKS role id)"
            + (f"; SSKS candidates sent: {sent}" if sent else "")
            + ("; old profiles kept: SSKS didn't answer every role name" if result.nothing_retired else ""))


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description="Publish the role profiles C03 reads (see module docs).")
    parser.add_argument("--preview-levels", action="store_true",
                        help="read only: show the required proficiency levels a publish would write")
    parser.add_argument("--out", type=Path, help="with --preview-levels: CSV file, one row per requirement "
                        "(default: data/processed/proficiency_preview.csv)")
    args = parser.parse_args(argv)
    settings = load_settings()
    if not settings.database_url:
        log.error("SKILLBRIDGE_DATABASE_URL is not set")
        return 2
    from app.database.loader import connect

    sites = [name for name, site in load_sites().items() if site.enabled]
    if args.preview_levels:
        client = SSKSClient(settings.ssks_url) if settings.ssks_url else None  # no cache path: nothing written
        if client is None:
            log.warning("SKILLBRIDGE_SSKS_URL is not set: roles get only their hand-set or candidate ids")
        out = args.out or settings.data_dir / "processed" / "proficiency_preview.csv"
        print(level_report(preview_levels(connect(settings.database_url), sites, client), out))
        print(f"one row per requirement: {out}")
        return 0
    result = publish_role_profiles(connect(settings.database_url), sites, settings.ssks_url,
                                   settings.data_dir / "processed")
    print(summary(result))
    top = ", ".join(f"{role} ({n})" for role, n in result.unmapped_roles.most_common(8))
    if top:
        print(f"biggest roles without an SSKS role id: {top}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
