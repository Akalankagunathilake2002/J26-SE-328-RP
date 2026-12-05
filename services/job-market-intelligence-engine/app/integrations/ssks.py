"""Client for the Shared Skill Knowledge Service (services/shared-skill-knowledge).

Set SKILLBRIDGE_SSKS_URL to use it, e.g. http://localhost:8080/ssks (through the API gateway), and
SKILLBRIDGE_SSKS_SERVICE_KEY to SSKS's internal service key: since SSKS's role-based access (PRs #73/#74) it
answers services only when they send that key in the X-Internal-Service-Key header.

- ``lookup`` / ``lookup_roles`` normalize skill and role names with POST /ssks/normalize/skills and
  /normalize/roles, 100 per request by default (the endpoints accept up to 500, but compare every unmatched
  name with all their entries: about 0.06 s per name, measured in October 2026, so 500 names take about 30 s).
  Results are cached in processed/ssks_cache.json: matched IDs are kept, other results are checked again
  after ``recheck_days`` (SSKS learns new skills, roles and aliases over time).
- If SSKS can't be reached, names without a cached result come back as "pending" and the run continues;
  they are looked up again on the next run.
- ``submit_candidate`` proposes a new skill or role (POST /ssks/candidates/entities) and reads SSKS's answer:
  a new candidate, one already waiting for review, one already approved, or a name SSKS already knows.
- ``candidate_statuses`` asks what happened to candidates (POST /ssks/candidates/entities/status, 500 ids
  per request): still pending, approved with a canonical SK-/RL- id, or rejected.
- ``role_domains`` gives each SSKS role's domain id (GET /ssks/roles/{id}/domains; SSKS links every role to
  one domain), cached like the lookups and asked again after ``recheck_days``. If SSKS refuses this read
  (an SSKS from before services were allowed it), the roles get no domain and nothing else is affected.

Errors: SSKSRefused when SSKS refuses C01 (401/403: the service key is missing or wrong), SSKSUnavailable
when it can't be reached or answers with a server error (tried ``retries`` more times first, waiting
``retry_wait``, 2 × ``retry_wait`` … seconds). An invalid name (422) is an answer, not an error: see
``Submission``.

Match types: ``exact`` (canonical name), ``alias`` (verified alias), ``fuzzy`` (only a suggestion, never
counted), ``unmatched``, ``pending`` (not looked up yet).
"""

from __future__ import annotations

import json
import logging
import time
import unicodedata
from urllib.parse import quote
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

import requests

from app.collectors.base import utc_now
from app.collectors.config import load_settings

log = logging.getLogger(__name__)

BATCH_LIMIT = 500  # the most POST /normalize/* and /candidates/entities/status accept
COUNTED = ("exact", "alias")
METHOD_TO_TYPE = {"CANONICAL_NAME": "exact", "VERIFIED_ALIAS": "alias"}
SERVICE_KEY_HEADER = "X-Internal-Service-Key"
REFUSED = "SSKS refused C01 ({status}): set SKILLBRIDGE_SSKS_SERVICE_KEY to SSKS's INTERNAL_SERVICE_KEY"
TEMPORARY = {429, 500, 502, 503, 504}  # worth trying again
KINDS = {"skills": "/normalize/skills", "roles": "/normalize/roles"}
CACHE_KINDS = (*KINDS, "role_domains")
# SSKS's 409 answers to a candidate (error_code) → Submission.outcome
CONFLICTS = {
    "PENDING_CANDIDATE_EXISTS": "pending",
    "APPROVED_CANDIDATE_EXISTS": "approved",
    "CANONICAL_ENTITY_EXISTS": "exists",
    "VERIFIED_ALIAS_EXISTS": "exists",
}


class SSKSUnavailable(Exception):
    """SSKS can't be reached or isn't working: try again later."""


class SSKSRefused(SSKSUnavailable):
    """SSKS refused C01 (401/403): the service key is missing or wrong."""


@dataclass(frozen=True)
class SSKSMatch:
    match_type: str  # exact | alias | fuzzy | unmatched | pending
    ssk_id: str | None = None
    preferred_name: str | None = None
    suggestion: str | None = None  # best fuzzy suggestion (for review only)
    suggestions: tuple[tuple[str, str, float], ...] = ()  # (canonical id, name, score), SSKS's order

    @property
    def counted(self) -> bool:
        return self.match_type in COUNTED

    def normalization_context(self) -> dict | None:
        """What SSKS said about the name, sent with a candidate so the reviewer sees it."""
        if self.match_type == "unmatched":
            return {"status": "UNMATCHED", "matching_method": None, "suggestions": []}
        if self.match_type == "fuzzy":
            return {"status": "SUGGESTED", "matching_method": "FUZZY_SUGGESTION",
                    "suggestions": [{"canonical_id": cid, "preferred_name": name, "score": score}
                                    for cid, name, score in self.suggestions[:10]]}
        return None


PENDING = SSKSMatch("pending")


@dataclass(frozen=True)
class Submission:
    """SSKS's answer to a candidate."""

    outcome: str  # created | pending (already waiting for review) | approved | exists (already in SSKS) | invalid
    candidate_id: str | None = None  # SSKS's candidate_entity_id
    canonical_id: str | None = None  # SK-… / RL-…, for approved and exists
    canonical_name: str | None = None
    resolution_outcome: str | None = None  # for approved: NEW_CANONICAL | MAPPED_EXISTING
    detail: str | None = None  # why an invalid name was refused


@dataclass(frozen=True)
class CandidateStatus:
    candidate_id: str
    review_status: str  # PENDING | APPROVED | REJECTED
    resolution_outcome: str | None = None  # NEW_CANONICAL | MAPPED_EXISTING | REJECTED
    canonical_id: str | None = None
    canonical_name: str | None = None


def normalize_key(name: str) -> str:
    """The same normalization SSKS uses: Unicode NFKC, case folded, single spaces."""
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


class SSKSClient:
    def __init__(
        self,
        base_url: str,
        cache_path: Path | None = None,
        session: requests.Session | None = None,
        timeout: float = 120.0,
        recheck_days: int = 7,
        now: Callable[[], str] = utc_now,
        batch_size: int = 100,
        service_key: str | None = None,
        retries: int = 2,
        retry_wait: float = 1.0,
        persist_cache: bool = True,
    ) -> None:
        """``service_key``: SSKS's internal service key; by default SKILLBRIDGE_SSKS_SERVICE_KEY."""
        self.base_url = base_url.rstrip("/")
        self.service_key = service_key if service_key is not None else load_settings().ssks_service_key
        self.batch_size = min(batch_size, BATCH_LIMIT)
        self.cache_path = cache_path
        self.persist_cache = persist_cache
        self.session = session or requests.Session()
        self.timeout = timeout
        self.recheck = timedelta(days=recheck_days)
        self.now = now
        self.retries = retries
        self.retry_wait = retry_wait
        self.reachable: bool | None = None  # None until SSKS was asked something
        self.domains_refused = False  # SSKS refused to give C01 role domains (401/403) in this run
        self._cache: dict[str, dict[str, dict]] = self._load_cache()

    # --- normalization ---------------------------------------------------------------------------

    def lookup(self, names: Iterable[str]) -> dict[str, SSKSMatch]:
        """The SSKS skill match of each name. Never raises: unreachable means "pending"."""
        return self._lookup("skills", names)

    def lookup_roles(self, names: Iterable[str]) -> dict[str, SSKSMatch]:
        """The SSKS role match of each name (send it without its seniority). Never raises."""
        return self._lookup("roles", names)

    def _lookup(self, kind: str, names: Iterable[str]) -> dict[str, SSKSMatch]:
        names = list(dict.fromkeys(n for n in names if n and n.strip()))
        keys = {name: normalize_key(name) for name in names}
        cache = self._cache.setdefault(kind, {})
        to_ask = list(dict.fromkeys(key for key in keys.values() if self._needs_lookup(cache.get(key))))
        if to_ask and self.reachable is not False:  # once unreachable, don't retry in this run
            try:
                self._ask(kind, to_ask)
                self.reachable = True
            except SSKSUnavailable as exc:
                log.warning("SSKS not reachable (%s): %d %s stay pending until the next run", exc, len(to_ask), kind)
                self.reachable = False
            self._save_cache()
        return {name: _match(cache.get(keys[name])) for name in names}

    def _needs_lookup(self, cached: dict | None) -> bool:
        if cached is None:
            return True
        if cached["match_type"] in COUNTED:
            return False  # SSKS IDs are stable
        checked = datetime.fromisoformat(cached["checked_at"])
        return datetime.fromisoformat(self.now()) - checked >= self.recheck

    def _ask(self, kind: str, keys: list[str]) -> None:
        checked_at = self.now()
        for i in range(0, len(keys), self.batch_size):
            response = self._post(KINDS[kind], {"items": keys[i:i + self.batch_size]})
            self._raise_for(response, "normalize")
            try:
                results = [(item["input_name"], _from_result(item)) for item in response.json()["results"]]
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise SSKSUnavailable(f"unexpected normalize answer ({type(exc).__name__})") from exc
            for name, match in results:
                self._cache[kind][normalize_key(name)] = {**asdict(match), "checked_at": checked_at}

    # --- candidates ------------------------------------------------------------------------------

    def submit_candidate(self, payload: dict) -> Submission:
        """Propose a new skill or role. Raises SSKSRefused / SSKSUnavailable; an invalid name is an answer."""
        response = self._post("/candidates/entities", payload)
        body = _json(response)
        if response.status_code in (200, 201) and body.get("candidate_entity_id"):
            # 201: a new candidate. 200 would be SSKS reusing a pending one (its contract's DR-01 option).
            outcome = "created" if response.status_code == 201 else "pending"
            return Submission(outcome, str(body["candidate_entity_id"]))
        if response.status_code == 409 and body.get("error_code") in CONFLICTS:
            candidate_id = body.get("candidate_entity_id")
            if CONFLICTS[body["error_code"]] in ("approved", "exists") and not body.get("canonical_id"):
                raise SSKSUnavailable(f"SSKS named no canonical id ({body['error_code']})")
            if CONFLICTS[body["error_code"]] == "pending" and not candidate_id:
                raise SSKSUnavailable("SSKS named no candidate id (PENDING_CANDIDATE_EXISTS)")
            return Submission(
                CONFLICTS[body["error_code"]], str(candidate_id) if candidate_id else None, body.get("canonical_id"),
                body.get("canonical_preferred_name"), body.get("resolution_outcome"), _detail(body),
            )
        if response.status_code in (400, 422):
            return Submission("invalid", detail=_detail(body) or f"HTTP {response.status_code}")
        if response.status_code == 409:  # e.g. two submissions at the same moment: try again later
            raise SSKSUnavailable(f"candidate submission conflict: {_detail(body)}")
        self._raise_for(response, "candidate submission")
        raise SSKSUnavailable(f"unexpected candidate submission answer ({response.status_code})")

    def candidate_statuses(self, candidate_ids: Iterable[str]) -> tuple[dict[str, CandidateStatus], list[str]]:
        """What happened to each candidate, and the ids SSKS doesn't know."""
        ids = list(dict.fromkeys(str(i) for i in candidate_ids))
        found: dict[str, CandidateStatus] = {}
        missing: list[str] = []
        for i in range(0, len(ids), BATCH_LIMIT):
            response = self._post("/candidates/entities/status", {"candidate_entity_ids": ids[i:i + BATCH_LIMIT]})
            self._raise_for(response, "candidate status")
            try:
                body = response.json()
                for item in body["results"]:
                    status = CandidateStatus(
                        str(item["candidate_entity_id"]), item["review_status"], item.get("resolution_outcome"),
                        item.get("canonical_id") or item.get("matched_entity_id"), item.get("canonical_preferred_name"),
                    )
                    found[status.candidate_id] = status
                missing += [str(i) for i in body.get("not_found_ids") or []]
            except (ValueError, KeyError, TypeError) as exc:
                raise SSKSUnavailable(f"unexpected candidate status answer ({type(exc).__name__})") from exc
        return found, missing

    # --- domains ---------------------------------------------------------------------------------

    def role_domains(self, role_ids: Iterable[str]) -> dict[str, str | None]:
        """The SSKS domain id of each SSKS role id, or None (a role SSKS doesn't know or links to no domain, or
        SSKS couldn't be asked and never was before). Never raises."""
        ids = list(dict.fromkeys(i for i in role_ids if i))
        cache = self._cache.setdefault("role_domains", {})
        to_ask = [i for i in ids if self._stale(cache.get(i))]
        if to_ask and self.reachable is not False and not self.domains_refused:
            checked_at = self.now()
            try:
                for role_id in to_ask:
                    cache[role_id] = {"domain_id": self._ask_domain(role_id), "checked_at": checked_at}
                self.reachable = True
            except SSKSRefused as exc:
                log.warning("%s. SSKS must let services read GET /roles/{id}/domains; until then role profiles "
                            "get their sector's domain", exc)
                self.domains_refused = True
            except SSKSUnavailable as exc:
                log.warning("SSKS not reachable (%s): role domains are asked again on the next run", exc)
                self.reachable = False
            self._save_cache()
        return {i: cache[i]["domain_id"] if i in cache else None for i in ids}

    def _stale(self, cached: dict | None) -> bool:
        return cached is None or (
            datetime.fromisoformat(self.now()) - datetime.fromisoformat(cached["checked_at"]) >= self.recheck)

    def _ask_domain(self, role_id: str) -> str | None:
        response = self._send("get", f"/roles/{quote(role_id, safe='')}/domains")
        if response.status_code == 404:
            return None
        self._raise_for(response, "role domains")
        try:
            body = response.json()
            domains = sorted(d["domain_id"] for d in body if d.get("status", "ACTIVE") == "ACTIVE")
        except (ValueError, KeyError, TypeError) as exc:
            raise SSKSUnavailable(f"unexpected role domains answer ({type(exc).__name__})") from exc
        if len(domains) > 1:
            log.info("SSKS role %s has %d domains (%s): %s is used", role_id, len(domains), ", ".join(domains),
                     domains[0])
        return domains[0] if domains else None

    # --- helpers ---------------------------------------------------------------------------------

    def _post(self, path: str, payload: dict):
        return self._send("post", path, payload)

    def _send(self, method: str, path: str, payload: dict | None = None):
        """GET or POST, trying again after a network error or a temporary server error."""
        headers = {SERVICE_KEY_HEADER: self.service_key} if self.service_key else {}
        body = {"json": payload} if method == "post" else {}
        for attempt in range(self.retries + 1):
            last = attempt == self.retries
            try:
                response = getattr(self.session, method)(f"{self.base_url}{path}", headers=headers,
                                                         timeout=self.timeout, **body)
            except requests.RequestException as exc:
                if last:
                    raise SSKSUnavailable(type(exc).__name__) from exc
            else:
                if response.status_code not in TEMPORARY or last:
                    return response
            if self.retry_wait:
                time.sleep(self.retry_wait * 2 ** attempt)
        raise AssertionError("unreachable")

    @staticmethod
    def _raise_for(response, what: str) -> None:
        if response.status_code in (401, 403):
            raise SSKSRefused(REFUSED.format(status=response.status_code))
        if response.status_code != 200:
            raise SSKSUnavailable(f"{what} returned {response.status_code}: {_detail(_json(response))}")

    def _load_cache(self) -> dict[str, dict[str, dict]]:
        if self.cache_path and self.cache_path.is_file():
            data = json.loads(self.cache_path.read_text(encoding="utf-8"))
            return {kind: data.get(kind, {}) for kind in CACHE_KINDS}
        return {kind: {} for kind in CACHE_KINDS}

    def _save_cache(self) -> None:
        if not self.cache_path or not self.persist_cache:
            return
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(
                json.dumps(self._cache, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8"
            )
        except OSError as exc:
            # Do not fail dry-runs or read-only API containers if the cache directory is not writable.
            log.warning("Could not write SSKS cache %s (%s); continuing in memory", self.cache_path, exc)


def _match(cached: dict | None) -> SSKSMatch:
    if cached is None:
        return PENDING
    values = {k: v for k, v in cached.items() if k != "checked_at"}
    values["suggestions"] = tuple(tuple(s) for s in values.get("suggestions") or ())
    return SSKSMatch(**values)


def _from_result(item: dict) -> SSKSMatch:
    if item["status"] == "MATCHED" and item.get("canonical_id"):
        return SSKSMatch(METHOD_TO_TYPE.get(item.get("matching_method"), "exact"), item["canonical_id"],
                         item.get("preferred_name"))
    if item["status"] == "SUGGESTED":
        suggestions = tuple((s["canonical_id"], s["preferred_name"], float(s["score"]))
                            for s in item.get("suggestions") or [])
        return SSKSMatch("fuzzy", suggestion=suggestions[0][1] if suggestions else None, suggestions=suggestions)
    return SSKSMatch("unmatched")


def _json(response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _detail(body: dict) -> str:
    """SSKS's reason, short: a string, or FastAPI's list of validation errors."""
    detail = body.get("detail")
    if isinstance(detail, list):
        detail = "; ".join(str(d.get("msg", d)) if isinstance(d, dict) else str(d) for d in detail)
    return str(detail or "")[:300]
