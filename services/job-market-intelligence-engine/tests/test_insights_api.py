"""The insights document and API (app/insights/build.py, database.py, api.py): the same document from the
database and from processed/insights.json, on a temporary SQLite database."""

import json
import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

import app.insights.build as build
import app.main as main
from app.collectors.config import load_sectors
from app.collectors.models import EXPIRED, ListingEntry
from app.collectors.storage import Storage
from app.database.loader import load
from app.insights import api
from app.insights.database import load_insight_ads
from app.processing.skills import write_profile
from tests.test_market_pulse_db import ad

client = TestClient(main.app)
IT_TEXT = ("Requirements:\nStrong knowledge of Python and SQL\nExperience with Git and REST APIs\n"
           "Good communication skills and a degree in Computer Science")
HR_SKILLS = {"English", "HR administration & records", "Labour law & statutory compliance", "Microsoft Excel", "Payroll"}
IT_SKILLS = {"Git", "Python", "REST APIs", "SQL"}


@pytest.fixture
def storage(tmp_path):
    """6 HR ads, 6 developer ads, an expired HR ad and a flyer, with the processed files written."""
    storage = Storage(tmp_path / "data")
    ads = [ad(str(i)) for i in range(1, 7)]
    ads += [ad(str(i), sectors=("IT",), job_title="Software Engineer", description_text=IT_TEXT) for i in range(7, 13)]
    ads += [ad("13", status=EXPIRED), ad("14", description_text="We're hiring!")]
    for item in ads:
        entry = ListingEntry("topjobs", item.job_id, item.url, item.sectors[0], "HAT")
        storage.save_raw(entry, "<html></html>", "2026-10-17T08:00:00+00:00")
    storage.write_jsonl("topjobs", ads)
    storage.append_sync_log({"synced_at": "2026-10-18T08:00:00+00:00", "site": "topjobs", "live_on_homepage": 3245,
                             "listed": 207, "new_ads": 14, "active": 13, "expired": 1, "removed": 0,
                             "reactivated": 0, "unconfirmed": 0})
    write_profile(storage, ["topjobs"])
    return storage


@pytest.fixture
def db_url(tmp_path, storage):
    url = f"sqlite:///{tmp_path / 'job_market.db'}"
    load(create_engine(url), storage, ["topjobs"])
    return url


def file_document(storage):
    return json.loads((storage.processed_dir / build.FILE_NAME).read_text(encoding="utf-8"))


def test_the_sync_writes_the_insights_with_the_profile(storage):
    document = file_document(storage)
    assert document["ads"] == 14 and document["ads_with_text"] == 13  # the expired ad counts: seen in the window
    groups = sorted(({s["skill"] for s in c["skills"]} for c in document["clusters"]["clusters"]), key=sorted)
    assert groups == [HR_SKILLS, IT_SKILLS]
    assert document["clusters"]["standalone"] == ["Communication"]  # in every ad: it tells nothing
    assert set(document["clusters_by_sector"]) == set(load_sectors())


def test_the_database_gives_the_same_insights_as_the_file(storage, db_url):
    ads, generated_at = load_insight_ads(create_engine(db_url), ["topjobs"])
    from_db = build.build_insights(ads, load_sectors(), generated_at)
    assert generated_at == "2026-10-18T08:00:00+00:00"  # the last sync
    assert {**from_db, "generated_at": None} == {**file_document(storage), "generated_at": None}


@pytest.fixture
def api_env(monkeypatch, storage):
    monkeypatch.setenv("SKILLBRIDGE_DATA_DIR", str(storage.root))
    monkeypatch.setattr(api, "_cache", api._Cache())
    return monkeypatch


def test_the_api_reads_the_database_when_it_is_set(api_env, db_url):
    api_env.setenv("SKILLBRIDGE_DATABASE_URL", db_url)
    body = client.get("/jobs/insights/clusters").json()
    assert body["data_source"] == "database" and body["window_days"] == 90 and len(body["clusters"]) == 2
    hr = client.get("/jobs/insights/clusters", params={"sector": "HR"}).json()
    assert hr["sector"] == "HR" and hr["clusters"] == []  # every HR ad asks for the same skills: nothing to learn
    assert client.get("/jobs/insights/clusters", params={"sector": "Space"}).status_code == 404
    trends = client.get("/jobs/insights/trends", params={"window_days": 14}).json()
    assert trends["window_days"] == 14 and trends["enough_history"] is False
    assert client.get("/jobs/insights/salaries").json()["enough_data"] is False
    assert client.get("/jobs/insights/company").json()["posting_days"]["busiest"] == "Saturday"  # 17 Oct 2026
    assert set(client.get("/jobs/insights").json()) >= {"clusters", "salaries", "trends", "company"}


def test_the_api_uses_the_file_without_a_database(api_env):
    api_env.delenv("SKILLBRIDGE_DATABASE_URL", raising=False)
    body = client.get("/jobs/insights/trends").json()
    assert body["data_source"] == "file" and body["window_days"] == 30
    assert client.get("/jobs/insights/trends", params={"window_days": 14}).status_code == 400


def test_the_api_falls_back_to_the_file_when_the_database_is_down(api_env, caplog):
    api_env.setenv("SKILLBRIDGE_DATABASE_URL", "postgresql+psycopg://user:secret@127.0.0.1:1/skillaro")
    assert client.get("/jobs/insights/salaries").json()["data_source"] == "file"
    assert "secret" not in caplog.text  # the password is never logged


def test_no_insights_without_data(api_env, tmp_path):
    api_env.setenv("SKILLBRIDGE_DATA_DIR", str(tmp_path / "empty"))
    api_env.delenv("SKILLBRIDGE_DATABASE_URL", raising=False)
    assert client.get("/jobs/insights").status_code == 404


def test_a_problem_in_the_insights_never_stops_the_skill_profile(tmp_path, storage, monkeypatch, caplog):
    def broken(*args, **kwargs):
        raise ValueError("broken")

    monkeypatch.setattr(build, "write_insights", broken)
    with caplog.at_level(logging.ERROR):
        md_path, json_path = write_profile(storage, ["topjobs"])
    assert json_path.is_file() and "Could not write the insights" in caplog.text
