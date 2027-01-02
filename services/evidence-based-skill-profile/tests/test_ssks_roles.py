"""SSKS roles for jobs (F-07): the student keeps their job title and may choose the SSKS role.

SSKS is replaced by a fake (httpx.MockTransport); nothing is sent to a real service.
"""
import json
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from httpx import AsyncClient

from app.integrations.ssks import SsksClient
from app.integrations.ssks_roles import SsksRoles, default_ssks_roles
from app.main import app
from app.profile.structured import structured_rows
from app.schemas.background import ExperienceEntry
from app.schemas.profile import SkillProfile

USER = "6f1c2a3e-8d4b-4c5a-9e7f-0a1b2c3d4e5f"
WEB_DEV = {"role_id": "RL-000045", "preferred_name": "Web Developer", "status": "ACTIVE"}
FRONTEND = {"role_id": "RL-000046", "preferred_name": "Frontend Developer", "status": "ACTIVE"}


def normalize_knows_web_dev(body):
    results = []
    for name in body["items"]:
        if name.lower() == "associate web developer":
            results.append({"input_name": name, "status": "MATCHED", "canonical_id": "RL-000045",
                            "preferred_name": "Web Developer", "matching_method": "VERIFIED_ALIAS"})
        else:
            results.append({"input_name": name, "status": "SUGGESTED", "suggestions": [
                {"canonical_id": "RL-000046", "preferred_name": "Frontend Developer",
                 "score": 0.8}]})
    return 200, {"results": results}


class FakeSsks:
    """Answers the role calls like SSKS and records what C02 sent."""

    def __init__(self, normalize=normalize_knows_web_dev, listed=None, roles=None):
        self.normalize = normalize
        self.listed = listed or (lambda params: (200, [WEB_DEV, FRONTEND]))
        self.roles = roles if roles is not None else {"RL-000045": WEB_DEV, "RL-000046": FRONTEND}
        self.requests: list[tuple[str, str, str]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append((request.method, path, request.content.decode() + str(request.url)))
        if path.endswith("/normalize/roles"):
            code, data = self.normalize(json.loads(request.content))
        elif path.endswith("/roles"):
            code, data = self.listed(dict(request.url.params))
        else:
            role_id = path.rsplit("/", 1)[-1]
            answer = self.roles.get(role_id)
            if isinstance(answer, tuple):
                code, data = answer
            else:
                code, data = (200, answer) if answer else (404, {"detail": "not found"})
        if isinstance(data, bytes):
            return httpx.Response(code, content=data)
        return httpx.Response(code, json=data)

    def roles_client(self) -> SsksRoles:
        return SsksRoles(SsksClient("http://ssks/ssks", "secret-key",
                                    transport=httpx.MockTransport(self.handler)))


def down(_):
    return 503, {}


# Searching

@pytest.mark.anyio
async def test_the_role_ssks_knows_by_the_title_comes_first():
    options = await FakeSsks().roles_client().search("Associate  Web Developer")

    assert [(o.role_id, o.match) for o in options] == [
        ("RL-000045", "exact"), ("RL-000046", "search")]
    assert options[0].name == "Web Developer"


@pytest.mark.anyio
async def test_close_names_come_before_plain_search_results():
    options = await FakeSsks().roles_client().search("Jr frontend dev")
    assert [(o.role_id, o.match) for o in options] == [
        ("RL-000046", "suggested"), ("RL-000045", "search")]


@pytest.mark.anyio
async def test_only_the_words_are_sent_with_the_service_key():
    fake = FakeSsks()
    await fake.roles_client().search("Web Dev Intern")
    sent = " ".join(text for *_, text in fake.requests)
    assert "Web Dev Intern" in sent or "Web+Dev+Intern" in sent
    assert "status=ACTIVE" in sent


@pytest.mark.anyio
async def test_one_answer_is_enough_and_malformed_items_are_skipped():
    fake = FakeSsks(normalize=down, listed=lambda params: (200, [
        WEB_DEV, {"role_id": "not-a-role", "preferred_name": "Bad"}, {"role_id": "RL-1"},
        "text", {"role_id": "RL-000099", "preferred_name": "Old", "status": "RETIRED"}]))
    options = await fake.roles_client().search("web")
    assert [o.role_id for o in options] == ["RL-000045"]


@pytest.mark.anyio
@pytest.mark.parametrize("answer", [
    lambda body: (503, {}), lambda body: (500, b"not json")])
async def test_without_any_answer_role_search_is_unavailable(answer, client: AsyncClient):
    fake = FakeSsks(normalize=answer, listed=lambda params: (503, {}))
    app.dependency_overrides[default_ssks_roles] = fake.roles_client
    try:
        found = await client.get("/api/v1/profile/roles", params={"q": "web"})
    finally:
        app.dependency_overrides.pop(default_ssks_roles, None)
    assert found.status_code == 503


@pytest.mark.anyio
async def test_switched_off_role_search_is_unavailable(client: AsyncClient):
    app.dependency_overrides[default_ssks_roles] = lambda: SsksRoles(None)
    try:
        found = await client.get("/api/v1/profile/roles", params={"q": "web"})
    finally:
        app.dependency_overrides.pop(default_ssks_roles, None)
    assert found.status_code == 503


@pytest.mark.anyio
async def test_the_search_endpoint_returns_the_options(client: AsyncClient):
    app.dependency_overrides[default_ssks_roles] = FakeSsks().roles_client
    try:
        found = await client.get("/api/v1/profile/roles",
                                 params={"q": "Associate Web Developer"})
        too_short = await client.get("/api/v1/profile/roles", params={"q": "w"})
    finally:
        app.dependency_overrides.pop(default_ssks_roles, None)
    assert found.status_code == 200
    assert found.json()[0] == {"role_id": "RL-000045", "name": "Web Developer", "match": "exact"}
    assert too_short.status_code == 422


# Saving the chosen role

def job(**extra):
    return {"position": "Associate Web Developer", "organisation": "Acme Ltd",
            "experience_type": "FULL_TIME_EMPLOYMENT", "start_date": "2025-01-01", **extra}


async def save(client, fake, jobs):
    app.dependency_overrides[default_ssks_roles] = fake.roles_client if fake else (
        lambda: SsksRoles(None))
    try:
        return await client.put(f"/api/v1/profile/users/{USER}/background",
                                json={"education": [], "experience": jobs})
    finally:
        app.dependency_overrides.pop(default_ssks_roles, None)


@pytest.mark.anyio
async def test_a_chosen_role_is_saved_next_to_the_students_own_title(client: AsyncClient):
    saved = await save(client, FakeSsks(), [job(role_id="RL-000045", role_name="typed by hand")])

    assert saved.status_code == 200
    entry = saved.json()["experience"][0]
    assert entry["position"] == "Associate Web Developer"  # the student's words are kept
    assert (entry["role_id"], entry["role_name"]) == ("RL-000045", "Web Developer")  # SSKS's name


@pytest.mark.anyio
async def test_a_merged_role_is_saved_as_the_role_it_became(client: AsyncClient):
    fake = FakeSsks(roles={"RL-000010": {**WEB_DEV, "role_id": "RL-000010",
                                         "preferred_name": "Web Programmer",
                                         "merged_into_role_id": "RL-000045"},
                           "RL-000045": WEB_DEV})
    saved = await save(client, fake, [job(role_id="RL-000010")])
    entry = saved.json()["experience"][0]
    assert (entry["role_id"], entry["role_name"]) == ("RL-000045", "Web Developer")


@pytest.mark.anyio
async def test_a_role_ssks_does_not_have_is_refused(client: AsyncClient):
    saved = await save(client, FakeSsks(roles={}), [job(role_id="RL-999999")])
    assert saved.status_code == 422
    assert "RL-999999" in saved.json()["detail"]


@pytest.mark.anyio
@pytest.mark.parametrize("bad", ["SK-000001", "RL-", "web developer", "RL-00 1"])
async def test_a_role_id_that_is_not_an_ssks_role_id_is_refused(bad, client: AsyncClient):
    saved = await save(client, FakeSsks(), [job(role_id=bad)])
    assert saved.status_code == 422


@pytest.mark.anyio
@pytest.mark.parametrize("fake", [
    FakeSsks(roles={"RL-000045": (503, {})}), None])  # SSKS down, or switched off
async def test_without_an_ssks_answer_the_chosen_role_is_kept(fake, client: AsyncClient):
    saved = await save(client, fake, [job(role_id="RL-000045", role_name="Web Developer")])
    assert saved.status_code == 200
    entry = saved.json()["experience"][0]
    assert (entry["role_id"], entry["role_name"]) == ("RL-000045", "Web Developer")


@pytest.mark.anyio
async def test_a_job_without_a_role_is_saved_as_before(client: AsyncClient):
    fake = FakeSsks()
    saved = await save(client, fake, [job(role_name="no role chosen")])
    entry = saved.json()["experience"][0]
    assert (entry["role_id"], entry["role_name"]) == (None, None)
    assert fake.requests == []  # nothing to check, nothing sent


# What C03 reads

def test_c03_gets_the_role_as_verified_and_a_job_without_one_as_unmapped():
    profile = SkillProfile(documents=[], skills=[], experience=[
        ExperienceEntry(position="Associate Web Developer", role_id="RL-000045",
                        role_name="Web Developer"),
        ExperienceEntry(position="Cashier"),
    ])
    *_, experience = structured_rows(profile, uuid.UUID(USER), "v1", datetime.now(UTC), {})
    rows = {r.position: r for r in experience}
    web = rows["Associate Web Developer"]
    assert (web.mapping_status, web.role_id, web.candidate_role_id) == (
        "VERIFIED", "RL-000045", None)
    cashier = rows["Cashier"]
    assert (cashier.mapping_status, cashier.role_id) == ("UNMAPPED", None)
