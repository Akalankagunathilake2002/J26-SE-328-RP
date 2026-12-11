"""C01's SSKS candidates: proposals after a sync, SSKS's answers, reconciliation and new profile versions.

Runs on a temporary SQLite database with a fake SSKS (tests/fake_ssks.py). No network.
"""

import re
import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select

from app.collectors.config import Settings, load_settings
from app.collectors.models import EXPIRED, JobAd, ListingEntry
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.database import companies  # noqa: F401  (registers the company tables for create_all)
from app.database.candidates import UNMAPPED, Known, ssks_candidates
from app.database.contract import metadata, role_profile_requirements, role_profiles
from app.database.loader import load
from app.database.role_profiles import publish_role_profiles
from app.integrations.ssks import SSKSClient, SSKSMatch
from app.processing.roles import RoleMatch, base_role, is_vague
from app.processing.ssks_candidates import (
    Proposal,
    acceptable_name,
    reconcile,
    role_proposals,
    skill_proposals,
    submit_proposals,
    sync,
)
from app.processing.ssks_candidates import _domains  # noqa: PLC2701 (testing the helper directly)
from app.processing.skills import AnalysedAd, DemandSkill, Skill, SkillLexicon, write_profile
from fake_ssks import FakeSSKS

TEXT = ("Requirements:\nBachelor's degree in Human Resource Management\nExcellent communication skills in English\n"
        "Experience with payroll and HR administration\nKnowledge of labour law and MS Excel")
NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 3, 7, 0, tzinfo=timezone.utc)
ADS = [  # (job id, title, status)
    ("1", "HR Executive", "active"), ("2", "HR Executive", "active"), ("3", "HR Executive", "active"),
    ("4", "Senior HR Executive", "active"),
    ("5", "Payroll Officer", "active"),  # Payroll: SSKS role id set by hand in the taxonomy → not proposed
    ("6", "HR Executive", EXPIRED),  # closed and last seen more than 90 days ago: not counted
    ("7", "Office Assistant - Colombo", "active"), ("8", "Senior Office Assistant", "active"),  # → "Office Assistant"
    ("9", "Barista", "active"), ("10", "Barista (Female)", "active"),  # SSKS knows "Barista": RL-000077
]


@pytest.fixture
def engine(tmp_path):
    storage = Storage(tmp_path / "data")
    for job_id, *_ in ADS:
        storage.save_raw(ListingEntry("topjobs", job_id, f"https://www.topjobs.lk/ad?jc={job_id}", "HR", "HAT"),
                         "<html></html>", "2026-11-30T08:00:00+00:00")
    storage.write_jsonl("topjobs", [
        clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["HR"],
                       job_title=title, company="ABC (Pvt) Ltd", description_text=TEXT, experience_level="2+ years",
                       collected_at="2026-08-01T08:00:00+00:00" if status == EXPIRED else "2026-11-30T08:00:00+00:00",
                       status=status))
        for job_id, title, status in ADS
    ])
    storage.append_sync_log({"synced_at": "2026-12-01T08:00:00+00:00", "site": "topjobs", "live_on_homepage": 1,
                             "listed": 10, "new_ads": 10, "active": 9, "expired": 1, "removed": 0, "reactivated": 0,
                             "unconfirmed": 0})
    write_profile(storage, ["topjobs"])
    engine = create_engine(f"sqlite:///{tmp_path / 'skillaro.db'}")
    load(engine, storage, ["topjobs"])
    metadata.create_all(engine)  # on Neon: setup.sql and the 2026-12-03 migration
    return engine


@pytest.fixture
def ssks():
    return FakeSSKS()


@pytest.fixture
def client(ssks, tmp_path):
    return SSKSClient("http://ssks.test/ssks", session=ssks, cache_path=tmp_path / "ssks_cache.json",
                      service_key="k" * 40, retry_wait=0)


def settings(tmp_path, **changes):
    return Settings(**{"data_dir": tmp_path / "data", "contact": None, "ssks_url": "http://ssks.test/ssks",
                       "database_url": "sqlite://", **changes})


def publish(engine, client, now=NOW, **kw):
    return publish_role_profiles(engine, ["topjobs"], client=client, now=now, **kw)


def candidates(engine):
    with engine.connect() as conn:
        return {(r.entity_type, r.submitted_name): r for r in conn.execute(select(ssks_candidates))}


def current(engine, **where):
    """Not-archived ROLE profiles matching ``where``."""
    query = select(role_profiles).where(role_profiles.c.profile_type == "ROLE",
                                        role_profiles.c.profile_status != "ARCHIVED")
    for name, value in where.items():
        query = query.where(role_profiles.c[name] == value)
    with engine.connect() as conn:
        return conn.execute(query).mappings().all()


def requirements(engine, profile_id):
    with engine.connect() as conn:
        rows = conn.execute(select(role_profile_requirements)
                            .where(role_profile_requirements.c.profile_id == profile_id)).mappings().all()
    return {r["standard_name"]: r for r in rows}


# --- proposals ------------------------------------------------------------------------------------------


def test_unknown_skills_and_roles_in_two_ads_are_proposed(engine, client, ssks):
    result = publish(engine, client)

    sent = {(body["entity_type"], body["submitted_name"]) for body in ssks.sent()}
    assert sent == {
        ("SKILL", "Communication"), ("SKILL", "English"), ("SKILL", "HR administration & records"),
        ("SKILL", "Human resource management (HRM)"), ("SKILL", "Labour law & statutory compliance"),
        ("SKILL", "Payroll"), ("ROLE", "Office Assistant"),
    }  # not Microsoft Excel (SSKS knows it), not the degree (a qualification), not Payroll the role (its id is set by hand)
    assert result.candidates == {"created": 7}
    assert {r.status for r in candidates(engine).values()} == {"PENDING"}


def test_a_proposal_says_where_it_comes_from(engine, client, ssks):
    publish(engine, client)
    by_name = {body["submitted_name"]: body for body in ssks.sent()}

    communication = by_name["Communication"]
    assert communication["source_component"] == "C01" and communication["submission_method"] == "SERVICE"
    assert communication["source_reference"] == "job_market.job_ads"
    assert communication["evidence_reference"].split(", ")[:3] == ["topjobs:1", "topjobs:10", "topjobs:2"]
    assert communication["submission_context"].startswith("Skill asked for in 9 job ads on Sri Lankan job sites in the last 90 days")
    assert (communication["proposed_skill_type"], communication["proposed_skill_nature"]) == (
        "OTHER_SKILL", "BEHAVIOURAL")
    assert communication["normalization_context"]["status"] == "SUGGESTED"  # SSKS's guess, for the reviewer
    assert communication["normalization_context"]["suggestions"][0]["preferred_name"] == "Telecommunications"
    assert communication["proposed_domain_ids"] == ["DOM-HR"]  # suggested from the ads' sector (all HR)

    role = by_name["Office Assistant"]
    assert "proposed_skill_type" not in role  # skill fields are refused for roles
    assert role["normalization_context"] == {"status": "UNMATCHED", "matching_method": None, "suggestions": []}
    assert "Office Assistant - Colombo" in role["submission_context"] and "topjobs:7" in role["evidence_reference"]
    assert role["proposed_domain_id"] == "DOM-HR"  # a role gets one domain, a skill a list


def test_candidate_ids_go_into_the_profiles(engine, client, ssks):
    publish(engine, client)

    office = current(engine, primary_observed_title="Office Assistant")[0]
    office_id, _ = ssks.candidate("Office Assistant", "ROLE")
    assert (office["mapping_status"], office["role_id"], str(office["candidate_role_id"])) == (
        "CANDIDATE", None, office_id)
    barista = current(engine, primary_observed_title="Barista")[0]
    assert (barista["mapping_status"], barista["role_id"]) == ("VERIFIED", "RL-000077")  # SSKS's match, not by hand
    hr = current(engine, role_id="RL-000016", career_level="MID_LEVEL")[0]  # by hand in the taxonomy
    reqs = requirements(engine, hr["profile_id"])
    payroll_id, _ = ssks.candidate("Payroll")
    assert (reqs["Payroll"]["mapping_status"], reqs["Payroll"]["skill_id"], str(reqs["Payroll"]["candidate_skill_id"])) == (
        "CANDIDATE", None, payroll_id)
    assert (reqs["Microsoft Excel"]["mapping_status"], reqs["Microsoft Excel"]["skill_id"]) == ("VERIFIED", "SK-000075")


def test_names_are_proposed_once(engine, client, ssks):
    publish(engine, client)
    result = publish(engine, client)

    assert len(ssks.sent()) == 7 and result.candidates == {}
    assert (result.published, result.drafts) == (0, 0)  # nothing changed either


def test_proposals_can_be_switched_off_and_need_more_ads(engine, client, ssks):
    publish(engine, client, submit=False)
    assert ssks.sent() == []

    publish(engine, client, min_ads=3)
    assert ("ROLE", "Office Assistant") not in {(b["entity_type"], b["submitted_name"]) for b in ssks.sent()}


def test_ssks_down_queues_the_names_and_reconciliation_sends_them(engine, client, ssks, tmp_path):
    ssks.fail, ssks.fail_on = [503] * 3, "/candidates"  # the first proposal fails 3 times: the rest wait too
    publish(engine, client)
    assert {r.status for r in candidates(engine).values()} == {"UNSENT"}
    assert len(ssks.sent()) == 3
    hr = current(engine, role_id="RL-000016", career_level="MID_LEVEL")[0]
    assert requirements(engine, hr["profile_id"])["Payroll"]["mapping_status"] == "UNMAPPED"

    result = sync(settings(tmp_path), engine, client, ["topjobs"], LATER)

    assert result.reconcile.sent == {"created": 7} and result.republished
    assert {r.status for r in candidates(engine).values()} == {"PENDING"}
    hr = current(engine, role_id="RL-000016", career_level="MID_LEVEL")[0]
    assert requirements(engine, hr["profile_id"])["Payroll"]["mapping_status"] == "CANDIDATE"


def test_without_the_table_profiles_are_published_as_before(engine, client, ssks):
    ssks_candidates.drop(engine)
    result = publish(engine, client)

    assert ssks.sent() == [] and result.published == 1
    known = Known.load_from(engine)
    assert known.available is False and "is missing" in known.reason


def test_a_database_that_cant_be_read_is_not_called_a_missing_table(monkeypatch):
    """6 Dec 2026: a dropped Neon connection was reported as "table ssks_candidates missing"."""
    from sqlalchemy.exc import OperationalError

    class Down:
        def connect(self):
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection"))

    known = Known.load_from(Down())
    assert known.available is False
    assert known.reason == "the database could not be read (OperationalError)"


# --- SSKS's other answers ---------------------------------------------------------------------------------


def test_answers_for_names_ssks_knows_or_refuses(engine, client, ssks):
    ssks.invalid.add("english")
    ssks.skills = {**ssks.skills, "payroll": ("MATCHED", "CANONICAL_NAME", "SK-000500", "payroll")}
    client.lookup(["Payroll"])  # C01 asked before SSKS knew it: the cached answer still says unmatched
    ssks.skills = {k: v for k, v in ssks.skills.items() if k != "payroll"}
    ssks.candidates["11111111-1111-1111-1111-111111111111"] = {
        "entity_type": "SKILL", "name": "Labour law & statutory compliance", "norm": "labour law & statutory compliance",
        "review_status": "PENDING", "outcome": None, "canonical_id": None, "canonical_name": None, "submissions": []}

    publish(engine, client)
    rows = candidates(engine)

    english = rows[("SKILL", "English")]
    assert (english.status, english.candidate_entity_id) == ("INVALID", None) and "concise" in english.last_error
    labour = rows[("SKILL", "Labour law & statutory compliance")]  # already waiting (another service's proposal)
    assert (labour.status, str(labour.candidate_entity_id)) == ("PENDING", "11111111-1111-1111-1111-111111111111")

    publish(engine, client)
    assert sum(b["submitted_name"] == "English" for b in ssks.sent()) == 1  # an invalid name is never sent again


def test_a_name_ssks_already_has_is_used_at_once(engine, client, ssks):
    client.lookup(["Payroll"])  # cached as unmatched
    ssks.skills = {**ssks.skills, "payroll": ("MATCHED", "CANONICAL_NAME", "SK-000500", "Payroll")}

    publish(engine, client)

    payroll = candidates(engine)[("SKILL", "Payroll")]
    assert (payroll.status, payroll.canonical_id, payroll.resolution_outcome) == ("APPROVED", "SK-000500", "ALREADY_IN_SSKS")
    hr = current(engine, role_id="RL-000016", career_level="MID_LEVEL")[0]
    assert requirements(engine, hr["profile_id"])["Payroll"]["skill_id"] == "SK-000500"


# --- reconciliation ---------------------------------------------------------------------------------------


def test_approved_and_rejected_candidates_change_the_next_version(engine, client, ssks, tmp_path):
    publish(engine, client)
    payroll_id, _ = ssks.candidate("Payroll")
    office_id, _ = ssks.candidate("Office Assistant", "ROLE")
    ssks.decide("Communication", "MAPPED_EXISTING", "SK-000123", "communicate effectively")
    ssks.decide("Payroll", "NEW_CANONICAL", "SK-002010", "Payroll")
    ssks.decide("HR administration & records", "REJECTED")
    ssks.decide("Office Assistant", "NEW_CANONICAL", "RL-000099", "Office Assistant", "ROLE")

    result = sync(settings(tmp_path), engine, client, ["topjobs"], LATER)

    assert (result.reconcile.approved, result.reconcile.rejected, result.reconcile.still_pending) == (3, 1, 3)
    rows = candidates(engine)
    payroll = rows[("SKILL", "Payroll")]
    assert (payroll.status, payroll.canonical_id, str(payroll.candidate_entity_id), payroll.resolution_outcome) == (
        "APPROVED", "SK-002010", payroll_id, "NEW_CANONICAL")  # the candidate id is kept for reference
    rejected = rows[("SKILL", "HR administration & records")]
    assert (rejected.status, rejected.canonical_id, rejected.resolution_outcome) == ("REJECTED", None, "REJECTED")

    hr = current(engine, role_id="RL-000016", career_level="MID_LEVEL")
    assert len(hr) == 1 and hr[0]["profile_version"] == "2026-12-01.2"  # a new version; the old one is archived
    reqs = requirements(engine, hr[0]["profile_id"])
    assert (reqs["Communication"]["mapping_status"], reqs["Communication"]["skill_id"]) == ("VERIFIED", "SK-000123")
    assert (reqs["Payroll"]["skill_id"], reqs["Payroll"]["candidate_skill_id"]) == ("SK-002010", None)
    assert (reqs["HR administration & records"]["mapping_status"],
            reqs["HR administration & records"]["candidate_skill_id"]) == ("UNMAPPED", None)
    assert reqs["English"]["mapping_status"] == "CANDIDATE"  # still waiting

    office = current(engine, primary_observed_title="Office Assistant")
    assert [(p["mapping_status"], p["role_id"], p["candidate_role_id"]) for p in office] == [
        ("VERIFIED", "RL-000099", None)]  # the profile under the candidate id is archived
    with engine.connect() as conn:
        archived = conn.execute(select(role_profiles.c.profile_status)
                                .where(role_profiles.c.candidate_role_id == uuid.UUID(office_id))).scalars().all()
    assert archived == ["ARCHIVED"]

    publish(engine, client)
    assert not any(b["submitted_name"] == "HR administration & records" for b in ssks.sent()[7:])  # never again


def test_nothing_decided_means_nothing_written(engine, client, ssks, tmp_path):
    publish(engine, client)
    result = sync(settings(tmp_path), engine, client, ["topjobs"], LATER)

    assert result.reconcile.still_pending == 7 and not result.reconcile.changed and not result.republished


def test_a_candidate_ssks_lost_is_proposed_again(engine, client, ssks, tmp_path):
    publish(engine, client)
    old_id, _ = ssks.candidate("Payroll")
    ssks.forget("Payroll")

    first = reconcile(engine, client, LATER)
    assert first.not_found == 1 and candidates(engine)[("SKILL", "Payroll")].status == "NOT_FOUND"

    second = reconcile(engine, client, LATER)
    assert second.sent == {"created": 1}
    payroll = candidates(engine)[("SKILL", "Payroll")]
    assert payroll.status == "PENDING" and str(payroll.candidate_entity_id) != old_id


def test_a_refusing_ssks_changes_nothing(engine, client, ssks, tmp_path):
    publish(engine, client)
    ssks.key = "the-right-key-" + "x" * 30  # C01's key no longer matches

    result = reconcile(engine, client, LATER)

    assert "SKILLBRIDGE_SSKS_SERVICE_KEY" in result.error
    assert {r.status for r in candidates(engine).values()} == {"PENDING"}


# --- names ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("title, role", [
    ("Assistant Manager - Valaichchenai", "Assistant Manager"),
    ("Automation Engineer (AUS Calendar - AUS Shift)", "Automation Engineer"),
    ("Senior Compliance Officer - Head Office", "Compliance Officer"),
    ("Sr. Data Analyst", "Data Analyst"),
    ("Software Engineer II", "Software Engineer"),
    ("Trainee Accountant", "Accountant"),
    ("Graduate Trainee", "Graduate Trainee"),  # nothing but seniority: kept
    ("UI/UX Designer", "UI/UX Designer"),
    # A level, then the job after the dash (6 Dec 2026: these all became "Manager", "Executive" or "Intern").
    ("Manager - Compensation & Benefits", "Compensation & Benefits Manager"),
    ("Senior Executive - Market Insight", "Market Insight Executive"),
    ("Intern - Asset Management", "Asset Management Intern"),
    ("Junior Associate - Contact Center", "Contact Center Associate"),
    ("Executive – Operational Analytics (UK Calendar - UK Shift)", "Operational Analytics Executive"),
    ("E - Commerce Assistant", "E-Commerce Assistant"),
    ("Manager - Deshodaya", "Manager"),  # a name, not a line of work
    ("Senior Executive - Regulatory Affairs (Surgical", "Regulatory Affairs Executive"),  # split at "|"
])
def test_base_role(title, role):
    assert base_role(title) == role


def test_acceptable_names_follow_ssks_rules():
    assert acceptable_name("HR administration & records")
    assert not acceptable_name("We need someone who can work under pressure.")
    assert not acceptable_name("one two three four five six seven eight nine ten eleven twelve thirteen")
    assert not acceptable_name("Excel; Word")
    assert not acceptable_name("Good at Excel. Team player")
    assert acceptable_name("Node.js")
    assert not acceptable_name("---")


def test_candidate_settings():
    assert load_settings({}).ssks_submit_candidates is True and load_settings({}).ssks_candidate_min_ads == 2


# --- suggested domain (agreed with Salma, 10 Dec 2026: a suggestion for the reviewer, not a fact) -------------


def _item(sectors, job_id="1"):
    ad = JobAd(site="topjobs", job_id=job_id, url="https://www.topjobs.lk", sectors=sectors)
    return AnalysedAd(ad, RoleMatch("", False, ""), [], [])


def test_domains_are_ranked_most_common_sector_first_and_deduplicated():
    sector_domains = {"IT": "DOM-IT", "HR": "DOM-HR", "Management": "DOM-BUS"}
    assert _domains(["IT", "HR", "IT"], sector_domains) == ("DOM-IT", "DOM-HR")  # IT (2) before HR (1)
    assert _domains(["IT", "IT"], sector_domains) == ("DOM-IT",)  # no duplicate
    assert _domains([], sector_domains) == ()


def test_a_sector_with_no_confirmed_domain_is_skipped():
    # Agriculture has no confirmed SSKS domain (checked with Salma, 9 Dec 2026): skipped, not invented.
    sector_domains = {"IT": "DOM-IT"}
    assert _domains(["Agriculture"], sector_domains) == ()
    assert _domains(["Agriculture", "IT"], sector_domains) == ("DOM-IT",)  # the other sector still suggests one


def test_a_role_proposal_gets_one_domain_a_skill_proposal_can_get_more():
    sector_domains = {"IT": "DOM-IT", "Management": "DOM-BUS"}
    items = [_item(["IT", "Management"], "1"), _item(["IT"], "2"), _item(["IT"], "3")]  # IT (3), Management (1)
    groups = {"Data Analyst": items}
    mappings = {"Data Analyst": UNMAPPED}
    matches = {"Data Analyst": SSKSMatch("unmatched")}

    [role] = role_proposals(groups, mappings, matches, min_ads=2, sector_domains=sector_domains)
    assert role.domain_ids == ("DOM-IT", "DOM-BUS")
    assert role.payload()["proposed_domain_id"] == "DOM-IT"  # the most common only
    assert "proposed_domain_ids" not in role.payload()

    lexicon = SkillLexicon([Skill(name="Looker Studio", category="Tool", pattern=re.compile("looker studio", re.I))])
    for item in items:
        item.skills.append(DemandSkill("Looker Studio", "Tool"))
    [skill] = skill_proposals(items, lexicon, {}, {"Looker Studio": SSKSMatch("unmatched")}, 2, sector_domains)
    assert skill.domain_ids == ("DOM-IT", "DOM-BUS")
    assert skill.payload()["proposed_domain_ids"] == ["DOM-IT", "DOM-BUS"]  # a skill may sit in more than one
    assert "proposed_domain_id" not in skill.payload()


def test_no_sector_with_a_confirmed_domain_means_no_suggestion():
    items = [_item(["Agriculture"], "1"), _item(["Agriculture"], "2")]
    groups = {"Farm Supervisor": items}
    [role] = role_proposals(groups, {"Farm Supervisor": UNMAPPED}, {"Farm Supervisor": SSKSMatch("unmatched")},
                            min_ads=2, sector_domains={"IT": "DOM-IT"})
    assert role.domain_ids == ()
    assert "proposed_domain_id" not in role.payload()


def _proposal(entity_type, name, domain_ids):
    return Proposal(entity_type, name, "job_market.company_vacancies:x", "context", ["x"],
                    SSKSMatch("unmatched"), domain_ids=domain_ids)


def test_two_proposals_for_the_same_name_merge_their_domains_not_drop_one(engine):
    """Salma's review (11 Dec 2026): two company jobs can each propose the same unknown skill (one call to
    ``submit_proposals``, e.g. the daily sync's batch), each with its own suggested domain. Before this fix,
    only the first proposal for a name survived at all, so the second one's domain was silently lost."""
    known = Known.load_from(engine)
    skill_a = _proposal("SKILL", "Looker Studio", ("DOM-IT",))
    skill_b = _proposal("SKILL", "Looker Studio", ("DOM-BUS",))
    sent = submit_proposals(engine, SSKSClient("http://ssks.test/ssks", session=FakeSSKS(), retry_wait=0),
                            [skill_a, skill_b], known, NOW)
    assert sent == {"created": 1}  # one candidate, not two

    cands = candidates(engine)
    assert set(cands) == {("SKILL", "Looker Studio")}
    assert set(cands[("SKILL", "Looker Studio")].payload["proposed_domain_ids"]) == {"DOM-IT", "DOM-BUS"}

    # A ROLE keeps only the more common of the two: SSKS allows it just one.
    role_a = _proposal("ROLE", "Growth Hacker", ("DOM-IT",))
    role_b = _proposal("ROLE", "Growth Hacker", ("DOM-IT",))
    role_c = _proposal("ROLE", "Growth Hacker", ("DOM-BUS",))
    submit_proposals(engine, SSKSClient("http://ssks.test/ssks", session=FakeSSKS(), retry_wait=0),
                     [role_a, role_b, role_c], Known.load_from(engine), NOW)
    assert candidates(engine)[("ROLE", "Growth Hacker")].payload["proposed_domain_id"] == "DOM-IT"


def test_known_blocks_or_an_unacceptable_name_is_skipped_even_as_the_first_duplicate(engine):
    known = Known.load_from(engine)
    bad = _proposal("SKILL", "one two three four five six seven eight nine ten eleven twelve thirteen", ("DOM-IT",))
    good = _proposal("SKILL", "Looker Studio", ("DOM-BUS",))
    submit_proposals(engine, SSKSClient("http://ssks.test/ssks", session=FakeSSKS(), retry_wait=0),
                     [bad, good], known, NOW)
    assert set(candidates(engine)) == {("SKILL", "Looker Studio")}
    env = {"SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES": "false", "SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS": "3"}
    assert (load_settings(env).ssks_submit_candidates, load_settings(env).ssks_candidate_min_ads) == (False, 3)
    with pytest.raises(ValueError, match="SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS"):
        load_settings({"SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS": "0"})


@pytest.mark.parametrize("name, vague", [
    ("Executive", True), ("Assistant Manager", True), ("Senior Executive / Manager", True), ("Analyst", True),
    ("Office Assistant", False), ("Management Trainee", False), ("General Manager / Director", False),
    ("Compliance Officer", False), ("Internship", True), ("Graduate Trainee", True), ("Interns", True),
])
def test_vague_roles_are_never_proposed(name, vague):
    assert is_vague(name) is vague


def test_a_dry_run_lists_the_proposals_and_sends_nothing(engine, client, ssks, tmp_path, capsys):
    from app.processing.ssks_candidates import planned

    found = planned(settings(tmp_path), engine, client, ["topjobs"])

    assert {(p.entity_type, p.name) for p in found} >= {("SKILL", "Payroll"), ("ROLE", "Office Assistant")}
    assert len(found) == 7 and ssks.sent() == [] and candidates(engine) == {}
