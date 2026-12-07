"""Salary value of skills: what ads that ask for a skill offer, against ads that don't.

Sri Lankan job ads rarely state a salary (15 of the 486 ads collected by 6 December 2026), so every figure
is indicative. Skills are compared only once at least ``MIN_SALARIED_ADS`` ads state a salary, and a skill
only when at least ``MIN_ADS`` salaried ads ask for it and as many don't. Below that the result says so
instead of showing a number. The method is ready for more data (more sources, or a dataset with salaries).

1. ``parse_salary``: the stated salary as a monthly range in LKR ("Rs. 60,000 — Rs. 75,000",
   "LKR 1.2 million per annum", "LKR 90k"). Other currencies, hourly or daily pay, and amounts outside
   ``PLAUSIBLE_MONTHLY`` are left out. Allowances after a "+" are not added.
2. ``skill_salary_value``: per skill, the median monthly midpoint of the ads asking for it and of those that
   don't, the premium (with ÷ without − 1) and a 90% bootstrap interval (seeded, so it is reproducible).
3. ``combination_premium``: the same for two skills asked together, against ads asking for only one of them.
"""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from statistics import median

from app.insights.model import InsightAd

MIN_SALARIED_ADS = 30  # ads stating a usable salary before any skill is compared
MIN_ADS = 5  # salaried ads needed on each side of a comparison
PLAUSIBLE_MONTHLY = (10_000, 2_000_000)  # LKR a month; "Rs. 19" or "Rs. 50,000,000" are reading errors
BOOTSTRAP_SAMPLES = 2000
SEED = 42

OTHER_CURRENCY = re.compile(r"\$|usd|gbp|eur|€|£|aud|inr", re.I)
NOT_MONTHLY = re.compile(r"per\s*(hour|day)|hourly|daily|/\s*(hr|hour|day)\b", re.I)
YEARLY = re.compile(r"per\s*(annum|year)|annual|annually|yearly|p\.?\s?a\.?\b|/\s*(yr|year)\b", re.I)
AMOUNT = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|mn|million)?\b", re.I)
RANGE_SEPARATOR = re.compile(r"^\s*(?:-|to)\s*(?:rs\.?|lkr)?\s*$", re.I)


@dataclass(frozen=True)
class SalaryRange:
    low: float  # LKR a month
    high: float

    @property
    def midpoint(self) -> float:
        return (self.low + self.high) / 2


def parse_salary(text: str | None) -> SalaryRange | None:
    """The salary an ad states, as a monthly LKR range; None if there is no usable amount."""
    if not text or OTHER_CURRENCY.search(text) or NOT_MONTHLY.search(text):
        return None
    text = text[:200]  # salary texts are short (the extractor keeps 100 characters)
    text = text.replace("—", "-").replace("–", "-").replace("/-", " ")
    yearly = bool(YEARLY.search(text))
    text = text.split("+", 1)[0]  # "Rs. 123,019 + 17,800 (cost of living)": the base salary
    found = [(match, value) for match in AMOUNT.finditer(text) if (value := _amount(match)) is not None]
    # Small numbers next to a salary are something else ("3 years"); keep them only if nothing else is there.
    found = [pair for pair in found if pair[1] >= 1_000] or found
    if not found:
        return None
    low = high = found[0][1]
    if len(found) >= 2 and RANGE_SEPARATOR.match(text[found[0][0].end():found[1][0].start()]):
        high = found[1][1]
    if yearly:
        low, high = low / 12, high / 12
    low, high = min(low, high), max(low, high)
    lowest, highest = PLAUSIBLE_MONTHLY
    if low < lowest or high > highest:
        return None
    return SalaryRange(round(low), round(high))


def _amount(match: re.Match) -> float | None:
    number, unit = match.group(1), (match.group(2) or "").lower()
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", number):  # "45.000": dots between thousands
        number = number.replace(".", "")
    try:
        value = float(number.replace(",", ""))
    except ValueError:
        return None
    return value * {"k": 1_000, "mn": 1_000_000, "million": 1_000_000}.get(unit, 1)


def salaried(ads: list[InsightAd]) -> list[tuple[InsightAd, SalaryRange]]:
    return [(ad, parsed) for ad in ads if (parsed := parse_salary(ad.salary_text))]


def skill_salary_value(ads: list[InsightAd], min_ads: int = MIN_ADS, seed: int = SEED) -> dict:
    """Per skill: median monthly salary of salaried ads with and without it, and the premium."""
    paid = salaried(ads)
    rng = random.Random(seed)
    names = sorted({name for ad, _ in paid for name in ad.skill_names(qualifications=True)})
    categories = {skill.name: skill.category for ad, _ in paid for skill in ad.item.skills}
    skills, too_few = [], []
    for name in names:
        with_ = [s.midpoint for ad, s in paid if name in ad.skill_names(qualifications=True)]
        without = [s.midpoint for ad, s in paid if name not in ad.skill_names(qualifications=True)]
        if len(with_) < min_ads or len(without) < min_ads:
            too_few.append({"skill": name, "ads_with_salary": len(with_)})
            continue
        skills.append({"skill": name, "category": categories.get(name), **_compare(with_, without, rng)})
    skills.sort(key=lambda row: (-row["premium"], row["skill"]))
    too_few.sort(key=lambda row: (-row["ads_with_salary"], row["skill"]))
    return {"skills": skills, "too_few_ads": too_few[:30]}


def combination_premium(ads: list[InsightAd], min_ads: int = MIN_ADS, seed: int = SEED, limit: int = 20) -> list[dict]:
    """Two skills asked together, against ads asking for only one of them (both sides need ``min_ads``)."""
    paid = salaried(ads)
    rng = random.Random(seed)
    together: dict[tuple[str, str], list[float]] = defaultdict(list)
    for ad, salary in paid:
        for pair in combinations(sorted(ad.skill_names()), 2):
            together[pair].append(salary.midpoint)
    rows = []
    for (a, b), both in sorted(together.items()):
        if len(both) < min_ads:
            continue
        one = [s.midpoint for ad, s in paid if len({a, b} & ad.skill_names()) == 1]
        if len(one) < min_ads:
            continue
        rows.append({"skills": [a, b], **_compare(both, one, rng)})
    rows.sort(key=lambda row: (-row["premium"], row["skills"]))
    return rows[:limit]


def role_salaries(ads: list[InsightAd], min_ads: int = 3) -> list[dict]:
    """Median stated monthly salary per role (roles with at least ``min_ads`` salaried ads)."""
    by_role: dict[str, list[SalaryRange]] = defaultdict(list)
    for ad, salary in salaried(ads):
        by_role[ad.role].append(salary)
    rows = [
        {"role": role, "ads_with_salary": len(values), "median_monthly": round(median(s.midpoint for s in values)),
         "low": round(min(s.low for s in values)), "high": round(max(s.high for s in values))}
        for role, values in by_role.items() if len(values) >= min_ads
    ]
    return sorted(rows, key=lambda row: (-row["ads_with_salary"], row["role"]))


def salary_insights(ads: list[InsightAd], min_ads: int = MIN_ADS, min_salaried: int = MIN_SALARIED_ADS) -> dict:
    paid = salaried(ads)
    value = skill_salary_value(ads, min_ads)
    if len(paid) < min_salaried:  # a handful of salaries says nothing about a skill's value
        value["skills"] = []
    midpoints = [salary.midpoint for _, salary in paid]
    with_text = sum(ad.salary_text is not None and ad.salary_text.strip() != "" for ad in ads)
    enough = bool(value["skills"])
    return {
        "ads": len(ads),
        "ads_with_salary": len(paid),
        "share_with_salary": round(len(paid) / len(ads), 4) if ads else 0.0,
        "ads_with_unusable_salary_text": with_text - len(paid),
        "median_monthly": round(median(midpoints)) if midpoints else None,
        "min_ads": min_ads,
        "enough_data": enough,
        "note": (
            "Indicative: few Sri Lankan job ads state a salary." if enough else
            f"Not enough data yet: {len(paid)} of {len(ads)} ads state a usable salary. Skills are compared once "
            f"{min_salaried} do, and a skill needs {min_ads} salaried ads with it and {min_ads} without it."
        ),
        "skills": value["skills"],
        "too_few_ads": value["too_few_ads"],
        "combinations": combination_premium(ads, min_ads) if enough else [],
        "roles": role_salaries(ads),
        "distribution": _distribution(midpoints),
    }


def _compare(with_: list[float], without: list[float], rng: random.Random) -> dict:
    """Medians, premium and a 90% percentile-bootstrap interval of the premium."""
    premium = median(with_) / median(without) - 1
    draws = sorted(
        median(rng.choices(with_, k=len(with_))) / median(rng.choices(without, k=len(without))) - 1
        for _ in range(BOOTSTRAP_SAMPLES)
    )
    low, high = draws[int(0.05 * len(draws))], draws[int(0.95 * len(draws)) - 1]
    return {
        "ads_with_salary": len(with_),
        "ads_without": len(without),
        "median_with": round(median(with_)),
        "median_without": round(median(without)),
        "premium": round(premium, 4),
        "interval": [round(low, 4), round(high, 4)],
        "clear": low > 0 or high < 0,  # the interval doesn't include 0
    }


def _distribution(midpoints: list[float]) -> list[dict]:
    """How many salaried ads fall in each monthly band (for a small chart)."""
    bands = [(0, 50_000), (50_000, 100_000), (100_000, 150_000), (150_000, 250_000), (250_000, 500_000),
             (500_000, None)]
    counts = Counter()
    for value in midpoints:
        for low, high in bands:
            if value >= low and (high is None or value < high):
                counts[(low, high)] += 1
                break
    return [{"from": low, "to": high, "ads": counts[(low, high)]} for low, high in bands]
