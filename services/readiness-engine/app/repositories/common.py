"""Shared types and exceptions for C03 upstream and snapshot repositories."""

from dataclasses import dataclass
from enum import Enum


class UpstreamQueryError(RuntimeError):
    """Raised when querying an upstream schema fails due to DB/SQL/permission errors."""

    def __init__(self, schema: str, message: str, cause: Exception | None = None) -> None:
        super().__init__(f"[{schema}] {message}")
        self.schema = schema
        self.cause = cause


class SnapshotIntegrityError(ValueError):
    """Raised when upstream source records violate C03 v1.2 snapshot invariants."""


class SnapshotConflictError(ValueError):
    """Raised when an existing immutable snapshot conflicts with a different source_profile_id."""


class SyncStorageUnavailableError(RuntimeError):
    """Raised when the persistent synchronisation state table has not been migrated yet."""


class IngestionStatus(str, Enum):
    CREATED = "CREATED"
    EXISTING = "EXISTING"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class SkippedRecord:
    """Audit record describing an upstream child row skipped during snapshot ingestion."""

    record_type: str
    source_id: str
    reason: str
