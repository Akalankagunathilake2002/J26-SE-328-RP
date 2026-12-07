"""CV retention: an applicant's CV is kept while the job is open and for ``SKILLBRIDGE_CV_RETENTION_DAYS``
(default 180) after it closed, then deleted. 0 keeps every CV.

Only the CV file is deleted. The application stays (the details the student agreed to share, and its
status), so the company and the student keep the record; the company's Applicants page simply shows no CV.
A student who withdraws deletes the application and its CV at once (app/companies/store.py).

A job closes on its closing date, or on the day the company closed it, whichever is first (Sri Lanka
dates). A published job without a closing date never closes here. The sync container runs this every hour
(app/collectors/schedule.py); it only deletes what has passed the limit, so running it often changes nothing.
"""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.engine import Connection, Engine

from app.companies.store import SRI_LANKA, today
from app.database.companies import application_cvs, company_vacancies, vacancy_applications

log = logging.getLogger(__name__)

DEFAULT_DAYS = 180


def closed_on(closing_date: date | None, status: str, updated_at: datetime | None) -> date | None:
    """The day a job closed (None: still open, or no closing date)."""
    days = [closing_date] if closing_date else []
    if status == "CLOSED" and updated_at is not None:
        if updated_at.tzinfo is None:  # SQLite gives naive datetimes; they are stored in UTC
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        days.append(updated_at.astimezone(SRI_LANKA).date())
    return min(days) if days else None


def expired_cvs(conn: Connection, days: int, on: date) -> list[uuid.UUID]:
    """The applications whose CV is past the limit on ``on``."""
    v, a, c = company_vacancies.c, vacancy_applications.c, application_cvs.c
    rows = conn.execute(
        select(c.application_id, v.closing_date, v.status, v.updated_at)
        .join(vacancy_applications, a.application_id == c.application_id)
        .join(company_vacancies, v.vacancy_id == a.vacancy_id)
    ).all()
    limit = on - timedelta(days=days)
    return [row.application_id for row in rows
            if (closed := closed_on(row.closing_date, row.status, row.updated_at)) and closed < limit]


def delete_expired_cvs(engine: Engine, days: int = DEFAULT_DAYS, on: date | None = None) -> int:
    """Delete the CVs past the limit; returns how many. ``days`` 0 deletes nothing."""
    if days <= 0:
        return 0
    with engine.begin() as conn:
        ids = expired_cvs(conn, days, on or today())
        if ids:
            conn.execute(delete(application_cvs).where(application_cvs.c.application_id.in_(ids)))
    if ids:
        log.info("Deleted %d CVs of jobs that closed more than %d days ago", len(ids), days)
    return len(ids)
