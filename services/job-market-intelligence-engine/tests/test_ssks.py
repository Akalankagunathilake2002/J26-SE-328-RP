"""The SSKS client, SSKS linking and the NER/both extractor modes, with a fake SSKS. No network.
C01's candidates (proposals and reconciliation) are in test_ssks_candidates.py."""

import json

import pytest

from app.collectors.config import Settings, load_settings
from app.collectors.models import JobAd
from app.collectors.storage import Storage
from app.collectors.text_utils import clean_ad
from app.integrations.ssks import BATCH_LIMIT, SSKSClient, SSKSRefused, SSKSUnavailable, normalize_key
from app.processing.ner_extractor import Mention, clean_mention
from app.processing.roles import RoleTaxonomy
from app.processing.skills import (
    Extraction,
    SkillLexicon,
    analyse,
    build_profile,
    extraction_from_settings,
    extraction_summary,
    skill_text,
    write_profile,
)
from fake_ssks import FakeResponse, FakeSSKS

TAXONOMY = RoleTaxonomy.load()
LEXICON = SkillLexicon.load()

def client(tmp_path, session=None, now="2026-10-18T10:00:00+00:00"):
    return SSKSClient("http://ssks.test/ssks", cache_path=tmp_path / "ssks_cache.json",
                      session=session or FakeSSKS(), now=lambda: now, retry_wait=0)


class FakeNer:
    """Finds the given words wherever they appear (a stand-in for a trained model)."""

    def __init__(self, *words, label="KNOWLEDGE"):
        self.words, self.label = words, label

    def extract(self, text):
        found = []
        for word in self.words:
            start = text.lower().find(word.lower())
            if start >= 0:
                found.append(Mention(text[start:start + len(word)], start, start + len(word), self.label))
        return found


TEXT = ("Requirements:\nGood communication skills and teamwork\nPython and MS Excel experience\n"
        "Degree in computer science with at least two years of relevant experience in a busy office")


def ad(job_id, text=TEXT, sectors=("IT",)):
    return clean_ad(JobAd(site="topjobs", job_id=job_id, url=f"https://www.topjobs.lk/ad?jc={job_id}",
                          sectors=list(sectors), job_title="Software Engineer", description_text=text))


def profile_for(extraction, ads):
    analysed = analyse(ads, TAXONOMY, LEXICON, [], extraction)
    return analysed, build_profile(analysed, [], "2026-10-18T10:00:00+00:00", sectors=["IT"],
                                   extraction=extraction_summary(analysed, extraction, LEXICON))


# --- the client --------------------------------------------------------------------------------------


def test_lookup_match_types(tmp_path):
    matches = client(tmp_path).lookup(["Python", "MS Excel", "Communication", "Teamwork"])
    assert (matches["Python"].match_type, matches["Python"].ssk_id) == ("exact", "SK-000899")
    assert (matches["MS Excel"].match_type, matches["MS Excel"].preferred_name) == ("alias", "use spreadsheets software")
    assert (matches["Communication"].match_type, matches["Communication"].suggestion) == ("fuzzy", "Telecommunications")
    assert matches["Teamwork"].match_type == "unmatched"
    assert [m.counted for m in matches.values()] == [True, True, False, False]


def test_lookup_sends_small_batches(tmp_path):
    session = FakeSSKS()
    client(tmp_path, session).lookup([f"skill {i}" for i in range(201)])
    assert [len(payload["items"]) for _, payload in session.calls] == [100, 100, 1]

    big = FakeSSKS()
    SSKSClient("http://ssks.test/ssks", session=big, batch_size=2000).lookup([f"s{i}" for i in range(501)])
    assert max(len(payload["items"]) for _, payload in big.calls) == BATCH_LIMIT  # the endpoint's limit


def test_cache_and_recheck(tmp_path):
    session = FakeSSKS()
    client(tmp_path, session).lookup(["Python", "Teamwork"])
    client(tmp_path, session, now="2026-10-20T10:00:00+00:00").lookup(["Python", "Teamwork"])
    assert len(session.calls) == 1  # both cached

    client(tmp_path, session, now="2026-10-26T10:00:00+00:00").lookup(["Python", "Teamwork"])
    assert session.calls[-1][1]["items"] == ["teamwork"]  # unmatched is asked again after 7 days; IDs are kept


def test_ssks_down_means_pending_not_failure(tmp_path):
    down = FakeSSKS(down=True)
    c = client(tmp_path, down)
    assert c.lookup(["Python"])["Python"].match_type == "pending" and c.reachable is False
    assert len(down.calls) == 3  # tried 3 times
    c.lookup(["Teamwork"])
    assert len(down.calls) == 3  # then not again in the same run

    assert client(tmp_path).lookup(["Python"])["Python"].match_type == "exact"  # looked up on the next run


def test_cache_readonly_and_persist_flag(tmp_path, monkeypatch, caplog):
    cache_file = tmp_path / "ssks_cache.json"
    readonly = SSKSClient("http://ssks.test/ssks", cache_path=cache_file, session=FakeSSKS(), persist_cache=False)
    assert readonly.lookup(["Python"])["Python"].ssk_id == "SK-000899"
    assert not cache_file.exists()

    def raise_ro(*_args, **_kwargs):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(type(cache_file), "write_text", raise_ro)
    fallback = client(tmp_path)
    with caplog.at_level("WARNING"):
        assert fallback.lookup(["Python"])["Python"].ssk_id == "SK-000899"
    assert "Could not write SSKS cache" in caplog.text


# --- extractor modes ----------------------------------------------------------------------------------


def test_lexicon_mode_counts_as_before_and_adds_ssk_ids(tmp_path):
    _, plain = profile_for(Extraction("lexicon"), [ad("1")])
    analysed, linked = profile_for(Extraction("lexicon", ssks=client(tmp_path)), [ad("1")])

    assert [s["skill"] for s in linked["skills"]] == [s["skill"] for s in plain["skills"]]
    skills = {s["skill"]: s for s in linked["skills"]}
    assert skills["Python"]["ssk_id"] == "SK-000899"
    assert skills["Microsoft Excel"]["ssk_ids"] == ["SK-000075"]  # through its aliases
    assert skills["Communication"]["ssk_ids"] == []  # a fuzzy suggestion is not a match
    assert linked["unverified"] == []
    assert linked["extraction"]["lexicon_skills"] == len(LEXICON.skills)
    assert linked["extraction"]["lexicon_skills_linked"] == 2  # Python, Microsoft Excel


def test_ner_mode_counts_only_exact_and_alias_matches(tmp_path):
    ner = FakeNer("Python", "MS Excel", "communication", "teamwork")
    _, profile = profile_for(Extraction("ner", ner=ner, ssks=client(tmp_path)), [ad("1"), ad("2")])

    assert {s["skill"]: (s["ssk_id"], s["source"], s["share"]) for s in profile["skills"]} == {
        "Python": ("SK-000899", "ner", 1.0),
        "use spreadsheets software": ("SK-000075", "ner", 1.0),
    }
    unverified = {u["text"]: u for u in profile["unverified"]}
    assert unverified["communication"]["match_type"] == "fuzzy"
    assert unverified["communication"]["suggestion"] == "Telecommunications"
    assert unverified["teamwork"] == {"text": "teamwork", "ads": 2, "match_type": "unmatched", "suggestion": None}
    assert profile["extraction"]["mention_match_types"] == {"exact": 2, "alias": 2, "fuzzy": 2, "unmatched": 2,
                                                            "pending": 0}
    assert profile["extraction"]["mention_match_rate"] == 0.5


def test_both_mode_does_not_count_a_skill_twice(tmp_path):
    ner = FakeNer("Python", "teamwork", "communication")
    _, profile = profile_for(Extraction("both", ner=ner, ssks=client(tmp_path)), [ad("1")])

    names = [s["skill"] for s in profile["skills"]]
    assert names.count("Python") == 1 and "Teamwork" in names  # from the lexicon
    assert profile["unverified"] == []  # NER mentions the lexicon already counted are not listed again


def test_ner_mode_with_ssks_down_keeps_the_raw_skills(tmp_path):
    storage = Storage(tmp_path)
    storage.write_jsonl("topjobs", [ad("1")])
    extraction = Extraction("ner", ner=FakeNer("Python", "teamwork"), ssks=client(tmp_path, FakeSSKS(down=True)))

    _, json_path = write_profile(storage, ["topjobs"], extraction=extraction)

    profile = json.loads(json_path.read_text())
    assert profile["skills"] == [] and {u["match_type"] for u in profile["unverified"]} == {"pending"}
    assert profile["extraction"]["ssks_reachable"] is False
    rows = [json.loads(line) for line in (tmp_path / "processed" / "ad_skills.jsonl").read_text().splitlines()]
    assert [(r["text"], r["match_type"]) for r in rows] == [("Python", "pending"), ("teamwork", "pending")]
    text = skill_text(ad("1"))
    assert all(text[r["start"]:r["end"]] == r["text"] for r in rows)  # offsets point at the raw text


def test_extraction_from_settings_falls_back_to_the_lexicon(tmp_path):
    storage = Storage(tmp_path)
    assert extraction_from_settings(Settings(tmp_path, None), storage).ssks is None
    no_model = extraction_from_settings(Settings(tmp_path, None, skill_extractor="ner"), storage)
    assert no_model.mode == "lexicon"
    missing = extraction_from_settings(Settings(tmp_path, None, "both", tmp_path / "nothing", "http://x/ssks"), storage)
    assert missing.mode == "lexicon" and missing.ssks is not None


def test_extractor_setting_is_checked(tmp_path):
    assert load_settings(env={"SKILLBRIDGE_SKILL_EXTRACTOR": "NER"}, env_file=tmp_path / ".env").skill_extractor == "ner"
    with pytest.raises(ValueError):
        load_settings(env={"SKILLBRIDGE_SKILL_EXTRACTOR": "magic"}, env_file=tmp_path / ".env")


def test_mentions_are_trimmed():
    text = "• Strong Python, .NET and C++ skills (MS Excel)"
    assert clean_mention(text, 0, 16, "KNOWLEDGE").text == "Strong Python"
    assert clean_mention(text, 16, 21, "KNOWLEDGE").text == ".NET"
    assert clean_mention(text, 26, 30, "KNOWLEDGE").text == "C++"
    assert clean_mention("- 1 -", 0, 5, "SKILL") is None


# --- SSKS's internal service key (SSKS refuses services without it since its role-based access) ---------


def RefusingSSKS(key):
    """Like SSKS with RBAC: answers only callers that send the right X-Internal-Service-Key."""
    return FakeSSKS(key=key)


def test_the_service_key_is_sent_with_every_request(tmp_path):
    ssks = RefusingSSKS("k" * 40)
    c = SSKSClient("http://ssks.test/ssks", session=ssks, service_key="k" * 40)

    assert c.lookup(["Python"])["Python"].counted
    assert c.submit_candidate({"entity_type": "SKILL", "submitted_name": "Looker Studio"}).outcome == "created"
    assert c.reachable is True


def test_without_the_key_ssks_refuses_and_names_the_setting(tmp_path, caplog):
    c = SSKSClient("http://ssks.test/ssks", session=RefusingSSKS("k" * 40), service_key="")

    assert c.lookup(["Python"])["Python"].match_type == "pending"
    assert c.reachable is False
    assert "SKILLBRIDGE_SSKS_SERVICE_KEY" in caplog.text
    with pytest.raises(SSKSRefused, match="SKILLBRIDGE_SSKS_SERVICE_KEY"):
        c.submit_candidate({"entity_type": "SKILL", "submitted_name": "Looker Studio"})


def test_the_key_comes_from_the_settings_by_default(monkeypatch):
    monkeypatch.setenv("SKILLBRIDGE_SSKS_SERVICE_KEY", "  from-the-environment-0123456789abcdef  ")
    ssks = FakeSSKS()

    SSKSClient("http://ssks.test/ssks", session=ssks).lookup(["Python"])

    assert ssks.headers == {"X-Internal-Service-Key": "from-the-environment-0123456789abcdef"}


# --- roles, candidates and errors --------------------------------------------------------------------------


def test_role_lookup_has_its_own_endpoint_and_cache(tmp_path):
    session = FakeSSKS()
    matches = client(tmp_path, session).lookup_roles(["Barista", "Office Assistant"])

    assert (matches["Barista"].match_type, matches["Barista"].ssk_id) == ("exact", "RL-000077")
    assert matches["Office Assistant"].match_type == "unmatched"
    assert [path for path, _ in session.calls] == ["/normalize/roles"]
    client(tmp_path, session).lookup_roles(["Barista"])
    client(tmp_path, session).lookup(["Barista"])  # a skill of the same name is another question
    assert [path for path, _ in session.calls] == ["/normalize/roles", "/normalize/skills"]


def test_fuzzy_suggestions_are_kept_for_the_reviewer(tmp_path):
    match = client(tmp_path).lookup(["Communication"])["Communication"]
    again = client(tmp_path).lookup(["Communication"])["Communication"]  # from the cache file

    assert match.suggestions == again.suggestions == (("SK-000775", "Telecommunications", 0.84),)
    assert again.normalization_context() == {
        "status": "SUGGESTED", "matching_method": "FUZZY_SUGGESTION",
        "suggestions": [{"canonical_id": "SK-000775", "preferred_name": "Telecommunications", "score": 0.84}]}
    assert client(tmp_path).lookup(["Teamwork"])["Teamwork"].normalization_context()["status"] == "UNMATCHED"


def skill(name):
    return {"entity_type": "SKILL", "submitted_name": name, "source_component": "C01"}


def test_each_answer_to_a_candidate(tmp_path):
    ssks = FakeSSKS()
    c = client(tmp_path, ssks)

    created = c.submit_candidate(skill("Looker Studio"))
    assert created.outcome == "created" and created.candidate_id

    pending = c.submit_candidate(skill("looker  studio"))  # SSKS normalizes names the same way
    assert (pending.outcome, pending.candidate_id) == ("pending", created.candidate_id)

    ssks.decide("Looker Studio", "MAPPED_EXISTING", "SK-000321", "Looker")
    approved = c.submit_candidate(skill("Looker Studio"))
    assert (approved.outcome, approved.candidate_id, approved.canonical_id, approved.resolution_outcome) == (
        "approved", created.candidate_id, "SK-000321", "MAPPED_EXISTING")

    exists = c.submit_candidate(skill("Python"))
    assert (exists.outcome, exists.candidate_id, exists.canonical_id, exists.canonical_name) == (
        "exists", None, "SK-000899", "Python")

    ssks.invalid.add("we need a good team player.")
    invalid = c.submit_candidate(skill("We need a good team player."))
    assert invalid.outcome == "invalid" and "concise" in invalid.detail


def test_a_409_without_a_known_code_means_try_later(tmp_path):
    class Racing(FakeSSKS):
        def _submit(self, data):
            return FakeResponse(409, {"detail": "Candidate conflicts with an existing record"})

    with pytest.raises(SSKSUnavailable, match="conflict"):
        client(tmp_path, Racing()).submit_candidate(skill("Looker Studio"))


def test_candidate_statuses(tmp_path):
    ssks = FakeSSKS()
    c = client(tmp_path, ssks)
    ids = {name: c.submit_candidate(skill(name)).candidate_id for name in ("Looker Studio", "Tableau Prep", "Hostel")}
    ssks.decide("Looker Studio", "NEW_CANONICAL", "SK-002001", "Looker Studio")
    ssks.decide("Hostel", "REJECTED")
    ssks.forget("Tableau Prep")

    found, missing = c.candidate_statuses(ids.values())

    assert (found[ids["Looker Studio"]].review_status, found[ids["Looker Studio"]].canonical_id) == (
        "APPROVED", "SK-002001")
    assert (found[ids["Hostel"]].review_status, found[ids["Hostel"]].canonical_id) == ("REJECTED", None)
    assert missing == [ids["Tableau Prep"]]


def test_statuses_are_asked_500_at_a_time(tmp_path):
    ssks = FakeSSKS()
    client(tmp_path, ssks).candidate_statuses([f"00000000-0000-0000-0000-{i:012d}" for i in range(501)])
    assert [len(body["candidate_entity_ids"]) for body in ssks.sent("/candidates/entities/status")] == [500, 1]


def test_temporary_errors_are_tried_again(tmp_path):
    ssks = FakeSSKS()
    ssks.fail = [503, 502]
    assert client(tmp_path, ssks).submit_candidate(skill("Looker Studio")).outcome == "created"
    assert len(ssks.sent()) == 3

    ssks.fail = [503, 503, 503]
    with pytest.raises(SSKSUnavailable, match="503"):
        client(tmp_path, ssks).submit_candidate(skill("Tableau Prep"))
    assert not isinstance(SSKSUnavailable("x"), SSKSRefused)


def test_refusals_are_not_tried_again(tmp_path):
    ssks = FakeSSKS(key="k" * 40)
    c = SSKSClient("http://ssks.test/ssks", session=ssks, service_key="wrong", retry_wait=0)
    with pytest.raises(SSKSRefused):
        c.candidate_statuses(["00000000-0000-0000-0000-000000000001"])
    assert len(ssks.calls) == 1


# --- role domains -----------------------------------------------------------------------------------


def test_role_domains_are_asked_once_and_cached(tmp_path):
    ssks = FakeSSKS(key="k" * 40)
    c = SSKSClient("http://ssks.test/ssks", cache_path=tmp_path / "ssks_cache.json", session=ssks,
                   service_key="k" * 40, now=lambda: "2026-12-05T10:00:00+00:00", retry_wait=0)

    assert c.role_domains(["RL-000030", "RL-000016", "RL-999999", None]) == {
        "RL-000030": "DOM-IT", "RL-000016": "DOM-HR", "RL-999999": None}  # SSKS doesn't know RL-999999 (404)
    assert ssks.asked_domains() == ["RL-000030", "RL-000016", "RL-999999"]
    assert ssks.headers["X-Internal-Service-Key"] == "k" * 40

    again = SSKSClient("http://ssks.test/ssks", cache_path=tmp_path / "ssks_cache.json", session=ssks,
                       service_key="k" * 40, now=lambda: "2026-12-06T10:00:00+00:00", retry_wait=0)
    assert again.role_domains(["RL-000030"]) == {"RL-000030": "DOM-IT"}
    assert len(ssks.asked_domains()) == 3  # from the cache file
    assert json.loads((tmp_path / "ssks_cache.json").read_text())["role_domains"]["RL-000030"]["domain_id"] == "DOM-IT"


def test_role_domains_are_checked_again_after_a_week(tmp_path):
    ssks = FakeSSKS()
    client(tmp_path, ssks, now="2026-12-01T10:00:00+00:00").role_domains(["RL-000030"])
    ssks.domains["RL-000030"] = ["DOM-BUS"]  # an SSKS admin moved the role
    assert client(tmp_path, ssks, now="2026-12-05T10:00:00+00:00").role_domains(["RL-000030"]) == {"RL-000030": "DOM-IT"}
    assert client(tmp_path, ssks, now="2026-12-08T10:00:00+00:00").role_domains(["RL-000030"]) == {"RL-000030": "DOM-BUS"}


def test_a_role_with_several_domains_gets_the_first(tmp_path):
    ssks = FakeSSKS(domains={"RL-000001": ["DOM-IT", "DOM-BUS"]})
    assert client(tmp_path, ssks).role_domains(["RL-000001"]) == {"RL-000001": "DOM-BUS"}


def test_refused_role_domains_leave_everything_else_working(tmp_path, caplog):
    """An SSKS from before services could read role domains answers 401: no domain, but C01 carries on."""
    ssks = FakeSSKS()
    ssks.refuse_domains = True
    c = client(tmp_path, ssks)
    with caplog.at_level("WARNING"):
        assert c.role_domains(["RL-000030", "RL-000016"]) == {"RL-000030": None, "RL-000016": None}
    assert "GET /roles/{id}/domains" in caplog.text
    assert c.domains_refused and c.reachable is not False
    assert len(ssks.asked_domains()) == 1  # not every role: SSKS said no
    c.role_domains(["RL-000010"])
    assert len(ssks.asked_domains()) == 1  # not again in this run
    assert c.lookup_roles(["Barista"])["Barista"].ssk_id == "RL-000077"  # lookups still work


def test_ssks_down_keeps_the_domains_it_gave_before(tmp_path):
    ssks = FakeSSKS()
    client(tmp_path, ssks, now="2026-12-01T10:00:00+00:00").role_domains(["RL-000030"])
    ssks.down = True
    later = client(tmp_path, ssks, now="2026-12-20T10:00:00+00:00")
    assert later.role_domains(["RL-000030", "RL-000016"]) == {"RL-000030": "DOM-IT", "RL-000016": None}
    assert later.reachable is False
