"""Rising and declining ("dead") skills: how the share of ads asking for a skill changes over time.

The sync keeps every ad with the day it went up, so the ads of any past period are known. Shares, not
counts, are compared: the number of ads collected per day depends on the sync (25 new ads per category a
day, days the Mac was off), the share of ads asking for a skill much less.

1. ``skill_trends``: the share of readable ads asking for each skill among the ads that went up in the last
   ``window_days`` against the ``window_days`` before. A two-proportion z-test gives a p-value per skill and
   the Benjamini–Hochberg procedure keeps the false discovery rate at ``ALPHA`` over all skills tested. A
   skill is rising or declining only when the change is significant and at least ``MIN_CHANGE``.
   "gone": asked for in at least ``MIN_GONE_ADS`` ads before and in none since (dead-skill candidates);
   "new": the other way round. These two are shown as things to watch, not as proven changes.
2. ``monthly``: the share per calendar month for the most asked-for skills, for small trend lines. A month
   with fewer than ``MIN_MONTH_ADS`` readable ads has no value (too noisy).

Until both periods have ``MIN_PERIOD_ADS`` readable ads, ``enough_history`` is False and the note says so.
"""

from __future__ import annotations

import math
from collections import Counter
from datetime import date, timedelta

from app.insights.model import InsightAd

WINDOW_DAYS = 30
ALPHA = 0.1  # false discovery rate over all skills tested
MIN_CHANGE = 0.03  # 3 percentage points
MIN_ADS = 5  # ads asking for the skill in the two periods together, to be tested
MIN_GONE_ADS = 3
MIN_PERIOD_ADS = 30
MIN_MONTH_ADS = 10
MONTHLY_SKILLS = 8


def skill_trends(ads: list[InsightAd], window_days: int = WINDOW_DAYS, as_of: date | None = None) -> dict:
    readable = [ad for ad in ads if ad.has_text and ad.start]
    as_of = as_of or max((ad.seen for ad in ads if ad.seen), default=None)
    if as_of is None:
        return _empty(window_days)
    later_from = as_of - timedelta(days=window_days - 1)
    earlier_from = later_from - timedelta(days=window_days)
    earlier = [ad for ad in readable if earlier_from <= ad.start < later_from]
    later = [ad for ad in readable if later_from <= ad.start <= as_of]
    n1, n2 = len(earlier), len(later)
    enough = n1 >= MIN_PERIOD_ADS and n2 >= MIN_PERIOD_ADS
    c1, c2 = _counts(earlier), _counts(later)
    category = {skill.name: skill.category for ad in readable for skill in ad.item.skills}

    rows = []
    for skill in sorted(set(c1) | set(c2)):
        x1, x2 = c1[skill], c2[skill]
        if x1 + x2 < MIN_ADS or not n1 or not n2:
            continue
        p1, p2 = x1 / n1, x2 / n2
        rows.append({"skill": skill, "category": category.get(skill), "earlier_ads": x1,
                     "earlier_share": round(p1, 4), "later_ads": x2, "later_share": round(p2, 4),
                     "change": round(p2 - p1, 4), "p_value": _two_proportion_p(x1, n1, x2, n2)})
    for row, q in zip(rows, benjamini_hochberg([row["p_value"] for row in rows])):
        row["q_value"] = round(q, 4)
        row["p_value"] = round(row["p_value"], 4)
        row["significant"] = enough and q <= ALPHA and abs(row["change"]) >= MIN_CHANGE

    def moved(up: bool) -> list[dict]:
        picked = [row for row in rows if row["significant"] and (row["change"] > 0) == up]
        return sorted(picked, key=lambda row: (-abs(row["change"]), row["skill"]))

    gone = [{"skill": s, "category": category.get(s), "earlier_ads": c1[s]}
            for s in c1 if c1[s] >= MIN_GONE_ADS and not c2[s]]
    new = [{"skill": s, "category": category.get(s), "later_ads": c2[s]}
           for s in c2 if c2[s] >= MIN_GONE_ADS and not c1[s]]
    return {
        "window_days": window_days,
        "as_of": as_of.isoformat(),
        "periods": {
            "earlier": {"from": earlier_from.isoformat(), "to": (later_from - timedelta(days=1)).isoformat(), "ads": n1},
            "later": {"from": later_from.isoformat(), "to": as_of.isoformat(), "ads": n2},
        },
        "enough_history": enough,
        "alpha": ALPHA,
        "min_change": MIN_CHANGE,
        "tested": len(rows),
        "rising": moved(True),
        "declining": moved(False),
        "gone": sorted(gone, key=lambda row: (-row["earlier_ads"], row["skill"])) if enough else [],
        "new": sorted(new, key=lambda row: (-row["later_ads"], row["skill"])) if enough else [],
        "skills": sorted(rows, key=lambda row: (row["q_value"], -abs(row["change"]), row["skill"])),
        "monthly": monthly(readable),
        "note": _note(enough, n1, n2, window_days),
    }


def monthly(ads: list[InsightAd], top: int = MONTHLY_SKILLS) -> dict:
    """Share of readable ads asking for each of the ``top`` skills, per month the ads went up."""
    by_month: dict[str, list[InsightAd]] = {}
    for ad in sorted(ads, key=lambda ad: ad.start):
        by_month.setdefault(ad.start.strftime("%Y-%m"), []).append(ad)
    months = _month_range(min(by_month), max(by_month)) if by_month else []
    totals = _counts(ads)
    skills = [skill for skill, _ in sorted(totals.items(), key=lambda pair: (-pair[1], pair[0]))[:top]]
    counts = {month: _counts(by_month.get(month, [])) for month in months}
    sizes = {month: len(by_month.get(month, [])) for month in months}
    return {
        "months": months,
        "ads": [sizes[month] for month in months],
        "min_month_ads": MIN_MONTH_ADS,
        "series": [
            {"skill": skill, "shares": [round(counts[m][skill] / sizes[m], 4) if sizes[m] >= MIN_MONTH_ADS else None
                                        for m in months]}
            for skill in skills
        ],
    }


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """Benjamini–Hochberg adjusted p-values (q-values), in the order given."""
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [1.0] * m
    smallest = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        smallest = min(smallest, p_values[i] * m / rank)
        adjusted[i] = smallest
    return adjusted


def _two_proportion_p(x1: int, n1: int, x2: int, n2: int) -> float:
    """Two-sided p-value of the two-proportion z-test (pooled)."""
    pooled = (x1 + x2) / (n1 + n2)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n1 + 1 / n2))
    if se == 0:
        return 1.0
    z = (x2 / n2 - x1 / n1) / se
    return math.erfc(abs(z) / math.sqrt(2))


def _counts(ads: list[InsightAd]) -> Counter:
    return Counter(skill for ad in ads for skill in ad.skill_names())


def _month_range(first: str, last: str) -> list[str]:
    year, month = int(first[:4]), int(first[5:])
    months = []
    while f"{year:04d}-{month:02d}" <= last:
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _note(enough: bool, n1: int, n2: int, window_days: int) -> str:
    if enough:
        return (f"Compares the {n2} readable ads of the last {window_days} days with the {n1} of the "
                f"{window_days} days before. Rising and declining skills passed a significance test; "
                "'gone' and 'new' skills are ones to watch.")
    return (f"Not enough history yet: each period needs at least {MIN_PERIOD_ADS} readable ads (the last "
            f"{window_days} days have {n2}, the {window_days} days before {n1}). The daily sync builds it up.")


def _empty(window_days: int) -> dict:
    return {"window_days": window_days, "as_of": None, "periods": None, "enough_history": False,
            "alpha": ALPHA, "min_change": MIN_CHANGE, "tested": 0, "rising": [], "declining": [], "gone": [],
            "new": [], "skills": [], "monthly": monthly([]), "note": _note(False, 0, 0, window_days)}
