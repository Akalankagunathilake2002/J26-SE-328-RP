"""Shared SSKS skill list (TAF task 9): SSKS has the skill -> its SK- ID; it does not -> a candidate.

SSKS is replaced by a fake (httpx.MockTransport); nothing is sent to a real service.
"""
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient

from app.config.settings import get_settings
from app.integrations.ssks import (
    NORMALIZE_BATCH, STATUS_BATCH, ProposedSkill, SsksClient, SsksResolver, acceptable_name, default_ssks_resolver,
    load_proposable_skills,
)
from app.main import app
from app.profile.ssks_link import CANDIDATE_PREFIX, link_profile, phrase_is_sendable
from app.profile.structured import structured_rows
from app.schemas.evidence import EvidenceType, SourceType
from app.schemas.extraction import SectionType, UnlinkedSpan
from app.schemas.normalisation import MatchMethod
from tests.test_structured_profile import guessed, sample_profile, with_guesses

DEEP = ProposedSkill("C02-000001", "Deep Learning", "Neural networks.", "KNOWLEDGE", "TECHNICAL")
CANDIDATE_ID = "0b5f0e8e-2a3c-4d1e-9f00-123456789abc"
PENDING = (201, {"candidate_entity_id": CANDIDATE_ID, "review_status": "PENDING"})


def unmatched(body):
    return 200, {"results": [{"input_name": name, "status": "UNMATCHED", "suggestions": []}
                             for name in body["items"]]}


def none_found(body):
    """SSKS lists the candidates it does not know, as its real status endpoint does."""
    return 200, {"results": [], "not_found_ids": body["candidate_entity_ids"]}


class FakeSsks:
    """Answers like SSKS and records what C02 sent. An answer given as bytes is sent as it is."""

    def __init__(self, propose=None, status=None, normalize=None):
        self.answers = {"/entities": propose or (lambda body: PENDING),
                        "/status": status or none_found,
                        "/skills": normalize or unmatched}
        self.requests: list[tuple[str, dict, httpx.Headers]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.requests.append((request.url.path, body, request.headers))
        ending = "/" + request.url.path.rsplit("/", 1)[-1]
        code, data = self.answers[ending](body)
        if isinstance(data, bytes):
            return httpx.Response(code, content=data)
        return httpx.Response(code, json=data)

    def client(self) -> SsksClient:
        return SsksClient("http://ssks/ssks", "secret-key",
                          transport=httpx.MockTransport(self.handler))

    def sent(self, ending: str) -> list[dict]:
        return [body for path, body, _ in self.requests if path.endswith(ending)]


class Clock:
    def __init__(self):
        self.time = datetime(2026, 12, 7, tzinfo=UTC)

    def __call__(self):
        return self.time


def resolver(fake: FakeSsks, clock=None, max_proposals=20) -> SsksResolver:
    return SsksResolver(fake.client(), {DEEP.reference: DEEP}, timedelta(hours=1),
                        clock or Clock(), max_proposals)


# C02's own skills (C02- IDs)

@pytest.mark.anyio
async def test_a_c02_skill_is_proposed_and_becomes_a_candidate():
    fake = FakeSsks()
    mappings = await resolver(fake).mappings(["SK-000899", "C02-000001"])

    assert mappings["C02-000001"].status == "CANDIDATE"
    assert mappings["C02-000001"].candidate_id == uuid.UUID(CANDIDATE_ID)
    assert "SK-000899" not in mappings  # SSKS skills are never sent
    (path, body, headers), = fake.requests
    assert path == "/ssks/candidates/entities"
    assert headers["X-Internal-Service-Key"] == "secret-key"
    assert body == {
        "entity_type": "SKILL", "submitted_name": "Deep Learning",
        "description": "Neural networks.", "proposed_skill_type": "KNOWLEDGE",
        "proposed_skill_nature": "TECHNICAL", "source_component": "C02",
        "source_reference": "C02-000001",
        "submission_context": "Skill found in student documents by C02 (Student Skill Profile); "
                              "not in SSKS yet.",
        "submission_method": "SERVICE",
    }


@pytest.mark.anyio
@pytest.mark.parametrize("code", ["CANONICAL_ENTITY_EXISTS", "APPROVED_CANDIDATE_EXISTS",
                                  "VERIFIED_ALIAS_EXISTS"])
async def test_a_skill_ssks_already_has_is_verified(code):
    fake = FakeSsks(propose=lambda body: (409, {
        "detail": "exists", "error_code": code, "canonical_id": "SK-009999",
        "canonical_preferred_name": "deep learning"}))
    mapping = (await resolver(fake).mappings(["C02-000001"]))["C02-000001"]

    assert (mapping.status, mapping.skill_id, mapping.name) == (
        "VERIFIED", "SK-009999", "deep learning")


@pytest.mark.anyio
async def test_a_skill_ssks_knows_by_an_alias_is_not_proposed_again():
    fake = FakeSsks(propose=lambda body: (409, {
        "detail": "alias", "error_code": "VERIFIED_ALIAS_EXISTS", "entity_type": "SKILL",
        "canonical_id": "SK-009999", "canonical_preferred_name": "deep learning"}))
    ssks = resolver(fake)
    await ssks.mappings(["C02-000001"])
    assert (await ssks.mappings(["C02-000001"]))["C02-000001"].skill_id == "SK-009999"
    assert len(fake.sent("/entities")) == 1


@pytest.mark.anyio
async def test_a_skill_already_waiting_for_review_keeps_its_candidate_id():
    fake = FakeSsks(propose=lambda body: (409, {
        "detail": "pending", "error_code": "PENDING_CANDIDATE_EXISTS",
        "candidate_entity_id": CANDIDATE_ID, "review_status": "PENDING"}))
    mapping = (await resolver(fake).mappings(["C02-000001"]))["C02-000001"]

    assert (mapping.status, mapping.candidate_id) == ("CANDIDATE", uuid.UUID(CANDIDATE_ID))


@pytest.mark.anyio
async def test_a_name_ssks_refuses_is_unmapped_and_not_sent_again():
    fake = FakeSsks(propose=lambda body: (422, {"detail": "not a skill name"}))
    ssks = resolver(fake)
    assert (await ssks.mappings(["C02-000001"]))["C02-000001"].status == "UNMAPPED"
    await ssks.mappings(["C02-000001"])
    assert len(fake.sent("/entities")) == 1


@pytest.mark.anyio
async def test_answers_are_remembered_between_builds():
    fake = FakeSsks()
    ssks = resolver(fake)
    await ssks.mappings(["C02-000001"])
    await ssks.mappings(["C02-000001"])
    assert len(fake.requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [
    lambda body: (500, {"detail": "boom"}),
    lambda body: (401, {"detail": "bad key"}),
])
async def test_without_an_answer_the_skill_is_left_out_and_asked_again(failure):
    fake = FakeSsks(propose=failure)
    ssks = resolver(fake)
    assert await ssks.mappings(["C02-000001"]) == {}
    await ssks.mappings(["C02-000001"])
    assert len(fake.sent("/entities")) == 2


@pytest.mark.anyio
async def test_an_unreachable_ssks_gives_no_mapping():
    def down(request):
        raise httpx.ConnectError("no route to host")

    client = SsksClient("http://ssks/ssks", "", transport=httpx.MockTransport(down))
    ssks = SsksResolver(client, {DEEP.reference: DEEP})
    assert await ssks.mappings(["C02-000001"]) == {}
    assert await ssks.link_phrases(["Power BI"]) == {}


@pytest.mark.anyio
async def test_switched_off_nothing_is_asked():
    ssks = SsksResolver(None, {DEEP.reference: DEEP})
    assert not ssks.enabled
    assert await ssks.mappings(["C02-000001"]) == {}
    assert await ssks.link_phrases(["Power BI"]) == {}


@pytest.mark.anyio
@pytest.mark.parametrize("decision, expected", [
    ({"review_status": "APPROVED", "canonical_id": "SK-010000"}, ("VERIFIED", "SK-010000")),
    ({"review_status": "REJECTED", "resolution_outcome": "REJECTED"}, ("UNMAPPED", None)),
    ({"review_status": "PENDING"}, ("CANDIDATE", None)),
])
async def test_a_pending_candidate_is_checked_again_later(decision, expected):
    status_answer = {"results": [{"candidate_entity_id": CANDIDATE_ID, "entity_type": "SKILL",
                                  "submitted_name": "Deep Learning", **decision}]}
    fake = FakeSsks(status=lambda body: (200, status_answer))
    clock = Clock()
    ssks = resolver(fake, clock)
    await ssks.mappings(["C02-000001"])

    clock.time += timedelta(minutes=30)
    await ssks.mappings(["C02-000001"])
    assert len(fake.requests) == 1  # too early to ask again

    clock.time += timedelta(minutes=31)
    mapping = (await ssks.mappings(["C02-000001"]))["C02-000001"]
    assert (mapping.status, mapping.skill_id) == expected
    assert fake.sent("/status")[-1] == {"candidate_entity_ids": [CANDIDATE_ID]}
    assert len(fake.sent("/entities")) == 1  # checked, not proposed again


@pytest.mark.anyio
async def test_a_candidate_ssks_no_longer_knows_is_proposed_again():
    fake = FakeSsks()
    clock = Clock()
    ssks = resolver(fake, clock)
    await ssks.mappings(["C02-000001"])
    clock.time += timedelta(hours=2)
    await ssks.mappings(["C02-000001"])
    assert len(fake.sent("/entities")) == 2


def test_only_the_c02_skills_of_the_dictionary_are_proposable():
    skills = load_proposable_skills(get_settings().dictionary_path)
    assert len(skills) == 11
    assert all(skill_id.startswith("C02-") for skill_id in skills)
    assert skills["C02-000001"].name == "Deep Learning"


# Phrases the dictionary could not link

def knows_power_bi(body):
    results = []
    for name in body["items"]:
        if name.lower() == "power bi":
            results.append({"input_name": name, "status": "MATCHED", "canonical_id": "SK-002000",
                            "preferred_name": "Microsoft Power BI",
                            "matching_method": "VERIFIED_ALIAS"})
        else:
            results.append({"input_name": name, "status": "SUGGESTED",
                            "suggestions": [{"canonical_id": "SK-000001",
                                             "preferred_name": "Something close", "score": 0.7}]})
    return 200, {"results": results}


@pytest.mark.anyio
async def test_a_phrase_ssks_knows_takes_its_id_and_an_unknown_one_is_proposed():
    fake = FakeSsks(normalize=knows_power_bi)
    answers = await resolver(fake).link_phrases(["Power BI", "HRIS system"])

    assert (answers["Power BI"].status, answers["Power BI"].skill_id) == ("VERIFIED", "SK-002000")
    assert answers["HRIS system"].status == "CANDIDATE"
    assert fake.sent("/skills") == [{"items": ["Power BI", "HRIS system"]}]
    proposal, = fake.sent("/entities")
    assert proposal["submitted_name"] == "HRIS system"
    assert proposal["source_reference"] == "phrase"
    # SSKS's close match goes with the proposal, for the reviewer.
    assert proposal["normalization_context"]["status"] == "SUGGESTED"
    # Only the name is sent: nothing from the student's sentence.
    assert set(proposal) == {"entity_type", "submitted_name", "source_component",
                             "source_reference", "submission_context", "submission_method",
                             "normalization_context"}


@pytest.mark.anyio
async def test_the_same_phrase_written_differently_is_asked_once():
    fake = FakeSsks()
    ssks = resolver(fake)
    await ssks.link_phrases(["HRIS system", "hris  System"])
    await ssks.link_phrases(["HRIS SYSTEM"])
    assert fake.sent("/skills") == [{"items": ["HRIS system"]}]
    assert len(fake.sent("/entities")) == 1


@pytest.mark.anyio
async def test_proposals_per_build_are_limited():
    fake = FakeSsks()
    answers = await resolver(fake, max_proposals=2).link_phrases(["Alpha", "Beta", "Gamma"])
    assert len(fake.sent("/entities")) == 2
    assert len(answers) == 2


# SSKS refuses requests with more than 500 items (422), so long lists are sent in groups

SSKS_LIMIT = 500


@pytest.mark.anyio
async def test_more_names_than_ssks_accepts_are_looked_up_in_groups():
    def all_known(body):
        if len(body["items"]) > SSKS_LIMIT:
            return 422, {"detail": "too many items"}
        return 200, {"results": [{"input_name": n, "status": "MATCHED", "canonical_id": f"SK-{n}",
                                  "preferred_name": n} for n in body["items"]]}

    names = [f"Skill {i}" for i in range(SSKS_LIMIT + 1)]
    fake = FakeSsks(normalize=all_known)
    answers = await resolver(fake).link_phrases(names)

    assert {name: m.skill_id for name, m in answers.items()} == {n: f"SK-{n}" for n in names}
    sent = [body["items"] for body in fake.sent("/skills")]
    assert max(len(items) for items in sent) == NORMALIZE_BATCH <= SSKS_LIMIT
    assert [name for items in sent for name in items] == names  # each name once


@pytest.mark.anyio
async def test_names_of_a_group_without_an_answer_are_asked_again():
    def fails_on_the_second_group(body):
        if len(fake.sent("/skills")) == 2:
            return 503, {"detail": "busy"}
        return 200, {"results": [{"input_name": n, "status": "MATCHED", "canonical_id": f"SK-{n}",
                                  "preferred_name": n} for n in body["items"]]}

    names = [f"Skill {i}" for i in range(NORMALIZE_BATCH + 1)]
    fake = FakeSsks(normalize=fails_on_the_second_group)
    ssks = resolver(fake)
    assert list(await ssks.link_phrases(names)) == names[:NORMALIZE_BATCH]
    assert list(await ssks.link_phrases(names)) == names
    assert fake.sent("/skills")[-1] == {"items": names[NORMALIZE_BATCH:]}


@pytest.mark.anyio
async def test_more_candidates_than_ssks_accepts_are_checked_in_groups():
    def approved(body):
        ids = body["candidate_entity_ids"]
        if len(ids) > SSKS_LIMIT:
            return 422, {"detail": "too many items"}
        return 200, {"results": [{"candidate_entity_id": i, "review_status": "APPROVED",
                                  "canonical_id": "SK-010000"} for i in ids]}

    fake = FakeSsks(status=approved)
    ids = [uuid.uuid4() for _ in range(SSKS_LIMIT + 1)]
    answers = await fake.client().statuses(ids)
    assert list(answers) == ids
    assert [len(b["candidate_entity_ids"]) for b in fake.sent("/status")] == [STATUS_BATCH, 1]


@pytest.mark.anyio
@pytest.mark.parametrize("count, groups", [(50, [50]), (51, [50, 1])])
async def test_names_are_split_exactly_at_the_group_limit(count, groups):
    names = [f"Skill {i}" for i in range(count)]
    fake = FakeSsks()
    assert list(await fake.client().normalize(names)) == names
    assert [len(body["items"]) for body in fake.sent("/skills")] == groups


@pytest.mark.anyio
@pytest.mark.parametrize("count, groups", [(500, [500]), (501, [500, 1])])
async def test_candidates_are_split_exactly_at_the_group_limit(count, groups):
    ids = [uuid.uuid4() for _ in range(count)]
    fake = FakeSsks(status=all_approved)
    assert list(await fake.client().statuses(ids)) == ids
    assert [len(b["candidate_entity_ids"]) for b in fake.sent("/status")] == groups


def all_approved(body):
    return 200, {"results": [{"candidate_entity_id": i, "review_status": "APPROVED",
                              "canonical_id": f"SK-{i}"} for i in body["candidate_entity_ids"]],
                 "not_found_ids": []}


def all_matched(body):
    return 200, {"results": [{"input_name": n, "status": "MATCHED", "canonical_id": f"SK-{n}",
                              "preferred_name": n} for n in body["items"]]}


def timed_out(body):
    raise httpx.ReadTimeout("too slow")


# Every way a whole answer can be unusable, also with HTTP 200
UNUSABLE = [
    pytest.param(lambda body: (503, {"detail": "busy"}), id="503"),
    pytest.param(timed_out, id="timeout"),
    pytest.param(lambda body: (200, b"<html>not JSON</html>"), id="not-json"),
    pytest.param(lambda body: (200, []), id="not-an-object"),
    pytest.param(lambda body: (200, {}), id="no-results"),
    pytest.param(lambda body: (200, {"results": None}), id="null-results"),
    pytest.param(lambda body: (200, {"results": "oops"}), id="text-results"),
]


def failing_once(call, good, bad, failing_group):
    """SSKS whose `failing_group`-th request of one kind is unusable, and every other one good."""
    fake = FakeSsks()

    def answer(body):
        return (bad if len(fake.sent(call)) == failing_group else good)(body)

    fake.answers[call] = answer
    return fake


@pytest.mark.anyio
@pytest.mark.parametrize("failing_group", [1, 2])
@pytest.mark.parametrize("bad", UNUSABLE)
async def test_a_failed_group_of_names_does_not_cost_the_other_group(bad, failing_group):
    names = [f"Skill {i}" for i in range(NORMALIZE_BATCH + 1)]
    groups = [names[:NORMALIZE_BATCH], names[NORMALIZE_BATCH:]]
    failed, answered = groups[failing_group - 1], groups[2 - failing_group]
    fake = failing_once("/skills", all_matched, bad, failing_group)
    ssks = resolver(fake)

    assert list(await ssks.link_phrases(names)) == answered
    assert fake.sent("/entities") == []  # a name without an answer is not taken for an unknown one
    assert list(await ssks.link_phrases(names)) == names
    assert [body["items"] for body in fake.sent("/skills")] == [*groups, failed]  # only those again


@pytest.mark.anyio
@pytest.mark.parametrize("failing_group", [1, 2])
@pytest.mark.parametrize("bad", UNUSABLE)
async def test_a_failed_group_of_candidates_does_not_cost_the_other_group(bad, failing_group):
    names = [f"Skill {i}" for i in range(STATUS_BATCH + 1)]
    groups = [names[:STATUS_BATCH], names[STATUS_BATCH:]]
    failed, answered = groups[failing_group - 1], groups[2 - failing_group]
    fake = failing_once("/status", all_approved, bad, failing_group)
    fake.answers["/entities"] = candidate_per_name
    clock = Clock()
    ssks = resolver(fake, clock, max_proposals=len(names))
    await ssks.link_phrases(names)
    clock.time += timedelta(hours=2)

    answers = await ssks.link_phrases(names)
    assert {answers[n].status for n in answered} == {"VERIFIED"}
    assert {answers[n].status for n in failed} == {"CANDIDATE"}  # still pending, not lost

    answers = await ssks.link_phrases(names)
    assert {m.status for m in answers.values()} == {"VERIFIED"}
    checked = [body["candidate_entity_ids"] for body in fake.sent("/status")]
    assert checked[2:] == [[str(candidate_id_of(n)) for n in failed]]  # only those again
    assert len(fake.sent("/entities")) == len(names)  # nothing proposed twice


# One malformed item in a good answer

@pytest.mark.anyio
@pytest.mark.parametrize("broken", [
    None, "text", 7, [], {},
    {"candidate_entity_id": "not-a-uuid", "review_status": "APPROVED", "canonical_id": "SK-1"},
    {"candidate_entity_id": None, "review_status": "PENDING"},
    {"candidate_entity_id": 7, "review_status": "PENDING"},
    {"candidate_entity_id": "<its ID>", "review_status": "APPROVED"},  # no SK- ID
    {"candidate_entity_id": "<its ID>", "review_status": "APPROVED", "canonical_id": 7},
    {"candidate_entity_id": "<its ID>", "review_status": "SOMETHING_NEW"},
    {"candidate_entity_id": "<its ID>"},
])
async def test_a_malformed_candidate_status_affects_only_that_candidate(broken):
    good_id, broken_id = str(candidate_id_of("Alpha")), str(candidate_id_of("Beta"))
    if isinstance(broken, dict) and broken.get("candidate_entity_id") == "<its ID>":
        broken = {**broken, "candidate_entity_id": broken_id}
    fake = FakeSsks(propose=candidate_per_name, status=lambda body: (200, {"results": [
        broken, {"candidate_entity_id": good_id, "review_status": "APPROVED",
                 "canonical_id": "SK-010000"}], "not_found_ids": ["not-a-uuid", None]}))
    clock = Clock()
    ssks = resolver(fake, clock)
    await ssks.link_phrases(["Alpha", "Beta"])
    clock.time += timedelta(hours=2)

    answers = await ssks.link_phrases(["Alpha", "Beta"])
    assert (answers["Alpha"].status, answers["Alpha"].skill_id) == ("VERIFIED", "SK-010000")
    assert (answers["Beta"].status, str(answers["Beta"].candidate_id)) == ("CANDIDATE", broken_id)

    await ssks.link_phrases(["Alpha", "Beta"])
    assert fake.sent("/status")[-1] == {"candidate_entity_ids": [broken_id]}
    assert len(fake.sent("/entities")) == 2  # not proposed again


@pytest.mark.anyio
@pytest.mark.parametrize("broken", [
    None, "text", 7, [], {},
    {"input_name": ["Broken"], "status": "MATCHED", "canonical_id": "SK-1"},
    {"input_name": "Broken", "status": "MATCHED"},  # no SK- ID
    {"input_name": "Broken", "status": "MATCHED", "canonical_id": 7},
    {"input_name": "Broken", "status": "SOMETHING_NEW"},
    {"input_name": "Broken"},
])
async def test_a_malformed_name_answer_affects_only_that_name(broken):
    fake = FakeSsks(normalize=lambda body: (200, {"results": [
        broken, {"input_name": "Power BI", "status": "MATCHED", "canonical_id": "SK-002000",
                 "preferred_name": "Microsoft Power BI"}]}))
    profile = sample_profile().model_copy(update={"unlinked": [span("Broken"), span("Power BI")]})
    linked = await link_profile(profile, resolver(fake))

    assert "SK-002000" in [s.skill_id for s in linked.skills]
    assert [s.text for s in linked.unlinked] == ["Broken"]
    assert "Broken" not in [body["submitted_name"] for body in fake.sent("/entities")]


@pytest.mark.anyio
async def test_malformed_suggestions_are_not_passed_on():
    good = {"canonical_id": "SK-000001", "preferred_name": "Close", "score": 0.7}
    fake = FakeSsks(normalize=lambda body: (200, {"results": [
        {"input_name": "HRIS", "status": "SUGGESTED", "suggestions": [None, {"score": 1}, good]},
        {"input_name": "Odoo", "status": "SUGGESTED", "suggestions": "oops"}]}))
    await resolver(fake).link_phrases(["HRIS", "Odoo"])
    contexts = [body["normalization_context"] for body in fake.sent("/entities")]
    assert [(c["status"], c["suggestions"]) for c in contexts] == [
        ("SUGGESTED", [good]), ("UNMATCHED", [])]


@pytest.mark.anyio
@pytest.mark.parametrize("malformed", [
    (201, {"candidate_entity_id": "not-a-uuid", "review_status": "PENDING"}),
    (201, {}),
    (201, b"not JSON"),
    (409, {"error_code": "PENDING_CANDIDATE_EXISTS", "candidate_entity_id": "not-a-uuid"}),
    (409, {"error_code": "CANONICAL_ENTITY_EXISTS", "canonical_id": 7}),
    (409, {"error_code": ["CANONICAL_ENTITY_EXISTS"]}),
])
async def test_a_malformed_proposal_answer_affects_only_that_phrase(malformed):
    def propose(body):
        return malformed if body["submitted_name"] == "Broken" else candidate_per_name(body)

    fake = FakeSsks(propose=propose)
    profile = sample_profile().model_copy(update={"unlinked": [span("Broken"), span("HRIS")]})
    ssks = resolver(fake)
    linked = await link_profile(profile, ssks)

    skills = {s.name: s.mapping_status for s in linked.skills}
    assert skills["HRIS"] == skills["Deep Learning"] == "CANDIDATE"
    assert [s.text for s in linked.unlinked] == ["Broken"]
    await link_profile(profile, ssks)  # asked again, as nothing was decided
    assert [b["submitted_name"] for b in fake.sent("/entities")].count("Broken") == 2
    assert len(fake.sent("/entities")) == 4


def test_names_follow_the_ssks_rules():
    assert acceptable_name("Power BI")
    assert not acceptable_name("Built the backend. Then tested it")
    assert not acceptable_name("Is this a skill?")
    assert not acceptable_name("one; two")
    assert not acceptable_name("---")


def span(text, score=0.9, section=SectionType.EXPERIENCE):
    return UnlinkedSpan(text=text, section=section, sentence=f"Used {text} daily",
                        detection_score=score, start=5, end=5 + len(text),
                        evidence_type=EvidenceType.PROJECT_DEMONSTRATED, document="cv.pdf",
                        source_type=SourceType.CV)


@pytest.mark.parametrize("phrase, sendable", [
    (span("Power BI"), True),
    (span("Power BI", score=0.55), False),                  # not confident enough
    (span("Nimal Perera", section=SectionType.HEADER), False),  # CV header: personal details
    (span("nimal@example.com"), False),
    (span("www.nimal.dev"), False),
    (span("+94 77 123 4567"), False),
    (span("managed the whole team and the budget"), False),  # too many words
    (span("software"), False),                             # too general
])
def test_only_short_confident_impersonal_phrases_are_sent(phrase, sendable):
    assert phrase_is_sendable(phrase, max_words=4, min_score=0.6) is sendable


# The whole build step

def candidate_id_of(name):
    return uuid.uuid5(uuid.NAMESPACE_DNS, name)


def candidate_per_name(body):
    """Like SSKS: each new name waits for review under its own candidate ID."""
    return 201, {"candidate_entity_id": str(candidate_id_of(body["submitted_name"])),
                 "review_status": "PENDING"}


@pytest.mark.anyio
async def test_linking_a_profile_turns_known_phrases_into_skills():
    profile = sample_profile().model_copy(update={"unlinked": [
        span("Power BI"), span("HRIS system"), span("Nimal Perera", section=SectionType.HEADER)]})
    fake = FakeSsks(normalize=knows_power_bi, propose=candidate_per_name)

    linked = await link_profile(profile, resolver(fake))
    skills = {s.name: s for s in linked.skills}
    hris_id = uuid.uuid5(uuid.NAMESPACE_DNS, "HRIS system")
    deep_id = uuid.uuid5(uuid.NAMESPACE_DNS, "Deep Learning")

    power_bi = skills["Microsoft Power BI"]
    assert (power_bi.skill_id, power_bi.mapping_status) == ("SK-002000", "VERIFIED")
    assert power_bi.mentions[0].sentence == "Used Power BI daily"
    assert power_bi.mentions[0].document == "cv.pdf"
    assert power_bi.confidence > 0

    hris = skills["HRIS system"]
    assert hris.skill_id == f"{CANDIDATE_PREFIX}{hris_id}"
    assert (hris.mapping_status, hris.candidate_skill_id) == ("CANDIDATE", hris_id)

    assert skills["Python"].mapping_status == "VERIFIED"
    assert (skills["Deep Learning"].mapping_status,
            skills["Deep Learning"].candidate_skill_id) == ("CANDIDATE", deep_id)
    # Only the header name stays unlinked, and it was never sent.
    assert [s.text for s in linked.unlinked] == ["Nimal Perera"]
    assert "Nimal Perera" not in json.dumps(fake.requests[0][1])


@pytest.mark.anyio
async def test_a_phrase_for_a_skill_already_in_the_profile_adds_to_its_evidence():
    def knows_python(body):
        return 200, {"results": [{"input_name": n, "status": "MATCHED",
                                  "canonical_id": "SK-000899", "preferred_name": "Python"}
                                 for n in body["items"]]}

    profile = sample_profile()
    before = next(s for s in profile.skills if s.skill_id == "SK-000899")
    profile = profile.model_copy(update={"unlinked": [span("Python 3 scripting")]})

    linked = await link_profile(profile, resolver(FakeSsks(normalize=knows_python)))
    python = [s for s in linked.skills if s.skill_id == "SK-000899"]
    assert len(python) == 1
    assert len(python[0].mentions) == len(before.mentions) + 1
    assert python[0].confidence >= before.confidence


@pytest.mark.anyio
async def test_a_phrase_written_in_other_cases_is_linked_every_time():
    profile = sample_profile().model_copy(update={"unlinked": [span("Power BI"), span("power bi"),
                                                               span("POWER  BI")]})
    linked = await link_profile(profile, resolver(FakeSsks(normalize=knows_power_bi)))
    power_bi = [s for s in linked.skills if s.skill_id == "SK-002000"]
    assert len(power_bi) == 1 and len(power_bi[0].mentions) == 3
    assert linked.unlinked == []


@pytest.mark.anyio
async def test_skills_ssks_knows_as_the_same_skill_become_one():
    # SSKS says C02's "Deep Learning" is SK-000899, which the profile already has (as Python here).
    def deep_learning_is_known(body):
        return 409, {"error_code": "CANONICAL_ENTITY_EXISTS", "canonical_id": "SK-000899",
                     "canonical_preferred_name": "Python"}

    profile = sample_profile()
    before = {s.skill_id: s for s in profile.skills}
    linked = await link_profile(profile, resolver(FakeSsks(propose=deep_learning_is_known)))

    ids = [s.skill_id for s in linked.skills]
    assert ids.count("SK-000899") == 1 and "C02-000001" not in ids
    merged = next(s for s in linked.skills if s.skill_id == "SK-000899")
    assert merged.name == "Python" and merged.mapping_status == "VERIFIED"
    assert len(merged.mentions) == len(before["SK-000899"].mentions) + len(before["C02-000001"].mentions)
    assert len(linked.skills) == len(profile.skills) - 1


@pytest.mark.anyio
async def test_a_verified_c02_skill_is_shown_and_saved_under_the_ssks_name():
    fake = FakeSsks(propose=lambda body: (409, {
        "error_code": "VERIFIED_ALIAS_EXISTS", "canonical_id": "SK-009999",
        "canonical_preferred_name": "Deep learning (neural networks)"}))
    linked = await link_profile(sample_profile(), resolver(fake))

    skill = next(s for s in linked.skills if s.ssks_skill_id == "SK-009999")
    assert (skill.name, skill.mapping_status) == ("Deep learning (neural networks)", "VERIFIED")
    _, rows, *_ = structured_rows(linked, uuid.uuid4(), "v1", datetime.now(UTC), {})
    row = next(r for r in rows if r.skill_id == "SK-009999")
    assert (row.standard_name, row.mapping_status) == ("Deep learning (neural networks)", "VERIFIED")


# Skills C02 only guessed (F-05)

def knows_javascrpit(body):
    """SSKS knows the misspelling as a verified alias of JavaScript; nothing else."""
    return 200, {"results": [
        {"input_name": n, "status": "MATCHED", "canonical_id": "SK-000777",
         "preferred_name": "JavaScript", "matching_method": "VERIFIED_ALIAS"}
        if n == "Javascrpit" else {"input_name": n, "status": "UNMATCHED", "suggestions": []}
        for n in body["items"]]}


def rows(profile):
    _, saved, *_ = structured_rows(profile, uuid.uuid4(), "v1", datetime.now(UTC), {})
    return {r.standard_name: r for r in saved}


@pytest.mark.anyio
async def test_a_guess_ssks_confirms_is_verified_under_the_ssks_skill():
    profile = with_guesses(guessed("SK-000777", "JavaScript", "Javascrpit"))
    fake = FakeSsks(normalize=knows_javascrpit)
    linked = await link_profile(profile, resolver(fake))

    js = next(s for s in linked.skills if s.name == "JavaScript")
    assert (js.skill_id, js.mapping_status, js.ssks_skill_id) == ("SK-000777", "VERIFIED", "SK-000777")
    assert js.mentions[0].match_method == MatchMethod.SSKS  # SSKS, not C02, linked it
    assert (rows(linked)["JavaScript"].mapping_status, rows(linked)["JavaScript"].skill_id) == (
        "VERIFIED", "SK-000777")
    # Only the student's words were sent, and only for the guess.
    assert fake.sent("/skills") == [{"items": ["Javascrpit"]}]
    assert fake.sent("/entities") == [{**DEEP.payload()}]  # C02's own skill, as before


@pytest.mark.anyio
async def test_a_guess_ssks_knows_under_another_skill_moves_there():
    profile = with_guesses(guessed("SK-000123", "Java", "Javascrpit"))
    linked = await link_profile(profile, resolver(FakeSsks(normalize=knows_javascrpit)))

    names = {s.name: s for s in linked.skills}
    assert "Java" not in names
    assert (names["JavaScript"].skill_id, names["JavaScript"].mapping_status) == (
        "SK-000777", "VERIFIED")


@pytest.mark.anyio
async def test_a_guess_ssks_does_not_know_is_proposed_and_saved_as_a_candidate():
    profile = with_guesses(guessed("SK-000888", "Machine Learning", "trained neural models",
                                   MatchMethod.SEMANTIC))
    fake = FakeSsks(propose=candidate_per_name)
    linked = await link_profile(profile, resolver(fake))

    ml = next(s for s in linked.skills if s.skill_id == "SK-000888")
    expected = candidate_id_of("trained neural models")
    # The student still sees C02's name; it is saved as waiting for SSKS's review.
    assert ml.name == "Machine Learning"
    assert (ml.mapping_status, ml.candidate_skill_id, ml.ssks_skill_id) == (
        "CANDIDATE", expected, None)
    row = rows(linked)["Machine Learning"]
    assert (row.mapping_status, row.skill_id, row.candidate_skill_id) == (
        "CANDIDATE", None, expected)
    proposal = next(p for p in fake.sent("/entities") if p["source_reference"] == "phrase")
    assert proposal["submitted_name"] == "trained neural models"
    # C02's guess goes with the words, so the reviewer can confirm it quickly.
    assert proposal["submission_context"].endswith(
        "C02 matched these words to Machine Learning (SK-000888) by meaning. Please confirm.")


@pytest.mark.anyio
async def test_a_spelling_guess_is_proposed_with_its_note():
    profile = with_guesses(guessed("SK-000777", "JavaScript", "Javascrpit"))
    fake = FakeSsks(propose=candidate_per_name)
    await link_profile(profile, resolver(fake))

    proposal = next(p for p in fake.sent("/entities") if p["submitted_name"] == "Javascrpit")
    assert "C02 matched these words to JavaScript (SK-000777) as a spelling fix." in (
        proposal["submission_context"])


@pytest.mark.anyio
async def test_a_phrase_without_a_guess_is_proposed_without_a_note():
    fake = FakeSsks(normalize=knows_power_bi)
    await resolver(fake).link_phrases(["HRIS system"], {"Something else": "a note"})
    proposal, = fake.sent("/entities")
    assert "C02 matched" not in proposal["submission_context"]
    assert "a note" not in proposal["submission_context"]


@pytest.mark.anyio
@pytest.mark.parametrize("failure", [lambda body: (503, {}), timed_out])
async def test_a_guess_without_an_answer_is_saved_as_unmapped(failure):
    profile = with_guesses(guessed("SK-000777", "JavaScript", "Javascrpit"))
    linked = await link_profile(profile, resolver(FakeSsks(normalize=failure)))

    js = next(s for s in linked.skills if s.skill_id == "SK-000777")
    assert js.mapping_status == "UNMAPPED"
    assert (rows(linked)["JavaScript"].mapping_status, rows(linked)["JavaScript"].skill_id) == (
        "UNMAPPED", None)
    assert next(s for s in linked.skills if s.name == "Python").mapping_status == "VERIFIED"


@pytest.mark.anyio
async def test_a_skill_found_by_its_name_is_not_sent_even_with_a_guess():
    profile = with_guesses(guessed("SK-000899", "Python", "Pyhton"))
    fake = FakeSsks()
    linked = await link_profile(profile, resolver(fake))

    assert fake.sent("/skills") == []
    python = next(s for s in linked.skills if s.skill_id == "SK-000899")
    assert python.mapping_status == "VERIFIED"


@pytest.mark.anyio
@pytest.mark.parametrize("words, section", [
    ("Nimal Perera", SectionType.HEADER),          # CV header: personal details
    ("nimal@example.com", SectionType.SKILLS),
    ("built and tested the whole backend", SectionType.SKILLS),  # too many words
])
async def test_personal_or_long_words_of_a_guess_are_not_sent(words, section):
    profile = with_guesses(guessed("SK-000777", "JavaScript", words, section=section))
    fake = FakeSsks()
    linked = await link_profile(profile, resolver(fake))

    assert words not in json.dumps([body for _, body, _ in fake.requests])
    assert next(s for s in linked.skills if s.skill_id == "SK-000777").mapping_status == "UNMAPPED"


@pytest.mark.anyio
async def test_switched_off_the_profile_stays_as_built():
    profile = sample_profile().model_copy(update={"unlinked": [span("Power BI")]})
    assert await link_profile(profile, SsksResolver(None, {})) == profile


@pytest.mark.anyio
async def test_an_ssks_failure_keeps_the_profile_as_built():
    class Broken(SsksResolver):
        async def link_phrases(self, names, notes=None):
            raise RuntimeError("unexpected answer")

    profile = sample_profile().model_copy(update={"unlinked": [span("Power BI")]})
    broken = Broken(FakeSsks().client(), {})
    assert await link_profile(profile, broken) == profile


@pytest.mark.anyio
async def test_the_build_endpoint_links_the_profile(client: AsyncClient):
    fake = FakeSsks()
    app.dependency_overrides[default_ssks_resolver] = lambda: resolver(fake)
    try:
        cv = [("files", ("cv.txt", b"Skills\nPython, Deep Learning\n", "text/plain"))]
        built = await client.post("/api/v1/profile/build", files=cv)
    finally:
        app.dependency_overrides.pop(default_ssks_resolver, None)

    skills = {s["name"]: s for s in built.json()["skills"]}
    assert skills["Python"]["mapping_status"] == "VERIFIED"
    assert skills["Deep Learning"]["mapping_status"] == "CANDIDATE"
    assert skills["Deep Learning"]["candidate_skill_id"] == CANDIDATE_ID
