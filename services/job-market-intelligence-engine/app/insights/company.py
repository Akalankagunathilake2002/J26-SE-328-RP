"""Insights for companies that post jobs (the TAF's company analytics). Market figures only: no company names.

1. ``posting_days``: how many ads go up on each weekday, overall and per sector. On the days with the fewest
   ads a new ad competes with the fewest others. Ads state a posting day but no time, so the "best posting
   time" is a weekday. The counts are of the ads collected: days the sync missed, and its limit of 25 new
   ads per category a day, can tilt them.
2. ``reposted_roles``: roles that the same company advertises again at least ``REPOST_DAYS`` after its
   previous ad for the same role, a sign the job wasn't filled the first time (hard-to-fill, "dead-zone"
   roles). Ads a few days apart are more openings or the same ad in more places, not reposts. Ads whose
   company is withheld can't be matched and are left out.
3. ``salary_alignment``: for roles with at least ``MIN_SALARY_ADS`` stated salaries, how many offers are
   below, in line with (±``ALIGNED``) or above the role's median: salary misalignment.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from statistics import median

from app.insights.model import InsightAd
from app.insights.salary import salaried

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
REPOST_DAYS = 7
MIN_ROLE_ADS = 5  # ads (with a known company) a role needs to be listed
MIN_SALARY_ADS = 3
ALIGNED = 0.15  # within 15% of the role's median
COMPANY_FORM = re.compile(r"\b(?:pvt|private|ltd|limited|plc|inc|llc|co|company)\b", re.I)


def posting_days(ads: list[InsightAd], sectors=()) -> dict:
    """Ads per weekday they went up (stated posting day only), overall and per sector."""
    dated = [ad for ad in ads if ad.posted]

    def count(subset: list[InsightAd]) -> list[dict]:
        days = Counter(ad.posted.weekday() for ad in subset)
        total = sum(days.values())
        return [{"day": name, "ads": days[i], "share": round(days[i] / total, 4) if total else 0.0}
                for i, name in enumerate(WEEKDAYS)]

    overall = count(dated)
    weekdays = overall[:5]
    return {
        "ads": len(dated),
        "days": overall,
        "busiest": max(overall, key=lambda d: d["ads"])["day"] if dated else None,
        "quietest_weekday": min(weekdays, key=lambda d: d["ads"])["day"] if dated else None,
        "sectors": {sector: count([ad for ad in dated if sector in ad.sectors]) for sector in sectors},
    }


def company_key(name: str | None) -> str | None:
    """A company name to match ads of one company: "ABC (Pvt) Ltd" and "ABC Private Limited" are one."""
    if not name:
        return None
    key = COMPANY_FORM.sub(" ", name.lower())
    key = re.sub(r"[^a-z0-9]+", " ", key).strip()
    return key or None


def reposted_roles(ads: list[InsightAd], min_ads: int = MIN_ROLE_ADS, repost_days: int = REPOST_DAYS) -> dict:
    """Per role: how many of its ads are reposts (the same company and role, ``repost_days`` after the previous)."""
    groups: dict[tuple[str, str], list[InsightAd]] = defaultdict(list)
    for ad in ads:
        key = company_key(ad.company)
        if key and ad.start:
            groups[(key, ad.role)].append(ad)
    by_role: dict[str, dict] = defaultdict(lambda: {"ads": 0, "companies": set(), "reposts": 0, "reposting": set()})
    for (company, role), items in groups.items():
        items.sort(key=lambda ad: ad.start)
        row = by_role[role]
        row["ads"] += len(items)
        row["companies"].add(company)
        for previous, ad in zip(items, items[1:]):
            if (ad.start - previous.start).days >= repost_days:
                row["reposts"] += 1
                row["reposting"].add(company)
    roles = [
        {"role": role, "ads": row["ads"], "companies": len(row["companies"]), "reposted_ads": row["reposts"],
         "reposting_companies": len(row["reposting"]), "repost_share": round(row["reposts"] / row["ads"], 4)}
        for role, row in by_role.items() if row["ads"] >= min_ads
    ]
    roles.sort(key=lambda r: (-r["reposted_ads"], -r["repost_share"], r["role"]))
    matched = sum(row["ads"] for row in by_role.values())
    reposts = sum(row["reposts"] for row in by_role.values())
    return {
        "ads": matched,
        "ads_without_company": sum(1 for ad in ads if not company_key(ad.company)),
        "reposted_ads": reposts,
        "repost_days": repost_days,
        "min_ads": min_ads,
        "roles": roles,
    }


def salary_alignment(ads: list[InsightAd], min_ads: int = MIN_SALARY_ADS, aligned: float = ALIGNED) -> dict:
    """Per role with enough stated salaries: offers below, in line with and above the role's median."""
    by_role: dict[str, list[float]] = defaultdict(list)
    for ad, salary in salaried(ads):
        by_role[ad.role].append(salary.midpoint)
    roles = []
    for role, values in by_role.items():
        if len(values) < min_ads:
            continue
        middle = median(values)
        below = sum(value < middle * (1 - aligned) for value in values)
        above = sum(value > middle * (1 + aligned) for value in values)
        roles.append({"role": role, "ads_with_salary": len(values), "median_monthly": round(middle),
                      "below": below, "in_line": len(values) - below - above, "above": above})
    roles.sort(key=lambda r: (-r["ads_with_salary"], r["role"]))
    return {
        "aligned_within": aligned,
        "min_ads": min_ads,
        "roles": roles,
        "note": None if roles else
        f"Not enough data yet: no role has {min_ads} or more ads that state a usable salary.",
    }


def company_insights(ads: list[InsightAd], recent: list[InsightAd] | None = None, sectors=()) -> dict:
    """Posting days and reposts over every ad collected; salary alignment over ``recent`` (default: all)."""
    starts = [ad.start for ad in ads if ad.start]
    return {
        "since": min(starts).isoformat() if starts else None,
        "posting_days": posting_days(ads, sectors),
        "reposted_roles": reposted_roles(ads),
        "salary_alignment": salary_alignment(ads if recent is None else recent),
    }
