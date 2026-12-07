"""Ads for the insights tests, built in memory as the database or the processed files give them."""

from app.collectors.models import ACTIVE, JobAd
from app.insights.model import InsightAd, from_analysed
from app.processing.roles import RoleMatch
from app.processing.skills import BANNER_ONLY, AnalysedAd, DemandSkill

CATEGORIES = {
    "Python": "Technical", "Django": "Technical", "SQL": "Technical", "AWS": "Technical", "Git": "Tool",
    "Excel": "Tool", "Payroll": "Domain knowledge", "Labour Law": "Domain knowledge",
    "Communication": "Soft skill", "Teamwork": "Soft skill", "English": "Language", "Degree": "Qualification",
}


def make_ad(job_id, skills=(), *, salary=None, sectors=("IT",), role="Software Engineer / Developer",
            company="ABC (Pvt) Ltd", posted=None, closing=None, collected="2026-12-01T04:00:00+00:00",
            last_seen=None, status=ACTIVE, banner=False, site="topjobs") -> InsightAd:
    ad = JobAd(site=site, job_id=str(job_id), url=f"https://example.lk/{job_id}", sectors=list(sectors),
               job_title=role, company=company, posted_date=posted, closing_date=closing, salary_text=salary,
               collected_at=collected, last_seen_at=last_seen, status=status)
    item = AnalysedAd(ad, RoleMatch(role, True, "Executive / Officer"),
                      [DemandSkill(name, CATEGORIES.get(name, "Technical")) for name in skills],
                      [BANNER_ONLY] if banner else [])
    return from_analysed(item)
