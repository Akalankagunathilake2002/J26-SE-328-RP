"""All insights in one document: processed/insights.json (written with the skill profile) and the API.

Clusters, salaries and salary alignment use the ads seen live in the ``WINDOW_DAYS`` up to the newest data
(open or closed since), like the role profiles' 90-day window. Trends and posting behaviour use every ad
collected, because they compare periods.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

from app.insights.clusters import clusters_by_sector, skill_clusters
from app.insights.company import company_insights
from app.insights.model import InsightAd, from_analysed
from app.insights.salary import salary_insights
from app.insights.trends import skill_trends
from app.processing.skills import AnalysedAd

WINDOW_DAYS = 90
FILE_NAME = "insights.json"


def build_insights(ads: list[InsightAd], sectors: Sequence[str], generated_at: str | None = None,
                   window_days: int = WINDOW_DAYS, as_of: date | None = None) -> dict:
    as_of = as_of or max((ad.seen for ad in ads if ad.seen), default=None)
    recent = [ad for ad in ads if as_of and ad.seen and ad.seen > as_of - timedelta(days=window_days)]
    return {
        "generated_at": generated_at,
        "as_of": as_of.isoformat() if as_of else None,
        "window_days": window_days,
        "ads": len(recent),
        "ads_with_text": sum(ad.has_text for ad in recent),
        "sectors": list(sectors),
        "clusters": skill_clusters(recent),
        "clusters_by_sector": clusters_by_sector(recent, sectors),
        "salaries": salary_insights(recent),
        "trends": skill_trends(ads, as_of=as_of),
        "company": company_insights(ads, recent, sectors),
    }


def write_insights(processed_dir: Path, analysed: list[AnalysedAd], sectors: Sequence[str],
                   generated_at: str | None) -> Path:
    """processed/insights.json from every stored ad (expired and removed ones too: their history)."""
    insights = build_insights([from_analysed(item) for item in analysed], sectors, generated_at)
    path = processed_dir / FILE_NAME
    path.write_text(json.dumps(insights, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path
