"""A stand-in for the Shared Skill Knowledge Service, used as the SSKSClient's requests session. No network.

It answers like SSKS does since its candidate entity pipeline (PRs #79–#82): /normalize/skills and /roles,
/candidates/entities (201, or 409 with an error_code, or 422), /candidates/entities/status and
GET /roles/{id}/domains. Tests play the SSKS admin with ``decide`` and ``forget``.
"""

import json
import uuid

import requests

from app.integrations.ssks import normalize_key

# What the fake SSKS knows: normalized name → (status, method, id, preferred name)
SKILLS = {
    "python": ("MATCHED", "CANONICAL_NAME", "SK-000899", "Python"),
    "ms excel": ("MATCHED", "VERIFIED_ALIAS", "SK-000075", "use spreadsheets software"),
    "excel": ("MATCHED", "VERIFIED_ALIAS", "SK-000075", "use spreadsheets software"),
    "microsoft excel": ("MATCHED", "VERIFIED_ALIAS", "SK-000075", "use spreadsheets software"),
    "communication": ("SUGGESTED", None, None, "Telecommunications"),
}
ROLES = {
    "barista": ("MATCHED", "CANONICAL_NAME", "RL-000077", "Barista"),
    "software engineer": ("MATCHED", "CANONICAL_NAME", "RL-000030", "Software Engineer"),
}
# SSKS role id → its domains (SSKS links every role to one)
ROLE_DOMAINS = {
    "RL-000077": ["DOM-HOS"],
    "RL-000030": ["DOM-IT"],
    "RL-000018": ["DOM-HR"],
    "RL-000016": ["DOM-HR"],
    "RL-000002": ["DOM-HR"],
    "RL-000035": ["DOM-HR"],
    "RL-000010": ["DOM-BUS"],
}


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code, self._body, self.text = status_code, body, json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class FakeSSKS:
    def __init__(self, skills=None, roles=None, down=False, key=None, domains=None):
        self.skills = SKILLS if skills is None else skills
        self.roles = ROLES if roles is None else roles
        self.domains = dict(ROLE_DOMAINS if domains is None else domains)
        self.refuse_domains = False  # an SSKS from before services could read role domains (401)
        self.down = down
        self.key = key  # set: refuse callers without this X-Internal-Service-Key (401)
        self.calls: list[tuple[str, dict]] = []
        self.headers: dict = {}
        self.fail: list[int] = []  # answer the next requests with these status codes (e.g. 503)
        self.fail_on = ""  # only requests whose path starts with this, e.g. "/candidates"
        self.invalid: set[str] = set()  # names SSKS's naming rules refuse (422)
        self.candidates: dict[str, dict] = {}  # candidate id → candidate

    # --- the session -------------------------------------------------------------------------------

    def post(self, url, json=None, headers=None, timeout=None):
        path = url.rsplit("/ssks", 1)[-1]
        self.calls.append((path, json))
        self.headers = headers or {}
        if self.down:
            raise requests.ConnectionError("refused")
        if self.fail and path.startswith(self.fail_on):
            return FakeResponse(self.fail.pop(0), {"detail": "Service temporarily unavailable"})
        if self.key is not None and self.headers.get("X-Internal-Service-Key") != self.key:
            return FakeResponse(401, {"detail": "Not authenticated"})
        if path == "/normalize/skills":
            return FakeResponse(200, {"results": [self._result(n, self.skills, "SK-000775") for n in json["items"]]})
        if path == "/normalize/roles":
            return FakeResponse(200, {"results": [self._result(n, self.roles, "RL-000040") for n in json["items"]]})
        if path == "/candidates/entities":
            return self._submit(json)
        if path == "/candidates/entities/status":
            return self._status(json["candidate_entity_ids"])
        return FakeResponse(404, {"detail": "Not Found"})

    def get(self, url, headers=None, timeout=None):
        path = url.rsplit("/ssks", 1)[-1]
        self.calls.append((path, None))
        self.headers = headers or {}
        if self.down:
            raise requests.ConnectionError("refused")
        if self.fail and path.startswith(self.fail_on):
            return FakeResponse(self.fail.pop(0), {"detail": "Service temporarily unavailable"})
        if self.refuse_domains or (self.key is not None and self.headers.get("X-Internal-Service-Key") != self.key):
            return FakeResponse(401, {"detail": "Not authenticated"})
        parts = path.strip("/").split("/")
        if len(parts) == 3 and parts[0] == "roles" and parts[2] == "domains":
            if parts[1] not in self.domains:
                return FakeResponse(404, {"detail": f"Role '{parts[1]}' not found"})
            return FakeResponse(200, [{"domain_id": d, "name": d, "code": d[4:], "description": None,
                                       "status": "ACTIVE"} for d in self.domains[parts[1]]])
        return FakeResponse(404, {"detail": "Not Found"})

    @staticmethod
    def _result(name, known, suggested_id):
        status, method, cid, preferred = known.get(normalize_key(name), ("UNMATCHED", None, None, None))
        if status == "SUGGESTED":
            return {"input_name": name, "status": status, "canonical_id": None, "preferred_name": None,
                    "matching_method": "FUZZY_SUGGESTION",
                    "suggestions": [{"canonical_id": suggested_id, "preferred_name": preferred, "score": 0.84}]}
        return {"input_name": name, "status": status, "canonical_id": cid, "preferred_name": preferred,
                "matching_method": method, "suggestions": []}

    def _submit(self, data):
        name, kind = data["submitted_name"], data["entity_type"]
        norm = normalize_key(name)
        if norm in self.invalid:
            return FakeResponse(422, {"detail": [{"msg": "Value error, submitted_name must be a concise skill or "
                                                         "role name, not a sentence or description"}]})
        known = (self.skills if kind == "SKILL" else self.roles).get(norm)
        if known and known[0] == "MATCHED":
            return FakeResponse(409, {"detail": "A canonical entry already exists", "error_code": "CANONICAL_ENTITY_EXISTS",
                                      "entity_type": kind, "canonical_id": known[2],
                                      "canonical_preferred_name": known[3]})
        for cid, c in self.candidates.items():
            if (c["entity_type"], c["norm"]) != (kind, norm):
                continue
            if c["review_status"] == "PENDING":
                c["submissions"].append(data)
                return FakeResponse(409, {"detail": "A pending candidate already exists",
                                          "error_code": "PENDING_CANDIDATE_EXISTS", "candidate_entity_id": cid,
                                          "entity_type": kind, "review_status": "PENDING",
                                          "submission_count": len(c["submissions"])})
            if c["review_status"] == "APPROVED":
                return FakeResponse(409, {"detail": "An approved candidate already maps it",
                                          "error_code": "APPROVED_CANDIDATE_EXISTS", "candidate_entity_id": cid,
                                          "entity_type": kind, "canonical_id": c["canonical_id"],
                                          "canonical_preferred_name": c["canonical_name"],
                                          "review_status": "APPROVED", "resolution_outcome": c["outcome"]})
        cid = str(uuid.uuid4())
        self.candidates[cid] = {"entity_type": kind, "name": name, "norm": norm, "review_status": "PENDING",
                                "outcome": None, "canonical_id": None, "canonical_name": None, "submissions": [data]}
        return FakeResponse(201, {"candidate_entity_id": cid, "entity_type": kind, "submitted_name": name,
                                  "normalized_name": norm, "review_status": "PENDING"})

    def _status(self, ids):
        results = [
            {"candidate_entity_id": cid, "entity_type": c["entity_type"], "submitted_name": c["name"],
             "review_status": c["review_status"], "resolution_outcome": c["outcome"],
             "canonical_id": c["canonical_id"], "matched_entity_id": c["canonical_id"],
             "canonical_preferred_name": c["canonical_name"], "updated_at": "2026-12-03T10:00:00Z",
             "reviewed_at": None}
            for cid in ids if (c := self.candidates.get(cid))
        ]
        return FakeResponse(200, {"results": results, "not_found_ids": [i for i in ids if i not in self.candidates]})

    # --- the SSKS admin ----------------------------------------------------------------------------

    def candidate(self, name, entity_type="SKILL"):
        """(id, candidate) of a name."""
        return next((cid, c) for cid, c in self.candidates.items()
                    if (c["entity_type"], c["norm"]) == (entity_type, normalize_key(name)))

    def decide(self, name, outcome, canonical_id=None, canonical_name=None, entity_type="SKILL"):
        """NEW_CANONICAL or MAPPED_EXISTING (approve, with the canonical id), or REJECTED."""
        _, c = self.candidate(name, entity_type)
        c.update(review_status="REJECTED" if outcome == "REJECTED" else "APPROVED", outcome=outcome,
                 canonical_id=canonical_id, canonical_name=canonical_name)

    def forget(self, name, entity_type="SKILL"):
        cid, _ = self.candidate(name, entity_type)
        del self.candidates[cid]

    def asked_domains(self):
        return [p.split("/")[2] for p, body in self.calls if p.startswith("/roles/") and p.endswith("/domains")]

    def sent(self, path="/candidates/entities"):
        return [body for p, body in self.calls if p == path]
