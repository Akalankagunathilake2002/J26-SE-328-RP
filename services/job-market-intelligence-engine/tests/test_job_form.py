"""The company job form (7 Dec 2026): fields, roles and skills from SSKS's lists (app/companies/catalog.py), what
employers ask for in a role (app/companies/market.py), and the role and field a company picks.

Runs on a temporary SQLite database with a fake SSKS (tests/fake_ssks.py); the Auth Service is replaced by a
fixed set of tokens.
"""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, insert, select

from app.companies import api, auth, catalog, store
from app.companies.auth import Caller
from app.database.candidates import ssks_candidates
from app.database.companies import company_vacancies
from app.database.contract import (
    metadata,
    role_profile_education,
    role_profile_experience,
    role_profile_requirements,
    role_profiles,
)
from app.integrations.ssks import SSKSClient
from app.main import app
from app.processing.ssks_candidates import reconcile
from fake_ssks import CATALOG, FakeSSKS

PEOPLE = {
    "hr": Caller(uuid.uuid4(), "Ishara Fernando", "hr@nuwaradigital.example", "hr"),
    "student": Caller(uuid.uuid4(), "Sachini Wijesinghe", "sachini.w@student.example", "user"),
    "admin": Caller(uuid.uuid4(), "Admin", "admin@skillaro.example", "admin"),
}
COMPANY = {"name": "Nuwara Digital Labs", "website": "nuwaradigital.example", "sector": "IT", "city": "Kandy"}
DESCRIPTION = "We are looking for a senior engineer to build and run our payment services in Java."
NOW = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)


@pytest.fixture
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'jobs.db'}"
    engine = create_engine(url)
    metadata.create_all(engine)
    monkeypatch.setenv("SKILLBRIDGE_DATABASE_URL", url)
    monkeypatch.setenv("SKILLBRIDGE_AUTH_URL", "http://auth.test/auth")
    monkeypatch.setenv("SKILLBRIDGE_SSKS_URL", "")
    monkeypatch.setattr(auth, "caller_from_token", lambda token, url: PEOPLE.get(token))
    store._shared["ids"] = None
    catalog.clear()
    api._waiting_names.update(url=None)
    yield engine
    catalog.clear()


@pytest.fixture
def ssks(db, monkeypatch):
    fake = FakeSSKS(lists=CATALOG)
    client = SSKSClient("http://ssks.test/ssks", session=fake, service_key="k" * 40, retry_wait=0)

    def shared():
        client.reachable = None
        return client

    monkeypatch.setenv("SKILLBRIDGE_SSKS_URL", "http://ssks.test/ssks")
    monkeypatch.setattr(store, "ssks", shared)
    monkeypatch.setattr(catalog, "http", fake)
    return fake


@pytest.fixture
def client(db):
    return TestClient(app)


def as_(who):
    return {"Authorization": f"Bearer {who}"}


def make_company(client, verify=False):
    assert client.post("/jobs/company", json=COMPANY, headers=as_("hr")).status_code == 201
    if verify:
        verify_company(client)


def verify_company(client):
    company_id = client.get("/jobs/company", headers=as_("hr")).json()["company_id"]
    assert client.post(f"/jobs/admin/companies/{company_id}/verify", headers=as_("admin")).status_code == 200


def job(**changes):
    body = {
        "title": "Senior Software Engineer – Payments", "career_level": "SENIOR", "employment_type": "FULL_TIME",
        "location": "Colombo 03", "closing_date": str(date.today() + timedelta(days=30)), "apply_url": None,
        "description": DESCRIPTION, "status": "PUBLISHED",
        "skills": [{"name": "Java", "importance": "REQUIRED"}, {"name": "Spring Framework", "importance": "REQUIRED"},
                   {"name": "Docker", "importance": "PREFERRED"}],
        "education": "Bachelor's degree", "minimum_years": 4, "certifications": [],
        "role_name": "Software Developers", "domain_id": "DOM-IT",
    }
    return {**body, **changes}


def post(client, **changes):
    posted = client.post("/jobs/company/vacancies", json=job(**changes), headers=as_("hr"))
    assert posted.status_code == 201, posted.text
    return posted.json()


def current_profile(db, vacancy_id):
    with db.connect() as conn:
        profile = conn.execute(select(role_profiles).where(role_profiles.c.vacancy_id == uuid.UUID(vacancy_id),
                                                           role_profiles.c.profile_status != "ARCHIVED")).one()
        reqs = conn.execute(select(role_profile_requirements)
                            .where(role_profile_requirements.c.profile_id == profile.profile_id)).mappings().all()
        vacancy = conn.execute(select(company_vacancies)
                               .where(company_vacancies.c.vacancy_id == uuid.UUID(vacancy_id))).one()
    return profile, {r["standard_name"]: r for r in reqs}, vacancy


def waiting(db, entity_type, name, status="PENDING"):
    """A name C01 sent to SSKS that waits for review."""
    with db.begin() as conn:
        conn.execute(insert(ssks_candidates).values(
            entity_type=entity_type, normalized_name=name.casefold(), submitted_name=name, status=status,
            candidate_entity_id=uuid.uuid4(), first_seen_at=NOW, updated_at=NOW))


# --- the form's lists ------------------------------------------------------------------------------------------


def test_the_form_gets_ssks_fields_all_levels_and_the_companys_field(client, ssks):
    make_company(client)

    form = client.get("/jobs/company/job-form", headers=as_("hr")).json()

    assert form["fields"] == [
        {"domain_id": "DOM-AGR", "name": "Agriculture", "roles": 0},
        {"domain_id": "DOM-BUS", "name": "Business", "roles": 1},
        {"domain_id": "DOM-HR", "name": "Human Resources", "roles": 1},
        {"domain_id": "DOM-IT", "name": "Information Technology", "roles": 3},
    ]
    assert form["suggested_field"] == "DOM-IT"  # the company's sector is IT
    assert [level["value"] for level in form["levels"]] == [
        "INTERN", "TRAINEE", "JUNIOR", "MID_LEVEL", "SENIOR", "LEAD", "PRINCIPAL", "EXECUTIVE"]
    assert form["lists"] == "ready"
    # read as the company (its token), never with C01's service key: SSKS refuses services here
    assert ssks.headers == {"Authorization": "Bearer hr"}


def test_roles_of_a_field_and_by_another_name(client, ssks):
    make_company(client)

    in_it = client.get("/jobs/company/roles", params={"domain_id": "DOM-IT"}, headers=as_("hr")).json()
    found = client.get("/jobs/company/roles", params={"q": "software engineer", "domain_id": "DOM-IT"},
                       headers=as_("hr")).json()
    hr = client.get("/jobs/company/roles", params={"q": "hr", "domain_id": "DOM-IT"}, headers=as_("hr")).json()

    assert [r["name"] for r in in_it["roles"]] == ["Network Administrator", "Robotics Software Engineer",
                                                   "Software Developers"]
    assert [(r["name"], r["also_called"]) for r in found["roles"]] == [
        ("Software Developers", "Software Engineer"), ("Robotics Software Engineer", None)]
    assert found["exact"] is True
    assert hr["roles"][0] == {"role_id": "RL-000018", "name": "human resources manager", "also_called": "HR Manager",
                              "domain_id": "DOM-HR", "waiting": False}  # another field's role is found too


def test_role_names_waiting_for_review_are_found_too(client, db, ssks):
    make_company(client)
    waiting(db, "ROLE", "Growth Hacker")
    waiting(db, "ROLE", "Software Engineer")  # SSKS knows it by now (another name of Software Developers)

    growth = client.get("/jobs/company/roles", params={"q": "growth"}, headers=as_("hr")).json()
    software = client.get("/jobs/company/roles", params={"q": "software eng"}, headers=as_("hr")).json()

    assert growth["roles"] == [{"role_id": None, "name": "Growth Hacker", "also_called": None, "domain_id": None,
                                "waiting": True}]
    assert not any(r["waiting"] for r in software["roles"])


def test_skills_from_ssks_market_pulse_and_waiting_names(client, db, ssks):
    make_company(client)
    waiting(db, "SKILL", "Payment gateways")

    sql = client.get("/jobs/company/skill-search", params={"q": "sql"}, headers=as_("hr")).json()
    spring = client.get("/jobs/company/skill-search", params={"q": "spring", "domain_id": "DOM-IT"},
                        headers=as_("hr")).json()
    payment = client.get("/jobs/company/skill-search", params={"q": "payment gateways"}, headers=as_("hr")).json()

    # Market Pulse's "SQL" and SSKS's "Structured query language SQL" are one skill: shown once, the closer name
    assert (sql["skills"][0]["name"], sql["skills"][0]["skill_id"]) == ("SQL", "SK-000919")
    assert "Structured query language SQL" not in [s["name"] for s in sql["skills"]]
    assert "Microsoft SQL Server" in [s["name"] for s in sql["skills"]]  # a word starting with the text
    assert sql["exact"] is True
    names = [s["name"] for s in spring["skills"]]
    assert names[:2] == ["Spring Boot", "Spring Framework"] and names[-1] == "spring cleaning"  # the field's first
    assert names.count("Spring Boot") == 1  # C01's "Spring Boot" is SSKS's, not Spring Framework (its alias)
    assert [s["skill_id"] for s in spring["skills"][:2]] == ["SK-001632", "SK-001239"]
    assert spring["skills"][0]["in_field"] is True and spring["exact"] is False
    assert payment["skills"] == [{"skill_id": None, "name": "Payment gateways", "also_called": None,
                                  "skill_type": "TECHNICAL", "in_field": False, "waiting": True}]
    assert payment["exact"] is True  # already sent to SSKS: nothing new to add


def test_only_companies_use_the_form_lists(client, ssks):
    assert client.get("/jobs/company/roles", headers=as_("student")).status_code == 403
    assert client.get("/jobs/company/skill-search", params={"q": "java"}, headers=as_("student")).status_code == 403
    assert client.get("/jobs/company/market", params={"role_id": "RL-000030"},
                      headers=as_("student")).status_code == 403


def test_without_ssks_the_form_still_works_with_typed_names(client, db):
    make_company(client)  # SKILLBRIDGE_SSKS_URL is empty

    form = client.get("/jobs/company/job-form", headers=as_("hr")).json()
    roles = client.get("/jobs/company/roles", params={"q": "software"}, headers=as_("hr")).json()
    body = post(client, role_name="Payments Engineer", domain_id=None)

    assert (form["fields"], form["suggested_field"], form["lists"]) == ([], None, "unavailable")
    assert roles["roles"] == []
    assert (body["role_name"], body["role_status"], body["domain_id"]) == ("Payments Engineer", "UNMAPPED", "DOM-IT")


def test_when_ssks_refuses_the_lists_jobs_can_still_be_posted(client, db, ssks):
    ssks.refuse_lists = True
    make_company(client)

    form = client.get("/jobs/company/job-form", headers=as_("hr")).json()
    body = post(client)

    assert (form["fields"], form["lists"]) == ([], "unavailable")
    assert (body["role_id"], body["role_status"]) == ("RL-000030", "VERIFIED")  # SSKS's name lookup still works


# --- loading and searching the lists ------------------------------------------------------------------------------


def test_lists_are_read_page_by_page(ssks, monkeypatch):
    monkeypatch.setattr(catalog, "PAGE", 2)

    lists = catalog.load("http://ssks.test/ssks", "hr")

    assert len(lists.roles) == len(CATALOG["roles"]) and len(lists.skills) == len(CATALOG["skills"])
    developers = next(r for r in lists.roles if r.id == "RL-000030")
    assert (developers.aliases, developers.domains) == (("Software Developer", "Software Engineer"), ("DOM-IT",))
    assert lists.named("skills", "ms excel")[1] == "MS Excel"


def test_old_lists_are_served_while_new_ones_load(client, ssks):
    first = catalog.lists("hr")
    first.loaded_at -= catalog.KEEP_SECONDS + 1
    ssks.lists = {**CATALOG, "roles": {**CATALOG["roles"], "RL-000090": ("Data Engineer", [], ["DOM-IT"])}}

    assert catalog.lists("hr") is first  # at once, while the new lists load
    with catalog._cond:
        catalog._cond.wait_for(lambda: not catalog._state["loading"], timeout=5)
    assert any(r.name == "Data Engineer" for r in catalog.lists("hr").roles)


def test_search_puts_whole_names_first_then_starts_then_words():
    lists = catalog.Catalog({}, [], [catalog.Entry(f"SK-{i}", name, aliases) for i, (name, aliases) in enumerate([
        ("Enterprise JavaBeans", ()), ("JavaScript", ()), ("Core Java", ()), ("Java", ()),
        ("Jakarta EE", ("Java EE",)), ("Kotlin", ()),
    ])])

    hits = lists.search("skills", "JAVA")

    assert [(h.entry.name, h.also_called) for h in hits] == [
        ("Java", None), ("JavaScript", None), ("Jakarta EE", "Java EE"), ("Core Java", None),
        ("Enterprise JavaBeans", None)]
    assert [h.exact for h in hits] == [True, False, False, False, False]
    assert catalog.fold(" C#,  .NET / Node.js ") == "c# .net node.js"


# --- what employers ask for --------------------------------------------------------------------------------------


def role_profile(db, level, ads, skills, role_id="RL-000030", candidate_role_id=None, status="PUBLISHED",
                 education=None, years=None, created_at=NOW):
    """A ROLE profile as C01's publish writes it: skills are (name, ads, skill type, stored SSKS id)."""
    profile_id = uuid.uuid4()
    with db.begin() as conn:
        conn.execute(insert(role_profiles).values(
            profile_id=profile_id, profile_type="ROLE", vacancy_id=None, role_id=role_id,
            candidate_role_id=candidate_role_id, primary_observed_title="Software Engineer",
            observed_titles=["Software Engineer"], mapping_status="VERIFIED" if role_id else "CANDIDATE",
            profile_status=status, profile_version=created_at.date().isoformat(), career_level=level,
            domain_id="DOM-IT", sector="IT", job_posting_count=ads, ads_with_text=ads, observation_period_from=None,
            observation_period_to=None, published_at=created_at, created_at=created_at))
        for name, n, skill_type, stored_id in skills:
            conn.execute(insert(role_profile_requirements).values(
                requirement_id=uuid.uuid4(), profile_id=profile_id, skill_id=stored_id, candidate_skill_id=None,
                standard_name=name, primary_observed_term=name, observed_terms=[name],
                mapping_status="VERIFIED" if stored_id else "UNMAPPED", skill_type=skill_type, importance=None,
                demand_weight=round(n / ads, 4), demand_frequency=round(n / ads, 4), job_ads_containing_skill=n,
                required_proficiency_level=None, required_proficiency_score=None))
        if education:
            conn.execute(insert(role_profile_education).values(
                education_req_id=uuid.uuid4(), profile_id=profile_id, qualification_level=education[0],
                accepted_fields=None, completion_requirement=education[1], is_mandatory=None, job_ads_count=education[2]))
        if years:
            conn.execute(insert(role_profile_experience).values(
                experience_req_id=uuid.uuid4(), profile_id=profile_id, minimum_years=years[0],
                relevant_experience_required=None, accepted_experience_types=None, job_ads_count=years[1]))
    return profile_id


@pytest.fixture
def market_data(db):
    role_profile(db, "SENIOR", 4, [("SQL", 3, "TECHNICAL", "SK-000499"), ("Git", 2, "TECHNICAL", "SK-000827"),
                                   ("Communication", 2, "BEHAVIOURAL", "SK-000722"), ("Java", 1, "TECHNICAL", None)],
                 education=("SLQF_5", "COMPLETED", 3), years=(5.0, 2))
    role_profile(db, "JUNIOR", 2, [("Git", 2, "TECHNICAL", "SK-000827"), ("Python", 1, "TECHNICAL", None)],
                 education=("SLQF_3", "COMPLETED", 1), years=(1.0, 2))
    role_profile(db, "SENIOR", 9, [("COBOL", 9, "TECHNICAL", None)], status="ARCHIVED",
                 created_at=NOW - timedelta(days=30))
    role_profile(db, "LEAD", 1, [("Fortran", 1, "TECHNICAL", None)], role_id="RL-000059")  # another role


def test_market_shows_what_employers_ask_for_at_a_level(client, ssks, market_data):
    make_company(client)

    senior = client.get("/jobs/company/market", params={"role_id": "RL-000030", "career_level": "SENIOR"},
                        headers=as_("hr")).json()

    assert (senior["levels"], senior["career_level"], senior["ads"], senior["window_days"]) == (
        {"SENIOR": 4, "JUNIOR": 2}, "SENIOR", 4, 90)
    assert [(s["name"], s["ads"], s["share"]) for s in senior["skills"]] == [
        ("SQL", 3, 0.75), ("Communication", 2, 0.5), ("Git", 2, 0.5), ("Java", 1, 0.25)]
    # the SSKS ids a job post would get now, not the ones stored when the profile was written
    ids = {s["name"]: (s["skill_id"], s["status"]) for s in senior["skills"]}
    assert ids["SQL"] == ("SK-000919", "VERIFIED") and ids["Git"] == ("SK-001189", "VERIFIED")
    assert ids["Java"] == (None, "UNMAPPED")
    assert senior["education"] == {"label": "Bachelor's degree", "ads": 3}
    assert senior["minimum_years"] == {"years": 5.0, "ads": 2}


def test_a_level_without_ads_shows_all_levels_together(client, ssks, market_data):
    make_company(client)

    lead = client.get("/jobs/company/market", params={"role_id": "RL-000030", "career_level": "LEAD"},
                      headers=as_("hr")).json()

    assert (lead["career_level"], lead["ads"]) == (None, 6)
    assert [(s["name"], s["ads"]) for s in lead["skills"]] == [
        ("Git", 4), ("SQL", 3), ("Communication", 2), ("Java", 1), ("Python", 1)]
    assert lead["education"] == {"label": "Bachelor's degree", "ads": 3}
    assert lead["minimum_years"] is None  # years differ too much between levels to add up


def test_market_by_role_name_or_a_role_waiting_for_review(client, db, ssks, market_data):
    make_company(client)
    waiting(db, "ROLE", "Growth Hacker")
    with db.connect() as conn:
        candidate_id = conn.execute(select(ssks_candidates.c.candidate_entity_id)).scalar()
    role_profile(db, "JUNIOR", 3, [("Figma", 3, "TECHNICAL", None)], role_id=None, candidate_role_id=candidate_id)

    by_name = client.get("/jobs/company/market", params={"role_name": "Software Engineer"}, headers=as_("hr")).json()
    by_candidate = client.get("/jobs/company/market", params={"role_name": "Growth Hacker"},
                              headers=as_("hr")).json()
    unknown = client.get("/jobs/company/market", params={"role_name": "Payments Engineer"}, headers=as_("hr")).json()

    assert (by_name["role_id"], by_name["ads"]) == ("RL-000030", 6)  # SSKS's other name of Software Developers
    assert (by_candidate["role_id"], by_candidate["levels"], by_candidate["skills"][0]["name"]) == (
        None, {"JUNIOR": 3}, "Figma")
    assert (unknown["levels"], unknown["ads"], unknown["skills"]) == ({}, 0, [])
    assert client.get("/jobs/company/market", headers=as_("hr")).status_code == 422
    assert client.get("/jobs/company/market", params={"role_id": "RL-000030", "career_level": "BOSS"},
                      headers=as_("hr")).status_code == 422


# --- saving the picked role and field ------------------------------------------------------------------------------


def test_a_job_keeps_the_picked_role_field_and_ssks_skills(client, db, ssks):
    make_company(client)
    client.get("/jobs/company/job-form", headers=as_("hr"))  # the form loads SSKS's lists

    body = post(client)

    assert (body["role_name"], body["role_id"], body["role_status"], body["role_picked"], body["domain_id"]) == (
        "Software Developers", "RL-000030", "VERIFIED", True, "DOM-IT")
    profile, reqs, vacancy = current_profile(db, body["vacancy_id"])
    assert (profile.role_id, profile.mapping_status, profile.domain_id, profile.career_level) == (
        "RL-000030", "VERIFIED", "DOM-IT", "SENIOR")
    assert (vacancy.role_name, vacancy.domain_id) == ("Software Developers", "DOM-IT")
    # SSKS's own skills stay as picked, not C01's wider "Docker & Kubernetes" or "Spring Boot"
    assert {name: r["skill_id"] for name, r in reqs.items()} == {
        "Java": None, "Spring Framework": "SK-001239", "Docker": "SK-001300"}


def test_two_names_of_one_skill_are_one_requirement(client, db, ssks):
    make_company(client)
    client.get("/jobs/company/job-form", headers=as_("hr"))

    body = post(client, skills=[{"name": "Structured query language SQL", "importance": "PREFERRED"},
                                {"name": "SQL", "importance": "REQUIRED"}])

    _, reqs, _ = current_profile(db, body["vacancy_id"])
    assert {name: (r["skill_id"], r["importance"]) for name, r in reqs.items()} == {"SQL": ("SK-000919", "REQUIRED")}


def test_a_typed_role_waits_for_review_in_the_picked_field(client, db, ssks):
    make_company(client)  # an IT company
    vacancy_id = post(client, role_name="Payments Engineer", domain_id="DOM-BUS")["vacancy_id"]

    profile, _, vacancy = current_profile(db, vacancy_id)
    assert (profile.mapping_status, profile.domain_id, vacancy.role_name) == ("UNMAPPED", "DOM-BUS", "Payments Engineer")
    assert ssks.sent() == []  # not before an admin verifies the company

    verify_company(client)
    roles = [b["submitted_name"] for b in ssks.sent() if b["entity_type"] == "ROLE"]
    assert roles == ["Payments Engineer"]  # the typed role, not one taken from the title
    profile, _, _ = current_profile(db, vacancy_id)
    assert (profile.mapping_status, profile.domain_id) == ("CANDIDATE", "DOM-BUS")  # the picked field stays

    ssks.decide("Payments Engineer", "NEW_CANONICAL", "RL-000099", "Payments Engineer", entity_type="ROLE")
    ssks.domains["RL-000099"] = ["DOM-IT"]
    reconcile(db, store.ssks(), store.utc_now())
    assert store.refresh_vacancy_profiles(db, store.utc_now(), store.ssks()) == 1
    profile, _, vacancy = current_profile(db, vacancy_id)
    assert (profile.mapping_status, profile.role_id, profile.domain_id, vacancy.role_id) == (
        "VERIFIED", "RL-000099", "DOM-IT", "RL-000099")  # approved: SSKS's field for the role
    assert store.refresh_vacancy_profiles(db, store.utc_now(), store.ssks()) == 0


def test_jobs_posted_before_take_their_role_from_the_title(client, db, ssks):
    make_company(client)

    body = post(client, role_name=None, domain_id=None)

    assert (body["role_name"], body["role_id"], body["role_picked"], body["domain_id"]) == (
        "Software Engineer / Developer", "RL-000030", False, "DOM-IT")


def test_every_level_and_only_ssks_fields(client, ssks):
    make_company(client)
    client.get("/jobs/company/job-form", headers=as_("hr"))

    assert post(client, career_level="EXECUTIVE")["career_level"] == "EXECUTIVE"
    assert post(client, career_level="PRINCIPAL")["career_level"] == "PRINCIPAL"
    wrong = client.post("/jobs/company/vacancies", json=job(domain_id="DOM-SPACE"), headers=as_("hr"))
    assert (wrong.status_code, wrong.json()["detail"]) == (422, "Choose the field from the list")
