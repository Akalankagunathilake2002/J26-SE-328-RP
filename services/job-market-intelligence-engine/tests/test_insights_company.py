"""Company insights (app/insights/company.py): posting days, reposted roles, salary alignment. No names out."""

from app.insights.company import company_insights, company_key, posting_days, reposted_roles, salary_alignment
from tests.insight_ads import make_ad

HR = "HR Executive / Officer"


def test_posting_days():
    ads = [make_ad(i, posted="2026-12-04") for i in range(3)]  # a Friday
    ads += [make_ad(10, posted="2026-12-01"), make_ad(11, posted="2026-12-06", sectors=("HR",))]  # Tuesday, Sunday
    ads.append(make_ad(12))  # no posting day stated: left out
    result = posting_days(ads, ["HR"])
    assert result["ads"] == 5
    assert [day["ads"] for day in result["days"]] == [0, 1, 0, 0, 3, 0, 1]
    assert result["busiest"] == "Friday" and result["quietest_weekday"] == "Monday"
    assert [day["ads"] for day in result["sectors"]["HR"]] == [0, 0, 0, 0, 0, 0, 1]


def test_company_names_are_matched_without_their_legal_form():
    assert company_key("ABC (Pvt) Ltd") == company_key("ABC Private Limited") == company_key("abc pvt. ltd.") == "abc"
    assert company_key(None) is None and company_key("(Pvt) Ltd") is None


def test_a_role_advertised_again_a_week_later_is_a_repost():
    ads = [
        make_ad(1, role=HR, company="ABC (Pvt) Ltd", posted="2026-10-01"),
        make_ad(2, role=HR, company="ABC Private Limited", posted="2026-10-03"),  # 2 days later: another opening
        make_ad(3, role=HR, company="ABC (Pvt) Ltd", posted="2026-10-20"),  # 17 days later: a repost
        make_ad(4, role=HR, company="XYZ PLC", posted="2026-10-02"),
        make_ad(5, role=HR, company="XYZ PLC", posted="2026-11-02"),  # a repost
        make_ad(6, role=HR, company=None, posted="2026-11-05"),  # withheld: can't be matched
        make_ad(7, role="Accountant", company="XYZ PLC", posted="2026-10-02"),
    ]
    result = reposted_roles(ads, min_ads=2)
    assert result["ads"] == 6 and result["ads_without_company"] == 1 and result["reposted_ads"] == 2
    assert result["roles"] == [{"role": HR, "ads": 5, "companies": 2, "reposted_ads": 2, "reposting_companies": 2,
                                "repost_share": 0.4}]  # the Accountant has too few ads
    assert "ABC" not in str(result) and "XYZ" not in str(result)  # no company names


def test_salary_alignment():
    ads = [make_ad(i, salary=f"Rs. {amount:,}", role=HR) for i, amount in enumerate([60_000, 100_000, 105_000, 150_000])]
    ads += [make_ad(10 + i, salary="Rs. 80,000", role="Accountant") for i in range(2)]  # too few
    result = salary_alignment(ads)
    assert result["roles"] == [{"role": HR, "ads_with_salary": 4, "median_monthly": 102_500, "below": 1, "in_line": 2,
                                "above": 1}]
    assert result["note"] is None
    assert salary_alignment(ads[4:])["note"].startswith("Not enough data yet")


def test_company_insights_put_together():
    ads = [make_ad(1, posted="2026-10-05"), make_ad(2, posted="2026-12-04")]
    result = company_insights(ads, recent=ads[1:])
    assert result["since"] == "2026-10-05"
    assert set(result) == {"since", "posting_days", "reposted_roles", "salary_alignment"}
