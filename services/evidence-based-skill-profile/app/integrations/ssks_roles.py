"""Job roles from the shared SSKS role list (F-07 of the C02 integration change request).

A student's job title is kept in their own words ("Associate Web Developer"). Next to it the student
may choose the SSKS role it belongs to ("Web Developer", RL-...), so C03 can compare the experience
with the roles of job profiles, which use the same SSKS role IDs. C02 suggests roles; it never
chooses one for the student.

    POST {SSKS_URL}/normalize/roles     the role SSKS knows by this title, or close ones
    GET  {SSKS_URL}/roles?search=...    roles whose name contains the words
    GET  {SSKS_URL}/roles/{role_id}     is this still an SSKS role, and its name

All three accept C02's internal service key. Only the words typed in the search box or the job
title are sent: never the student's name, organisation or description.

| SSKS says                                   | Search answer                   |
|---------------------------------------------|---------------------------------|
| it knows the title (name or verified alias) | that role first (`exact`)       |
| close names                                 | then those (`suggested`)        |
| roles whose name contains the words         | then those (`search`)           |
| nothing (switched off, unreachable, error)  | "role search unavailable"       |
"""
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import httpx
from pydantic import BaseModel

from app.config.settings import get_settings
from app.integrations.ssks import SsksClient, _dicts, _json, _text

logger = logging.getLogger(__name__)

ROLE_ID = re.compile(r"^RL-[A-Za-z0-9_-]{1,47}$")  # SSKS's rule for role IDs
MAX_OPTIONS = 10


class RoleOption(BaseModel):
    role_id: str
    name: str
    match: Literal["exact", "suggested", "search"]


class RolesUnavailable(Exception):
    """SSKS could not answer: switched off, unreachable or an answer C02 cannot read."""


@dataclass(frozen=True)
class KnownRole:
    """An SSKS role as it is now: its current ID (after a merge) and name."""

    role_id: str
    name: str


def _role(role_id: object, name: object) -> KnownRole | None:
    found, text = _text(role_id), _text(name)
    return KnownRole(found, text) if found and text and ROLE_ID.match(found) else None


class SsksRoles:
    """The role calls C02 makes. Without a client (SSKS_URL empty) role search is unavailable."""

    def __init__(self, client: SsksClient | None):
        self.client = client

    @property
    def enabled(self) -> bool:
        return self.client is not None

    async def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        if self.client is None:
            raise RolesUnavailable("SSKS is switched off")
        try:
            async with self.client._client() as client:
                return await client.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            logger.warning("SSKS could not be reached (%s): %s", path, error)
            raise RolesUnavailable(str(error)) from error

    async def search(self, words: str) -> list[RoleOption]:
        """SSKS roles for the words, best first; raises RolesUnavailable when SSKS cannot answer."""
        words = " ".join(words.split())
        normalized = await self._call("POST", "/normalize/roles", json={"items": [words]})
        listed = await self._call("GET", "/roles", params={
            "search": words, "status": "ACTIVE", "limit": MAX_OPTIONS})
        if normalized.status_code != 200 and listed.status_code != 200:
            logger.warning("SSKS answered %s and %s to a role search",
                           normalized.status_code, listed.status_code)
            raise RolesUnavailable("no usable answer")

        options: dict[str, RoleOption] = {}

        def add(role: KnownRole | None, match: str) -> None:
            if role and role.role_id not in options:
                options[role.role_id] = RoleOption(role_id=role.role_id, name=role.name,
                                                   match=match)

        if normalized.status_code == 200:
            for item in _dicts(_json(normalized).get("results")):
                if item.get("status") == "MATCHED":
                    add(_role(item.get("canonical_id"), item.get("preferred_name")), "exact")
                for suggestion in _dicts(item.get("suggestions")):
                    add(_role(suggestion.get("canonical_id"), suggestion.get("preferred_name")),
                        "suggested")
        if listed.status_code == 200:
            body = _safe_list(listed)
            for item in _dicts(body):
                if item.get("status", "ACTIVE") == "ACTIVE":
                    add(_role(item.get("role_id"), item.get("preferred_name")), "search")
        return list(options.values())[:MAX_OPTIONS]

    async def current(self, role_id: str, _merges: int = 0) -> KnownRole | None:
        """The role as SSKS has it now (a merged role gives the role it was merged into);
        None when SSKS does not have it. Raises RolesUnavailable when SSKS cannot answer."""
        response = await self._call("GET", f"/roles/{role_id}")
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            logger.warning("SSKS answered %s for role %s", response.status_code, role_id)
            raise RolesUnavailable("no usable answer")
        body = _json(response)
        merged_into = _text(body.get("merged_into_role_id"))
        if merged_into and merged_into != role_id and ROLE_ID.match(merged_into):
            if _merges >= 3:  # a chain of merges this long is not expected: do not follow it
                raise RolesUnavailable("too many merges")
            return await self.current(merged_into, _merges + 1)
        role = _role(body.get("role_id"), body.get("preferred_name"))
        if role is None:
            raise RolesUnavailable("unreadable role")
        return role


def _safe_list(response: httpx.Response) -> list:
    try:
        body = response.json()
    except ValueError:
        return []
    return body if isinstance(body, list) else []


@lru_cache
def get_ssks_roles() -> SsksRoles:
    settings = get_settings()
    client = (SsksClient(settings.ssks_url, settings.ssks_service_key,
                         settings.ssks_timeout_seconds) if settings.ssks_url else None)
    return SsksRoles(client)


def default_ssks_roles() -> SsksRoles:
    """The role client the service uses (a FastAPI dependency, so tests can replace it)."""
    return get_ssks_roles()
