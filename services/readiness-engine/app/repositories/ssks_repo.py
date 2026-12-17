"""Read-only SQLAlchemy Core repository for Shared Skill Knowledge (`ssks.*`)."""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CHAR,
    Column,
    DateTime,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    TypeDecorator,
    Uuid,
    or_,
    select,
)
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased
from sqlalchemy.sql import cast as sa_cast
from sqlalchemy.types import UserDefinedType

from app.repositories.common import UpstreamQueryError

# Separate Core metadata for ssks; never registered on readiness Base.metadata.
ssks_metadata = MetaData(schema="ssks")


class _VectorPGType(UserDefinedType):
    cache_ok = True

    def __init__(self, dimensions: int = 384) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: Any) -> str:
        return f"vector({self.dimensions})"

    def bind_expression(self, bindvalue: Any) -> Any:
        return sa_cast(bindvalue, self)


class _ReadOnlyVectorType(TypeDecorator):
    """Dialect-safe reader for pgvector(384) on PostgreSQL and JSON text in tests."""

    impl = Text
    cache_ok = True

    def __init__(self, dimensions: int = 384) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(_VectorPGType(self.dimensions))
        return dialect.type_descriptor(Text())

    def process_result_value(self, value: Any, dialect: Any) -> list[float] | None:
        if value is None:
            return None
        if isinstance(value, (list, tuple)):
            return [float(x) for x in value]
        return [float(x) for x in json.loads(str(value))]


skills_table = Table(
    "skills",
    ssks_metadata,
    Column("skill_id", String(50), primary_key=True),
    Column("preferred_name", String(255), nullable=False),
    Column("description", Text),
    Column("skill_type", String(100), nullable=False),
    Column("skill_nature", String(50)),
    Column("status", String(50), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

roles_table = Table(
    "roles",
    ssks_metadata,
    Column("role_id", String(50), primary_key=True),
    Column("preferred_name", String(255), nullable=False),
    Column("description", Text),
    Column("domain_id", String(50)),
    Column("status", String(50), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

domains_table = Table(
    "domains",
    ssks_metadata,
    Column("domain_id", String(50), primary_key=True),
    Column("name", String(255), nullable=False),
    Column("code", String(50), nullable=False),
    Column("description", Text),
    Column("status", String(50), nullable=False),
)

skill_domains_table = Table(
    "skill_domains",
    ssks_metadata,
    Column("skill_id", String(50), primary_key=True),
    Column("domain_id", String(50), primary_key=True),
)

skill_aliases_table = Table(
    "skill_aliases",
    ssks_metadata,
    Column("alias_id", Uuid(as_uuid=True), primary_key=True),
    Column("skill_id", String(50), nullable=False),
    Column("alias_text", String(255), nullable=False),
    Column("normalized_alias", String(255), nullable=False),
    Column("source_id", Uuid(as_uuid=True)),
    Column("verification_status", String(50), nullable=False),
)

skill_relationships_table = Table(
    "skill_relationships",
    ssks_metadata,
    Column("relationship_id", Uuid(as_uuid=True), primary_key=True),
    Column("source_skill_id", String(50), nullable=False),
    Column("target_skill_id", String(50), nullable=False),
    Column("relationship_type", String(50), nullable=False),
    Column("verification_status", String(50), nullable=False),
    Column("source_id", Uuid(as_uuid=True)),
    Column("evidence_note", Text),
    Column("evidence_description", Text),
    Column("evidence_url", String(500)),
    Column("reviewed_by", Uuid(as_uuid=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

skill_embeddings_table = Table(
    "skill_embeddings",
    ssks_metadata,
    Column("skill_id", String(50), primary_key=True),
    Column("embedding_model", String(150), primary_key=True),
    Column("model_revision", String(64), nullable=False),
    Column("embedding_dimension", SmallInteger, nullable=False),
    Column("embedding_text_hash", CHAR(64), nullable=False),
    Column("embedding", _ReadOnlyVectorType(384), nullable=False),
    Column("generated_at", DateTime(timezone=True), nullable=False),
)

skill_embedding_status_table = Table(
    "skill_embedding_status",
    ssks_metadata,
    Column("skill_id", String(50), primary_key=True),
    Column("embedding_model", String(150), primary_key=True),
    Column("model_revision", String(64), nullable=False),
    Column("sync_status", String(30), nullable=False),
    Column("expected_text_hash", CHAR(64)),
)


@dataclass(frozen=True)
class SSKSSkillRecord:
    skill_id: str
    preferred_name: str
    description: str | None
    skill_type: str
    skill_nature: str | None
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SSKSRoleRecord:
    role_id: str
    preferred_name: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SSKSDomainRecord:
    domain_id: str
    name: str
    code: str
    description: str | None
    status: str


@dataclass(frozen=True)
class SSKSAliasRecord:
    alias_id: uuid.UUID
    skill_id: str
    alias_text: str
    normalized_alias: str
    source_id: uuid.UUID | None
    verification_status: str


@dataclass(frozen=True)
class SSKSRelationshipRecord:
    relationship_id: uuid.UUID
    source_skill_id: str
    target_skill_id: str
    relationship_type: str
    verification_status: str
    source_id: uuid.UUID | None
    evidence_note: str | None
    evidence_description: str | None
    evidence_url: str | None
    reviewed_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SSKSEmbeddingRecord:
    skill_id: str
    embedding_model: str
    model_revision: str
    embedding_dimension: int
    embedding_text_hash: str
    embedding: tuple[float, ...]
    generated_at: datetime


def _as_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def compute_skill_embedding_hash(preferred_name: str, description: str | None) -> str:
    """Compute canonical SHA-256 embedding text hash matching SSKS contract."""
    clean_name = (preferred_name or "").strip()
    clean_desc = (description or "").strip()
    text_val = f"{clean_name}. {clean_desc}" if clean_desc else clean_name
    return hashlib.sha256(text_val.encode("utf-8")).hexdigest()


def _classify_consumption_row(
    row: Any,
    *,
    embedding_model: str,
) -> tuple[str, str] | None:
    """Return (reason_code, human_detail) if skill cannot be consumed by C03, else None."""
    if row.skill_status != "ACTIVE":
        return (
            "INACTIVE_OR_RETIRED",
            f"Canonical skill status is {row.skill_status}; C03 consumes ACTIVE skills only.",
        )
    if row.sync_status is None:
        return (
            "MISSING_EMBEDDING",
            f"No embedding status record exists in SSKS for model {embedding_model}.",
        )
    if row.sync_status == "PENDING":
        return (
            "PENDING",
            "Embedding generation has not completed yet in SSKS (status: PENDING).",
        )
    if row.sync_status == "STALE":
        return (
            "STALE",
            "Canonical skill text or model revision changed; existing vector is marked STALE.",
        )
    if row.sync_status == "FAILED":
        return (
            "FAILED",
            "Last SSKS embedding generation attempt failed; awaiting admin retry.",
        )
    if row.sync_status != "READY":
        return (
            "MISSING_EMBEDDING",
            f"Embedding sync status is {row.sync_status}, not READY.",
        )
    if row.embedding_dimension is None or row.embedding_text_hash is None:
        return (
            "MISSING_EMBEDDING",
            "Status is READY in SSKS, but no vector row exists in skill_embeddings.",
        )
    if int(row.embedding_dimension) != 384:
        return (
            "DIMENSION_MISMATCH",
            f"Vector dimension is {row.embedding_dimension}; C03 requires 384 dimensions.",
        )
    if row.emb_revision != row.status_revision:
        return (
            "REVISION_MISMATCH",
            f"Vector revision ({row.emb_revision}) does not match SSKS status revision ({row.status_revision}).",
        )
    canonical_hash = compute_skill_embedding_hash(row.preferred_name, row.description)
    if row.embedding_text_hash != row.expected_text_hash or row.embedding_text_hash != canonical_hash:
        return (
            "HASH_MISMATCH",
            "Stored vector text hash does not match current canonical skill text.",
        )
    return None


class SSKSRepository:
    """Read-only access to authoritative `ssks.*` knowledge tables."""

    async def get_active_skills(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str] | None = None,
    ) -> list[SSKSSkillRecord]:
        t = skills_table.c
        stmt = select(skills_table).where(t.status == "ACTIVE")
        if skill_ids is not None:
            clean_ids = [s for s in skill_ids if s]
            if not clean_ids:
                return []
            stmt = stmt.where(t.skill_id.in_(clean_ids))
        stmt = stmt.order_by(t.skill_id)
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError("ssks", "Failed to query active skills", exc) from exc

        return [
            SSKSSkillRecord(
                skill_id=r.skill_id,
                preferred_name=r.preferred_name,
                description=r.description,
                skill_type=r.skill_type,
                skill_nature=r.skill_nature,
                status=r.status,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rows
        ]

    async def get_inactive_skill_ids(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str],
    ) -> set[str]:
        clean_ids = [s for s in skill_ids if s]
        if not clean_ids:
            return set()
        t = skills_table.c
        stmt = select(t.skill_id).where(
            t.skill_id.in_(clean_ids),
            t.status != "ACTIVE",
        )
        try:
            rows = (await session.execute(stmt)).scalars().all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError("ssks", "Failed to query inactive skills", exc) from exc
        return {str(r) for r in rows if r}

    async def get_verified_aliases(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str] | None = None,
        normalized_aliases: Sequence[str] | None = None,
    ) -> list[SSKSAliasRecord]:
        a = skill_aliases_table.c
        s = skills_table.c
        stmt = (
            select(skill_aliases_table)
            .select_from(
                skill_aliases_table.join(skills_table, a.skill_id == s.skill_id)
            )
            .where(
                a.verification_status == "VERIFIED",
                s.status == "ACTIVE",
            )
        )
        if skill_ids is not None:
            clean_ids = [sid for sid in skill_ids if sid]
            if not clean_ids:
                return []
            stmt = stmt.where(a.skill_id.in_(clean_ids))
        if normalized_aliases is not None:
            clean_norms = [n for n in normalized_aliases if n]
            if not clean_norms:
                return []
            stmt = stmt.where(a.normalized_alias.in_(clean_norms))

        stmt = stmt.order_by(a.skill_id, a.alias_id)
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query verified skill aliases", exc
            ) from exc

        return [
            SSKSAliasRecord(
                alias_id=_as_uuid(r.alias_id),  # type: ignore[arg-type]
                skill_id=r.skill_id,
                alias_text=r.alias_text,
                normalized_alias=r.normalized_alias,
                source_id=_as_uuid(r.source_id),
                verification_status=r.verification_status,
            )
            for r in rows
        ]

    async def get_verified_relationships(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str] | None = None,
    ) -> list[SSKSRelationshipRecord]:
        r = skill_relationships_table.c
        src_skill = aliased(skills_table, name="src_skill")
        tgt_skill = aliased(skills_table, name="tgt_skill")
        stmt = (
            select(skill_relationships_table)
            .select_from(
                skill_relationships_table.join(
                    src_skill, r.source_skill_id == src_skill.c.skill_id
                ).join(tgt_skill, r.target_skill_id == tgt_skill.c.skill_id)
            )
            .where(
                r.verification_status == "VERIFIED",
                src_skill.c.status == "ACTIVE",
                tgt_skill.c.status == "ACTIVE",
            )
        )
        if skill_ids is not None:
            clean_ids = [sid for sid in skill_ids if sid]
            if not clean_ids:
                return []
            stmt = stmt.where(
                or_(
                    r.source_skill_id.in_(clean_ids),
                    r.target_skill_id.in_(clean_ids),
                )
            )

        stmt = stmt.order_by(
            r.source_skill_id, r.target_skill_id, r.relationship_type, r.relationship_id
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query verified skill relationships", exc
            ) from exc

        return [
            SSKSRelationshipRecord(
                relationship_id=_as_uuid(row.relationship_id),  # type: ignore[arg-type]
                source_skill_id=row.source_skill_id,
                target_skill_id=row.target_skill_id,
                relationship_type=row.relationship_type,
                verification_status=row.verification_status,
                source_id=_as_uuid(row.source_id),
                evidence_note=row.evidence_note,
                evidence_description=row.evidence_description,
                evidence_url=row.evidence_url,
                reviewed_by=_as_uuid(row.reviewed_by),
                created_at=row.created_at,
                updated_at=row.updated_at,
            )
            for row in rows
        ]

    async def get_active_roles(
        self,
        session: AsyncSession,
        *,
        role_ids: Sequence[str] | None = None,
    ) -> list[SSKSRoleRecord]:
        t = roles_table.c
        stmt = select(roles_table).where(t.status == "ACTIVE")
        if role_ids is not None:
            clean_ids = [rid for rid in role_ids if rid]
            if not clean_ids:
                return []
            stmt = stmt.where(t.role_id.in_(clean_ids))
        stmt = stmt.order_by(t.role_id)
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError("ssks", "Failed to query active roles", exc) from exc

        return [
            SSKSRoleRecord(
                role_id=r.role_id,
                preferred_name=r.preferred_name,
                description=r.description,
                status=r.status,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
            for r in rows
        ]

    async def get_active_domains(
        self,
        session: AsyncSession,
        *,
        domain_ids: Sequence[str] | None = None,
    ) -> list[SSKSDomainRecord]:
        t = domains_table.c
        stmt = select(domains_table).where(t.status == "ACTIVE")
        if domain_ids is not None:
            clean_ids = [did for did in domain_ids if did]
            if not clean_ids:
                return []
            stmt = stmt.where(t.domain_id.in_(clean_ids))
        stmt = stmt.order_by(t.domain_id)
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query active domains", exc
            ) from exc

        return [
            SSKSDomainRecord(
                domain_id=r.domain_id,
                name=r.name,
                code=r.code,
                description=r.description,
                status=r.status,
            )
            for r in rows
        ]

    async def get_role_domains(
        self, session: AsyncSession, role_ids: Sequence[str]
    ) -> dict[str, list[SSKSDomainRecord]]:
        clean_ids = [rid for rid in role_ids if rid]
        if not clean_ids:
            return {}
        r = roles_table.c
        d = domains_table.c
        stmt = (
            select(r.role_id, domains_table)
            .select_from(
                roles_table.join(domains_table, r.domain_id == d.domain_id)
            )
            .where(r.role_id.in_(clean_ids), r.domain_id.is_not(None), d.status == "ACTIVE")
            .order_by(r.role_id, d.domain_id)
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query role domain associations", exc
            ) from exc

        grouped: dict[str, list[SSKSDomainRecord]] = {}
        for row in rows:
            grouped.setdefault(row.role_id, []).append(
                SSKSDomainRecord(
                    domain_id=row.domain_id,
                    name=row.name,
                    code=row.code,
                    description=row.description,
                    status=row.status,
                )
            )
        return grouped

    async def get_skill_embeddings(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str],
        embedding_model: str,
    ) -> list[SSKSEmbeddingRecord]:
        clean_ids = [sid for sid in skill_ids if sid]
        if not clean_ids:
            return []
        e = skill_embeddings_table.c
        s = skills_table.c
        st = skill_embedding_status_table.c
        stmt = (
            select(skill_embeddings_table)
            .select_from(
                skill_embeddings_table.join(skills_table, e.skill_id == s.skill_id).join(
                    skill_embedding_status_table,
                    (e.skill_id == st.skill_id) & (e.embedding_model == st.embedding_model),
                )
            )
            .where(
                e.skill_id.in_(clean_ids),
                e.embedding_model == embedding_model,
                s.status == "ACTIVE",
                st.sync_status == "READY",
                e.model_revision == st.model_revision,
                e.embedding_text_hash == st.expected_text_hash,
                e.embedding_dimension == 384,
            )
            .order_by(e.skill_id)
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query skill embeddings", exc
            ) from exc

        return [
            SSKSEmbeddingRecord(
                skill_id=r.skill_id,
                embedding_model=r.embedding_model,
                model_revision=r.model_revision,
                embedding_dimension=int(r.embedding_dimension),
                embedding_text_hash=r.embedding_text_hash,
                embedding=tuple(float(v) for v in (r.embedding or ())),
                generated_at=r.generated_at,
            )
            for r in rows
        ]

    async def get_skill_embedding_diagnostics(
        self,
        session: AsyncSession,
        *,
        skill_ids: Sequence[str],
        embedding_model: str,
    ) -> dict[str, int]:
        """Return mutually exclusive requested/ready/missing/unready counts for discovery telemetry."""
        clean_ids = sorted({sid.strip() for sid in skill_ids if sid and sid.strip()})
        if not clean_ids:
            return {
                "skills_requested_count": 0,
                "skills_ready_count": 0,
                "skills_missing_embedding_count": 0,
                "skills_unready_embedding_count": 0,
            }

        s = skills_table.c
        st = skill_embedding_status_table.c
        e = skill_embeddings_table.c
        stmt = (
            select(
                s.skill_id,
                s.status.label("skill_status"),
                st.sync_status,
                st.model_revision.label("status_revision"),
                st.expected_text_hash,
                e.model_revision.label("emb_revision"),
                e.embedding_text_hash,
                e.embedding_dimension,
            )
            .select_from(
                skills_table.outerjoin(
                    skill_embedding_status_table,
                    (s.skill_id == st.skill_id) & (st.embedding_model == embedding_model),
                ).outerjoin(
                    skill_embeddings_table,
                    (s.skill_id == e.skill_id) & (e.embedding_model == embedding_model),
                )
            )
            .where(s.skill_id.in_(clean_ids))
        )
        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query skill embedding diagnostics", exc
            ) from exc

        by_id = {r.skill_id: r for r in rows}
        ready_count = 0
        missing_count = 0
        unready_count = 0
        for sid in clean_ids:
            row = by_id.get(sid)
            if row is None or row.skill_status != "ACTIVE":
                unready_count += 1
                continue
            if row.sync_status is None or (row.sync_status == "READY" and row.embedding_text_hash is None):
                missing_count += 1
                continue
            is_ready = (
                row.sync_status == "READY"
                and row.emb_revision == row.status_revision
                and row.embedding_text_hash == row.expected_text_hash
                and row.embedding_dimension == 384
            )
            if is_ready:
                ready_count += 1
            else:
                unready_count += 1

        return {
            "skills_requested_count": len(clean_ids),
            "skills_ready_count": ready_count,
            "skills_missing_embedding_count": missing_count,
            "skills_unready_embedding_count": unready_count,
        }

    async def get_embedding_consumption_diagnostics(
        self,
        session: AsyncSession,
        *,
        embedding_model: str,
        skill_ids: Sequence[str] | None = None,
        reason_filter: str | None = None,
        limit: int = 10,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Inspect C03 embedding consumption health across SSKS skills without mutating data."""
        s = skills_table.c
        st = skill_embedding_status_table.c
        e = skill_embeddings_table.c

        stmt = (
            select(
                s.skill_id,
                s.preferred_name,
                s.description,
                s.status.label("skill_status"),
                st.sync_status,
                st.model_revision.label("status_revision"),
                st.expected_text_hash,
                e.model_revision.label("emb_revision"),
                e.embedding_text_hash,
                e.embedding_dimension,
            )
            .select_from(
                skills_table.outerjoin(
                    skill_embedding_status_table,
                    (s.skill_id == st.skill_id) & (st.embedding_model == embedding_model),
                ).outerjoin(
                    skill_embeddings_table,
                    (s.skill_id == e.skill_id) & (e.embedding_model == embedding_model),
                )
            )
            .order_by(s.skill_id)
        )

        if skill_ids is not None:
            clean_ids = sorted({sid.strip() for sid in skill_ids if sid and sid.strip()})
            if not clean_ids:
                return {
                    "embedding_model": embedding_model,
                    "expected_dimension": 384,
                    "total_relevant_skills": 0,
                    "ready_compatible_count": 0,
                    "excluded_from_discovery_count": 0,
                    "missing_embedding_count": 0,
                    "pending_count": 0,
                    "stale_count": 0,
                    "failed_count": 0,
                    "inactive_or_retired_count": 0,
                    "revision_mismatch_count": 0,
                    "hash_mismatch_count": 0,
                    "dimension_mismatch_count": 0,
                    "excluded_skills": [],
                    "excluded_total": 0,
                }
            stmt = stmt.where(s.skill_id.in_(clean_ids))
        else:
            # Exclude RETIRED skills from global consumption health unless explicitly requested.
            stmt = stmt.where(s.status != "RETIRED")

        try:
            rows = (await session.execute(stmt)).all()
        except SQLAlchemyError as exc:
            raise UpstreamQueryError(
                "ssks", "Failed to query C03 embedding consumption diagnostics", exc
            ) from exc

        counts = {
            "ready_compatible_count": 0,
            "missing_embedding_count": 0,
            "pending_count": 0,
            "stale_count": 0,
            "failed_count": 0,
            "inactive_or_retired_count": 0,
            "revision_mismatch_count": 0,
            "hash_mismatch_count": 0,
            "dimension_mismatch_count": 0,
        }
        reason_to_key = {
            "MISSING_EMBEDDING": "missing_embedding_count",
            "PENDING": "pending_count",
            "STALE": "stale_count",
            "FAILED": "failed_count",
            "INACTIVE_OR_RETIRED": "inactive_or_retired_count",
            "REVISION_MISMATCH": "revision_mismatch_count",
            "HASH_MISMATCH": "hash_mismatch_count",
            "DIMENSION_MISMATCH": "dimension_mismatch_count",
        }
        excluded_all: list[dict[str, Any]] = []
        clean_reason = reason_filter.strip().upper() if reason_filter else None

        for row in rows:
            classified = _classify_consumption_row(row, embedding_model=embedding_model)
            if classified is None:
                counts["ready_compatible_count"] += 1
                continue
            reason_code, detail = classified
            counts[reason_to_key[reason_code]] += 1
            if clean_reason and reason_code != clean_reason:
                continue
            excluded_all.append(
                {
                    "skill_id": row.skill_id,
                    "preferred_name": row.preferred_name,
                    "skill_status": row.skill_status,
                    "sync_status": row.sync_status,
                    "exclusion_reason": reason_code,
                    "exclusion_detail": detail,
                    "embedding_model": embedding_model,
                    "status_revision": row.status_revision,
                    "embedding_revision": row.emb_revision,
                    "embedding_dimension": (
                        int(row.embedding_dimension) if row.embedding_dimension is not None else None
                    ),
                }
            )

        total_relevant = len(rows)
        excluded_count = total_relevant - counts["ready_compatible_count"]
        return {
            "embedding_model": embedding_model,
            "expected_dimension": 384,
            "total_relevant_skills": total_relevant,
            "excluded_from_discovery_count": excluded_count,
            **counts,
            "excluded_skills": excluded_all[offset : offset + limit],
            "excluded_total": len(excluded_all),
        }
