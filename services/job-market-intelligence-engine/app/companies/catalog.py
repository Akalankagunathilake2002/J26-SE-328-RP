"""SSKS's fields, roles and skills for the company job form, searchable by name or other name.

The job form lets a company pick its job's field (an SSKS domain), role and skills from SSKS's lists, or type a
name that isn't there yet (SSKS's team reviews it: see store.after_vacancy_change).

- Loading: SSKS's list endpoints (GET /domains, /roles, /skills, /aliases/roles, /aliases/skills, and the role
  and skill lists of each domain) answer a logged-in person, not a service, so C01 reads them with the token of
  the company that uses the form. That is about 25 requests, a few seconds. The lists are kept for an hour;
  after that the next request gets the old lists at once and C01 loads new ones in the background. A load that
  failed is tried again after a minute.
- Search (``Catalog.search``): a whole name or verified other name (alias) first, then names that start with
  the text, then names with a word that starts with it, then names where every word of the text starts a word,
  then the text anywhere. A name beats an other name; then the company's field first, then shorter names.
  Names C01 sent to SSKS that wait for review (job_market.ssks_candidates) can be searched with them.
"""

from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import urlencode

import requests

from app.collectors.config import load_settings
from app.integrations.ssks import normalize_key

log = logging.getLogger(__name__)

PAGE = 500  # the most SSKS's list endpoints give at once
KEEP_SECONDS = 3600.0
RETRY_SECONDS = 60.0
WAIT_SECONDS = 25.0  # how long a request waits for the first load
TIMEOUT = 20.0
WORKERS = 6
NOT_A_WORD = re.compile(r"[^\w+#.]+")  # keeps C#, C++, .NET and Node.js in one word

http = requests  # sends the requests (the tests put a fake SSKS here)


class CatalogUnavailable(Exception):
    """SSKS's lists can't be read now: SSKS is down, or it refused the token."""


@dataclass(frozen=True)
class Entry:
    id: str | None  # SK-… / RL-…; None for a name waiting for SSKS's review
    name: str
    aliases: tuple[str, ...] = ()  # SSKS's verified other names
    domains: tuple[str, ...] = ()  # SSKS domain ids
    nature: str | None = None  # skills: TECHNICAL | BEHAVIOURAL | OTHER
    waiting: bool = False  # a name C01 sent to SSKS, waiting for review


@dataclass(frozen=True)
class Hit:
    entry: Entry
    also_called: str | None  # the other name the text matched, when it wasn't the name
    score: float  # lower is better; below 1 is a whole name or other name

    @property
    def exact(self) -> bool:
        return self.score < 1


def fold(text: str) -> str:
    """Text for searching: case folded, punctuation (except + # .) as spaces, single spaces."""
    return " ".join(NOT_A_WORD.sub(" ", unicodedata.normalize("NFKC", text).casefold()).split())


def _score(query: str, words: list[str], text: str) -> float | None:
    if text == query:
        return 0
    if text.startswith(query):
        return 1
    text_words = text.split()
    if any(w.startswith(query) for w in text_words):
        return 2
    if len(words) > 1 and all(any(w.startswith(q) for w in text_words) for q in words):
        return 3
    if query in text:
        return 4
    return None


@dataclass
class Catalog:
    domains: dict[str, str]  # domain id → name, in SSKS's order
    roles: list[Entry]
    skills: list[Entry]
    loaded_at: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        kinds = (("roles", self.roles), ("skills", self.skills))
        self._folded = {kind: [(e, fold(e.name), tuple(fold(a) for a in e.aliases)) for e in entries]
                        for kind, entries in kinds}
        # SSKS's way of comparing names → (entry, the name or other name as SSKS writes it)
        self._named: dict[str, dict[str, tuple[Entry, str]]] = {}
        for kind, entries in kinds:
            named = self._named[kind] = {}
            for entry in entries:
                for text in (entry.name, *entry.aliases):
                    named.setdefault(normalize_key(text), (entry, text))
        self._skills = {e.id: e for e in self.skills}

    def role_count(self, domain_id: str) -> int:
        return sum(domain_id in r.domains for r in self.roles)

    def roles_in(self, domain_id: str | None) -> list[Entry]:
        """Every role of a field (all roles without one), by name."""
        return sorted((r for r in self.roles if domain_id is None or domain_id in r.domains),
                      key=lambda r: r.name.casefold())

    def skill(self, skill_id: str) -> Entry | None:
        return self._skills.get(skill_id)

    def named(self, kind: str, name: str) -> tuple[Entry, str] | None:
        """The entry whose name or verified other name ``name`` is (compared as SSKS compares names), and that
        name as SSKS writes it."""
        return self._named[kind].get(normalize_key(name))

    def knows(self, kind: str, name: str) -> bool:
        return self.named(kind, name) is not None

    def search(self, kind: str, text: str, domain_id: str | None = None, extra: Iterable[Entry] = (),
               limit: int = 12) -> list[Hit]:
        """The best matches for ``text`` among SSKS's roles or skills and ``extra`` entries (matched by name;
        a waiting one only when its start or a word's start matches)."""
        query = fold(text)
        if not query:
            return []
        words = query.split()
        others = [(e, fold(e.name), ()) for e in extra]
        hits = []
        for entry, name, aliases in [*self._folded[kind], *others]:
            best, also = _score(query, words, name), None
            for alias, folded in zip(entry.aliases, aliases):
                score = _score(query, words, folded)
                if score is not None and (best is None or score + 0.5 < best):
                    best, also = score + 0.5, alias
            if best is None or (entry.waiting and best > 2):
                continue
            hits.append(Hit(entry, also, best))
        hits.sort(key=lambda h: (h.score, bool(domain_id) and domain_id not in h.entry.domains, h.entry.waiting,
                                 len(h.entry.name), h.entry.name.casefold()))
        return hits[:limit]


# --- loading ------------------------------------------------------------------------------------------------


class _Reader:
    """GET requests to SSKS as a person (never with the service key: SSKS refuses services here)."""

    def __init__(self, base_url: str, token: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"Authorization": f"Bearer {token}"}

    def get(self, path: str, **params) -> list[dict]:
        url = f"{self.base_url}{path}?{urlencode(params)}" if params else f"{self.base_url}{path}"
        try:
            response = http.get(url, headers=self.headers, timeout=TIMEOUT)
        except requests.RequestException as exc:
            raise CatalogUnavailable(type(exc).__name__) from exc
        if response.status_code != 200:
            raise CatalogUnavailable(f"GET {path} answered {response.status_code}")
        try:
            body = response.json()
        except ValueError as exc:
            raise CatalogUnavailable(f"GET {path} didn't answer JSON") from exc
        if not isinstance(body, list):
            raise CatalogUnavailable(f"GET {path} didn't answer a list")
        return body

    def every(self, path: str, **params) -> list[dict]:
        """Every page of a list."""
        items: list[dict] = []
        while True:
            page = self.get(path, limit=PAGE, offset=len(items), **params)
            items += page
            if len(page) < PAGE:
                return items


def load(base_url: str, token: str) -> Catalog:
    """Read SSKS's lists with a person's token. Raises CatalogUnavailable."""
    ssks = _Reader(base_url, token)
    try:
        with ThreadPoolExecutor(WORKERS) as pool:
            domains = pool.submit(ssks.get, "/domains", status="ACTIVE")
            roles = pool.submit(ssks.every, "/roles", status="ACTIVE")
            skills = pool.submit(ssks.every, "/skills", status="ACTIVE")
            role_aliases = pool.submit(ssks.every, "/aliases/roles", verification_status="VERIFIED")
            skill_aliases = pool.submit(ssks.every, "/aliases/skills", verification_status="VERIFIED")
            names = {d["domain_id"]: d.get("name") or d["domain_id"] for d in domains.result()}
            by_domain = [(d, pool.submit(ssks.every, path, domain_id=d, status="ACTIVE"))
                         for path in ("/roles", "/skills") for d in names]
            in_domain: dict[str, set[str]] = defaultdict(set)
            for domain_id, future in by_domain:
                for item in future.result():
                    in_domain[item.get("role_id") or item.get("skill_id")].add(domain_id)
            return Catalog(
                names,
                _entries(roles.result(), "role_id", _aliases(role_aliases.result(), "role_id"), in_domain),
                _entries(skills.result(), "skill_id", _aliases(skill_aliases.result(), "skill_id"), in_domain),
            )
    except (KeyError, TypeError, AttributeError) as exc:
        raise CatalogUnavailable(f"unexpected answer ({type(exc).__name__})") from exc


def _aliases(rows: list[dict], key: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        found[row[key]].append(row["alias_text"])
    return found


def _entries(rows: list[dict], key: str, aliases: dict[str, list[str]], in_domain: dict[str, set[str]]) -> list[Entry]:
    entries = []
    for row in rows:
        name = " ".join(row["preferred_name"].split())
        names = {normalize_key(name)}
        other = []
        for alias in aliases.get(row[key], []):
            alias = " ".join(alias.split())
            if alias and normalize_key(alias) not in names:
                names.add(normalize_key(alias))
                other.append(alias)
        entries.append(Entry(row[key], name, tuple(other), tuple(sorted(in_domain.get(row[key], ()))),
                             row.get("skill_nature")))
    return entries


# --- kept for an hour -----------------------------------------------------------------------------------------

_cond = threading.Condition()
_state: dict = {"url": None, "catalog": None, "loading": False, "failed_at": None}


def lists(token: str, wait: float = WAIT_SECONDS) -> Catalog | None:
    """SSKS's lists, loaded first if there are none yet (waiting up to ``wait`` seconds), or None without
    SKILLBRIDGE_SSKS_URL or when they can't be read now. Lists older than an hour are loaded again in the
    background; until then the old ones are returned."""
    url = (load_settings().ssks_url or "").rstrip("/")
    if not url or not token:
        return None
    deadline = time.monotonic() + wait
    with _cond:
        if _state["url"] != url:
            _state.update(url=url, catalog=None, failed_at=None)
        _start(url, token)
        while _state["catalog"] is None and _state["loading"]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            _cond.wait(remaining)
        return _state["catalog"]


def state() -> str:
    """ready | loading | unavailable"""
    with _cond:
        if _state["catalog"] is not None:
            return "ready"
        return "loading" if _state["loading"] else "unavailable"


def _start(url: str, token: str) -> None:  # with _cond held
    now = time.monotonic()
    catalog = _state["catalog"]
    if _state["loading"] or (catalog is not None and now - catalog.loaded_at < KEEP_SECONDS):
        return
    if _state["failed_at"] is not None and now - _state["failed_at"] < RETRY_SECONDS:
        return
    _state["loading"] = True
    threading.Thread(target=_refresh, args=(url, token), daemon=True, name="ssks-lists").start()


def _refresh(url: str, token: str) -> None:
    catalog = None
    try:
        catalog = load(url, token)
    except CatalogUnavailable as exc:
        log.warning("SSKS's lists for the job form not loaded (%s): tried again in a minute", exc)
    except Exception:  # never leave a form waiting for a load that died
        log.exception("SSKS's lists for the job form not loaded")
    with _cond:
        if _state["url"] == url and catalog is not None:
            _state.update(catalog=catalog, failed_at=None)
            log.info("SSKS's lists for the job form: %d fields, %d roles, %d skills",
                     len(catalog.domains), len(catalog.roles), len(catalog.skills))
        elif catalog is None:
            _state["failed_at"] = time.monotonic()
        _state["loading"] = False
        _cond.notify_all()


def clear() -> None:
    """Forget the lists (tests)."""
    with _cond:
        _state.update(url=None, catalog=None, loading=False, failed_at=None)
