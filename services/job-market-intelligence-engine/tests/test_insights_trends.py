"""Rising and declining skills (app/insights/trends.py). No network, no database."""

from datetime import date

import pytest

from app.insights.trends import _two_proportion_p, benjamini_hochberg, skill_trends
from tests.insight_ads import make_ad

AS_OF = date(2026, 12, 6)  # 30-day periods: 8 Oct – 6 Nov and 7 Nov – 6 Dec


def period(first_id, posted, plan):
    """Ads that went up on ``posted``: ``plan`` is a list of (number of ads, skills)."""
    ads, job_id = [], first_id
    for number, skills in plan:
        for _ in range(number):
            ads.append(make_ad(job_id, skills, posted=posted))
            job_id += 1
    return ads


@pytest.fixture
def ads():
    earlier = period(0, "2026-10-20", [(5, ["Python", "Excel", "Communication"]), (25, ["Excel", "Communication"]),
                                       (4, ["Fortran"]), (6, ["Teamwork"])])
    later = period(100, "2026-11-20", [(10, ["Python", "Excel", "Communication"]), (10, ["Python", "Communication"])])
    later += period(200, "2026-12-02", [(5, ["Python", "Communication"]), (3, ["AWS"]),
                                        (5, ["Teamwork", "Communication"]), (7, ["Teamwork"])])
    flyers = [make_ad(300 + i, ["Excel"], posted="2026-11-25", banner=True) for i in range(20)]
    return earlier + later + flyers


def test_rising_declining_gone_and_new_skills(ads):
    result = skill_trends(ads, as_of=AS_OF)

    assert result["periods"]["earlier"] == {"from": "2026-10-08", "to": "2026-11-06", "ads": 40}
    assert result["periods"]["later"] == {"from": "2026-11-07", "to": "2026-12-06", "ads": 40}  # flyers left out
    assert result["enough_history"] is True
    assert [row["skill"] for row in result["rising"]] == ["Python"]  # 5 of 40 → 25 of 40
    assert [row["skill"] for row in result["declining"]] == ["Excel"]  # 30 of 40 → 10 of 40
    python = result["rising"][0]
    assert python["earlier_share"] == 0.125 and python["later_share"] == 0.625 and python["change"] == 0.5
    assert python["q_value"] <= 0.1
    assert result["gone"] == [{"skill": "Fortran", "category": "Technical", "earlier_ads": 4}]
    assert result["new"] == [{"skill": "AWS", "category": "Technical", "later_ads": 3}]
    steady = {row["skill"]: row for row in result["skills"]}
    assert steady["Communication"]["change"] == 0 and steady["Communication"]["significant"] is False
    assert steady["Teamwork"]["significant"] is False  # 6 of 40 → 12 of 40: not clear with so few ads


def test_monthly_shares(ads):
    monthly = skill_trends(ads, as_of=AS_OF)["monthly"]
    assert monthly["months"] == ["2026-10", "2026-11", "2026-12"]
    assert monthly["ads"] == [40, 20, 20]
    python = next(series for series in monthly["series"] if series["skill"] == "Python")
    assert python["shares"] == [0.125, 1.0, 0.25]


def test_without_enough_history_nothing_is_called_rising_or_declining():
    ads = period(0, "2026-10-20", [(5, ["Python"])]) + period(10, "2026-11-20", [(20, ["Python", "Excel"])])
    result = skill_trends(ads, as_of=AS_OF)
    assert result["enough_history"] is False
    assert result["rising"] == result["declining"] == result["gone"] == result["new"] == []
    assert result["note"].startswith("Not enough history yet")


def test_the_latest_day_seen_is_the_default_end():
    ads = [make_ad(1, ["Python"], posted="2026-11-01", last_seen="2026-11-30T03:00:00+00:00")]
    assert skill_trends(ads)["as_of"] == "2026-11-30"
    assert skill_trends([])["periods"] is None


def test_two_proportion_test():
    assert _two_proportion_p(10, 100, 30, 100) == pytest.approx(0.000407, abs=1e-5)
    assert _two_proportion_p(0, 10, 0, 10) == 1.0


def test_benjamini_hochberg():
    # The same as statsmodels' multipletests(method="fdr_bh").
    assert benjamini_hochberg([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.02, 0.04, 0.04, 0.02])
    assert benjamini_hochberg([]) == []
