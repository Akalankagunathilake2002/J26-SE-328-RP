"""GET /jobs/insights/...: skill clusters, the salary value of skills, rising and declining skills, and
insights for companies. See app/insights/__init__.py for what each one is.

GET /jobs/insights            everything in one document
GET /jobs/insights/clusters   ?sector=IT for one sector
GET /jobs/insights/salaries
GET /jobs/insights/trends     ?window_days=30 (7–180; another length than 30 needs the database)
GET /jobs/insights/company

With SKILLBRIDGE_DATABASE_URL set they are built from the database and kept for INSIGHTS_CACHE_SECONDS;
after that the old copy is still served while a background thread rebuilds it. Without a database, or if it
can't be reached, they are read from data/processed/insights.json, which the sync writes. Like Market Pulse,
no login is needed: the figures are about the market, with no personal data and no company names.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time

from fastapi import APIRouter, HTTPException, Query

from app.collectors.config import load_sectors, load_settings, load_sites
from app.insights.build import FILE_NAME, build_insights
from app.insights.trends import WINDOW_DAYS as TREND_DAYS
from app.insights.trends import skill_trends

log = logging.getLogger(__name__)

CACHE_SECONDS = float(os.environ.get("INSIGHTS_CACHE_SECONDS", "600"))
NO_INSIGHTS = "No insights yet. Collect ads first: python -m app.collectors.run --site topjobs --sector all"

router = APIRouter(prefix="/jobs/insights", tags=["insights"])


class _Cache:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.url: str | None = None
        self.engine = None
        self.at = 0.0
        self.value: dict | None = None  # {"insights": ..., "ads": [...], "as_of": date}
        self.refreshing = False


_cache = _Cache()


@router.get("")
def insights() -> dict:
    return _document()[0]


@router.get("/clusters")
def clusters(sector: str | None = None) -> dict:
    document, _ = _document()
    if sector is None:
        return {**_header(document), **document["clusters"]}
    by_sector = document["clusters_by_sector"]
    if sector not in by_sector:
        raise HTTPException(status_code=404, detail=f"Unknown sector {sector!r}. Sectors: {', '.join(by_sector)}")
    return {**_header(document), "sector": sector, **by_sector[sector]}


@router.get("/salaries")
def salaries() -> dict:
    document, _ = _document()
    return {**_header(document), **document["salaries"]}


@router.get("/trends")
def trends(window_days: int = Query(TREND_DAYS, ge=7, le=180)) -> dict:
    document, cached = _document()
    header = {key: value for key, value in _header(document).items() if key != "window_days"}
    if window_days == document["trends"]["window_days"]:
        return {**header, **document["trends"]}
    if cached is None:
        raise HTTPException(status_code=400, detail=f"Only window_days={TREND_DAYS} is available without the database")
    return {**header, **skill_trends(cached["ads"], window_days, cached["as_of"])}


@router.get("/company")
def company() -> dict:
    document, _ = _document()
    return {**_header(document), **document["company"]}


def _header(document: dict) -> dict:
    return {key: document.get(key) for key in ("data_source", "generated_at", "as_of", "window_days")}


def _document() -> tuple[dict, dict | None]:
    """The insights, and the cache entry they came from (None: read from the file)."""
    settings = load_settings()
    cached = database_insights(settings.database_url) if settings.database_url else None
    if cached is not None:
        return {**cached["insights"], "data_source": "database"}, cached
    path = settings.data_dir / "processed" / FILE_NAME
    if not path.is_file():
        raise HTTPException(status_code=404, detail=NO_INSIGHTS)
    return {**json.loads(path.read_text(encoding="utf-8")), "data_source": "file"}, None


def database_insights(url: str) -> dict | None:
    with _cache.lock:
        if _cache.url == url and _cache.value is not None:
            if time.monotonic() - _cache.at >= CACHE_SECONDS and not _cache.refreshing:
                _cache.refreshing = True
                threading.Thread(target=refresh, args=(url,), daemon=True).start()
            return _cache.value
    return refresh(url)


def refresh(url: str) -> dict | None:
    """Rebuild the insights from the database (also called at start-up to warm the cache)."""
    from sqlalchemy import create_engine

    from app.insights.database import load_insight_ads

    try:
        with _cache.lock:
            if _cache.url != url or _cache.engine is None:
                _cache.url, _cache.engine, _cache.value, _cache.at = url, create_engine(url, pool_pre_ping=True), None, 0.0
            engine = _cache.engine
        loaded = load_insight_ads(engine, [name for name, site in load_sites().items() if site.enabled])
        value = None
        if loaded is not None:
            ads, generated_at = loaded
            document = build_insights(ads, load_sectors(), generated_at)
            as_of = max((ad.seen for ad in ads if ad.seen), default=None)
            value = {"insights": document, "ads": ads, "as_of": as_of}
    except Exception:  # the page still works from the file
        log.exception("Insights: database not available, using the file")
        value = None
    with _cache.lock:
        _cache.refreshing = False
        if value is not None:
            _cache.value, _cache.at = value, time.monotonic()
        return value
