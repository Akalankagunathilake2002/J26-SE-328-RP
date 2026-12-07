"""What employers ask for in a role, for the company job form: the skills, education and years in C01's ROLE
profiles (the job ads of the last WINDOW_DAYS days; see app/database/role_profiles.py), by career level.

A role is found by its SSKS role id, or by the candidate id of a role name waiting for SSKS's review. Every
career level with a profile (published, or a draft below three ads) gives its number of readable ads. The
skills are those of the level asked for, or of all levels together when that level has no readable ads.
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.companies.skills import EDUCATION_LABELS
from app.database.candidates import Mapping
from app.database.contract import (
    role_profile_education,
    role_profile_experience,
    role_profile_requirements,
    role_profiles,
)
from app.database.role_profiles import WINDOW_DAYS


def role_market(conn: Connection, role: Mapping, career_level: str | None) -> dict:
    """{levels: {level: ads}, career_level: the level of the skills (None: all levels), ads, window_days,
    skills: [{name, ads, share, skill_type}] (most asked first), education: {label, ads} | None,
    minimum_years: {years, ads} | None}"""
    p = role_profiles.c
    answer = {"levels": {}, "career_level": None, "ads": 0, "window_days": WINDOW_DAYS, "skills": [],
              "education": None, "minimum_years": None}
    if role.canonical_id:
        which = p.role_id == role.canonical_id
    elif role.candidate_id:
        which = p.candidate_role_id == role.candidate_id
    else:
        return answer
    rows = conn.execute(select(p.profile_id, p.career_level, p.ads_with_text, p.created_at)
                        .where(p.profile_type == "ROLE", p.profile_status != "ARCHIVED", which)).all()
    newest = {}
    for row in sorted(rows, key=lambda r: r.created_at):
        newest[row.career_level] = row  # a role and level has one current profile; the newest if not
    answer["levels"] = {level: int(row.ads_with_text or 0) for level, row in newest.items()}
    if career_level and answer["levels"].get(career_level):
        chosen = [newest[career_level]]
        answer["career_level"] = career_level
    else:
        chosen = [row for row in newest.values() if row.ads_with_text]
    ads = sum(int(row.ads_with_text) for row in chosen)
    answer["ads"] = ads
    if not chosen:
        return answer
    ids = [row.profile_id for row in chosen]

    r = role_profile_requirements.c
    counts: Counter = Counter()
    types: dict[str, str] = {}
    for row in conn.execute(select(r.standard_name, r.skill_type, r.job_ads_containing_skill)
                            .where(r.profile_id.in_(ids))).all():
        counts[row.standard_name] += int(row.job_ads_containing_skill or 0)
        types.setdefault(row.standard_name, row.skill_type)
    answer["skills"] = [
        {"name": name, "ads": n, "share": round(n / ads, 4), "skill_type": types[name]}
        for name, n in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0].casefold())) if n
    ]

    e = role_profile_education.c
    education: Counter = Counter()
    for row in conn.execute(select(e.qualification_level, e.completion_requirement, e.job_ads_count)
                            .where(e.profile_id.in_(ids))).all():
        label = EDUCATION_LABELS.get((row.qualification_level, row.completion_requirement))
        if label and row.job_ads_count:
            education[label] += int(row.job_ads_count)
    if education:
        label, n = max(education.items(), key=lambda pair: (pair[1], pair[0]))
        answer["education"] = {"label": label, "ads": n}

    if len(chosen) == 1:  # years differ too much between levels to add them up
        x = role_profile_experience.c
        row = conn.execute(select(x.minimum_years, x.job_ads_count).where(x.profile_id == ids[0])).first()
        if row is not None and row.minimum_years is not None and row.job_ads_count:
            answer["minimum_years"] = {"years": float(row.minimum_years), "ads": int(row.job_ads_count)}
    return answer
