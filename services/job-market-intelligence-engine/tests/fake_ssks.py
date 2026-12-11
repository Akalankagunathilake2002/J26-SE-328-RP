"""A stand-in for the Shared Skill Knowledge Service, used as the SSKSClient's requests session. No network.

It answers like SSKS does since its candidate entity pipeline (PRs #79–#82): /normalize/skills and /roles,
/candidates/entities (201, or 409 with an error_code, or 422), /candidates/entities/status and
GET /roles/{id}/domains. Tests play the SSKS admin with ``decide`` and ``forget``.

With ``lists`` (e.g. CATALOG) it also answers the lists the company job form reads (GET /domains, /roles,
/skills, /aliases/roles, /aliases/skills, with limit, offset and domain_id) like SSKS does: only to a person's
Bearer token (401 without one, 403 to a service key), and it normalizes those names and other names too.
"""

import json
import uuid
from urllib.parse import parse_qs, urlsplit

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
    "RL-000077": ["DOM-HR"],  # a real domain (checked 9 Dec 2026), not "Hospitality": SSKS has no such domain
    "RL-000030": ["DOM-IT"],
    "RL-000018": ["DOM-HR"],
    "RL-000016": ["DOM-HR"],
    "RL-000002": ["DOM-HR"],
    "RL-000035": ["DOM-HR"],
    "RL-000010": ["DOM-BUS"],
}


# SSKS's lists, as the job form reads them: id → (preferred name, other names, domains[, nature])
CATALOG = {
    "domains": {"DOM-AGR": "Agriculture", "DOM-BUS": "Business", "DOM-HR": "Human Resources",
                "DOM-IT": "Information Technology"},
    "roles": {
        "RL-000030": ("Software Developers", ["Software Engineer", "Software Developer"], ["DOM-IT"]),
        "RL-000042": ("Network Administrator", [], ["DOM-IT"]),
        "RL-000070": ("Robotics Software Engineer", [], ["DOM-IT"]),
        "RL-000018": ("human resources manager", ["HR Manager"], ["DOM-HR"]),
        "RL-000059": ("Sales Manager", [], ["DOM-BUS"]),
    },
    "skills": {
        "SK-000899": ("Python", [], ["DOM-IT"], "TECHNICAL"),
        "SK-000919": ("Structured query language SQL", ["SQL"], ["DOM-IT"], "TECHNICAL"),
        "SK-001189": ("Git", [], ["DOM-IT"], "TECHNICAL"),
        "SK-000827": ("GitHub", [], ["DOM-IT"], "TECHNICAL"),  # C01's Git has the alias "github"
        "SK-001632": ("Spring Boot", [], ["DOM-IT"], "TECHNICAL"),  # SSKS's real ids: Spring Framework's is lower
        "SK-001239": ("Spring Framework", [], ["DOM-IT"], "TECHNICAL"),
        "SK-001300": ("Docker", [], ["DOM-IT"], "TECHNICAL"),
        "SK-000722": ("communication principles", [], [], "BEHAVIOURAL"),
        "SK-000075": ("use spreadsheets software", ["MS Excel", "Excel"], ["DOM-BUS"], "TECHNICAL"),
        "SK-000500": ("spring cleaning", [], [], "OTHER"),
    },
}


LIST_ROUTES = {"/domains", "/roles", "/skills", "/aliases/roles", "/aliases/skills"}


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code, self._body, self.text = status_code, body, json.dumps(body)

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class FakeSSKS:
    def __init__(self, skills=None, roles=None, down=False, key=None, domains=None, lists=None):
        self.skills = SKILLS if skills is None else skills
        self.roles = ROLES if roles is None else roles
        self.domains = dict(ROLE_DOMAINS if domains is None else domains)
        self.lists = lists
        if lists is not None:  # SSKS normalizes the names and other names in its lists
            self.skills, self.roles = dict(self.skills), dict(self.roles)
            for kind, known in (("skills", self.skills), ("roles", self.roles)):
                for cid, (name, aliases, *_) in lists[kind].items():
                    known.setdefault(normalize_key(name), ("MATCHED", "CANONICAL_NAME", cid, name))
                    for alias in aliases:
                        known.setdefault(normalize_key(alias), ("MATCHED", "VERIFIED_ALIAS", cid, name))
            for cid, (_, _, role_domains) in lists["roles"].items():
                self.domains.setdefault(cid, list(role_domains))
        self.refuse_domains = False  # an SSKS from before services could read role domains (401)
        self.refuse_lists = False  # answer the lists 401 (e.g. an expired token)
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
        route, query = urlsplit(path).path, {k: v[0] for k, v in parse_qs(urlsplit(path).query).items()}
        if self.lists is not None and route in LIST_ROUTES:
            return self._list(route, query)
        if self.refuse_domains or (self.key is not None and self.headers.get("X-Internal-Service-Key") != self.key):
            return FakeResponse(401, {"detail": "Not authenticated"})
        parts = path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "roles":
            if parts[1] not in self.domains:
                return FakeResponse(404, {"detail": f"Role '{parts[1]}' not found"})
            doms = self.domains[parts[1]]
            domain_id = doms[0] if isinstance(doms, list) and doms else (None if isinstance(doms, list) else doms)
            return FakeResponse(200, {
                "role_id": parts[1],
                "preferred_name": parts[1],
                "description": None,
                "domain_id": domain_id,
                "status": "ACTIVE",
                "created_at": "2026-11-28T00:00:00Z",
                "updated_at": "2026-11-28T00:00:00Z",
            })
        return FakeResponse(404, {"detail": "Not Found"})

    def _list(self, route, query):
        if "X-Internal-Service-Key" in self.headers:
            return FakeResponse(403, {"detail": "Internal services are not authorized for this operation"})
        if self.refuse_lists or not self.headers.get("Authorization", "").startswith("Bearer "):
            return FakeResponse(401, {"detail": "Not authenticated"})
        if route == "/domains":
            return FakeResponse(200, [{"domain_id": d, "name": n, "code": d[4:], "description": None, "status": "ACTIVE"}
                                      for d, n in sorted(self.lists["domains"].items())])
        kind = route.rsplit("/", 1)[-1]  # roles | skills
        key = "role_id" if kind == "roles" else "skill_id"
        if route.startswith("/aliases/"):
            rows = [{"alias_id": str(uuid.uuid4()), key: cid, "alias_text": alias, "normalized_alias": normalize_key(alias),
                     "source_id": None, "verification_status": "VERIFIED"}
                    for cid, (_, aliases, *_) in sorted(self.lists[kind].items()) for alias in sorted(aliases)]
        else:
            rows = [{key: cid, "preferred_name": name, "description": None, "status": "ACTIVE",
                     **({"skill_type": "OTHER_SKILL", "skill_nature": rest[0]} if rest else {}),
                     "created_at": "2026-11-28T00:00:00Z", "updated_at": "2026-11-28T00:00:00Z"}
                    for cid, (name, _, domains, *rest) in sorted(self.lists[kind].items())
                    if "domain_id" not in query or query["domain_id"] in domains]
        offset, limit = int(query.get("offset", 0)), int(query.get("limit", 100))
        return FakeResponse(200, rows[offset:offset + limit])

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
        return [p.split("/")[2] for p, body in self.calls
                if p.startswith("/roles/") and len(p.strip("/").split("/")) == 2]

    def sent(self, path="/candidates/entities"):
        return [body for p, body in self.calls if p == path]
