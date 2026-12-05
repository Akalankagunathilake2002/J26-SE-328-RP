"""Role profiles for C03 (the contract tables), on a temporary SQLite database."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select

from app.collectors.models import EXPIRED, JobAd, ListingEntry
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.database.contract import (
    metadata,
    requirement_evidence,
    role_profile_certifications,
    role_profile_education,
    role_profile_experience,
    role_profile_requirements,
    role_profiles,
)
from app.database.loader import load
from app.database.market_pulse import load_analysed
from app.database.role_profiles import build_profiles, publish, publish_role_profiles, summary
from app.integrations.ssks import SSKSClient, SSKSMatch
from app.processing.roles import RoleTaxonomy
from app.processing.skills import SkillLexicon, write_profile
from fake_ssks import FakeSSKS

TEXT = ("Requirements:\nBachelor's degree in Human Resource Management\nExcellent communication skills in English\n"
        "Experience with payroll and HR administration\nKnowledge of labour law and MS Excel")
NOW = datetime(2026, 11, 24, 6, 0, tzinfo=timezone.utc)
SEEN = "2026-10-17T08:00:00+00:00"
LONG_AGO = "2026-07-01T08:00:00+00:00"  # more than 90 days before NOW: outside the profiles' window


def ad(job_id, title="HR Executive", status="active", experience="2+ years", text=TEXT, seen=SEEN):
    return clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["HR"],
                          job_title=title, company="ABC (Pvt) Ltd", description_text=text, experience_level=experience,
                          collected_at=min(seen, SEEN), last_seen_at=seen, status=status))


@pytest.fixture
def storage(tmp_path):
    storage = Storage(tmp_path / "data")
    for job_id in "123456":
        entry = ListingEntry("topjobs", job_id, f"https://www.topjobs.lk/ad?jc={job_id}", "HR", "HAT")
        storage.save_raw(entry, "<html></html>", "2026-10-17T08:00:00+00:00")
    storage.write_jsonl("topjobs", [
        ad("1"), ad("2", experience="3–5 years"), ad("3", experience=None),  # 3 × HR Executive / Officer
        ad("4", title="Senior HR Executive"),  # SENIOR: only one ad → DRAFT
        ad("5", title="Office Assistant"),  # no SSKS role id (not in the taxonomy, SSKS not asked) → not published
        ad("6", status=EXPIRED, seen=LONG_AGO),  # last seen more than 90 days ago: left out
    ])
    storage.append_sync_log({"synced_at": "2026-10-18T08:00:00+00:00", "site": "topjobs", "live_on_homepage": 1,
                             "listed": 6, "new_ads": 6, "active": 5, "expired": 1, "removed": 0, "reactivated": 0,
                             "unconfirmed": 0})
    write_profile(storage, ["topjobs"])  # the role and skills of each ad, which the loader stores
    return storage


@pytest.fixture
def engine(tmp_path, storage):
    engine = create_engine(f"sqlite:///{tmp_path / 'skillaro.db'}")
    load(engine, storage, ["topjobs"])
    metadata.create_all(engine)  # on Neon these come from infrastructure/neon/setup.sql
    return engine


def rows(engine, table, **where):
    query = select(table)
    for name, value in where.items():
        query = query.where(table.c[name] == value)
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(query).mappings()]


def test_profiles_per_role_and_career_level(engine):
    result = publish_role_profiles(engine, ["topjobs"], now=NOW)

    assert (result.published, result.drafts) == (1, 1)
    assert result.unmapped_roles == {"Office Assistant": 1}
    mid = rows(engine, role_profiles, career_level="MID_LEVEL")[0]
    assert (mid["role_id"], mid["mapping_status"], mid["profile_status"], mid["profile_version"]) == (
        "RL-000016", "VERIFIED", "PUBLISHED", "2026-10-18")  # version = date of the newest sync
    assert (mid["job_posting_count"], mid["ads_with_text"], mid["sector"]) == (3, 3, "HR")
    senior = rows(engine, role_profiles, career_level="SENIOR")[0]
    assert senior["profile_status"] == "DRAFT"  # fewer than 3 readable ads


def test_requirements_education_and_experience(engine):
    publish_role_profiles(engine, ["topjobs"], now=NOW)
    profile_id = rows(engine, role_profiles, career_level="MID_LEVEL")[0]["profile_id"]

    requirements = {r["standard_name"]: r for r in rows(engine, role_profile_requirements, profile_id=profile_id)}
    communication = requirements["Communication"]
    assert float(communication["demand_weight"]) == float(communication["demand_frequency"]) == 1.0
    assert (communication["mapping_status"], communication["skill_id"], communication["skill_type"]) == (
        "UNMAPPED", None, "BEHAVIOURAL")  # no SSKS here
    assert communication["required_proficiency_level"] is None  # never invented
    assert "Bachelor's degree" not in requirements  # qualifications are not skills

    education = rows(engine, role_profile_education, profile_id=profile_id)
    assert [(e["qualification_level"], e["completion_requirement"], e["job_ads_count"]) for e in education] == [
        ("SLQF_5", "COMPLETED", 3)]
    experience = rows(engine, role_profile_experience, profile_id=profile_id)[0]
    assert (float(experience["minimum_years"]), experience["job_ads_count"]) == (2.5, 2)  # median of 2 and 3
    evidence = rows(engine, requirement_evidence, requirement_id=communication["requirement_id"])
    assert sorted(e["job_id"] for e in evidence) == ["1", "2", "3"]
    assert rows(engine, role_profile_certifications) == []


def test_ssks_ids_make_requirements_verified(engine):
    lexicon = SkillLexicon.load()
    analysed, _, _ = load_analysed(engine, ["topjobs"], False, lexicon)
    profiles, _ = build_profiles(analysed, RoleTaxonomy.load(), "2026-10-18", {"Communication": ("SK-000123",)})
    with engine.begin() as conn:
        publish(conn, profiles, NOW)

    communication = rows(engine, role_profile_requirements, standard_name="Communication")[0]
    assert (communication["mapping_status"], communication["skill_id"]) == ("VERIFIED", "SK-000123")


def test_publishing_again_without_changes_writes_nothing(engine):
    publish_role_profiles(engine, ["topjobs"], now=NOW)
    before = len(rows(engine, role_profile_requirements))

    result = publish_role_profiles(engine, ["topjobs"], now=NOW)

    assert (result.published, result.drafts, result.unchanged) == (0, 0, 2)
    assert len(rows(engine, role_profile_requirements)) == before


def test_a_changed_profile_gets_a_new_version_and_archives_the_old(engine, storage):
    publish_role_profiles(engine, ["topjobs"], now=NOW)
    storage.write_jsonl("topjobs", [ad("1"), ad("2", experience="3–5 years"), ad("3", experience=None),
                                    ad("7"), ad("4", title="Senior HR Executive"), ad("5", title="Office Assistant"),
                                    ad("6", status=EXPIRED, seen=LONG_AGO)])
    write_profile(storage, ["topjobs"])
    load(engine, storage, ["topjobs"])

    publish_role_profiles(engine, ["topjobs"], now=NOW)

    mid = sorted(rows(engine, role_profiles, career_level="MID_LEVEL"), key=lambda r: r["profile_version"])
    assert [(p["profile_version"], p["profile_status"], p["job_posting_count"]) for p in mid] == [
        ("2026-10-18", "ARCHIVED", 3), ("2026-10-18.2", "PUBLISHED", 4)]  # versions never change


def ssks_client(**fake):
    return SSKSClient("http://ssks.test/ssks", session=FakeSSKS(**fake), retry_wait=0)


def test_the_domain_is_the_roles_in_ssks(engine):
    publish_role_profiles(engine, ["topjobs"], now=NOW, client=ssks_client(domains={"RL-000016": ["DOM-PEOPLE"]}),
                          submit=False)

    mid = rows(engine, role_profiles, career_level="MID_LEVEL")[0]
    assert (mid["role_id"], mid["sector"], mid["domain_id"]) == ("RL-000016", "HR", "DOM-PEOPLE")


def test_without_an_ssks_domain_the_sectors_is_used_and_a_new_one_is_a_new_version(engine):
    publish_role_profiles(engine, ["topjobs"], now=NOW)  # no SSKS: the HR sector's domain
    assert {p["domain_id"] for p in rows(engine, role_profiles)} == {"DOM-HR"}

    result = publish_role_profiles(engine, ["topjobs"], now=NOW + timedelta(days=1), submit=False,
                                   client=ssks_client(domains={"RL-000016": ["DOM-PEOPLE"]}))

    # Versions never change: new ones. Archived: the old MID_LEVEL one and the old SENIOR draft.
    assert (result.published, result.drafts, result.archived, result.retired_published) == (1, 1, 2, 0)
    mid = sorted(rows(engine, role_profiles, career_level="MID_LEVEL"), key=lambda r: r["profile_version"])
    assert [(p["profile_version"], p["profile_status"], p["domain_id"]) for p in mid] == [
        ("2026-10-18", "ARCHIVED", "DOM-HR"), ("2026-10-18.2", "PUBLISHED", "DOM-PEOPLE")]
    assert publish_role_profiles(engine, ["topjobs"], now=NOW + timedelta(days=2), submit=False,
                                 client=ssks_client(domains={"RL-000016": ["DOM-PEOPLE"]})).unchanged == 2


def test_names_with_the_same_ssks_role_are_one_profile(engine, storage):
    storage.write_jsonl("topjobs", [ad("1"), ad("2"), ad("3"), ad("4", title="People Partner")])
    write_profile(storage, ["topjobs"])
    load(engine, storage, ["topjobs"])
    analysed, _, _ = load_analysed(engine, ["topjobs"], False, SkillLexicon.load())
    matches = {"People Partner": SSKSMatch("exact", "RL-000016", "human resources officer")}

    profiles, unmapped = build_profiles(analysed, RoleTaxonomy.load(), "2026-10-18", {}, matches,
                                        role_domains={"RL-000016": "DOM-HR"})

    assert unmapped == {"Office Assistant": 1}  # still loaded: the loader never deletes ads
    assert [(p.role, p.role_id, p.career_level, len(p.items)) for p in profiles] == [
        ("HR Executive / Officer", "RL-000016", "MID_LEVEL", 4)]  # titled with the name of most of its ads
    with engine.begin() as conn:
        publish(conn, profiles, NOW)
    profile = rows(engine, role_profiles)[0]
    assert "People Partner" in profile["observed_titles"] and profile["domain_id"] == "DOM-HR"


LATER = datetime(2027, 1, 20, 6, 0, tzinfo=timezone.utc)  # the window starts on 22 Oct 2026


def close_ads(engine, storage, *job_ids):
    """By LATER, these ads closed on 17 Oct and fell out of the window; the fixture's others are still listed."""
    ads = [ad("1"), ad("2", experience="3–5 years"), ad("3", experience=None), ad("4", title="Senior HR Executive"),
           ad("5", title="Office Assistant")]
    storage.write_jsonl("topjobs", [
        ad(a.job_id, title=a.job_title, status=EXPIRED) if a.job_id in job_ids
        else ad(a.job_id, title=a.job_title, experience=a.experience_level, seen="2027-01-19T08:00:00+00:00")
        for a in ads] + [ad("6", status=EXPIRED, seen=LONG_AGO)])
    write_profile(storage, ["topjobs"])
    load(engine, storage, ["topjobs"])


def current_profiles(engine):
    return sorted((p["career_level"], p["profile_status"]) for p in rows(engine, role_profiles)
                  if p["profile_status"] != "ARCHIVED")


@pytest.mark.parametrize(("closed", "left"), [
    (("2", "3"), [("MID_LEVEL", "DRAFT"), ("SENIOR", "DRAFT")]),  # one HR Executive ad left: a new DRAFT
    (("1", "2", "3"), [("SENIOR", "DRAFT")]),  # none left: no MID_LEVEL profile at all
])
def test_a_role_and_level_with_too_few_recent_ads_has_no_published_profile(engine, storage, closed, left):
    """5 Dec 2026: C03 kept reading profiles whose role and level had too few ads left."""
    publish_role_profiles(engine, ["topjobs"], now=NOW, client=ssks_client(), submit=False)
    assert current_profiles(engine) == [("MID_LEVEL", "PUBLISHED"), ("SENIOR", "DRAFT")]
    close_ads(engine, storage, *closed)

    result = publish_role_profiles(engine, ["topjobs"], now=LATER, client=ssks_client(), submit=False)

    assert current_profiles(engine) == left
    assert (result.archived, result.retired_published, result.nothing_retired) == (1, 1, False)
    assert "1 published ones because their role and level has too few ads in the last 90 days" in summary(result)


@pytest.mark.parametrize("client", [None, "down"])
def test_without_an_ssks_answer_for_every_role_nothing_is_retired(engine, storage, client):
    """Without SSKS, roles it matched have no id in that run only: their profiles must not disappear."""
    publish_role_profiles(engine, ["topjobs"], now=NOW, client=ssks_client(), submit=False)
    close_ads(engine, storage, "1", "2", "3")

    result = publish_role_profiles(engine, ["topjobs"], now=LATER, submit=False,
                                   client=ssks_client(down=True) if client else None)

    assert ("MID_LEVEL", "PUBLISHED") in current_profiles(engine)  # kept, though its ads have closed
    assert (result.archived, result.nothing_retired) == (0, True)
    assert summary(result).endswith("old profiles kept: SSKS didn't answer every role name")


def test_a_profile_counts_the_ads_of_the_last_90_days_open_or_closed(engine, storage):
    """Choice B (5 Dec 2026): an ad that closed recently still shows what employers ask for."""
    storage.write_jsonl("topjobs", [ad("1"), ad("2", status=EXPIRED), ad("3", status=EXPIRED),
                                    ad("6", status=EXPIRED, seen=LONG_AGO)])
    write_profile(storage, ["topjobs"])
    load(engine, storage, ["topjobs"])

    publish_role_profiles(engine, ["topjobs"], now=NOW)

    mid = rows(engine, role_profiles, career_level="MID_LEVEL", profile_status="PUBLISHED")[0]
    assert mid["job_posting_count"] == 3  # 1 open and 2 closed in October; ad 6 (July) is too old
