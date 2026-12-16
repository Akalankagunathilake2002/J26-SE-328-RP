"""Job roles, skill extraction and the skill profile, using the real config files. No network."""

import json
import re

import pytest
import yaml

from app.collectors.models import EXPIRED, JobAd
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.processing.roles import DEFAULT_TAXONOMY, RoleMatch, RoleTaxonomy
from app.processing.skills import (
    BANNER_ONLY,
    CATEGORIES,
    DEFAULT_LEXICON,
    NO_REQUIREMENTS_SECTION,
    NOT_AGRICULTURE,
    SkillLexicon,
    analyse,
    build_profile,
    render,
    skill_text,
    write_profile,
)

TAXONOMY = RoleTaxonomy.load()
LEXICON = SkillLexicon.load()
AGRICULTURE_KEYWORDS = ["agriculture", "agricultural", "plantation", "farm", "estate"]


def ad(job_id, title, text=None, sectors=("HR",), **fields):
    """A processed ad: cleaned like the real pipeline, so requirements are filled in."""
    return clean_ad(JobAd(
        site="topjobs",
        job_id=job_id,
        url=f"https://www.topjobs.lk/employer/JobAdvertismentServlet?jc={job_id}",
        sectors=list(sectors),
        job_title=title,
        description_text=text,
        **fields,
    ))


def skills_in(text, sectors=("HR",)):
    return {skill.name for skill in LEXICON.find(text, sectors)}


# --- config files ---------------------------------------------------------------------------------


def test_lexicon_file_is_valid():
    entries = yaml.safe_load(DEFAULT_LEXICON.read_text())["skills"]
    names = [entry["skill"] for entry in entries]
    assert len(names) >= 100 and len(names) == len(set(names))
    for entry in entries:
        assert entry["category"] in CATEGORIES, entry["skill"]
        assert "ssk_id" in entry, entry["skill"]  # filled in when linked to Shared Skill Knowledge
        assert entry.get("aliases") or entry.get("patterns"), entry["skill"]
        assert all(alias == alias.lower() for alias in entry.get("aliases", [])), entry["skill"]


def test_taxonomy_file_is_valid():
    data = yaml.safe_load(DEFAULT_TAXONOMY.read_text())
    names = [role["role"] for role in data["roles"]]
    assert len(names) == len(set(names))
    assert {"HR Executive / Officer", "Software Engineer / Developer", "Management Trainee"} <= set(names)


# --- roles ------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("title", "sector", "role"),
    [
        ("HR Executive", "HR", "HR Executive / Officer"),
        ("Executive – Human Resources", "HR", "HR Executive / Officer"),
        ("HR & Admin Executive", "HR", "HR Executive / Officer"),
        ("HR Executive / HR Assistant", "HR", "HR Executive / Officer"),  # the first title named
        ("HR Assistant", "HR", "HR Assistant"),
        ("Head of HR", "HR", "HR Manager"),
        ("Payroll Administrator", "HR", "Payroll"),
        ("Talent Acquisition Specialist | Senior Executive - Talent Acquisition", "HR",
         "Recruitment / Talent Acquisition"),
        ("Senior Software Engineer", "IT", "Software Engineer / Developer"),
        ("QA Engineer", "IT", "QA / Test Engineer"),
        ("UI/UX Designer", "IT", "UI/UX Designer"),
        ("Quality Assurance Executive", "Agriculture", "Food Safety / Quality"),  # not software QA
        ("Management Trainee", "Management", "Management Trainee"),
        # Titles of ads that had no SSKS role id on 6 Dec 2026 (133 ads in 100 roles).
        ("Graphic Designer & Video Editor - (Work from Home)", "IT", "Graphic Designer"),
        ("Video Editor", "IT", "Graphic Designer"),
        ("Manager - Compensation & Benefits", "HR", "Compensation & Benefits Manager"),
        ("Manager - People & Culture (Jungle Beach)", "HR", "HR Manager"),
        ("Executive Officer - Talent Development", "HR", "Training & Development"),
        ("Digital Marketing Executive", "IT", "Marketing / Digital Marketing Executive"),
        ("SEO Executive", "Management", "Marketing / Digital Marketing Executive"),
        ("E - Commerce Assistant", "Management", "Marketing / Digital Marketing Executive"),
        ("Manager - Growth Marketing, SEO, AEO & GEO", "Management", "Marketing Manager"),
        ("Sales & Marketing Intern", "Management", "Business Development / Sales Manager"),  # sales first, as before
        ("Sales Executive -IT Products", "IT", "Business Development / Sales Manager"),
        ("Consultant - Cyber Security", "IT", "Cyber Security"),
        ("Assistant Manager / Deputy Manager - IT Risk", "Management", "Cyber Security"),
        ("Senior Analyst - AML & Fraud Detection", "Management", "Risk & Compliance"),
        ("Compliance Officer - Head Office", "Management", "Risk & Compliance"),
        ("Executive - OHS & Compliance", "HR", "HSE / Safety Officer"),
        ("Safety Manger", "Agriculture", "HSE / Safety Officer"),
        ("Food Safety Officer", "Agriculture", "Food Safety / Quality"),
        ("IT Executive", "IT", "IT Support / Technical Support"),
        ("Technical Support Officer", "IT", "IT Support / Technical Support"),
        ("System & Network Administrator", "IT", "Network / Systems Administrator"),
        ("Head of IT", "IT", "IT Manager"),
        ("Full Stack Developement Intern", "IT", "Software Engineer / Developer"),
        ("Engineer .NET", "IT", "Software Engineer / Developer"),
        ("BigCommerce Tech Lead", "IT", "Software Engineer / Developer"),
        ("NetSuite Quality Engineer", "IT", "QA / Test Engineer"),
        ("Senior Quality Engineering Lead", "IT", "QA / Test Engineer"),
        ("Platform & Integration Engineer", "IT", "Integration Engineer"),
        ("Principal Architect (Microsoft 365)", "IT", "Software Architect"),
        ("Executive - MIS", "Management", "Data Analyst / Scientist"),
        ("Financial Analyst", "Management", "Financial Analyst"),
        ("Financial Controller", "Management", "Finance Manager"),
        ("Finance Executive", "Management", "Finance / Accounting"),
        ("Call Centre Executive", "Management", "Customer Service / Contact Centre"),
        ("ERP Consultant", "Management", "ERP Consultant / Specialist"),
        ("Demand Planning Intern", "Management", "Supply Chain"),
        ("Project Officer", "Agriculture", "Project Manager / Coordinator"),
        ("General Manager", "Agriculture", "General Manager / Director"),
        ("Hatchery Officer", "Agriculture", "Agriculture / Plantation Officer"),
        ("Boiler Closed House Manager", "Agriculture", "Agriculture / Plantation Officer"),
    ],
)
def test_titles_map_to_roles(title, sector, role):
    match = TAXONOMY.classify(title, [sector])
    assert (match.role, match.mapped) == (role, True)


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Senior Executive - Talent Acquisition", "Senior / Lead"),
        ("HR Assistant", "Assistant / Junior"),
        ("Head of HR", "Manager / Head"),
        ("Management Trainee", "Trainee / Intern"),
        ("HR Executive", "Executive / Officer"),
        ("HR Interns Wanted", "Trainee / Intern"),  # plural "Interns": \b blocked it before the fix
        ("Graduate Software Engineer", "Trainee / Intern"),
        ("Go-To-Market (GTM) Internships", "Trainee / Intern"),
    ],
)
def test_seniority(title, level):
    assert TAXONOMY.classify(title, ["HR", "Management"]).seniority == level


def test_multi_title_ads_keep_seniority_stated_in_another_segment():
    # The module's own former docstring example: the role is named in the first segment, the level only
    # in the second. Before the fix, only the matched segment's own words were checked, so this silently
    # fell back to the default seniority (MID_LEVEL) even though the ad states Senior.
    match = TAXONOMY.classify("Talent Acquisition Specialist | Senior Executive - Talent Acquisition", ["HR"])
    assert (match.role, match.seniority) == ("Recruitment / Talent Acquisition", "Senior / Lead")
    match = TAXONOMY.classify("HR Executive / HR Assistant", ["HR"])
    assert match.seniority == "Assistant / Junior"


def test_multi_title_ads_do_not_borrow_seniority_from_an_unrelated_job():
    # "Senior Software Engineer" is a different job from "Marketing Executive": its "Senior" must not leak
    # onto the marketing role just because they're in the same ad title.
    match = TAXONOMY.classify("Marketing Executive | Senior Software Engineer", ["Management", "IT"])
    assert match.role == "Marketing / Digital Marketing Executive"
    assert match.seniority == "Executive / Officer"
    # Same for an unrelated HR management title next to a Graphic Designer vacancy.
    match = TAXONOMY.classify("Graphic Designer | Assistant HR Manager", ["IT", "HR"])
    assert match.role == "Graphic Designer"
    assert match.seniority == "Executive / Officer"


def test_plural_vague_words_are_still_vague():
    # "Trainees" (plural) must count as a level word, not a distinct job, the same as "Trainee" does,
    # or a multi-title ad naming the job elsewhere loses the level stated here.
    match = TAXONOMY.classify("Trainees / Interns – Digital, Software & Project Management", ["IT"])
    assert match.seniority == "Trainee / Intern"


def test_unmapped_titles_keep_a_cleaned_title():
    assert TAXONOMY.classify("URGENT - BARISTA (Female)", ["Management"]) == RoleMatch(
        "Barista", mapped=False, seniority="Executive / Officer"
    )
    # IT-only roles are not given to ads from other sectors.
    assert TAXONOMY.classify("Software Engineer", ["HR"]).mapped is False
    # The part of the title that names a job, not only a level.
    assert TAXONOMY.classify("Senior Executive / Assistant Manager – Group Audit", ["HR"]).role == (
        "Assistant Manager – Group Audit")


def test_every_ssks_role_id_in_the_taxonomy_is_an_ssks_role_id():
    for role in TAXONOMY.roles:
        assert role.ssks_role_id is None or re.fullmatch(r"RL-\d{6}", role.ssks_role_id), role.name
    assert TAXONOMY.classify(None, ["HR"]).role == "Unknown title"


# --- skills -----------------------------------------------------------------------------------------


def test_aliases_match_whole_words_and_hyphenated_forms():
    found = skills_in("Strong problem-solving skills, MS Office / Excel knowledge and a team player")
    assert {"Problem solving", "Microsoft Office", "Microsoft Excel", "Teamwork"} <= found
    assert "Microsoft Excel" not in skills_in("Excellent written skills")


def test_degree_subjects_and_higher_degrees_are_not_misread():
    found = skills_in("Master's degree in Business Administration or HR administration experience")
    assert "Master's degree" in found and "HR administration & records" in found
    assert "Bachelor's degree" not in found and "Office administration" not in found


def test_networking_counts_only_in_it_ads():
    assert "Networking" in skills_in("Networking and firewall configuration", ["IT"])
    assert "Networking" not in skills_in("Strong networking and relationship building", ["HR"])


def test_ocr_misreads_are_recognised():
    assert "G.C.E. A/L" in skills_in("Passed G.C.E. AIL in Commerce")


def test_urls_and_company_name_are_not_read_as_skills():
    text = "Requirements:\nSend applications via www.abc.lk/applyhere.php\nSage Holdings is a great place"
    item = ad("1", "HR Executive", text, company="Sage Holdings")
    found = skill_text(item)
    assert "php" not in found and "Sage" not in found


def test_company_name_without_its_legal_suffix_is_still_stripped():
    # The stored name is "XERO Lanka Pvt Ltd", but the flyer itself just says "Xero Lanka" (no "Pvt Ltd"),
    # so stripping only the exact stored name misses it, and "Xero" (the company's own name) is then read
    # as the "Accounting software" skill's alias.
    text = "Xero Lanka\nWe are hiring!\nRequirements:\nGood communication skills"
    item = ad("1", "Full Stack Web Developer", text, company="XERO Lanka Pvt Ltd", sectors=["IT"])
    assert "Xero" not in skill_text(item)


def test_a_short_single_word_company_core_is_not_stripped():
    # "CMS (Pvt) Ltd" minus its suffix is just "CMS" — too short and generic to strip blindly: a real ad
    # could legitimately need the "Content management systems (CMS)" skill, which must not be eaten too.
    text = "Requirements:\nExperience with CMS platforms such as WordPress"
    item = ad("1", "Content Editor", text, company="CMS (Pvt) Ltd", sectors=["IT"])
    assert "CMS" in skill_text(item)


def test_audit_logging_is_not_read_as_the_auditing_skill():
    assert "Auditing" not in skills_in("Implement audit logging and dependency scanning", ["IT"])
    assert "Auditing" not in skills_in("Maintain audit trails for every transaction", ["IT"])
    assert "Auditing" in skills_in("Support the annual external audit process", ["Management"])


def test_administrative_dashboard_is_not_read_as_office_administration():
    assert "Office administration" not in skills_in("Build a secure administrative dashboard", ["IT"])
    assert "Office administration" in skills_in("Handle day-to-day administrative tasks", ["HR"])


def test_system_and_network_administration_are_not_read_as_office_administration():
    found = skills_in("Experience in System Administration and Active Directory", ["IT"])
    assert "Office administration" not in found
    assert "System administration" in found
    found = skills_in("Strong background in Network Administration and routing", ["IT"])
    assert "Office administration" not in found
    assert "Networking" in found
    assert "Office administration" not in skills_in(
        "Database Administration and performance tuning", ["IT"])
    assert "Office administration" not in skills_in(
        "Design administration workflows for the internal admin panel", ["IT"])
    # Genuine office/business administration duties must still count.
    assert "Office administration" in skills_in(
        "Perform other HR, accounts and administrative and operational tasks as required", ["HR"])
    assert "Office administration" in skills_in(
        "General office administration and record keeping", ["HR"])


def test_about_us_benefits_and_how_to_apply_are_skipped():
    text = (
        "About us\nWe are an ERP software company\n"
        "Job Responsibilities\nManage payroll\n"
        "Requirements:\nGood communication skills\n"
        "Benefits\nFree Excel training\n"
        "How to apply\nSend your CV"
    )
    assert skill_text(ad("1", "HR Executive", text)) == (
        "Job Responsibilities\nManage payroll\nRequirements:\nGood communication skills"
    )


# --- one ad -----------------------------------------------------------------------------------------

HR_EXECUTIVE_A = (
    "We are hiring an HR Executive.\nRequirements:\n"
    "Excellent communication skills in English and Sinhala\n"
    "Experience with payroll and HR administration\n"
    "Bachelor's degree in Business Administration\n"
    "Strong communication with staff at all levels\n"
    "How to apply\nApply via www.example.lk/applyhere.php before the closing date"
)
HR_EXECUTIVE_B = (
    "Requirements:\nGood communication skills\n"
    "At least 2 years of experience in a similar HR role\n"
    "Team player who can work under pressure and meet deadlines"
)
BARISTA = (
    "We are looking for a barista who loves coffee and people. You will prepare drinks, keep the "
    "counter clean and give every guest excellent customer service."
)


def test_flags():
    ads = [
        ad("1", "HR Executive", "WE ARE HIRING\nHR Executive"),
        ad("2", "Barista", BARISTA, sectors=["Management"]),
        ad("3", "HSE Officer", BARISTA.replace("barista", "safety officer"), sectors=["Agriculture"]),
        ad("4", "Field Officer", BARISTA, sectors=["Agriculture"], company="Lanka Plantations PLC"),
        ad("5", "Agricultural Officer", BARISTA, sectors=["Agriculture"]),
    ]
    flags = {item.ad.job_id: item.flags for item in analyse(ads, TAXONOMY, LEXICON, AGRICULTURE_KEYWORDS)}
    assert flags["1"] == [BANNER_ONLY]
    assert flags["2"] == [NO_REQUIREMENTS_SECTION]
    assert NOT_AGRICULTURE in flags["3"]
    assert NOT_AGRICULTURE not in flags["4"] and NOT_AGRICULTURE not in flags["5"]


def test_ads_that_are_not_agriculture_are_not_counted_as_agriculture():
    """topjobs' Agriculture/Dairy/Environment category also lists jobs such as a call-centre coordinator."""
    from app.collectors.config import load_agriculture_keywords

    keywords = load_agriculture_keywords()
    ads = [
        ad("1", "Call Center Coordinator", BARISTA, sectors=["Agriculture", "Management"]),
        ad("2", "Deputy General Manager - Agro Fertilizer", BARISTA, sectors=["Agriculture"]),
        ad("3", "Team Leader", BARISTA.replace("people", "our team"), sectors=["Agriculture"]),  # "team" isn't "tea"
    ]
    analysed = analyse(ads, TAXONOMY, LEXICON, keywords)
    assert [NOT_AGRICULTURE in item.flags for item in analysed] == [True, False, True]
    assert [item.sectors for item in analysed] == [["Management"], ["Agriculture"], []]
    profile = build_profile(analysed, [], "2026-12-06T00:00:00+00:00", sectors=["Agriculture", "Management"])
    assert {s["sector"]: s["ads"] for s in profile["sectors"]} == {"Agriculture": 1, "Management": 1}
    assert profile["totals"]["ads"] == 3  # still counted overall


def test_banner_only_ads_get_no_skills():
    [item] = analyse([ad("1", "HR Executive", "WE ARE HIRING\nHR Executive")], TAXONOMY, LEXICON, [])
    assert item.skills == [] and not item.has_text


# --- the profile -------------------------------------------------------------------------------------


@pytest.fixture
def profile():
    ads = [
        ad("1", "HR Executive", HR_EXECUTIVE_A),
        ad("2", "Executive – Human Resources", HR_EXECUTIVE_B),
        ad("3", "HR Executive", "WE ARE HIRING\nHR Executive"),  # banner only
        ad("4", "Barista", BARISTA, sectors=["Management"]),
    ]
    sources = [{"site": "topjobs", "ads": 4, "last_collected": "2026-10-17T10:00:00+00:00", "last_checked": None}]
    analysed = analyse(ads, TAXONOMY, LEXICON, AGRICULTURE_KEYWORDS)
    return build_profile(analysed, sources, "2026-10-17T10:00:00+00:00", sectors=["IT", "HR"])


def test_profile_counts_each_skill_once_per_ad(profile):
    role = profile["roles"][0]
    assert (role["role"], role["ads"], role["ads_with_text"]) == ("HR Executive / Officer", 3, 2)
    skills = {skill["skill"]: skill for skill in role["skills"]}
    # "communication" is mentioned twice in ad 1 and once in ad 2.
    assert (skills["Communication"]["ads"], skills["Communication"]["share"]) == (2, 1.0)
    assert (skills["Payroll"]["ads"], skills["Payroll"]["share"]) == (1, 0.5)
    assert skills["Payroll"]["category"] == "Domain knowledge" and skills["Payroll"]["ssk_id"] is None
    assert "PHP" not in skills and "Office administration" not in skills
    assert role["skills"][0]["skill"] == "Communication"  # most requested first


def test_profile_role_details(profile):
    role = profile["roles"][0]
    assert role["sectors"] == ["HR"] and role["mapped"] is True
    assert role["titles"] == ["Executive – Human Resources", "HR Executive"]
    assert role["experience"] == {"Not stated": 2, "2+ years": 1}
    assert role["seniority"] == {"Executive / Officer": 3}
    assert role["flags"] == {BANNER_ONLY: 1}


def test_profile_totals(profile):
    assert profile["totals"] == {"ads": 4, "ads_with_text": 3, "roles": 2, "unmapped_roles": 1, "unique_skills": 10}
    # Configured sectors first, even without ads; then any other sector found in the ads.
    assert [(s["sector"], s["ads"], s["ads_with_text"]) for s in profile["sectors"]] == [
        ("IT", 0, 0), ("HR", 3, 2), ("Management", 1, 1)
    ]
    hr_skills = {skill["skill"]: skill["share"] for skill in profile["sectors"][1]["skills"]}
    assert hr_skills["Communication"] == 1.0 and "Customer service" not in hr_skills
    assert profile["roles"][1]["role"] == "Barista" and profile["roles"][1]["mapped"] is False
    assert profile["skills"][0] == {
        "skill": "Communication", "category": "Soft skill", "ssk_id": None, "ssk_ids": [], "source": "lexicon",
        "ads": 2, "share": 0.667,
    }


def test_rendered_profile(profile):
    text = render(profile)
    assert "## HR Executive / Officer: 3 ads" in text
    assert "| Communication | Soft skill | 2 of 2 (100%) |" in text
    assert "Barista *(unmapped)*" in text
    assert "Flags: banner only, no requirements readable (1)" in text


def test_only_active_ads_unless_asked(tmp_path):
    storage = Storage(tmp_path)
    storage.write_jsonl("topjobs", [
        ad("1", "HR Executive", HR_EXECUTIVE_A, collected_at="2026-10-16T08:00:00+00:00"),
        ad("2", "HR Executive", HR_EXECUTIVE_B, status=EXPIRED, collected_at="2026-10-17T08:00:00+00:00"),
    ])

    md_path, json_path = write_profile(storage, ["topjobs"])
    active = json.loads(json_path.read_text())
    assert active["totals"]["ads"] == 1 and active["ad_statuses"] == ["active"]
    assert active["sources"][0]["last_collected"] == "2026-10-16T08:00:00+00:00"
    assert md_path.read_text().startswith("# Skill demand profile")

    _, json_path = write_profile(storage, ["topjobs"], include_inactive=True)
    history = json.loads(json_path.read_text())
    assert history["totals"]["ads"] == 2 and history["ad_statuses"] == ["active", "expired", "removed"]


def test_a_lexicon_skill_takes_its_own_ssks_id_before_its_aliases():
    """An alias can match another SSKS skill with a lower id (Git's "github" matches GitHub): the skill keeps the
    id its own name matched, and the aliases' ids follow in the lexicon's order."""
    from app.database.candidates import verified
    from app.integrations.ssks import SSKSMatch
    from app.processing.skills import Skill, _lexicon_ids

    git = Skill("Git", "Tool", re.compile("git"), aliases=("git", "github", "version control"))
    matches = {"Git": SSKSMatch("exact", "SK-001189"), "git": SSKSMatch("exact", "SK-001189"),
               "github": SSKSMatch("exact", "SK-000827"), "version control": SSKSMatch("unmatched")}
    assert _lexicon_ids(git, matches) == ("SK-001189", "SK-000827")
    assert verified(_lexicon_ids(git, matches)).canonical_id == "SK-001189"
    # a skill SSKS has no entry for takes its first alias's match
    bucket = Skill("Docker & Kubernetes", "Technical", re.compile("docker"), aliases=("kubernetes", "docker"))
    assert _lexicon_ids(bucket, {"docker": SSKSMatch("exact", "SK-001300"),
                                 "kubernetes": SSKSMatch("exact", "SK-001400")}) == ("SK-001400", "SK-001300")
