"""C01's own record of the skills and roles it proposed to SSKS (the job_market.ssks_candidates table).

One row per (entity type, normalized name). SSKS keeps the candidates; C01 keeps what it needs to use them:
SSKS's candidate id while a candidate waits for review, and the canonical SK-/RL- id once an admin approves
it (the candidate id stays, for reference). See app/processing/ssks_candidates.py for how rows change.

Status:
- UNSENT     not sent yet (SSKS couldn't be reached): sent again by the next reconciliation
- PENDING    waiting for review in SSKS; requirements and profiles use the candidate id (mapping CANDIDATE)
- APPROVED   an admin approved or mapped it, or SSKS already knew the name: the canonical id is used (VERIFIED)
- REJECTED   an admin rejected it: no id (UNMAPPED), and C01 never proposes the name again
- INVALID    SSKS refused the name (e.g. too long, or a sentence): never sent again
- NOT_FOUND  SSKS no longer knows the candidate: sent again by the next reconciliation

On the shared database the table comes from infrastructure/neon/migrations/2026-12-03-c01-ssks-candidates.sql;
this definition lets C01 write to it and the tests create it on SQLite.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, String, Table, Text, Uuid, inspect, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from app.database.contract import metadata
from app.integrations.ssks import normalize_key

log = logging.getLogger(__name__)

SKILL, ROLE = "SKILL", "ROLE"
UNSENT, PENDING, APPROVED, REJECTED, INVALID, NOT_FOUND = (
    "UNSENT", "PENDING", "APPROVED", "REJECTED", "INVALID", "NOT_FOUND")
TO_SEND = (UNSENT, NOT_FOUND)  # sent (again) by the reconciliation
ALREADY_IN_SSKS = "ALREADY_IN_SSKS"  # resolution of a name SSKS already had when C01 proposed it

ssks_candidates = Table(
    "ssks_candidates", metadata,
    Column("entity_type", String(10), primary_key=True),  # SKILL | ROLE
    Column("normalized_name", String(255), primary_key=True),  # as SSKS normalizes names
    Column("submitted_name", String(255), nullable=False),
    Column("status", String(20), nullable=False),
    Column("candidate_entity_id", Uuid),  # SSKS's candidate id; kept after approval
    Column("resolution_outcome", String(20)),  # NEW_CANONICAL | MAPPED_EXISTING | REJECTED | ALREADY_IN_SSKS
    Column("canonical_id", String(50)),  # SK-… / RL-…, only when APPROVED
    Column("canonical_name", String(255)),
    Column("payload", JSON().with_variant(JSONB(), "postgresql")),  # what was (or will be) sent to SSKS
    Column("last_error", Text),
    Column("first_seen_at", DateTime(timezone=True), nullable=False),
    Column("submitted_at", DateTime(timezone=True)),
    Column("checked_at", DateTime(timezone=True)),  # last asked SSKS for its status
    Column("resolved_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)


@dataclass(frozen=True)
class Mapping:
    """How a requirement or profile points at SSKS (the contract's mapping_status)."""

    status: str  # VERIFIED | CANDIDATE | UNMAPPED
    canonical_id: str | None = None
    candidate_id: uuid.UUID | None = None


UNMAPPED = Mapping("UNMAPPED")


def verified(ids: Iterable[str]) -> Mapping | None:
    """VERIFIED with the first ID: a lexicon skill's own match comes before its aliases' (see _lexicon_ids)."""
    ids = list(dict.fromkeys(ids))
    return Mapping("VERIFIED", ids[0]) if ids else None


MISSING_TABLE = "the table ssks_candidates is missing (run infrastructure/neon/migrations/2026-12-03-c01-ssks-candidates.sql)"


class Known:
    """The rows of ssks_candidates, by (entity type, normalized name). ``available`` is False when the table
    doesn't exist yet (the migration wasn't run) or the database can't be read: then C01 works as before,
    without candidates, and ``reason`` says which."""

    def __init__(self, rows: Iterable = (), available: bool = True, reason: str | None = None) -> None:
        self.available = available
        self.reason = None if available else reason or MISSING_TABLE
        self.rows = {(row.entity_type, row.normalized_name): row for row in rows}

    @classmethod
    def load(cls, conn: Connection) -> Known:
        if not table_ready(conn):
            return cls(available=False, reason=MISSING_TABLE)
        return cls(conn.execute(select(ssks_candidates)).all())

    @classmethod
    def load_from(cls, engine: Engine) -> Known:
        try:
            with engine.connect() as conn:
                return cls.load(conn)
        except SQLAlchemyError as exc:
            log.warning("SSKS candidates not read (%s): working without them", type(exc).__name__)
            return cls(available=False, reason=f"the database could not be read ({type(exc).__name__})")

    def get(self, entity_type: str, name: str):
        return self.rows.get((entity_type, normalize_key(name)))

    def mapping(self, entity_type: str, name: str) -> Mapping | None:
        """VERIFIED for an approved candidate, CANDIDATE for one waiting for review, else None."""
        row = self.get(entity_type, name)
        if row is None:
            return None
        if row.status == APPROVED and row.canonical_id:
            return Mapping("VERIFIED", row.canonical_id)
        if row.status == PENDING and row.candidate_entity_id:
            return Mapping("CANDIDATE", candidate_id=_uuid(row.candidate_entity_id))
        return None

    def approved_candidate(self, entity_type: str, name: str) -> uuid.UUID | None:
        """The candidate id an approved name had: profiles written under it are replaced by the canonical id."""
        row = self.get(entity_type, name)
        if row is not None and row.status == APPROVED and row.candidate_entity_id:
            return _uuid(row.candidate_entity_id)
        return None

    def blocks(self, entity_type: str, name: str) -> bool:
        """True when the name must not be proposed now: C01 already did, or SSKS refused or rejected it."""
        row = self.get(entity_type, name)
        return row is not None and row.status not in TO_SEND


def resolve(ids: Iterable[str], known: Known, entity_type: str, name: str) -> Mapping:
    """The mapping of a name: its SSKS id(s), else C01's candidate record, else UNMAPPED."""
    return verified(ids) or known.mapping(entity_type, name) or UNMAPPED


def table_ready(conn: Connection) -> bool:
    try:
        return inspect(conn).has_table(ssks_candidates.name)
    except SQLAlchemyError:  # pragma: no cover - a broken connection fails the caller anyway
        return False


def save(conn: Connection, entity_type: str, name: str, now: datetime, **values) -> None:
    """Insert or update the row of a name (``values``: the columns to set)."""
    key = normalize_key(name)[:255]
    t = ssks_candidates.c
    exists = conn.execute(select(t.status).where(t.entity_type == entity_type, t.normalized_name == key)).first()
    if exists is None:
        conn.execute(ssks_candidates.insert().values(
            entity_type=entity_type, normalized_name=key, submitted_name=name[:255], first_seen_at=now,
            updated_at=now, **{"status": UNSENT, **values}))
    else:
        conn.execute(update(ssks_candidates).where(t.entity_type == entity_type, t.normalized_name == key)
                     .values(updated_at=now, **values))


def _uuid(value) -> uuid.UUID:
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
