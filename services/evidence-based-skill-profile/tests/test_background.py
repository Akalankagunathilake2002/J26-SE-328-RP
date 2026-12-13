"""Education and work experience (TAF task 9): found in CVs, reviewed by the student, saved for C03."""
import uuid
from datetime import UTC, date, datetime

import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.models.profile import EducationRecord, ExperienceRecord, StudentProfile
from app.profile.background import (
    education_from_text, experience_from_text, merge_education, merge_experience,
)
from app.profile.store import DatabaseProfileStore
from app.profile.structured import structured_rows
from app.schemas.background import EducationEntry, ExperienceEntry
from app.schemas.profile import SkillProfile
from tests.test_structured_profile import USER, count, database  # noqa: F401 (fixture)

TODAY = date(2026, 12, 12)
UNDERGRADUATE = """Nimal Perera
Education
BSc (Hons) in Information Technology
Sri Lanka Institute of Information Technology (SLIIT) | 2023 - Present
G.C.E. Advanced Level (2021) - Physical Science stream
Experience
Software Engineering Intern, ABC Technologies (Pvt) Ltd
Jun 2025 - Dec 2025
- Built REST APIs with FastAPI.
Volunteer Work
Volunteer, Red Cross Society 2022 - 2023
Skills
Python, SQL
"""
EMPLOYEE = """Professional Experience
Senior Software Engineer | WSO2 | 03/2021 - Current
Led the API gateway team.
Software Engineer | Virtusa | 2018 - 2021
Education
MSc in Computer Science, University of Moratuwa, 2020
BSc Engineering (Hons), University of Moratuwa, 2014 - 2018
Skills
Java
"""


def test_an_undergraduate_degree_is_found_with_its_slqf_level_and_still_in_progress():
    degree, al = education_from_text(UNDERGRADUATE, TODAY)
    assert (degree.qualification_level, degree.field_of_study, degree.completion_status) == (
        "SLQF_6", "Information Technology", "IN_PROGRESS")
    assert degree.institution.startswith("Sri Lanka Institute of Information Technology")
    assert (degree.start_date, degree.end_date) == (date(2023, 1, 1), None)
    assert (al.qualification_level, al.completion_status, al.institution) == (
        "SLQF_2", "COMPLETED", None)
    assert not degree.confirmed and degree.source == "cv"


def test_completed_degrees_of_an_employee():
    masters, bachelors = education_from_text(EMPLOYEE, TODAY)
    assert (masters.qualification_level, masters.field_of_study) == ("SLQF_9", "Computer Science")
    assert (bachelors.qualification_level, bachelors.field_of_study,
            bachelors.institution) == ("SLQF_6", "Engineering", "University of Moratuwa")
    assert masters.completion_status == bachelors.completion_status == "COMPLETED"


def test_jobs_internships_and_volunteering_are_found():
    internship, volunteering = experience_from_text(UNDERGRADUATE, TODAY)
    assert (internship.position, internship.organisation, internship.experience_type) == (
        "Software Engineering Intern", "ABC Technologies Pvt Ltd", "INTERNSHIP")
    assert (internship.start_date, internship.end_date, internship.is_current) == (
        date(2025, 6, 1), date(2025, 12, 1), False)
    assert internship.description == "Built REST APIs with FastAPI."
    assert volunteering.experience_type == "VOLUNTEERING"


def test_a_current_job_has_no_end_date_and_its_type_is_not_guessed():
    current, earlier = experience_from_text(EMPLOYEE, TODAY)
    assert (current.position, current.organisation, current.is_current, current.end_date) == (
        "Senior Software Engineer", "WSO2", True, None)
    assert current.experience_type is None          # the CV does not say full time
    assert (earlier.organisation, earlier.is_current) == ("Virtusa", False)


def test_nothing_is_invented_when_the_cv_has_no_such_sections():
    cv = "Skills\nPython\nProjects\nBuilt a web scraper in 2024.\n"
    assert education_from_text(cv, TODAY) == [] and experience_from_text(cv, TODAY) == []


def test_a_qualification_without_dates_keeps_unknown_values_empty():
    (degree,) = education_from_text("Education\nBSc (Hons) in Information Technology\n", TODAY)
    assert degree.completion_status is None and degree.start_date is None
    assert degree.end_date is None and degree.institution is None


def test_records_are_checked():
    with pytest.raises(ValidationError):
        EducationEntry(start_date=date(2024, 1, 1), end_date=date(2023, 1, 1))
    with pytest.raises(ValidationError):
        EducationEntry(qualification_level="DEGREE")
    with pytest.raises(ValidationError):
        ExperienceEntry(is_current=True, end_date=date(2024, 1, 1))
    with pytest.raises(ValidationError):
        ExperienceEntry(experience_type="SOMETHING")


def test_a_confirmed_record_wins_over_the_same_suggestion_even_after_a_correction():
    confirmed = EducationEntry(qualification_level="SLQF_6", field_of_study="Information Technology",
                               institution="SLIIT")
    suggestion = EducationEntry(source="cv", confirmed=False, qualification_level="SLQF_5",
                                field_of_study="Information Technology", institution="SLIIT")
    other = EducationEntry(source="cv", confirmed=False, qualification_level="SLQF_2")
    assert merge_education([confirmed], [suggestion, other]) == [confirmed, other]
    job = ExperienceEntry(position="Intern", organisation="ABC", start_date=date(2025, 6, 1))
    again = job.model_copy(update={"confirmed": False, "description": "edited away"})
    assert merge_experience([job], [again]) == [job]


def _profile() -> SkillProfile:
    return SkillProfile(documents=[], skills=[], education=[
        EducationEntry(qualification_level="SLQF_6", field_of_study="IT", completion_status="IN_PROGRESS"),
        EducationEntry(source="cv", confirmed=False, qualification_level="SLQF_2"),
    ], experience=[
        ExperienceEntry(position="Intern", organisation="ABC", experience_type="INTERNSHIP",
                        start_date=date(2025, 6, 1), end_date=date(2025, 12, 1), is_current=False),
        ExperienceEntry(source="cv", confirmed=False, position="Volunteer"),
    ])


def test_only_confirmed_records_become_rows_for_c03():
    *_, education, experience = structured_rows(
        _profile(), uuid.UUID(USER), "v1", datetime(2026, 12, 12, tzinfo=UTC), {})
    assert [e.qualification_level for e in education] == ["SLQF_6"]
    assert [(e.position, e.mapping_status, e.role_id) for e in experience] == [
        ("Intern", "UNMAPPED", None)]


@pytest.mark.anyio
async def test_all_five_tables_are_saved_per_version_and_old_versions_stay(database):  # noqa: F811
    store = DatabaseProfileStore()
    await store.save(USER, _profile())
    await store.save(USER, _profile())
    assert await count(database, StudentProfile) == 2
    assert await count(database, EducationRecord) == 2
    assert await count(database, ExperienceRecord) == 2
    async with database() as session:
        row = await session.scalar(select(ExperienceRecord))
    assert (row.experience_type, row.start_date, row.end_date) == (
        "INTERNSHIP", date(2025, 6, 1), date(2025, 12, 1))
    loaded = await store.load(USER)
    assert len(loaded.education) == 2 and not loaded.education[1].confirmed
    await store.delete(USER)
    assert await count(database, EducationRecord) == await count(database, ExperienceRecord) == 0


CV = (b"Education\nBSc (Hons) in Information Technology\nSLIIT | 2023 - Present\n"
      b"Experience\nSoftware Engineering Intern, ABC Ltd\nJun 2025 - Dec 2025\nSkills\nPython\n")


@pytest.mark.anyio
async def test_build_suggests_records_and_save_confirms_them(client: AsyncClient, store):
    built = (await client.post("/api/v1/profile/build", files=[("files", ("cv.txt", CV, "text/plain"))],
                               data={"user_id": USER})).json()
    assert [(e["qualification_level"], e["confirmed"]) for e in built["education"]] == [
        ("SLQF_6", False)]
    assert built["experience"][0]["experience_type"] == "INTERNSHIP"

    reviewed = {"education": [{**built["education"][0], "field_of_study": "Software Engineering"}],
                "experience": [], }
    saved = await client.put(f"/api/v1/profile/users/{USER}/background", json=reviewed)
    assert saved.status_code == 200
    body = saved.json()
    assert body["profile_version"] == "v2" and body["skills"]          # skills kept
    assert body["education"][0]["confirmed"] and body["experience"] == []

    # Building again keeps the corrected record and does not suggest the CV's version again.
    again = (await client.post("/api/v1/profile/build", files=[("files", ("cv.txt", CV, "text/plain"))],
                               data={"user_id": USER})).json()
    assert [e["field_of_study"] for e in again["education"]] == ["Software Engineering"]
    assert [e["confirmed"] for e in again["experience"]] == [False]


@pytest.mark.anyio
async def test_records_can_be_saved_before_any_upload_and_bad_ones_are_refused(client: AsyncClient):
    new_user = "7a1c2a3e-8d4b-4c5a-9e7f-0a1b2c3d4e5f"
    ok = await client.put(f"/api/v1/profile/users/{new_user}/background", json={
        "education": [{"qualification_level": "SLQF_2", "completion_status": "COMPLETED"}]})
    assert ok.status_code == 200 and ok.json()["profile_version"] == "v1"
    bad = await client.put(f"/api/v1/profile/users/{new_user}/background", json={
        "experience": [{"start_date": "2025-06-01", "end_date": "2024-01-01"}]})
    assert bad.status_code == 422
