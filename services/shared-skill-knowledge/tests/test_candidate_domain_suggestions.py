"""Suggested domains on candidate submissions (added for C01, 10 Dec 2026) and the 3 fixes from Salma's
review of that work (11 Dec 2026):

1. Service-authenticated retrieval of a ROLE candidate used to crash (``CandidateServiceReadOut`` read
   undeclared attributes); this file covers both ROLE and SKILL through the service-mode list and detail
   endpoints.
2. A proposed domain id's format was checked, never whether it names a real, active SSKS domain.
3. A repeat submission's proposed domain(s) were recorded on its own provenance row only, never merged
   onto the candidate a reviewer actually sees.

Runs on a temporary SQLite database with no network (``tests/conftest.py``).
"""

import pytest
from httpx import AsyncClient

from app.models.core import Domain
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
