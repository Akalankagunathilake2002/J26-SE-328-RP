"""CV retention (app/companies/retention.py): CVs of jobs closed longer than the limit are deleted, the
applications stay. On a temporary SQLite database, through the company API."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.collectors import schedule
from app.collectors.config import load_settings
from app.companies.retention import closed_on, delete_expired_cvs
from app.database.companies import application_cvs, company_vacancies, vacancy_applications
from tests.test_companies import apply, as_, client, company_with_job, db  # noqa: F401  (fixtures)

TODAY = date(2027, 6, 30)


def count(engine, table):
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(table)).scalar_one()


def with_closing(engine, vacancy_id, closing, status="PUBLISHED", updated=None):
    values = {"closing_date": closing, "status": status}
    if updated:
        values["updated_at"] = updated
    with engine.begin() as conn:
        conn.execute(update(company_vacancies).where(company_vacancies.c.vacancy_id == uuid.UUID(vacancy_id))
                     .values(**values))


def test_closed_on():
    evening = datetime(2027, 1, 10, 20, 0, tzinfo=timezone.utc)  # 11 January in Sri Lanka
    assert closed_on(date(2027, 1, 31), "PUBLISHED", evening) == date(2027, 1, 31)
    assert closed_on(date(2027, 1, 31), "CLOSED", evening) == date(2027, 1, 11)  # closed before the closing date
    assert closed_on(None, "CLOSED", evening) == date(2027, 1, 11)
    assert closed_on(None, "PUBLISHED", evening) is None  # open with no closing date: kept


def test_cvs_of_jobs_closed_long_ago_are_deleted_and_the_applications_stay(client, db):
    vacancy_id = company_with_job(client)
    assert apply(client, vacancy_id).status_code == 201
    assert count(db, application_cvs) == 1

    with_closing(db, vacancy_id, TODAY - timedelta(days=180))  # exactly the limit: kept
    assert delete_expired_cvs(db, 180, TODAY) == 0
    with_closing(db, vacancy_id, TODAY - timedelta(days=181))
    assert delete_expired_cvs(db, 0, TODAY) == 0  # 0 keeps every CV
    assert delete_expired_cvs(db, 180, TODAY) == 1
    assert count(db, application_cvs) == 0 and count(db, vacancy_applications) == 1
    assert delete_expired_cvs(db, 180, TODAY) == 0  # nothing left to do

    applicant = client.get("/jobs/company/applications", headers=as_("hr")).json()[0]
    assert applicant["cv_file_name"] is None  # the Applicants page shows no CV
    assert client.get(f"/jobs/company/applications/{applicant['application_id']}/cv", headers=as_("hr")).status_code == 404


def test_a_job_the_company_closed_counts_from_that_day(client, db):
    vacancy_id = company_with_job(client)
    assert apply(client, vacancy_id).status_code == 201
    closed = datetime(2026, 12, 1, 3, 0, tzinfo=timezone.utc)
    with_closing(db, vacancy_id, date(2027, 6, 1), status="CLOSED", updated=closed)
    assert delete_expired_cvs(db, 180, TODAY) == 1  # closed on 1 Dec 2026: 211 days ago


def test_an_open_job_keeps_its_cvs(client, db):
    vacancy_id = company_with_job(client)
    assert apply(client, vacancy_id).status_code == 201
    with_closing(db, vacancy_id, None)
    assert delete_expired_cvs(db, 1, TODAY) == 0


def test_the_schedule_runs_it_and_never_fails(client, db, monkeypatch, caplog):
    vacancy_id = company_with_job(client)
    assert apply(client, vacancy_id).status_code == 201
    with_closing(db, vacancy_id, date(2020, 1, 1))
    monkeypatch.setenv("SKILLBRIDGE_CV_RETENTION_DAYS", "0")
    assert schedule.delete_old_cvs(load_settings()) is None  # switched off
    monkeypatch.setenv("SKILLBRIDGE_CV_RETENTION_DAYS", "180")
    assert schedule.delete_old_cvs(load_settings()) == 1
    monkeypatch.setenv("SKILLBRIDGE_DATABASE_URL", "postgresql+psycopg://user:secret@127.0.0.1:1/skillaro")
    assert schedule.delete_old_cvs(load_settings()) is None
    assert "Old CVs not checked" in caplog.text and "secret" not in caplog.text


@pytest.mark.parametrize("value, expected", [("", 180), ("0", 0), ("30", 30)])
def test_the_setting(value, expected):
    assert load_settings({"SKILLBRIDGE_CV_RETENTION_DAYS": value}).cv_retention_days == expected


def test_a_wrong_setting_is_refused():
    with pytest.raises(ValueError, match="SKILLBRIDGE_CV_RETENTION_DAYS"):
        load_settings({"SKILLBRIDGE_CV_RETENTION_DAYS": "-5"})
