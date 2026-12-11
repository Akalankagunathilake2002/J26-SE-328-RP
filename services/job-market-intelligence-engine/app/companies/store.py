"""Reads and writes company job posts: companies, vacancies (with their VACANCY role profile) and applications.

Rules:
- A company is PENDING until an admin verifies it; REJECTED keeps all its jobs hidden. Changing the name or
  website sends a company back to PENDING.
- A vacancy is live (students see it and can apply) when it is PUBLISHED, its company is verified and its
  closing date (Sri Lanka time) hasn't passed.
- A vacancy's skills, education, minimum years and certificates are its VACANCY role profile
  (Skillaro_DB_Contract_v2): demand_weight 1.0 for REQUIRED skills, 0.5 for PREFERRED. Saving a vacancy writes
  a new profile version (v1, v2 …) and archives the previous one.
- The job's role: the role the company picked from SSKS's list or typed (role_name, since 7 Dec 2026); for jobs
  posted before, the taxonomy's role for the title, else the title without seniority, place and brackets.
- SSKS ids: the role and each skill get their SSKS id (by hand in the taxonomy or lexicon, SSKS's match of the
  name or a verified other name, or a candidate SSKS approved), else the SSKS candidate id of a name waiting for
  review (CANDIDATE), else UNMAPPED. Two skill names with the same SSKS id are one requirement (Required wins).
  After a live job of a verified company is saved, its unknown role and skills are proposed to SSKS in the
  background (``after_vacancy_change``); when the ids change (a new candidate, or SSKS's decision, see
  app/processing/ssks_candidates.py) ``refresh_vacancy_profiles`` writes a new profile version.
- domain_id: the SSKS domain of the job's role (GET /ssks/roles/{id}/domains), else the field the company
  picked (company_vacancies.domain_id), else the company sector's (`ssks_domains` in
  config/sector_mapping.yaml; "Other" has none).
- An application keeps a copy of what the student agreed to share (name, email, phone, education, note, CV).
  Withdrawing deletes it, CV included.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, delete, func, insert, select, update
from sqlalchemy.engine import Connection, Engine, Row
from sqlalchemy.exc import SQLAlchemyError

from app.collectors.config import load_sector_domains, load_settings
from app.companies.skills import EDUCATION_LABELS, EDUCATION_OPTIONS
from app.database.companies import (
    application_cvs,
    companies,
    company_users,
    company_vacancies,
    vacancy_applications,
)
from app.database.contract import (
    role_profile_certifications,
    role_profile_education,
    role_profile_experience,
    role_profile_requirements,
    role_profiles,
)
from app.database.candidates import ROLE, SKILL, Known, Mapping, resolve
from app.database.role_profiles import domain_of, lexicon_links
from app.integrations.ssks import PENDING as NOT_LOOKED_UP
from app.integrations.ssks import SSKSClient, SSKSMatch
from app.processing.roles import RoleTaxonomy, base_role, is_vague
from app.processing.skills import SkillLexicon
from app.processing.ssks_candidates import LEXICON_TYPES, Proposal, submit_proposals

log = logging.getLogger(__name__)

SRI_LANKA = ZoneInfo("Asia/Colombo")
DEMAND_WEIGHT = {"REQUIRED": 1.0, "PREFERRED": 0.5}
LEXICON_IDS_SECONDS = 3600
SSKS_TIMEOUT = 10  # seconds: a company is waiting for its page


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    return datetime.now(SRI_LANKA).date()


# --- the skill list, the role taxonomy and SSKS skill ids (loaded once) -----------------------------

_shared: dict = {"lexicon": None, "taxonomy": None, "ids": None, "matches": {}, "ids_at": 0.0, "client": None,
                 "sector_domains": None}


def lexicon() -> SkillLexicon:
    if _shared["lexicon"] is None:
        _shared["lexicon"] = SkillLexicon.load()
    return _shared["lexicon"]


def taxonomy() -> RoleTaxonomy:
    if _shared["taxonomy"] is None:
        _shared["taxonomy"] = RoleTaxonomy.load()
    return _shared["taxonomy"]


def ssks() -> SSKSClient | None:
    """The SSKS client of this process (results cached in memory), or None without SKILLBRIDGE_SSKS_URL."""
    url = load_settings().ssks_url
    if not url:
        return None
    client = _shared["client"]
    if client is None or client.base_url != url.rstrip("/"):
        client = _shared["client"] = SSKSClient(url, timeout=SSKS_TIMEOUT, retries=0)
    client.reachable = None  # this process runs for days: ask again after SSKS was down
    client.domains_refused = False
    return client


def skill_ids() -> dict[str, tuple[str, ...]]:
    """SSKS ids of the lexicon skills: hand-set ones, plus SSKS matches when SKILLBRIDGE_SSKS_URL is set.
    Kept for an hour, unless SSKS couldn't be asked: then asked again next time."""
    if _shared["ids"] is None or time.monotonic() - _shared["ids_at"] > LEXICON_IDS_SECONDS:
        client = ssks()
        _shared["ids"], _shared["matches"] = lexicon_links(lexicon(), client)
        _shared["ids_at"] = time.monotonic() if client is None or client.reachable is not False else float("-inf")
    return _shared["ids"]


def vacancy_role(title: str, sector: str | None) -> str:
    """The role a job title names: the taxonomy's role, or the title without seniority, place and brackets."""
    match = taxonomy().classify(title, [sector] if sector else [])
    return match.role if match.mapped else base_role(match.role)


def job_role(title: str, sector: str | None, role_name: str | None) -> str:
    """A job's role: the one the company picked or typed, else the one its title names (jobs posted before
    the company could pick one)."""
    return role_name or vacancy_role(title, sector)


def role_mapping(name: str, known: Known, client: SSKSClient | None) -> tuple[Mapping, SSKSMatch]:
    """A role's SSKS id (set by hand in the taxonomy, or SSKS's match) or C01's candidate record, and SSKS's
    answer for the name."""
    by_hand = next((r.ssks_role_id for r in taxonomy().roles if r.name == name and r.ssks_role_id), None)
    match = client.lookup_roles([name])[name] if client is not None and not by_hand else NOT_LOOKED_UP
    ids = [by_hand] if by_hand else [match.ssk_id] if match.counted else []
    return resolve(ids, known, ROLE, name), match


def sector_domain(sector: str | None) -> str | None:
    """The SSKS domain of a company sector (none for "Other")."""
    if _shared["sector_domains"] is None:
        _shared["sector_domains"] = load_sector_domains()
    return _shared["sector_domains"].get(sector or "")


def vacancy_domain(role: Mapping, sector: str | None, client: SSKSClient | None,
                   chosen: str | None = None) -> str | None:
    """A job's SSKS domain: its role's in SSKS, else the field the company picked, else its company's sector's
    (none for "Other")."""
    role_domains = client.role_domains([role.canonical_id]) if client is not None and role.canonical_id else {}
    return domain_of(role.canonical_id, None, role_domains, {}) or chosen or sector_domain(sector)


def skill_mappings(names: list[str], known: Known, client: SSKSClient | None) -> dict[str, tuple[Mapping, SSKSMatch]]:
    """Each skill's SSKS id (the lexicon's, or SSKS's match of a skill the company typed) or C01's candidate
    record, and SSKS's answer for the name."""
    ids = skill_ids()
    typed = [name for name in names if name not in ids]
    typed_matches = client.lookup(typed) if client is not None and typed else {}
    result = {}
    for name in names:
        if name in ids:
            found, match = ids[name], _shared["matches"].get(name, NOT_LOOKED_UP)
        else:
            match = typed_matches.get(name, NOT_LOOKED_UP)
            found = (match.ssk_id,) if match.counted else ()
        result[name] = (resolve(found, known, SKILL, name), match)
    return result


# --- companies ---------------------------------------------------------------------------------------


def company_status(row) -> str:
    if row.verified:
        return "VERIFIED"
    return "REJECTED" if row.rejected_at else "PENDING"


def company_of_user(conn: Connection, user_id: uuid.UUID) -> Row | None:
    return conn.execute(
        select(companies).join(company_users, company_users.c.company_id == companies.c.company_id)
        .where(company_users.c.user_id == user_id)
    ).first()


def create_company(conn: Connection, user_id: uuid.UUID, contact_name: str, contact_email: str, fields: dict,
                   now: datetime) -> uuid.UUID:
    if company_of_user(conn, user_id) is not None:
        raise Conflict("Your account already has a company")
    company_id = uuid.uuid4()
    conn.execute(insert(companies).values(
        company_id=company_id, verified=False, created_by_user_id=user_id, created_at=now,
        contact_name=contact_name, contact_email=contact_email, **fields,
    ))
    conn.execute(insert(company_users).values(company_id=company_id, user_id=user_id, added_at=now))
    return company_id


def update_company(conn: Connection, company: Row, fields: dict) -> None:
    """Changing the name or website sends the company back for verification."""
    values = dict(fields)
    if any(k in values and (values[k] or None) != (getattr(company, k) or None) for k in ("name", "website")):
        values.update(verified=False, verified_at=None, rejected_at=None)
    if values:
        conn.execute(update(companies).where(companies.c.company_id == company.company_id).values(**values))


def review_company(conn: Connection, company_id: uuid.UUID, action: str, admin_id: uuid.UUID, now: datetime) -> None:
    values = {
        "verify": {"verified": True, "verified_at": now, "rejected_at": None},
        "reject": {"verified": False, "verified_at": None, "rejected_at": now},
        "reopen": {"verified": False, "verified_at": None, "rejected_at": None},
    }[action]
    done = conn.execute(update(companies).where(companies.c.company_id == company_id)
                        .values(reviewed_by_user_id=admin_id, **values)).rowcount
    if not done:
        raise NotFound("No such company")


def set_role_profile_publication(conn: Connection, profile_id: uuid.UUID, publish: bool, now: datetime) -> dict:
    """Publish or unpublish a C01 industry role or vacancy profile version without altering history."""
    row = conn.execute(select(role_profiles).where(role_profiles.c.profile_id == profile_id)).first()
    if row is None:
        raise NotFound("No such industry profile")

    if publish and row.profile_status == "PUBLISHED":
        raise Conflict("This profile version is already published")
    if not publish and row.profile_status != "PUBLISHED":
        raise Conflict("Only published profiles can be unpublished")

    archived_siblings = 0
    if publish:
        # Archive any other currently published version sharing the same logical profile identity.
        sibling_filter = [
            role_profiles.c.profile_id != profile_id,
            role_profiles.c.profile_type == row.profile_type,
            role_profiles.c.profile_status == "PUBLISHED",
        ]
        if row.profile_type == "VACANCY":
            sibling_filter.append(role_profiles.c.vacancy_id == row.vacancy_id)
        else:
            sibling_filter.append(role_profiles.c.career_level == row.career_level)
            if row.role_id is not None:
                sibling_filter.append(role_profiles.c.role_id == row.role_id)
            else:
                sibling_filter.append(role_profiles.c.candidate_role_id == row.candidate_role_id)

        archived_siblings = conn.execute(
            update(role_profiles).where(*sibling_filter).values(profile_status="ARCHIVED")
        ).rowcount
        published_at = row.published_at or now
        next_status = "PUBLISHED"
        conn.execute(
            update(role_profiles)
            .where(role_profiles.c.profile_id == profile_id)
            .values(profile_status=next_status, published_at=published_at)
        )
    else:
        # Unpublishing uses DRAFT under chk_role_profiles_status while preserving published_at and requirements.
        next_status = "DRAFT"
        published_at = row.published_at
        conn.execute(
            update(role_profiles)
            .where(role_profiles.c.profile_id == profile_id)
            .values(profile_status=next_status)
        )

    return {
        "profile_id": row.profile_id,
        "profile_type": row.profile_type,
        "profile_version": row.profile_version,
        "profile_status": next_status,
        "previous_status": row.profile_status,
        "archived_sibling_count": archived_siblings,
        "published_at": published_at,
    }


def all_companies(conn: Connection) -> list[dict]:
    """Every company with its job counts, newest first (for the admin)."""
    rows = conn.execute(select(companies).order_by(companies.c.created_at.desc())).all()
    vacancies = conn.execute(select(company_vacancies.c.company_id, company_vacancies.c.status,
                                    company_vacancies.c.closing_date)).all()
    counts: dict = defaultdict(lambda: {"published": 0, "drafts": 0})
    for v in vacancies:
        if v.status == "PUBLISHED" and not _past(v.closing_date):
            counts[v.company_id]["published"] += 1
        elif v.status == "DRAFT":
            counts[v.company_id]["drafts"] += 1
    return [{**company_dict(row), **counts[row.company_id]} for row in rows]


def company_dict(row) -> dict:
    return {
        "company_id": row.company_id, "name": row.name, "website": row.website, "sector": row.sector,
        "city": row.city, "description": row.description, "contact_name": row.contact_name,
        "contact_email": row.contact_email, "status": company_status(row), "created_at": row.created_at,
        "verified_at": row.verified_at, "rejected_at": row.rejected_at,
    }


# --- vacancies ---------------------------------------------------------------------------------------


def _past(closing: date | None) -> bool:
    return closing is not None and closing < today()


def vacancy_state(status: str, closing: date | None, company) -> str:
    """What a vacancy is right now: DRAFT, WAITING (published, company not verified), HIDDEN (company
    rejected), LIVE, EXPIRED (closing date passed) or CLOSED."""
    if status in ("DRAFT", "CLOSED"):
        return status
    if _past(closing):
        return "EXPIRED"
    state = company_status(company)
    return "LIVE" if state == "VERIFIED" else "HIDDEN" if state == "REJECTED" else "WAITING"


@dataclass
class VacancyInput:
    title: str
    career_level: str
    employment_type: str
    location: str | None
    closing_date: date | None
    apply_url: str | None
    description: str
    status: str  # DRAFT | PUBLISHED
    skills: list[tuple[str, str, str]]  # (name, skill type, importance)
    education: str | None  # a label of EDUCATION_OPTIONS
    minimum_years: int | None
    certifications: list[str]
    role_name: str | None = None  # picked from SSKS's list or typed; None: the role comes from the title
    domain_id: str | None = None  # the field the company picked


def save_vacancy(conn: Connection, company: Row, user_id: uuid.UUID, data: VacancyInput, now: datetime,
                 vacancy_id: uuid.UUID | None = None) -> uuid.UUID:
    known, client = Known.load(conn), ssks()
    role, _ = role_mapping(job_role(data.title, company.sector, data.role_name), known, client)
    values = dict(
        job_title=data.title, role_id=role.canonical_id, candidate_role_id=role.candidate_id,
        role_name=data.role_name, domain_id=data.domain_id, career_level=data.career_level,
        employment_type=data.employment_type, location=data.location, description=data.description,
        closing_date=data.closing_date, apply_url=data.apply_url, status=data.status, updated_at=now,
    )
    if vacancy_id is None:
        vacancy_id = uuid.uuid4()
        conn.execute(insert(company_vacancies).values(
            vacancy_id=vacancy_id, company_id=company.company_id, posted_by_user_id=user_id, created_at=now,
            published_at=now if data.status == "PUBLISHED" else None, **values))
    else:
        old = _own_vacancy(conn, company.company_id, vacancy_id)
        if data.status == "PUBLISHED" and old.published_at is None:
            values["published_at"] = now
        conn.execute(update(company_vacancies).where(company_vacancies.c.vacancy_id == vacancy_id).values(**values))
    _write_profile(conn, vacancy_id, data, role, company.sector, now, known, client)
    return vacancy_id


def set_vacancy_status(conn: Connection, company_id: uuid.UUID, vacancy_id: uuid.UUID, status: str, now: datetime) -> None:
    old = _own_vacancy(conn, company_id, vacancy_id)
    values = {"status": status, "updated_at": now}
    if status == "PUBLISHED" and old.published_at is None:
        values["published_at"] = now
    conn.execute(update(company_vacancies).where(company_vacancies.c.vacancy_id == vacancy_id).values(**values))
    if status == "PUBLISHED":
        conn.execute(update(role_profiles)
                     .where(role_profiles.c.vacancy_id == vacancy_id, role_profiles.c.profile_type == "VACANCY",
                            role_profiles.c.profile_status == "DRAFT")
                     .values(profile_status="PUBLISHED", published_at=now))


def _own_vacancy(conn: Connection, company_id: uuid.UUID, vacancy_id: uuid.UUID) -> Row:
    row = conn.execute(select(company_vacancies).where(company_vacancies.c.vacancy_id == vacancy_id,
                                                       company_vacancies.c.company_id == company_id)).first()
    if row is None:
        raise NotFound("No such job post")
    return row


def _write_profile(conn: Connection, vacancy_id: uuid.UUID, data: VacancyInput, role: Mapping,
                   sector: str | None, now: datetime, known: Known, client: SSKSClient | None) -> None:
    versions = conn.execute(select(role_profiles.c.profile_version).where(
        role_profiles.c.profile_type == "VACANCY", role_profiles.c.vacancy_id == vacancy_id)).scalars().all()
    conn.execute(update(role_profiles)
                 .where(role_profiles.c.profile_type == "VACANCY", role_profiles.c.vacancy_id == vacancy_id,
                        role_profiles.c.profile_status != "ARCHIVED")
                 .values(profile_status="ARCHIVED"))
    published = data.status == "PUBLISHED" or conn.execute(
        select(company_vacancies.c.status).where(company_vacancies.c.vacancy_id == vacancy_id)).scalar() == "CLOSED"
    profile_id = uuid.uuid4()
    conn.execute(insert(role_profiles).values(
        profile_id=profile_id, profile_type="VACANCY", vacancy_id=vacancy_id, role_id=role.canonical_id,
        candidate_role_id=role.candidate_id, primary_observed_title=data.title, observed_titles=[data.title],
        mapping_status=role.status,
        profile_status="PUBLISHED" if published else "DRAFT", profile_version=f"v{len(versions) + 1}",
        career_level=data.career_level, domain_id=vacancy_domain(role, sector, client, data.domain_id),
        sector=sector, job_posting_count=1, ads_with_text=1,
        observation_period_from=None, observation_period_to=None, published_at=now if published else None,
        created_at=now,
    ))
    mappings = skill_mappings([name for name, _, _ in data.skills], known, client)
    written: set[str] = set()  # SSKS ids: two names of one skill are one requirement, Required first
    for name, skill_type, importance in sorted(data.skills, key=lambda s: s[2] != "REQUIRED"):
        mapping = mappings[name][0]
        if mapping.canonical_id in written:
            continue
        if mapping.canonical_id:
            written.add(mapping.canonical_id)
        conn.execute(insert(role_profile_requirements).values(
            requirement_id=uuid.uuid4(), profile_id=profile_id, skill_id=mapping.canonical_id,
            candidate_skill_id=mapping.candidate_id, standard_name=name, primary_observed_term=name,
            observed_terms=[name], mapping_status=mapping.status, skill_type=skill_type, importance=importance,
            demand_weight=DEMAND_WEIGHT[importance], demand_frequency=None, job_ads_containing_skill=None,
            required_proficiency_level=None, required_proficiency_score=None,
        ))
    if data.education:
        level, completion = EDUCATION_OPTIONS[data.education]
        conn.execute(insert(role_profile_education).values(
            education_req_id=uuid.uuid4(), profile_id=profile_id, qualification_level=level, accepted_fields=None,
            completion_requirement=completion, is_mandatory=True, job_ads_count=None))
    if data.minimum_years is not None:
        conn.execute(insert(role_profile_experience).values(
            experience_req_id=uuid.uuid4(), profile_id=profile_id, minimum_years=data.minimum_years,
            relevant_experience_required=None, accepted_experience_types=None, job_ads_count=None))
    for name in data.certifications:
        conn.execute(insert(role_profile_certifications).values(
            certification_req_id=uuid.uuid4(), profile_id=profile_id, certification_name=name,
            issuing_organization=None, is_mandatory=True, job_ads_count=None, created_at=now))


def requirements_of(conn: Connection, vacancy_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict]:
    """The current (not archived) profile of each vacancy: skills by importance, education, years, certificates,
    and its SSKS domain (``profile_domain_id``)."""
    result = {v: {"required": [], "preferred": [], "skills": [], "education": None, "minimum_years": None,
                  "certifications": [], "profile_domain_id": None} for v in vacancy_ids}
    if not vacancy_ids:
        return result
    profiles = conn.execute(
        select(role_profiles.c.profile_id, role_profiles.c.vacancy_id, role_profiles.c.created_at,
               role_profiles.c.domain_id)
        .where(role_profiles.c.profile_type == "VACANCY", role_profiles.c.vacancy_id.in_(vacancy_ids),
               role_profiles.c.profile_status != "ARCHIVED")
    ).all()
    current: dict = {}
    for p in sorted(profiles, key=lambda p: p.created_at):
        current[p.vacancy_id] = p.profile_id
        result[p.vacancy_id]["profile_domain_id"] = p.domain_id
    by_profile = {profile_id: result[vacancy_id] for vacancy_id, profile_id in current.items()}
    if not by_profile:
        return result
    r = role_profile_requirements.c
    for row in conn.execute(select(r.profile_id, r.standard_name, r.skill_type, r.importance, r.skill_id)
                            .where(r.profile_id.in_(by_profile))).all():
        item = by_profile[row.profile_id]
        item["preferred" if row.importance == "PREFERRED" else "required"].append(row.standard_name)
        item["skills"].append({"name": row.standard_name, "skill_type": row.skill_type,
                               "importance": row.importance or "REQUIRED", "skill_id": row.skill_id})
    e = role_profile_education.c
    for row in conn.execute(select(e.profile_id, e.qualification_level, e.completion_requirement)
                            .where(e.profile_id.in_(by_profile))).all():
        by_profile[row.profile_id]["education"] = _education_label(row.qualification_level, row.completion_requirement)
    x = role_profile_experience.c
    for row in conn.execute(select(x.profile_id, x.minimum_years).where(x.profile_id.in_(by_profile))).all():
        if row.minimum_years is not None:
            by_profile[row.profile_id]["minimum_years"] = int(row.minimum_years)
    c = role_profile_certifications.c
    for row in conn.execute(select(c.profile_id, c.certification_name).where(c.profile_id.in_(by_profile))).all():
        by_profile[row.profile_id]["certifications"].append(row.certification_name)
    return result


def _education_label(level: str, completion: str | None) -> str | None:
    for label, (code, done) in EDUCATION_OPTIONS.items():
        if code == level and done == completion:
            return label
    return EDUCATION_LABELS.get((level, completion))


def company_vacancies_list(conn: Connection, company: Row) -> list[dict]:
    rows = conn.execute(select(company_vacancies).where(company_vacancies.c.company_id == company.company_id)
                        .order_by(company_vacancies.c.created_at.desc())).all()
    reqs = requirements_of(conn, [r.vacancy_id for r in rows])
    apps = conn.execute(select(vacancy_applications.c.vacancy_id, vacancy_applications.c.status)
                        .where(vacancy_applications.c.vacancy_id.in_([r.vacancy_id for r in rows]))).all() if rows else []
    counts: dict = defaultdict(lambda: {"applicants": 0, "new_applicants": 0})
    for a in apps:
        counts[a.vacancy_id]["applicants"] += 1
        counts[a.vacancy_id]["new_applicants"] += a.status == "NEW"
    return [{**vacancy_dict(r, company, reqs[r.vacancy_id]), **counts[r.vacancy_id]} for r in rows]


def company_vacancy(conn: Connection, company: Row, vacancy_id: uuid.UUID) -> dict:
    row = _own_vacancy(conn, company.company_id, vacancy_id)
    return vacancy_dict(row, company, requirements_of(conn, [vacancy_id])[vacancy_id])


def vacancy_dict(row, company, reqs: dict) -> dict:
    reqs = dict(reqs)
    profile_domain = reqs.pop("profile_domain_id", None)
    role_status = "UNMAPPED"
    if row.role_id:
        role_status = "VERIFIED"
    elif row.candidate_role_id:
        role_status = "CANDIDATE"
    return {
        "vacancy_id": row.vacancy_id, "title": row.job_title, "career_level": row.career_level,
        "employment_type": row.employment_type, "location": row.location, "description": row.description or "",
        "closing_date": row.closing_date, "apply_url": row.apply_url, "status": row.status,
        "state": vacancy_state(row.status, row.closing_date, company), "published_at": row.published_at,
        "created_at": row.created_at, "updated_at": row.updated_at,
        "company": {"company_id": company.company_id, "name": company.name, "sector": company.sector,
                    "city": company.city, "website": company.website},
        "role_name": job_role(row.job_title, company.sector, row.role_name), "role_id": row.role_id,
        "role_status": role_status, "role_picked": row.role_name is not None,
        "domain_id": row.domain_id or profile_domain,
        **reqs,
    }


def _live_clause():
    return and_(company_vacancies.c.status == "PUBLISHED", companies.c.verified.is_(True),
                (company_vacancies.c.closing_date.is_(None)) | (company_vacancies.c.closing_date >= today()))


def live_vacancies(conn: Connection, student_id: uuid.UUID | None) -> list[dict]:
    """Every live vacancy, newest first, with whether (and how) the student applied."""
    rows = conn.execute(
        select(company_vacancies, *[c.label(f"co_{c.name}") for c in companies.c])
        .join(companies, companies.c.company_id == company_vacancies.c.company_id)
        .where(_live_clause()).order_by(company_vacancies.c.published_at.desc())
    ).all()
    reqs = requirements_of(conn, [r.vacancy_id for r in rows])
    mine = _my_statuses(conn, student_id)
    out = []
    for r in rows:
        company = _company_from_prefixed(r)
        item = vacancy_dict(r, company, reqs[r.vacancy_id])
        item["application_status"] = mine.get(r.vacancy_id)
        out.append(item)
    return out


def live_vacancy(conn: Connection, vacancy_id: uuid.UUID, student_id: uuid.UUID | None) -> dict:
    row = conn.execute(
        select(company_vacancies, *[c.label(f"co_{c.name}") for c in companies.c])
        .join(companies, companies.c.company_id == company_vacancies.c.company_id)
        .where(_live_clause(), company_vacancies.c.vacancy_id == vacancy_id)
    ).first()
    if row is None:
        raise NotFound("This job isn't open any more")
    item = vacancy_dict(row, _company_from_prefixed(row), requirements_of(conn, [vacancy_id])[vacancy_id])
    item["application_status"] = _my_statuses(conn, student_id).get(vacancy_id)
    return item


@dataclass
class _Company:
    company_id: uuid.UUID
    name: str
    sector: str | None
    city: str | None
    website: str | None
    verified: bool
    rejected_at: datetime | None


def _company_from_prefixed(row) -> _Company:
    m = row._mapping
    return _Company(m["co_company_id"], m["co_name"], m["co_sector"], m["co_city"], m["co_website"],
                    bool(m["co_verified"]), m["co_rejected_at"])


def _my_statuses(conn: Connection, student_id: uuid.UUID | None) -> dict:
    if student_id is None:
        return {}
    return dict(conn.execute(select(vacancy_applications.c.vacancy_id, vacancy_applications.c.status)
                             .where(vacancy_applications.c.student_user_id == student_id)).all())


# --- applications ------------------------------------------------------------------------------------


@dataclass
class ApplicationInput:
    phone: str
    education: str | None
    note: str | None
    cv: tuple[str, str, bytes] | None  # (file name, content type, bytes); None: reuse the last CV


def apply(conn: Connection, vacancy_id: uuid.UUID, student_id: uuid.UUID, full_name: str, email: str,
          data: ApplicationInput, now: datetime) -> uuid.UUID:
    live_vacancy(conn, vacancy_id, None)  # NotFound unless students can apply
    if conn.execute(select(vacancy_applications.c.application_id).where(
            vacancy_applications.c.vacancy_id == vacancy_id,
            vacancy_applications.c.student_user_id == student_id)).first():
        raise Conflict("You have already applied for this job")
    cv = data.cv or last_cv(conn, student_id, with_content=True)
    if cv is None:
        raise ValueError("Add your CV as a PDF")
    application_id = uuid.uuid4()
    conn.execute(insert(vacancy_applications).values(
        application_id=application_id, vacancy_id=vacancy_id, student_user_id=student_id, full_name=full_name,
        email=email, phone=data.phone, education=data.education, note=data.note, status="NEW",
        consent_at=now, applied_at=now, updated_at=now))
    name, content_type, content = cv
    conn.execute(insert(application_cvs).values(application_id=application_id, file_name=name,
                                                content_type=content_type, size_bytes=len(content), content=content))
    return application_id


def last_cv(conn: Connection, student_id: uuid.UUID, with_content: bool = False):
    """The CV of the student's newest application: (name, type, bytes), or (name, size) without content."""
    cols = [application_cvs.c.file_name, application_cvs.c.content_type, application_cvs.c.size_bytes]
    if with_content:
        cols.append(application_cvs.c.content)
    row = conn.execute(
        select(*cols).join(vacancy_applications,
                           vacancy_applications.c.application_id == application_cvs.c.application_id)
        .where(vacancy_applications.c.student_user_id == student_id)
        .order_by(vacancy_applications.c.applied_at.desc()).limit(1)
    ).first()
    if row is None:
        return None
    return (row.file_name, row.content_type, bytes(row.content)) if with_content else (row.file_name, row.size_bytes)


def my_applications(conn: Connection, student_id: uuid.UUID) -> dict:
    a, v = vacancy_applications.c, company_vacancies.c
    rows = conn.execute(
        select(a.application_id, a.vacancy_id, a.status, a.applied_at, a.phone, a.education,
               v.job_title, v.location, v.status.label("vacancy_status"), v.closing_date,
               companies.c.company_id, companies.c.name.label("company_name"), companies.c.verified,
               companies.c.rejected_at, application_cvs.c.file_name, application_cvs.c.size_bytes)
        .join(company_vacancies, v.vacancy_id == a.vacancy_id)
        .join(companies, companies.c.company_id == v.company_id)
        .outerjoin(application_cvs, application_cvs.c.application_id == a.application_id)
        .where(a.student_user_id == student_id).order_by(a.applied_at.desc())
    ).all()
    items = [{
        "application_id": r.application_id, "vacancy_id": r.vacancy_id, "status": r.status, "applied_at": r.applied_at,
        "title": r.job_title, "location": r.location, "company_id": r.company_id, "company_name": r.company_name,
        "job_open": vacancy_state(r.vacancy_status, r.closing_date, r) == "LIVE",
        "cv_file_name": r.file_name,
    } for r in rows]
    newest = rows[0] if rows else None
    return {
        "applications": items,
        "last_cv": {"file_name": newest.file_name, "size_bytes": newest.size_bytes} if newest and newest.file_name else None,
        "last_phone": newest.phone if newest else None,
        "last_education": newest.education if newest else None,
    }


def withdraw(conn: Connection, student_id: uuid.UUID, application_id: uuid.UUID) -> None:
    own = conn.execute(select(vacancy_applications.c.application_id).where(
        vacancy_applications.c.application_id == application_id,
        vacancy_applications.c.student_user_id == student_id)).first()
    if own is None:
        raise NotFound("No such application")
    conn.execute(delete(application_cvs).where(application_cvs.c.application_id == application_id))
    conn.execute(delete(vacancy_applications).where(vacancy_applications.c.application_id == application_id))


def _company_application_query(company_id: uuid.UUID):
    a, v = vacancy_applications.c, company_vacancies.c
    return (
        select(a.application_id, a.vacancy_id, a.student_user_id, a.full_name, a.email, a.phone, a.education, a.note, a.status,
               a.applied_at, a.updated_at, v.job_title, application_cvs.c.file_name, application_cvs.c.size_bytes)
        .join(company_vacancies, v.vacancy_id == a.vacancy_id)
        .outerjoin(application_cvs, application_cvs.c.application_id == a.application_id)
        .where(v.company_id == company_id)
    )


def _application_dict(r) -> dict:
    return {
        "application_id": r.application_id, "vacancy_id": r.vacancy_id, "job_title": r.job_title,
        "student_user_id": r.student_user_id,
        "full_name": r.full_name, "email": r.email, "phone": r.phone, "education": r.education, "note": r.note,
        "status": r.status, "applied_at": r.applied_at, "updated_at": r.updated_at,
        "cv_file_name": r.file_name, "cv_size_bytes": r.size_bytes,
    }


def company_applications(conn: Connection, company_id: uuid.UUID, vacancy_id: uuid.UUID | None = None,
                         status: str | None = None) -> list[dict]:
    query = _company_application_query(company_id)
    if vacancy_id:
        query = query.where(vacancy_applications.c.vacancy_id == vacancy_id)
    if status:
        query = query.where(vacancy_applications.c.status == status)
    return [_application_dict(r) for r in conn.execute(query.order_by(vacancy_applications.c.applied_at.desc())).all()]


def company_application(conn: Connection, company_id: uuid.UUID, application_id: uuid.UUID) -> dict:
    """One application. Reading it changes nothing: the portal marks it SEEN once the company has opened it."""
    row = conn.execute(_company_application_query(company_id)
                       .where(vacancy_applications.c.application_id == application_id)).first()
    if row is None:
        raise NotFound("No such application")
    return _application_dict(row)


def set_application_status(conn: Connection, company_id: uuid.UUID, application_id: uuid.UUID, status: str,
                           now: datetime) -> dict:
    """SEEN (opened), SHORTLISTED or NOT_SELECTED; the student sees each. SEEN never undoes a decision."""
    current = company_application(conn, company_id, application_id)
    if not (status == "SEEN" and current["status"] != "NEW"):
        conn.execute(update(vacancy_applications).where(vacancy_applications.c.application_id == application_id)
                     .values(status=status, updated_at=now))
    return company_application(conn, company_id, application_id)


def application_cv(conn: Connection, company_id: uuid.UUID, application_id: uuid.UUID) -> tuple[str, str, bytes]:
    row = conn.execute(
        select(application_cvs.c.file_name, application_cvs.c.content_type, application_cvs.c.content)
        .join(vacancy_applications, vacancy_applications.c.application_id == application_cvs.c.application_id)
        .join(company_vacancies, company_vacancies.c.vacancy_id == vacancy_applications.c.vacancy_id)
        .where(application_cvs.c.application_id == application_id, company_vacancies.c.company_id == company_id)
    ).first()
    if row is None:
        raise NotFound("No such CV")
    return row.file_name, row.content_type, bytes(row.content)


def company_counts(conn: Connection, company_id: uuid.UUID) -> dict:
    a = vacancy_applications.c
    rows = conn.execute(select(a.status, func.count()).join(company_vacancies, company_vacancies.c.vacancy_id == a.vacancy_id)
                        .where(company_vacancies.c.company_id == company_id).group_by(a.status)).all()
    by_status = dict(rows)
    return {"applicants": sum(by_status.values()), "new_applicants": by_status.get("NEW", 0)}


# --- SSKS candidates of company jobs ----------------------------------------------------------------------


def vacancy_proposals(conn: Connection, known: Known, client: SSKSClient | None,
                      vacancy_ids: list[uuid.UUID] | None = None) -> list[Proposal]:
    """The roles and skills SSKS doesn't know in the live jobs of verified companies (or only ``vacancy_ids``)."""
    query = (select(company_vacancies, companies.c.name.label("company_name"), companies.c.sector)
             .join(companies, companies.c.company_id == company_vacancies.c.company_id).where(_live_clause()))
    if vacancy_ids is not None:
        query = query.where(company_vacancies.c.vacancy_id.in_(vacancy_ids))
    rows = conn.execute(query).all()
    reqs = requirements_of(conn, [r.vacancy_id for r in rows])
    categories = {skill.name: skill.category for skill in lexicon().skills}
    proposals = []
    for r in rows:
        reference = f"job_market.company_vacancies:{r.vacancy_id}"
        where = f"a job post by a verified company on Skillaro ({r.company_name}, {r.sector or 'no sector'})"
        role = job_role(r.job_title, r.sector, r.role_name)
        mapping, match = role_mapping(role, known, client)
        # The candidate's suggested domain (a suggestion for the reviewer, not a fact), same order as the
        # vacancy's own profile: the role's verified SSKS domain, else the domain the company explicitly
        # picked in the job form, else its sector's (none for "Other"). Fixed 11 Dec 2026 (Salma's review):
        # this used to fall back to the sector alone, losing an explicit pick or a verified role domain.
        domain = vacancy_domain(mapping, r.sector, client, r.domain_id)
        domain_ids = (domain,) if domain else ()
        if mapping.status == "UNMAPPED" and match.match_type != NOT_LOOKED_UP.match_type and not is_vague(role):
            proposals.append(Proposal(ROLE, role, reference, f"Job role of {where}; title: {r.job_title}.",
                                      [str(r.vacancy_id)], match, domain_ids=domain_ids))
        skills = reqs[r.vacancy_id]["skills"]
        mappings = skill_mappings([s["name"] for s in skills], known, client)
        for skill in skills:
            mapping, match = mappings[skill["name"]]
            if mapping.status != "UNMAPPED" or match.match_type == NOT_LOOKED_UP.match_type:
                continue
            nature = "BEHAVIOURAL" if skill["skill_type"] == "BEHAVIOURAL" else "TECHNICAL"
            skill_type, nature = LEXICON_TYPES.get(categories.get(skill["name"], ""), ("OTHER_SKILL", nature))
            context = f"{skill['importance'].capitalize()} skill of {where}; job: {r.job_title}."
            proposals.append(Proposal(SKILL, skill["name"], reference, context, [str(r.vacancy_id)], match,
                                      skill_type, nature, domain_ids))
    return proposals


def propose_vacancy_candidates(engine: Engine, client: SSKSClient | None, now: datetime,
                               vacancy_ids: list[uuid.UUID] | None = None) -> Counter:
    """Send the live company jobs' unknown roles and skills to SSKS. Returns the count of each outcome."""
    if client is None:
        return Counter()
    with engine.connect() as conn:
        known = Known.load(conn)
        if not known.available:
            return Counter()
        proposals = vacancy_proposals(conn, known, client, vacancy_ids)
    return submit_proposals(engine, client, proposals, known, now)


def refresh_vacancy_profiles(engine: Engine, now: datetime, client: SSKSClient | None = None,
                             vacancy_ids: list[uuid.UUID] | None = None) -> int:
    """Write a new profile version for every job whose role or skill ids or domain changed (a new SSKS candidate,
    SSKS approved or rejected one, or SSKS's domain of the role). Returns how many were written."""
    written = 0
    with engine.begin() as conn:
        known = Known.load(conn)
        if not known.available:
            return 0
        query = select(company_vacancies, companies.c.sector).join(
            companies, companies.c.company_id == company_vacancies.c.company_id)
        if vacancy_ids is not None:
            query = query.where(company_vacancies.c.vacancy_id.in_(vacancy_ids))
        rows = conn.execute(query).all()
        reqs = requirements_of(conn, [r.vacancy_id for r in rows])
        current = _current_profile_ids(conn, [r.vacancy_id for r in rows])
        for r in rows:
            profile_id = current.get(r.vacancy_id)
            if profile_id is None:
                continue
            role, _ = role_mapping(job_role(r.job_title, r.sector, r.role_name), known, client)
            skills = reqs[r.vacancy_id]["skills"]
            mappings = skill_mappings([s["name"] for s in skills], known, client)
            stored = _stored_ids(conn, profile_id)
            new = {name: (m.canonical_id, m.candidate_id) for name, (m, _) in mappings.items()}
            domain = vacancy_domain(role, r.sector, client, r.domain_id)
            if stored == ((role.canonical_id, role.candidate_id, domain), new):
                continue
            conn.execute(update(company_vacancies).where(company_vacancies.c.vacancy_id == r.vacancy_id)
                         .values(role_id=role.canonical_id, candidate_role_id=role.candidate_id))
            item = reqs[r.vacancy_id]
            data = VacancyInput(
                title=r.job_title, career_level=r.career_level, employment_type=r.employment_type,
                location=r.location, closing_date=r.closing_date, apply_url=r.apply_url,
                description=r.description or "", status=r.status,
                skills=[(s["name"], s["skill_type"], s["importance"]) for s in skills],
                education=item["education"], minimum_years=item["minimum_years"],
                certifications=item["certifications"], role_name=r.role_name, domain_id=r.domain_id)
            _write_profile(conn, r.vacancy_id, data, role, r.sector, now, known, client)
            written += 1
    return written


def after_vacancy_change(engine: Engine, vacancy_ids: list[uuid.UUID]) -> None:
    """Run in the background after a job is saved or published, or its company verified (the company already has
    its answer): proposes the jobs' unknown roles and skills to SSKS and writes the candidate ids into a new
    profile version. Never fails: the hourly reconciliation catches up."""
    settings = load_settings()
    client = ssks()
    if client is None or not settings.ssks_submit_candidates:
        return
    try:
        now = utc_now()
        sent = propose_vacancy_candidates(engine, client, now, vacancy_ids)
        if sum(n for outcome, n in sent.items() if outcome != "unsent"):
            refresh_vacancy_profiles(engine, now, client, vacancy_ids)
    except SQLAlchemyError as exc:
        log.warning("SSKS candidates of company jobs not sent (%s); the hourly reconciliation tries again",
                    type(exc).__name__)


def company_vacancy_ids(conn: Connection, company_id: uuid.UUID) -> list[uuid.UUID]:
    return list(conn.execute(select(company_vacancies.c.vacancy_id)
                             .where(company_vacancies.c.company_id == company_id)).scalars())


def _current_profile_ids(conn: Connection, vacancy_ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    if not vacancy_ids:
        return {}
    rows = conn.execute(select(role_profiles.c.vacancy_id, role_profiles.c.profile_id, role_profiles.c.created_at)
                        .where(role_profiles.c.profile_type == "VACANCY", role_profiles.c.vacancy_id.in_(vacancy_ids),
                               role_profiles.c.profile_status != "ARCHIVED")).all()
    return {r.vacancy_id: r.profile_id for r in sorted(rows, key=lambda r: r.created_at)}


def _stored_ids(conn: Connection, profile_id: uuid.UUID) -> tuple:
    p = conn.execute(select(role_profiles.c.role_id, role_profiles.c.candidate_role_id, role_profiles.c.domain_id)
                     .where(role_profiles.c.profile_id == profile_id)).one()
    r = role_profile_requirements.c
    skills = {row.standard_name: (row.skill_id, row.candidate_skill_id) for row in conn.execute(
        select(r.standard_name, r.skill_id, r.candidate_skill_id).where(r.profile_id == profile_id))}
    return (p.role_id, p.candidate_role_id, p.domain_id), skills
