"""Company job posts: companies post jobs, an admin verifies each company, students apply on Skillaro.

Every endpoint needs a logged-in caller (Authorization: Bearer <token from the Auth Service>):

Company (role hr)
    GET/POST/PATCH /jobs/company                       the caller's company (POST creates it, waiting for an admin)
    GET  /jobs/company/job-form                        what the post form picks from: fields, levels, education
    GET  /jobs/company/roles?q=&domain_id=             SSKS roles of a field, or the roles matching a text
    GET  /jobs/company/skill-search?q=&domain_id=      skills matching a text (SSKS, Market Pulse, waiting names)
    GET  /jobs/company/market?role_id=|role_name=&career_level=   what employers ask for in that role
    GET  /jobs/company/skill-list                      skill names and education choices for the post form
    POST /jobs/company/skills                          find skills, education, years and certificates in a description
    GET/POST /jobs/company/vacancies                   the company's job posts / post a job (DRAFT or PUBLISHED)
    GET/PUT /jobs/company/vacancies/{id}               one job post / replace it
    PATCH /jobs/company/vacancies/{id}                 {status: PUBLISHED | CLOSED | DRAFT}
    GET  /jobs/company/applications                    applicants (?vacancy_id=&status=)
    GET  /jobs/company/applications/{id}               one applicant
    PATCH /jobs/company/applications/{id}              {status: SEEN (opened) | SHORTLISTED | NOT_SELECTED}
    GET  /jobs/company/applications/{id}/cv            the applicant's CV (PDF)
Admin (role admin)
    GET  /jobs/admin/companies                         every company and its status
    POST /jobs/admin/companies/{id}/verify | reject | reopen
    POST /jobs/admin/role-profiles/{id}/publish | unpublish   publish or unpublish a C01 profile version
Students (any logged-in user; applying needs role user)
    GET  /jobs/vacancies, /jobs/vacancies/{id}         live jobs from verified companies
    POST /jobs/vacancies/{id}/applications             apply (multipart: phone, education, note, consent, cv)
    GET  /jobs/applications                            my applications, and my last CV / phone / education
    DELETE /jobs/applications/{id}                     withdraw (deletes the application and its CV)

Needs SKILLBRIDGE_DATABASE_URL (the job_market tables) and SKILLBRIDGE_AUTH_URL; without them these answer 503.
The fields, roles and skills to pick from are SSKS's (app/companies/catalog.py, read with the company's token);
without SKILLBRIDGE_SSKS_URL the form still works with typed names.
After a job is saved or published, or its company verified, its unknown role and skills are proposed to SSKS in
the background (store.after_vacancy_change), so the answer never waits for SSKS's review queue.
"""

from __future__ import annotations

import re
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import PurePath
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine

from app.collectors.config import load_settings
from app.companies import catalog, store
from app.companies.auth import ADMIN, COMPANY, STUDENT, Caller, current_caller, require_role
from app.companies.market import role_market
from app.companies.skills import EDUCATION_OPTIONS, canonical_skill, detect
from app.database.candidates import NOT_FOUND, PENDING, ROLE, SKILL, UNSENT, Known, Mapping
from app.database.role_profiles import QUALIFICATION, SKILL_TYPE

router = APIRouter(prefix="/jobs", tags=["company job posts"])

SECTORS = ("IT", "HR", "Management", "Agriculture", "Other")
# The contract's career levels, as the form names them
LEVELS = {"INTERN": "Intern", "TRAINEE": "Trainee", "JUNIOR": "Junior", "MID_LEVEL": "Mid level",
          "SENIOR": "Senior", "LEAD": "Lead", "PRINCIPAL": "Principal", "EXECUTIVE": "Executive"}
CAREER_LEVELS = tuple(LEVELS)
WAITING = (UNSENT, PENDING, NOT_FOUND)  # C01 sent the name to SSKS (or will): waiting for review
WAITING_SECONDS = 60.0
FORM_WAIT = 20.0  # the form waits this long for SSKS's lists when there are none yet
SAVE_WAIT = 10.0  # saving a job waits this long for them (to keep the SSKS names it picked)
ROLE_ID = re.compile(r"^RL-\d{1,12}$")
EMPLOYMENT_TYPES = ("FULL_TIME", "PART_TIME", "CONTRACT", "INTERNSHIP")
APPLICATION_STATUSES = ("NEW", "SEEN", "SHORTLISTED", "NOT_SELECTED")
MAX_CV_BYTES = 2 * 1024 * 1024
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[a-z]{2,}$", re.IGNORECASE)
WEB = re.compile(r"^(https?://)?[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?(/\S*)?$", re.IGNORECASE)
PHONE = re.compile(r"^\+?[0-9][0-9 ()-]{6,18}[0-9]$")

# --- database ------------------------------------------------------------------------------------------

_engine: dict = {"url": None, "engine": None}
_engine_lock = threading.Lock()


def engine() -> Engine:
    url = load_settings().database_url
    if not url:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Company job posts need SKILLBRIDGE_DATABASE_URL")
    with _engine_lock:
        if _engine["url"] != url:
            _engine.update(url=url, engine=create_engine(url, pool_pre_ping=True))
        return _engine["engine"]


@contextmanager
def transaction() -> Iterator[Connection]:
    """One database transaction; the store's errors become HTTP answers."""
    try:
        with engine().begin() as conn:
            yield conn
    except store.NotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
    except store.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


def _company(conn: Connection, caller: Caller):
    require_role(caller, COMPANY)
    company = store.company_of_user(conn, caller.id)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Create your company profile first")
    return company


# --- models ----------------------------------------------------------------------------------------------


def _clean(value: str | None) -> str | None:
    value = " ".join((value or "").split())
    return value or None


class CompanyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    website: str | None = Field(default=None, max_length=200)
    sector: Literal[SECTORS]  # type: ignore[valid-type]
    city: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("Enter the company name")
        return value

    @field_validator("website")
    @classmethod
    def _website(cls, value: str | None) -> str | None:
        value = _clean(value)
        if value and not WEB.match(value):
            raise ValueError("Enter the company's web address, for example yourcompany.lk")
        return value

    @field_validator("city", "description")
    @classmethod
    def _text(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None


class CompanyPatch(CompanyIn):
    name: str | None = Field(default=None, min_length=2, max_length=120)  # type: ignore[assignment]
    sector: Literal[SECTORS] | None = None  # type: ignore[valid-type,assignment]


class CompanyOut(BaseModel):
    company_id: uuid.UUID
    name: str
    website: str | None
    sector: str | None
    city: str | None
    description: str | None
    contact_name: str | None
    contact_email: str | None
    status: str  # PENDING | VERIFIED | REJECTED
    created_at: datetime
    verified_at: datetime | None
    rejected_at: datetime | None
    published: int | None = None  # admin list: published jobs that haven't passed their closing date
    drafts: int | None = None
    applicants: int | None = None  # the company's own view
    new_applicants: int | None = None


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    importance: Literal["REQUIRED", "PREFERRED"] = "REQUIRED"
    skill_type: Literal["TECHNICAL", "BEHAVIOURAL"] | None = None  # for a skill that isn't in the skill list


class VacancyIn(BaseModel):
    title: str = Field(min_length=2, max_length=150)
    career_level: Literal[CAREER_LEVELS]  # type: ignore[valid-type]
    employment_type: Literal[EMPLOYMENT_TYPES]  # type: ignore[valid-type]
    location: str | None = Field(default=None, max_length=120)
    closing_date: date | None = None
    apply_url: str | None = Field(default=None, max_length=300)
    description: str = Field(default="", max_length=8000)
    status: Literal["DRAFT", "PUBLISHED"] = "DRAFT"
    skills: list[SkillIn] = Field(default_factory=list, max_length=40)
    education: str | None = None
    minimum_years: int | None = Field(default=None, ge=0, le=40)
    certifications: list[str] = Field(default_factory=list, max_length=10)
    # The role picked from SSKS's list (its SSKS name) or typed; None: C01 takes the role from the title
    role_name: str | None = Field(default=None, max_length=120)
    domain_id: str | None = Field(default=None, max_length=50, pattern=r"^DOM-[A-Z0-9_-]+$")  # the field

    @field_validator("title", "location", "role_name")
    @classmethod
    def _one_line(cls, value: str | None) -> str | None:
        return _clean(value)

    @field_validator("apply_url")
    @classmethod
    def _apply_url(cls, value: str | None) -> str | None:
        value = _clean(value)
        if not value:
            return None
        if EMAIL.match(value):
            return value
        if WEB.match(value):
            return value if value.lower().startswith(("http://", "https://")) else f"https://{value}"
        raise ValueError("Your own application page must be a web address or an email address. Or leave it empty.")

    @field_validator("education")
    @classmethod
    def _education(cls, value: str | None) -> str | None:
        if value and value not in EDUCATION_OPTIONS:
            raise ValueError(f"Education must be one of: {', '.join(EDUCATION_OPTIONS)}")
        return value or None

    @field_validator("certifications")
    @classmethod
    def _certificates(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(c for c in (_clean(v) for v in value) if c))[:10]


class CompanyInfo(BaseModel):
    company_id: uuid.UUID
    name: str
    sector: str | None
    city: str | None
    website: str | None


class SkillOut(BaseModel):
    name: str
    skill_type: str
    importance: str
    skill_id: str | None = None


class VacancyOut(BaseModel):
    vacancy_id: uuid.UUID
    title: str
    career_level: str | None
    employment_type: str | None
    location: str | None
    description: str
    closing_date: date | None
    apply_url: str | None  # for students: only after they applied
    status: str  # DRAFT | PUBLISHED | CLOSED
    state: str  # DRAFT | WAITING | HIDDEN | LIVE | EXPIRED | CLOSED
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    company: CompanyInfo
    required: list[str]
    preferred: list[str]
    skills: list[SkillOut]
    education: str | None
    minimum_years: int | None
    certifications: list[str]
    role_name: str  # the role the company picked or typed, else the one the title names
    role_id: str | None  # its SSKS id
    role_status: str  # VERIFIED (SSKS knows it) | CANDIDATE (waiting for SSKS's review) | UNMAPPED
    role_picked: bool  # False: posted before the company could pick a role (taken from the title)
    domain_id: str | None  # the field (SSKS domain)
    applicants: int | None = None
    new_applicants: int | None = None
    application_status: str | None = None  # the calling student's application, if any


class StatusIn(BaseModel):
    status: str


class DetectIn(BaseModel):
    title: str = Field(default="", max_length=150)
    description: str = Field(max_length=8000)


class DetectedSkillOut(BaseModel):
    name: str
    skill_type: str
    category: str
    importance: str
    in_skill_list: bool


class DetectOut(BaseModel):
    skills: list[DetectedSkillOut]
    education: str | None
    minimum_years: int | None
    certifications: list[str]


class SkillListOut(BaseModel):
    skills: list[dict]
    education_options: list[str]


class FieldOut(BaseModel):
    domain_id: str
    name: str
    roles: int  # SSKS roles in this field


class LevelOut(BaseModel):
    value: str
    label: str


class JobFormOut(BaseModel):
    fields: list[FieldOut]  # empty when SSKS's lists can't be read now
    suggested_field: str | None  # the field of the company's sector
    levels: list[LevelOut]
    education_options: list[str]
    lists: str  # SSKS's lists: ready | loading | unavailable


class RoleOption(BaseModel):
    role_id: str | None  # None: a name waiting for SSKS's review
    name: str
    also_called: str | None = None  # the other name the text matched
    domain_id: str | None = None  # the role's field in SSKS
    waiting: bool = False


class RolesOut(BaseModel):
    roles: list[RoleOption]
    exact: bool  # the text is a role's name or other name: nothing new to add
    lists: str


class SkillOption(BaseModel):
    skill_id: str | None  # None: not in SSKS (yet)
    name: str
    also_called: str | None = None
    skill_type: str  # TECHNICAL | BEHAVIOURAL
    in_field: bool  # SSKS links it to the field asked for
    waiting: bool = False  # waiting for SSKS's review


class SkillsOut(BaseModel):
    skills: list[SkillOption]
    exact: bool
    lists: str


class MarketSkill(BaseModel):
    name: str
    ads: int  # the ads asking for it
    share: float  # of the ads
    skill_type: str
    skill_id: str | None  # its SSKS id, as a job post gets it
    status: str  # VERIFIED | CANDIDATE | UNMAPPED


class MarketOut(BaseModel):
    role_name: str | None
    role_id: str | None
    levels: dict[str, int]  # career level → readable ads in the last window_days days
    career_level: str | None  # the level of the skills; None: all levels together
    ads: int
    window_days: int
    skills: list[MarketSkill]  # most asked first
    education: dict | None  # {label, ads}: what most ads ask for
    minimum_years: dict | None  # {years, ads}: the median of the ads that state years


class ApplicationOut(BaseModel):
    application_id: uuid.UUID
    vacancy_id: uuid.UUID
    # The applicant's Skillaro account id: C04 uses it to invite them to a scheduled AI interview
    student_user_id: uuid.UUID | None = None
    job_title: str
    full_name: str
    email: str
    phone: str
    education: str | None
    note: str | None
    status: str
    applied_at: datetime
    updated_at: datetime
    cv_file_name: str | None
    cv_size_bytes: int | None


class MyApplication(BaseModel):
    application_id: uuid.UUID
    vacancy_id: uuid.UUID
    status: str
    applied_at: datetime
    title: str
    location: str | None
    company_id: uuid.UUID
    company_name: str
    job_open: bool
    cv_file_name: str | None


class MyApplications(BaseModel):
    applications: list[MyApplication]
    last_cv: dict | None
    last_phone: str | None
    last_education: str | None


class ProfilePublicationOut(BaseModel):
    profile_id: uuid.UUID
    profile_type: Literal["ROLE", "VACANCY"]
    profile_version: str
    profile_status: Literal["DRAFT", "PUBLISHED", "ARCHIVED"]
    previous_status: Literal["DRAFT", "PUBLISHED", "ARCHIVED"]
    archived_sibling_count: int
    published_at: datetime | None = None


# --- company -------------------------------------------------------------------------------------------


@router.get("/company", response_model=CompanyOut)
def my_company(caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
        return {**store.company_dict(company), **store.company_counts(conn, company.company_id)}


@router.post("/company", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(body: CompanyIn, caller: Caller = Depends(current_caller)) -> dict:
    require_role(caller, COMPANY)
    with transaction() as conn:
        store.create_company(conn, caller.id, caller.full_name, caller.email, body.model_dump(), store.utc_now())
        return store.company_dict(store.company_of_user(conn, caller.id))


@router.patch("/company", response_model=CompanyOut)
def update_company(body: CompanyPatch, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
        store.update_company(conn, company, body.model_dump(exclude_unset=True))
        return store.company_dict(store.company_of_user(conn, caller.id))


@router.get("/company/job-form", response_model=JobFormOut)
def job_form(caller: Caller = Depends(current_caller)) -> dict:
    """What the post form picks from. Loads SSKS's lists first when C01 has none yet (a few seconds, once an
    hour at most), so the role and skill searches answer at once."""
    with transaction() as conn:
        company = _company(conn, caller)
    lists = catalog.lists(caller.token, FORM_WAIT)
    fields = [{"domain_id": d, "name": name, "roles": lists.role_count(d)}
              for d, name in lists.domains.items()] if lists else []
    suggested = store.sector_domain(company.sector)
    return {
        "fields": fields,
        "suggested_field": suggested if any(f["domain_id"] == suggested for f in fields) else None,
        "levels": [{"value": value, "label": label} for value, label in LEVELS.items()],
        "education_options": list(EDUCATION_OPTIONS),
        "lists": catalog.state(),
    }


@router.get("/company/roles", response_model=RolesOut)
def search_roles(q: str = Query(default="", max_length=80), domain_id: str | None = Query(default=None, max_length=50),
                 caller: Caller = Depends(current_caller)) -> dict:
    """Without q: every SSKS role of the field, by name. With q: the best matches by name or other name, the
    field's first, and role names waiting for SSKS's review."""
    require_role(caller, COMPANY)
    lists = catalog.lists(caller.token)
    text = " ".join(q.split())
    if not text:
        roles = [_role_option(e, None, domain_id) for e in lists.roles_in(domain_id)] if lists else []
        return {"roles": roles, "exact": False, "lists": catalog.state()}
    lists = lists or catalog.Catalog({}, [], [])
    hits = lists.search("roles", text, domain_id, _waiting(ROLE, lists), limit=20)
    return {"roles": [_role_option(h.entry, h.also_called, domain_id) for h in hits],
            "exact": any(h.exact for h in hits), "lists": catalog.state()}


@router.get("/company/skill-search", response_model=SkillsOut)
def search_skills(q: str = Query(default="", max_length=80), domain_id: str | None = Query(default=None, max_length=50),
                  caller: Caller = Depends(current_caller)) -> dict:
    """The skills matching q: SSKS's, Market Pulse's (C01's skill list) and names waiting for SSKS's review;
    one per SSKS id, the field's first."""
    require_role(caller, COMPANY)
    text = " ".join(q.split())
    if not text:
        return {"skills": [], "exact": False, "lists": catalog.state()}
    lists = catalog.lists(caller.token) or catalog.Catalog({}, [], [])
    hits = lists.search("skills", text, domain_id, [*_lexicon_entries(lists), *_waiting(SKILL, lists)], limit=40)
    options: list[dict] = []
    by_id: set[str] = set()
    by_name: dict[str, int] = {}
    for hit in hits:
        entry = hit.entry
        if entry.id in by_id:
            continue
        option = {"skill_id": entry.id, "name": entry.name, "also_called": hit.also_called,
                  "skill_type": "BEHAVIOURAL" if entry.nature == "BEHAVIOURAL" else "TECHNICAL",
                  "in_field": bool(domain_id) and domain_id in entry.domains, "waiting": entry.waiting}
        same_name = by_name.get(catalog.fold(entry.name))
        if same_name is not None:  # one name once: SSKS's skill if the first had no id
            if options[same_name]["skill_id"] is None and entry.id:
                options[same_name] = option
                by_id.add(entry.id)
            continue
        if entry.id:
            by_id.add(entry.id)
        by_name[catalog.fold(entry.name)] = len(options)
        options.append(option)
    return {"skills": options[:12], "exact": any(h.exact for h in hits), "lists": catalog.state()}


@router.get("/company/market", response_model=MarketOut)
def market(role_id: str | None = Query(default=None, max_length=50),
           role_name: str | None = Query(default=None, max_length=120),
           career_level: str | None = Query(default=None, max_length=30),
           caller: Caller = Depends(current_caller)) -> dict:
    """What employers ask for in a role (its SSKS id, or a name: SSKS's match or C01's candidate id) at a
    level: C01's ROLE profiles of the last 90 days. Skill ids are looked up as a job post's would be."""
    require_role(caller, COMPANY)
    if career_level is not None and career_level not in LEVELS:
        raise HTTPException(422, f"Level must be one of: {', '.join(LEVELS)}")
    if role_id is not None and not ROLE_ID.match(role_id):
        raise HTTPException(422, "Unknown role id")
    name = _clean(role_name)
    if not role_id and not name:
        raise HTTPException(422, "Pick a role first")
    client = store.ssks()
    with transaction() as conn:
        known = Known.load(conn)
        role = Mapping("VERIFIED", role_id) if role_id else store.role_mapping(name, known, client)[0]
        answer = role_market(conn, role, career_level)
    mappings = store.skill_mappings([s["name"] for s in answer["skills"]], known, client)
    for skill in answer["skills"]:
        mapping = mappings[skill["name"]][0]
        skill.update(skill_id=mapping.canonical_id, status=mapping.status)
    return {**answer, "role_name": name, "role_id": role.canonical_id}


def _role_option(entry: catalog.Entry, also_called: str | None, domain_id: str | None) -> dict:
    field = domain_id if domain_id in entry.domains else (entry.domains[0] if entry.domains else None)
    return {"role_id": entry.id, "name": entry.name, "also_called": also_called, "domain_id": field,
            "waiting": entry.waiting}


_waiting_names: dict = {"url": None, "at": float("-inf"), "rows": []}


def _waiting(kind: str, lists: catalog.Catalog) -> list[catalog.Entry]:
    """The role or skill names C01 sent (or will send) to SSKS that wait for review and SSKS doesn't know by
    another name yet. Read from job_market.ssks_candidates at most once a minute."""
    url, now = load_settings().database_url, time.monotonic()
    if _waiting_names["url"] != url or now - _waiting_names["at"] > WAITING_SECONDS:
        known = Known.load_from(engine())
        rows = [(r.entity_type, r.submitted_name) for r in known.rows.values() if r.status in WAITING]
        _waiting_names.update(url=url, at=now, rows=rows)
    list_kind = "roles" if kind == ROLE else "skills"
    return [catalog.Entry(None, name, waiting=True) for entity_type, name in _waiting_names["rows"]
            if entity_type == kind and not lists.knows(list_kind, name)]


def _lexicon_entries(lists: catalog.Catalog) -> list[catalog.Entry]:
    """C01's skill list (the names Market Pulse shows) with their SSKS ids, by name only: its aliases are
    words found in ads, not other names of the skill."""
    ids = store.skill_ids()
    entries = []
    for skill in store.lexicon().skills:
        if skill.category == QUALIFICATION:
            continue
        found = ids.get(skill.name) or ()  # its own match first, as a job post's requirement gets it
        ssks_entry = lists.skill(found[0]) if found else None
        nature = SKILL_TYPE.get(skill.category, "TECHNICAL")
        entries.append(catalog.Entry(found[0] if found else None, skill.name, (),
                                     ssks_entry.domains if ssks_entry else (), nature))
    return entries


@router.get("/company/skill-list", response_model=SkillListOut)
def skill_list(caller: Caller = Depends(current_caller)) -> dict:
    require_role(caller, COMPANY)
    skills = sorted(({"name": s.name, "skill_type": SKILL_TYPE.get(s.category, "TECHNICAL")}
                     for s in store.lexicon().skills if s.category != QUALIFICATION), key=lambda s: s["name"].casefold())
    return {"skills": skills, "education_options": list(EDUCATION_OPTIONS)}


@router.post("/company/skills", response_model=DetectOut)
def find_skills(body: DetectIn, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
    found = detect(body.title, body.description, company.sector, store.lexicon())
    return {"skills": [vars(s) for s in found.skills], "education": found.education,
            "minimum_years": found.minimum_years, "certifications": found.certifications}


@router.get("/company/vacancies", response_model=list[VacancyOut])
def my_vacancies(caller: Caller = Depends(current_caller)) -> list[dict]:
    with transaction() as conn:
        return store.company_vacancies_list(conn, _company(conn, caller))


@router.post("/company/vacancies", response_model=VacancyOut, status_code=status.HTTP_201_CREATED)
def post_vacancy(body: VacancyIn, background: BackgroundTasks, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
        data = _vacancy_input(body, catalog.lists(caller.token, SAVE_WAIT))
        vacancy_id = store.save_vacancy(conn, company, caller.id, data, store.utc_now())
        answer = store.company_vacancy(conn, company, vacancy_id)
    background.add_task(store.after_vacancy_change, engine(), [vacancy_id])
    return answer


@router.get("/company/vacancies/{vacancy_id}", response_model=VacancyOut)
def my_vacancy(vacancy_id: uuid.UUID, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        return store.company_vacancy(conn, _company(conn, caller), vacancy_id)


@router.put("/company/vacancies/{vacancy_id}", response_model=VacancyOut)
def replace_vacancy(vacancy_id: uuid.UUID, body: VacancyIn, background: BackgroundTasks,
                    caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
        data = _vacancy_input(body, catalog.lists(caller.token, SAVE_WAIT))
        current = store.company_vacancy(conn, company, vacancy_id)
        if current["status"] == "CLOSED" and data.status == "DRAFT":
            data.status = "CLOSED"  # editing a closed job keeps it closed
        store.save_vacancy(conn, company, caller.id, data, store.utc_now(), vacancy_id)
        answer = store.company_vacancy(conn, company, vacancy_id)
    background.add_task(store.after_vacancy_change, engine(), [vacancy_id])
    return answer


@router.patch("/company/vacancies/{vacancy_id}", response_model=VacancyOut)
def change_vacancy_status(vacancy_id: uuid.UUID, body: StatusIn, background: BackgroundTasks,
                          caller: Caller = Depends(current_caller)) -> dict:
    if body.status not in ("DRAFT", "PUBLISHED", "CLOSED"):
        raise HTTPException(422, "Status must be DRAFT, PUBLISHED or CLOSED")
    with transaction() as conn:
        company = _company(conn, caller)
        current = store.company_vacancy(conn, company, vacancy_id)
        if body.status == "PUBLISHED":
            _check_publishable(current["title"], current["description"], len(current["skills"]), current["closing_date"])
        store.set_vacancy_status(conn, company.company_id, vacancy_id, body.status, store.utc_now())
        answer = store.company_vacancy(conn, company, vacancy_id)
    if body.status == "PUBLISHED":
        background.add_task(store.after_vacancy_change, engine(), [vacancy_id])
    return answer


def _vacancy_input(body: VacancyIn, lists: catalog.Catalog | None = None) -> store.VacancyInput:
    """The job as the store saves it. A skill typed as one of C01's skill names (or their words) becomes that
    name; a skill picked from SSKS's list keeps SSKS's name. ``lists``: SSKS's lists, if C01 has them."""
    skills: dict[str, tuple[str, str, str]] = {}
    for item in body.skills:
        name, skill_type = _job_skill(item, lists)
        skills.setdefault(name.casefold(), (name, skill_type, item.importance))
    if body.domain_id and lists is not None and body.domain_id not in lists.domains:
        raise ValueError("Choose the field from the list")
    if body.status == "PUBLISHED":
        _check_publishable(body.title, body.description, len(skills), body.closing_date)
    return store.VacancyInput(
        title=body.title, career_level=body.career_level, employment_type=body.employment_type,
        location=body.location, closing_date=body.closing_date, apply_url=body.apply_url,
        description=body.description.strip(), status=body.status, skills=list(skills.values()),
        education=body.education, minimum_years=body.minimum_years, certifications=body.certifications,
        role_name=body.role_name, domain_id=body.domain_id,
    )


def _job_skill(item: SkillIn, lists: catalog.Catalog | None) -> tuple[str, str]:
    """(name, skill type) of a skill in a job post."""
    typed = " ".join(item.name.split())
    found = canonical_skill(typed, store.lexicon())
    if found is None:
        raise ValueError(f"{typed} is a qualification: choose it under Education or Certificates")
    name, skill_type, in_list = found
    if in_list and name.casefold() == typed.casefold():
        return name, skill_type  # one of C01's skill names
    in_ssks = lists.named("skills", typed) if lists is not None else None
    if in_ssks is not None:  # picked from SSKS's list: keep SSKS's skill, not a wider one of C01's
        entry, name = in_ssks
        return name, "BEHAVIOURAL" if entry.nature == "BEHAVIOURAL" else "TECHNICAL"
    return name, skill_type if in_list else (item.skill_type or skill_type)


def _check_publishable(title: str, description: str, skill_count: int, closing: date | None) -> None:
    if len((description or "").split()) < 5:
        raise ValueError("Write the job description before publishing")
    if skill_count == 0:
        raise ValueError("Add at least one skill before publishing, so students can see what you need")
    if closing is not None and closing < store.today():
        raise ValueError("The closing date has passed. Choose a later date to publish")


# --- the company's applicants --------------------------------------------------------------------------


@router.get("/company/applications", response_model=list[ApplicationOut])
def applicants(vacancy_id: uuid.UUID | None = None, status_filter: str | None = Query(default=None, alias="status"),
               caller: Caller = Depends(current_caller)) -> list[dict]:
    if status_filter and status_filter not in APPLICATION_STATUSES:
        raise HTTPException(422, "Unknown status")
    with transaction() as conn:
        company = _company(conn, caller)
        return store.company_applications(conn, company.company_id, vacancy_id, status_filter)


@router.get("/company/applications/{application_id}", response_model=ApplicationOut)
def applicant(application_id: uuid.UUID, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        company = _company(conn, caller)
        return store.company_application(conn, company.company_id, application_id)


@router.patch("/company/applications/{application_id}", response_model=ApplicationOut)
def change_applicant_status(application_id: uuid.UUID, body: StatusIn, caller: Caller = Depends(current_caller)) -> dict:
    if body.status not in ("SEEN", "SHORTLISTED", "NOT_SELECTED"):
        raise HTTPException(422, "Status must be SEEN, SHORTLISTED or NOT_SELECTED")
    with transaction() as conn:
        company = _company(conn, caller)
        return store.set_application_status(conn, company.company_id, application_id, body.status, store.utc_now())


@router.get("/company/applications/{application_id}/cv")
def applicant_cv(application_id: uuid.UUID, caller: Caller = Depends(current_caller)) -> Response:
    with transaction() as conn:
        company = _company(conn, caller)
        name, content_type, content = store.application_cv(conn, company.company_id, application_id)
    safe = re.sub(r'[^A-Za-z0-9._ -]', "_", name)
    return Response(content, media_type=content_type,
                    headers={"Content-Disposition": f'inline; filename="{safe}"', "Cache-Control": "private, no-store"})


# --- admin -----------------------------------------------------------------------------------------------


@router.get("/admin/companies", response_model=list[CompanyOut])
def admin_companies(caller: Caller = Depends(current_caller)) -> list[dict]:
    require_role(caller, ADMIN)
    with transaction() as conn:
        return store.all_companies(conn)


@router.post("/admin/companies/{company_id}/{action}", response_model=CompanyOut)
def review_company(company_id: uuid.UUID, action: Literal["verify", "reject", "reopen"], background: BackgroundTasks,
                   caller: Caller = Depends(current_caller)) -> dict:
    require_role(caller, ADMIN)
    with transaction() as conn:
        store.review_company(conn, company_id, action, caller.id, store.utc_now())
        answer = next(c for c in store.all_companies(conn) if c["company_id"] == company_id)
        vacancy_ids = store.company_vacancy_ids(conn, company_id)
    if action == "verify" and vacancy_ids:
        background.add_task(store.after_vacancy_change, engine(), vacancy_ids)
    return answer


@router.post("/admin/role-profiles/{profile_id}/{action}", response_model=ProfilePublicationOut)
def set_role_profile_publication(
    profile_id: uuid.UUID,
    action: Literal["publish", "unpublish"],
    caller: Caller = Depends(current_caller),
) -> dict:
    require_role(caller, ADMIN)
    with transaction() as conn:
        return store.set_role_profile_publication(conn, profile_id, action == "publish", store.utc_now())


# --- students ----------------------------------------------------------------------------------------------


def _for_student(item: dict) -> dict:
    """Students see a company's own application page only after they applied on Skillaro."""
    return item if item.get("application_status") else {**item, "apply_url": None}


@router.get("/vacancies", response_model=list[VacancyOut])
def vacancies(caller: Caller = Depends(current_caller)) -> list[dict]:
    with transaction() as conn:
        return [_for_student(v) for v in store.live_vacancies(conn, caller.id)]


@router.get("/vacancies/{vacancy_id}", response_model=VacancyOut)
def vacancy(vacancy_id: uuid.UUID, caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        return _for_student(store.live_vacancy(conn, vacancy_id, caller.id))


@router.post("/vacancies/{vacancy_id}/applications", response_model=MyApplication, status_code=status.HTTP_201_CREATED)
def apply(
    vacancy_id: uuid.UUID,
    phone: str = Form(max_length=40),
    consent: bool = Form(),
    education: str | None = Form(default=None, max_length=300),
    note: str | None = Form(default=None, max_length=1000),
    cv: UploadFile | None = File(default=None),
    caller: Caller = Depends(current_caller),
) -> dict:
    require_role(caller, STUDENT)
    if not consent:
        raise HTTPException(422, "Agree to share your details with the company first")
    phone = " ".join(phone.split())
    if not PHONE.match(phone):
        raise HTTPException(422, "Enter a phone number, for example 077 123 4567")
    file = None
    if cv is not None and cv.filename:
        content = cv.file.read(MAX_CV_BYTES + 1)
        if len(content) > MAX_CV_BYTES:
            raise HTTPException(413, "Your CV must be 2 MB or smaller")
        if not content.startswith(b"%PDF-"):
            raise HTTPException(422, "Your CV must be a PDF file")
        file = (PurePath(cv.filename).name[-120:] or "CV.pdf", "application/pdf", content)
    data = store.ApplicationInput(phone=phone, education=_clean(education), note=(note or "").strip() or None, cv=file)
    with transaction() as conn:
        application_id = store.apply(conn, vacancy_id, caller.id, caller.full_name, caller.email, data, store.utc_now())
        mine = store.my_applications(conn, caller.id)["applications"]
    return next(a for a in mine if a["application_id"] == application_id)


@router.get("/applications", response_model=MyApplications)
def my_applications(caller: Caller = Depends(current_caller)) -> dict:
    with transaction() as conn:
        return store.my_applications(conn, caller.id)


@router.delete("/applications/{application_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw(application_id: uuid.UUID, caller: Caller = Depends(current_caller)) -> Response:
    with transaction() as conn:
        store.withdraw(conn, caller.id, application_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
