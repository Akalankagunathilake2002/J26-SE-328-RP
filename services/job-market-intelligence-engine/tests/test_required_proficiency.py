"""Required proficiency levels in the role profiles C03 reads, on a temporary SQLite database."""

from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select

from app.collectors.models import JobAd, ListingEntry
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.database.contract import metadata, requirement_evidence, role_profile_requirements, role_profiles
from app.database.loader import load
from app.database.role_profiles import level_report, preview_levels, publish_role_profiles
from app.processing.skills import write_profile

NOW = datetime(2026, 11, 24, 6, 0, tzinfo=timezone.utc)
SEEN = "2026-10-17T08:00:00+00:00"
ADS = [  # (job id, company, text): all HR Executive (MID_LEVEL). Each at least 15 words (MIN_WORDS), with
    # filler words chosen not to match any other lexicon skill, so only Excel/Communication/Payroll are found.
    ("1", "Alpha Holdings",
     "Requirements:\nWorking knowledge of MS Excel is required for this role, suitable for anyone willing "
     "to join our busy team quickly and reliably every single weekday without any trouble at all.\n"
     "Excellent communication skills are expected of every candidate who wishes to apply for this role.\n"
     "Experience with payroll processing for a small group of people is wanted for this particular role."),
    ("2", "Beta Lanka",
     "Requirements:\nWorking knowledge of MS Excel is needed to help a small friendly team that meets "
     "weekly and enjoys working together closely on a wide range of different tasks every single week.\n"
     "Good communication skills are needed to speak with colleagues who work in different parts of the firm."),
    ("3", "Gamma PLC",
     "Requirements:\nAdvanced Excel skills are required for a small friendly team based near a quiet and "
     "pleasant part of the city, where everyone enjoys their work and their colleagues very much indeed.\n"
     "Excellent communication skills are required for this role, which suits a friendly and cheerful person."),
    ("4", "Alpha Holdings",  # Alpha again: counts once
     "Requirements:\nWorking knowledge of MS Excel is required to help a small friendly team that enjoys "
     "working together closely on a wide range of different tasks every single week without any trouble."),
]


@pytest.fixture
def engine(tmp_path):
    storage = Storage(tmp_path / "data")
    for job_id, _, _ in ADS:
        storage.save_raw(ListingEntry("topjobs", job_id, f"https://www.topjobs.lk/ad?jc={job_id}", "HR", "HAT"),
                         "<html></html>", SEEN)
    storage.write_jsonl("topjobs", [
        clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["HR"],
                       job_title="HR Executive", company=company, description_text=text, collected_at=SEEN,
                       last_seen_at=SEEN))
        for job_id, company, text in ADS
    ])
    storage.append_sync_log({"synced_at": SEEN, "site": "topjobs", "live_on_homepage": 1, "listed": 4, "new_ads": 4,
                             "active": 4, "expired": 0, "removed": 0, "reactivated": 0, "unconfirmed": 0})
    write_profile(storage, ["topjobs"])
    engine = create_engine(f"sqlite:///{tmp_path / 'skillaro.db'}")
    load(engine, storage, ["topjobs"])
    metadata.create_all(engine)
    return engine


def requirements(engine):
    r, p = role_profile_requirements.c, role_profiles.c
    with engine.connect() as conn:
        reqs = conn.execute(select(r.requirement_id, r.standard_name, r.required_proficiency_level,
                                   r.required_proficiency_score)
                            .join(role_profiles, p.profile_id == r.profile_id)
                            .where(p.profile_status == "PUBLISHED")).mappings().all()
        evidence = {}
        for req in reqs:
            evidence[req["standard_name"]] = conn.execute(
                select(requirement_evidence.c.job_id, requirement_evidence.c.text_excerpt)
                .where(requirement_evidence.c.requirement_id == req["requirement_id"])
                .order_by(requirement_evidence.c.job_id)).all()
    return {req["standard_name"]: (req["required_proficiency_level"],
                                   float(req["required_proficiency_score"]) if req["required_proficiency_score"] else None)
            for req in reqs}, evidence


def test_off_by_default_nothing_changes(engine):
    publish_role_profiles(engine, ["topjobs"], now=NOW)
    levels, evidence = requirements(engine)
    assert set(levels.values()) == {(None, None)}
    assert [job for job, _ in evidence["Microsoft Excel"]] == ["1", "2", "3", "4"]


def test_levels_are_the_mean_of_every_independent_detection(engine):
    """Agreed with C03 (Salma), corrected 9 Dec 2026: every independent ad counts (not only those stating
    the same level), the score is their mean, and the level is the one nearest that mean."""
    result = publish_role_profiles(engine, ["topjobs"], now=NOW, levels=True)
    levels, evidence = requirements(engine)

    # Excel: Alpha (ads 1 and 4: one source) and Beta say INTERMEDIATE, Gamma says ADVANCED.
    # Mean of (0.6667, 0.6667, 1.0) = 0.7778, nearest INTERMEDIATE (not plain majority's 0.6667).
    assert levels["Microsoft Excel"] == ("INTERMEDIATE", 0.7778)
    assert [job for job, _ in evidence["Microsoft Excel"]] == ["1", "2", "3"]  # every detection, not a subset
    assert evidence["Microsoft Excel"][0][1].startswith("Working knowledge of MS Excel is required")
    # Communication: Alpha and Gamma say ADVANCED, Beta says INTERMEDIATE.
    # Mean of (1.0, 0.6667, 1.0) = 0.8889, nearest ADVANCED.
    assert levels["Communication"] == ("ADVANCED", 0.8889)
    assert [job for job, _ in evidence["Communication"]] == ["1", "2", "3"]
    assert evidence["Communication"][0][1].startswith("Excellent communication skills are expected")
    # Payroll: one ad only → below the minimum of 2 detections → NULL; the evidence keeps the sentence
    # around the skill, as it does for any requirement with no level.
    payroll = next(name for name in levels if "ayroll" in name)
    assert levels[payroll] == (None, None)
    assert evidence[payroll] == [("1", "Experience with payroll processing for a small group of people is "
                                       "wanted for this particular role.")]
    assert result.with_level == 2
    from app.database.role_profiles import summary
    assert "2 with a required proficiency level" in summary(result)


def test_levels_are_part_of_the_version(engine):
    # A different `now` each call (as a real daily sync would give), so "latest" isn't a tie.
    a_day_later = NOW.replace(day=NOW.day + 1)
    two_days_later = NOW.replace(day=NOW.day + 2)
    publish_role_profiles(engine, ["topjobs"], now=NOW)
    switched = publish_role_profiles(engine, ["topjobs"], now=a_day_later, levels=True)
    assert (switched.published, switched.archived) == (1, 1)  # the levels changed: a new version
    again = publish_role_profiles(engine, ["topjobs"], now=two_days_later, levels=True)
    assert (again.published, again.unchanged) == (0, 1)


def test_the_preview_writes_nothing(engine, tmp_path):
    out = tmp_path / "preview.csv"
    report = level_report(preview_levels(engine, ["topjobs"], None, now=NOW), out)

    with engine.connect() as conn:
        assert conn.execute(select(role_profiles)).first() is None
    assert "requirements with a level: 2 of 3 (67%)" in report
    assert "skill positions that didn't match the ad text (skipped): 0 of" in report
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("role,career_level,status,skill,")
    excel = next(line for line in lines if line.split(",")[3] == "Microsoft Excel")
    assert "INTERMEDIATE" in excel
    assert "0.7778" in excel
    assert "topjobs:1 topjobs:2 topjobs:3" in excel  # every detection, not only the INTERMEDIATE ones
    assert "INTERMEDIATE:2" in excel
    assert "ADVANCED:1" in excel


def test_a_changed_score_writes_a_new_version_even_when_the_level_does_not(tmp_path):
    """Fixed 11 Dec 2026 (Salma's review): the fingerprint compared the required level but not its score,
    so a profile whose mean moved without crossing into a different nearest level (more ads agreeing, but
    still closest to the same level) was wrongly treated as unchanged, and kept a stale score forever."""
    storage = Storage(tmp_path / "data")
    texts = {
        "1": "Requirements:\nGood knowledge of Java is required for a small friendly team that enjoys "
             "working together closely on a wide range of different tasks every single week without any "
             "trouble at all.",
        "2": "Requirements:\nGood knowledge of Java is required for a small friendly team that meets "
             "weekly and enjoys working together closely on a wide range of different tasks every single "
             "week without fail.",
        "3": "Requirements:\nWe are a small friendly team that enjoys working together closely on a wide "
             "range of different tasks every single week without facing any trouble, in a quiet pleasant "
             "location here.",
    }
    companies = {"1": "Alpha", "2": "Beta", "3": "Gamma"}
    for job_id, text in texts.items():
        storage.save_raw(ListingEntry("topjobs", job_id, f"https://www.topjobs.lk/ad?jc={job_id}", "IT", "SD"),
                         "<html></html>", SEEN)
    storage.write_jsonl("topjobs", [
        clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["IT"],
                       job_title="Software Developer", company=companies[job_id], description_text=text,
                       collected_at=SEEN, last_seen_at=SEEN))
        for job_id, text in texts.items()
    ])
    storage.append_sync_log({"synced_at": SEEN, "site": "topjobs", "live_on_homepage": 1, "listed": 3, "new_ads": 3,
                             "active": 3, "expired": 0, "removed": 0, "reactivated": 0, "unconfirmed": 0})
    write_profile(storage, ["topjobs"])
    engine = create_engine(f"sqlite:///{tmp_path / 'skillaro.db'}")
    load(engine, storage, ["topjobs"])
    metadata.create_all(engine)

    publish_role_profiles(engine, ["topjobs"], now=NOW, levels=True)
    levels, _ = requirements(engine)
    assert levels["Java"] == ("INTERMEDIATE", 0.6667)  # 2 of 2 detections agree

    # A 4th ad arrives, stating ADVANCED: the mean moves to 0.7778, still nearest INTERMEDIATE.
    texts["4"] = ("Requirements:\nStrong knowledge of Java is required for a small friendly team that "
                 "enjoys working together closely on a wide range of different tasks every single week "
                 "without facing much trouble.")
    companies["4"] = "Delta"
    storage.save_raw(ListingEntry("topjobs", "4", "https://www.topjobs.lk/ad?jc=4", "IT", "SD"),
                     "<html></html>", SEEN)
    storage.write_jsonl("topjobs", [
        clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["IT"],
                       job_title="Software Developer", company=companies[job_id], description_text=text,
                       collected_at=SEEN, last_seen_at=SEEN))
        for job_id, text in texts.items()
    ])
    write_profile(storage, ["topjobs"])  # re-extracts skill mentions for the new ad too
    load(engine, storage, ["topjobs"])

    a_day_later = NOW.replace(day=NOW.day + 1)  # a different `now`, so "latest" isn't a created_at tie
    result = publish_role_profiles(engine, ["topjobs"], now=a_day_later, levels=True)
    assert (result.published, result.archived) == (1, 1)  # a new version, even though the level is the same
    levels, _ = requirements(engine)
    assert levels["Java"] == ("INTERMEDIATE", 0.7778)

    again = publish_role_profiles(engine, ["topjobs"], now=NOW.replace(day=NOW.day + 2), levels=True)
    assert (again.published, again.unchanged) == (0, 1)  # stable once the score itself stops moving


def test_years_alone_never_produce_a_published_level(tmp_path):
    """Experience independence, tested at the profile-building level too (Salma's review, 11 Dec 2026): a
    bare year count next to a skill, in ads from two different companies, must not give it a level, even
    though two ads would otherwise be enough."""
    years_ads = [  # 3 ads (MIN_ADS_WITH_TEXT), so the profile is PUBLISHED, not left as a DRAFT
        ("1", "Delta Systems",
         "Requirements:\n5 years in Java is wanted for a small friendly team that meets weekly and enjoys "
         "working together closely on a wide range of different tasks every single week without any trouble."),
        ("2", "Epsilon Software",
         "Requirements:\n5 years in Java is wanted for a small friendly team that enjoys working together "
         "closely on a wide range of different tasks every single week without any trouble at all please."),
        ("3", "Zeta Technologies",
         "Requirements:\n5 years in Java is wanted for a small friendly team that enjoys working together "
         "closely on a wide range of different tasks every single week without facing any trouble at all."),
    ]
    storage = Storage(tmp_path / "data")
    for job_id, _, _ in years_ads:
        storage.save_raw(ListingEntry("topjobs", job_id, f"https://www.topjobs.lk/ad?jc={job_id}", "IT", "SD"),
                         "<html></html>", SEEN)
    storage.write_jsonl("topjobs", [
        clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}", sectors=["IT"],
                       job_title="Software Developer", company=company, description_text=text, collected_at=SEEN,
                       last_seen_at=SEEN))
        for job_id, company, text in years_ads
    ])
    storage.append_sync_log({"synced_at": SEEN, "site": "topjobs", "live_on_homepage": 1, "listed": 3, "new_ads": 3,
                             "active": 3, "expired": 0, "removed": 0, "reactivated": 0, "unconfirmed": 0})
    write_profile(storage, ["topjobs"])
    engine = create_engine(f"sqlite:///{tmp_path / 'skillaro.db'}")
    load(engine, storage, ["topjobs"])
    metadata.create_all(engine)

    publish_role_profiles(engine, ["topjobs"], now=NOW, levels=True)
    levels, evidence = requirements(engine)
    assert levels["Java"] == (None, None)  # three ads, but none states a level in words
    assert [job for job, _ in evidence["Java"]] == ["1", "2", "3"]  # the evidence is still kept
