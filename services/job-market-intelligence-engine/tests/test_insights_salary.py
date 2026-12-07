"""Salary parsing and the salary value of skills (app/insights/salary.py). No network, no database."""

import pytest

from app.insights.salary import SalaryRange, combination_premium, parse_salary, salary_insights, skill_salary_value
from tests.insight_ads import make_ad


@pytest.mark.parametrize("text, expected", [
    # Real salary texts of the ads collected by 6 Dec 2026.
    ("LKR 175,000–225,000,", SalaryRange(175_000, 225_000)),
    ("Rs. 60,000 — Rs. 75,000 (Negotiable based on qualifications and experience)", SalaryRange(60_000, 75_000)),
    ("LKR 60,000 to 200,000", SalaryRange(60_000, 200_000)),
    ("Rs.85,000 - 90,000", SalaryRange(85_000, 90_000)),
    ("LKR90,000", SalaryRange(90_000, 90_000)),
    ("RS. 45.000", SalaryRange(45_000, 45_000)),  # dots between thousands
    ("Rs. 123,019 + 17,800/- (Cost of living)", SalaryRange(123_019, 123_019)),  # allowances not added
    ("LKR 1.2 million per annum", SalaryRange(100_000, 100_000)),
    ("LKR 90k - 120k", SalaryRange(90_000, 120_000)),
    ("3 years experience, Rs. 50,000", SalaryRange(50_000, 50_000)),
    # Not usable.
    ("Rs. 19", None), ("rs 08", None), ("rs,", None), ("Negotiable", None), (None, None),
    ("USD 2,000 per month", None), ("Rs. 2,500 per day", None), ("Rs. 50,000,000", None),
])
def test_parse_salary(text, expected):
    assert parse_salary(text) == expected


def test_a_skill_is_valued_only_with_enough_salaried_ads_on_both_sides():
    ads = [make_ad(i, ["Python", "SQL"], salary=f"Rs. {150 + i},000") for i in range(5)]
    ads += [make_ad(10 + i, ["SQL"], salary=f"Rs. {100 + i},000") for i in range(5)]
    ads += [make_ad(20 + i, ["Python"]) for i in range(10)]
    value = skill_salary_value(ads)
    [python] = value["skills"]
    assert python["skill"] == "Python" and python["ads_with_salary"] == 5 and python["ads_without"] == 5
    assert python["median_with"] == 152_000 and python["median_without"] == 102_000
    assert python["premium"] == pytest.approx(152 / 102 - 1, abs=1e-4)
    assert python["interval"][0] > 0 and python["clear"]
    # SQL is in every salaried ad: nothing to compare it with.
    assert {"skill": "SQL", "ads_with_salary": 10} in value["too_few_ads"]
    assert skill_salary_value(ads) == value  # seeded: the same numbers every time


def test_without_enough_salaries_it_says_so():
    ads = [make_ad(1, ["Python"], salary="Rs. 60,000"), make_ad(2, ["SQL"], salary="rs,"), make_ad(3, ["SQL"])]
    result = salary_insights(ads)
    assert result["ads_with_salary"] == 1 and result["ads_with_unusable_salary_text"] == 1
    assert result["enough_data"] is False and result["skills"] == []
    assert "Not enough data yet" in result["note"]


def test_combination_premium():
    ads = [make_ad(i, ["Python", "AWS"], salary="Rs. 200,000") for i in range(5)]
    ads += [make_ad(10 + i, ["Python"], salary="Rs. 100,000") for i in range(3)]
    ads += [make_ad(20 + i, ["AWS"], salary="Rs. 120,000") for i in range(3)]
    [row] = combination_premium(ads)
    assert row["skills"] == ["AWS", "Python"] and row["median_with"] == 200_000 and row["median_without"] == 110_000
