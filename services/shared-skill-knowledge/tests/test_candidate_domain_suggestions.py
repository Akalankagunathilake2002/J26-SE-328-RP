"""Suggested domains on candidate submissions (added for C01, 10 Dec 2026) and the fixes from Salma's two
reviews of that work:

11 Dec 2026, first review:
1. Service-authenticated retrieval of a ROLE candidate used to crash (``CandidateServiceReadOut`` read
   undeclared attributes); this file covers both ROLE and SKILL through the service-mode list and detail
   endpoints.
2. A proposed domain id's format was checked, never whether it names a real, active SSKS domain.
3. A repeat submission's proposed domain(s) were recorded on its own provenance row only, never merged
   onto the candidate a reviewer actually sees.

11 Dec 2026, second review (the audit of the first review's own fix):
4. ``append_submission_if_new`` took a row lock but never re-checked the candidate was still PENDING
   under it, so a candidate a reviewer resolved in the race window could still be appended to.
5. Two proposals for the same name in one ``submit_proposals`` call (e.g. two company jobs both asking for
   the same unknown skill) kept only the first; the second's domain was dropped, not merged — covered in
   ``services/job-market-intelligence-engine/tests/test_ssks_candidates.py``, the C01 side of that fix.
6. The "is this an identical retry" check short-circuited before the domain merge, so a resend that
   matched on everything else but carried a different domain lost that domain too.

Runs on a temporary SQLite database with no network (``tests/conftest.py``).
"""

import uuid

import pytest
import sqlalchemy as sa
from httpx import AsyncClient

from app.models.candidates import CandidateEntity
from app.models.core import Domain
from app.core.text import normalize_name
from app.repositories.base import ConflictError
from app.repositories.candidates import CandidateRepository
from app.schemas.candidates import CandidateEntityCreate
from tests.conftest import TestingSessionLocal


async def _seed_domains(*rows: tuple[str, str]) -> None:
    async with TestingSessionLocal() as session:
        for domain_id, status in rows:
            session.add(Domain(domain_id=domain_id, name=domain_id, code=domain_id.removeprefix("DOM-"),
                               status=status))
        await session.commit()


# --- 1. service-mode retrieval must not crash for either entity type (the AttributeError Salma found) ------


@pytest.mark.anyio
async def test_a_service_can_list_and_fetch_both_a_role_and_a_skill_candidate(client: AsyncClient, service_headers):
    await _seed_domains(("DOM-IT", "ACTIVE"))
    role_res = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Growth Hacker", "proposed_domain_id": "DOM-IT",
             "source_component": "C01"},
    )
    assert role_res.status_code == 201, role_res.text
    role_id = role_res.json()["candidate_entity_id"]

    skill_res = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "Looker Studio", "proposed_domain_ids": ["DOM-IT"],
             "source_component": "C01"},
    )
    assert skill_res.status_code == 201, skill_res.text
    skill_id = skill_res.json()["candidate_entity_id"]

    # Before the fix this 200 was a 500 (AttributeError) whenever the list contained a ROLE candidate.
    listing = await client.get("/ssks/candidates/entities", headers=service_headers)
    assert listing.status_code == 200
    by_type = {row["entity_type"]: row for row in listing.json()}
    assert set(by_type) == {"ROLE", "SKILL"}

    role_detail = await client.get(f"/ssks/candidates/entities/{role_id}", headers=service_headers)
    assert role_detail.status_code == 200
    assert role_detail.json()["entity_type"] == "ROLE"

    skill_detail = await client.get(f"/ssks/candidates/entities/{skill_id}", headers=service_headers)
    assert skill_detail.status_code == 200
    assert skill_detail.json()["entity_type"] == "SKILL"

    # The minimal service contract carries no domain fields at all (it never did for SKILL either); that's
    # unchanged by the fix, which only stopped it crashing for ROLE.
    assert "proposed_domain_id" not in role_detail.json()
    assert "proposed_domain_ids" not in skill_detail.json()


# --- 2. a proposed domain must exist and be ACTIVE in the SSKS catalogue ------------------------------------


@pytest.mark.anyio
async def test_an_unknown_proposed_domain_is_dropped_not_rejected(client: AsyncClient, service_headers):
    res = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Farm Supervisor", "proposed_domain_id": "DOM-AGR",
             "source_component": "C01"},
    )
    # DOM-AGR passes the "DOM-*" format check but names no real domain in this catalogue: the candidate is
    # still created (a bad guess must not block an otherwise valid proposal), just without that domain.
    assert res.status_code == 201, res.text
    assert res.json()["proposed_domain_id"] is None
    assert res.json()["proposed_domain_ids"] == []


@pytest.mark.anyio
async def test_a_retired_domain_is_dropped_the_same_way(client: AsyncClient, service_headers):
    await _seed_domains(("DOM-OLD", "RETIRED"))
    res = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "COBOL Maintenance", "proposed_domain_ids": ["DOM-OLD"],
             "source_component": "C01"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["proposed_domain_ids"] == []


@pytest.mark.anyio
async def test_a_mix_of_valid_and_invalid_domains_keeps_only_the_valid_ones(client: AsyncClient, service_headers):
    await _seed_domains(("DOM-IT", "ACTIVE"), ("DOM-OLD", "RETIRED"))
    res = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "Looker Studio",
             "proposed_domain_ids": ["DOM-IT", "DOM-FAKE", "DOM-OLD"], "source_component": "C01"},
    )
    assert res.status_code == 201, res.text
    assert res.json()["proposed_domain_ids"] == ["DOM-IT"]  # the single-domain rule doesn't apply: it's a SKILL


# --- 3. a repeat submission's domain suggestion is merged onto the candidate, not lost ----------------------


@pytest.mark.anyio
async def test_a_repeat_skill_submission_adds_its_domain_to_the_existing_ones(
    client: AsyncClient, service_headers, hr_headers
):
    await _seed_domains(("DOM-IT", "ACTIVE"), ("DOM-BUS", "ACTIVE"))
    first = await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "Looker Studio", "proposed_domain_ids": ["DOM-IT"],
             "source_component": "C01", "source_reference": "job:1"},
    )
    assert first.status_code == 201
    candidate_id = first.json()["candidate_entity_id"]

    second = await client.post(  # same name, a different ad: proposes a second, new domain
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "SKILL", "submitted_name": "Looker Studio", "proposed_domain_ids": ["DOM-BUS"],
             "source_component": "C01", "source_reference": "job:2"},
    )
    assert second.status_code == 409  # still PENDING_CANDIDATE_EXISTS, as before
    assert second.json()["error_code"] == "PENDING_CANDIDATE_EXISTS"

    # The reviewer's own view (CandidateEntityOut), not the minimal service one, is where this is checked:
    # the service contract has never carried domain fields, even before this fix.
    detail = await client.get(f"/ssks/candidates/entities/{candidate_id}", headers=hr_headers)
    # Before the fix this stayed ["DOM-IT"]: the second submission's domain never reached the candidate.
    assert detail.json()["proposed_domain_ids"] == ["DOM-IT", "DOM-BUS"]


@pytest.mark.anyio
async def test_a_submission_recognised_as_an_identical_retry_still_merges_its_domain(
    client: AsyncClient, service_headers, hr_headers
):
    """Fixed 11 Dec 2026 (Salma's review): the "is this an identical retry" check (same source, context,
    confidence, model, evidence) used to short-circuit *before* the domain merge, so a resend that happens
    to match on everything else but carries a different proposed domain lost that domain too, not just its
    (rightly deduplicated) provenance row."""
    await _seed_domains(("DOM-IT", "ACTIVE"), ("DOM-BUS", "ACTIVE"))
    payload = {"entity_type": "SKILL", "submitted_name": "Looker Studio", "source_component": "C01",
              "source_reference": "job:1", "submission_context": "Seen in 3 ads"}
    first = await client.post("/ssks/candidates/entities", headers=service_headers,
                              json={**payload, "proposed_domain_ids": ["DOM-IT"]})
    assert first.status_code == 201
    candidate_id = first.json()["candidate_entity_id"]

    retry = await client.post("/ssks/candidates/entities", headers=service_headers,
                              json={**payload, "proposed_domain_ids": ["DOM-BUS"]})
    assert retry.status_code == 409
    assert retry.json()["provenance_recorded"] is False  # recognised as the same submission, as before

    detail = await client.get(f"/ssks/candidates/entities/{candidate_id}", headers=hr_headers)
    assert len(detail.json()["submissions"]) == 1  # still one provenance row: this part is unchanged
    # Before the fix this stayed ["DOM-IT"]: the retry's domain was dropped along with its (correctly
    # deduplicated) submission row.
    assert detail.json()["proposed_domain_ids"] == ["DOM-IT", "DOM-BUS"]


@pytest.mark.anyio
async def test_a_repeat_role_submission_fills_in_a_domain_but_never_overwrites_one(
    client: AsyncClient, service_headers, hr_headers
):
    await _seed_domains(("DOM-IT", "ACTIVE"), ("DOM-BUS", "ACTIVE"))
    first = await client.post(  # no domain suggested the first time
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Growth Hacker", "source_component": "C01",
             "source_reference": "job:1"},
    )
    assert first.status_code == 201
    candidate_id = first.json()["candidate_entity_id"]

    await client.post(
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Growth Hacker", "proposed_domain_id": "DOM-IT",
             "source_component": "C01", "source_reference": "job:2"},
    )
    detail = await client.get(f"/ssks/candidates/entities/{candidate_id}", headers=hr_headers)
    assert detail.json()["proposed_domain_ids"] == ["DOM-IT"]  # filled in, since it had none

    await client.post(  # a later ad suggests a different domain: the first one already proposed stays
        "/ssks/candidates/entities", headers=service_headers,
        json={"entity_type": "ROLE", "submitted_name": "Growth Hacker", "proposed_domain_id": "DOM-BUS",
             "source_component": "C01", "source_reference": "job:3"},
    )
    detail = await client.get(f"/ssks/candidates/entities/{candidate_id}", headers=hr_headers)
    assert detail.json()["proposed_domain_ids"] == ["DOM-IT"]  # unchanged: never silently overwritten


@pytest.mark.anyio
async def test_a_candidate_resolved_concurrently_is_never_appended_to(setup_db):
    """Direct repository-level reproduction of Salma's second review, point 1/2: a candidate resolved by a
    reviewer in the window between another caller's own (unlocked) pending lookup and this function's
    locked re-read must not be touched — not its submission_count, not its proposed domains. Before the
    fix, nothing re-checked ``review_status`` after the lock, so this silently succeeded instead."""
    cid = uuid.uuid4()
    async with TestingSessionLocal() as session:
        session.add(Domain(domain_id="DOM-IT", name="Information Technology", code="IT", status="ACTIVE"))
        session.add(Domain(domain_id="DOM-BUS", name="Business", code="BUS", status="ACTIVE"))
        session.add(CandidateEntity(
            candidate_entity_id=cid, entity_type="SKILL", submitted_name="Looker Studio",
            normalized_name=normalize_name("Looker Studio"), proposed_domain_ids=["DOM-IT"],
            review_status="PENDING", submission_count=1,
        ))
        await session.commit()

    # A reviewer resolves it (bypassing the normal review flow on purpose: this test only needs the
    # *result* of a concurrent resolution, not to exercise stage_pending_resolution itself).
    async with TestingSessionLocal() as session:
        await session.execute(
            sa.update(CandidateEntity).where(CandidateEntity.candidate_entity_id == cid)
            .values(review_status="APPROVED", matched_entity_id="SK-000321",
                   resolution_outcome="MAPPED_EXISTING", resolved_name="Looker Studio")
        )
        await session.commit()

    # Another caller, having seen it PENDING a moment earlier, now tries to append a retry-with-a-
    # different-domain submission to it.
    async with TestingSessionLocal() as session:
        repo = CandidateRepository(session)
        with pytest.raises(ConflictError):
            await repo.append_submission_if_new(
                cid,
                data=CandidateEntityCreate(entity_type="SKILL", submitted_name="Looker Studio",
                                           proposed_domain_ids=["DOM-BUS"], source_component="C01"),
                source_component="C01", submission_method="SERVICE", submitted_by=None,
                normalization_context_payload=None,
            )

    async with TestingSessionLocal() as session:
        reloaded = await session.get(CandidateEntity, cid)
        assert reloaded.review_status == "APPROVED"  # unchanged: the reviewer's decision stands
        assert reloaded.submission_count == 1  # no phantom submission was recorded
        assert reloaded.proposed_domain_ids == ["DOM-IT"]  # the "retry's" domain was not merged in
