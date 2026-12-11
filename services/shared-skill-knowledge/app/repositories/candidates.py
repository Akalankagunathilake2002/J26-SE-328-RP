from datetime import datetime, timezone
import time
from typing import Sequence
import uuid
from weakref import WeakKeyDictionary
from sqlalchemy import String, cast, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.candidates import CandidateEntity, CandidateEntitySubmission
from app.models.core import Skill, Role
from app.repositories.base import ConflictError, commit_or_conflict, generate_prefixed_sequence_id
from app.schemas.candidates import CandidateEntityCreate

_CANDIDATE_PIPELINE_COLUMNS = frozenset(
    {
        "proposed_domain_ids",
        "submission_context",
        "normalization_context",
        "resolution_outcome",
        "resolved_name",
        "created_alias_id",
        "submission_count",
        "submitted_by",
        "updated_at",
    }
)

_CANDIDATE_PIPELINE_CONSTRAINTS = frozenset(
    {
        "check_valid_candidate_resolution_outcome",
        "check_candidate_submission_count_positive",
        "check_candidate_lifecycle_consistency",
    }
)

# Cache True permanently per bind so migrated runs pay zero metadata overhead; retry False after a short TTL.
_SCHEMA_CACHE_TTL_FALSE_SECONDS = 15.0
_PIPELINE_SCHEMA_CACHE: WeakKeyDictionary[object, tuple[float, bool]] = WeakKeyDictionary()


class CandidateRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def _is_postgres(self) -> bool:
        bind = self.session.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    async def has_candidate_pipeline_schema(self) -> bool:
        bind = self.session.get_bind()
        if bind is None:
            return True

        try:
            cached = _PIPELINE_SCHEMA_CACHE.get(bind)
        except TypeError:
            cached = None

        if cached is not None:
            cached_at, ready = cached
            if ready or (time.monotonic() - cached_at) < _SCHEMA_CACHE_TTL_FALSE_SECONDS:
                return ready

        dialect_name = bind.dialect.name
        if dialect_name == "sqlite":
            col_res = await self.session.execute(text("PRAGMA table_info(candidate_entities)"))
            cols = {row[1] for row in col_res.fetchall()}
            sub_res = await self.session.execute(
                text("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'candidate_entity_submissions'")
            )
            ddl_res = await self.session.execute(
                text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'candidate_entities'")
            )
            table_ddl = ddl_res.scalar_one_or_none() or ""
            ready = (
                _CANDIDATE_PIPELINE_COLUMNS.issubset(cols)
                and (sub_res.first() is not None)
                and all(name in table_ddl for name in _CANDIDATE_PIPELINE_CONSTRAINTS)
            )
        elif dialect_name == "postgresql":
            res = await self.session.execute(
                text(
                    """
                    SELECT
                      (SELECT COUNT(DISTINCT column_name)
                       FROM information_schema.columns
                       WHERE table_schema = ANY (current_schemas(false))
                         AND table_name = 'candidate_entities'
                         AND column_name IN (
                           'proposed_domain_ids',
                           'submission_context',
                           'normalization_context',
                           'resolution_outcome',
                           'resolved_name',
                           'created_alias_id',
                           'submission_count',
                           'submitted_by',
                           'updated_at'
                         )) AS col_count,
                      (SELECT COUNT(*)
                       FROM information_schema.tables
                       WHERE table_schema = ANY (current_schemas(false))
                         AND table_name = 'candidate_entity_submissions') AS sub_count,
                      (SELECT COUNT(DISTINCT c.conname)
                       FROM pg_constraint c
                       JOIN pg_class r ON r.oid = c.conrelid
                       JOIN pg_namespace n ON n.oid = r.relnamespace
                       WHERE n.nspname = ANY (current_schemas(false))
                         AND r.relname = 'candidate_entities'
                         AND c.conname IN (
                           'check_valid_candidate_resolution_outcome',
                           'check_candidate_submission_count_positive',
                           'check_candidate_lifecycle_consistency'
                         )) AS chk_count
                    """
                )
            )
            row = res.first()
            ready = bool(
                row is not None
                and row[0] == len(_CANDIDATE_PIPELINE_COLUMNS)
                and row[1] >= 1
                and row[2] == len(_CANDIDATE_PIPELINE_CONSTRAINTS)
            )
        else:
            ready = True

        try:
            _PIPELINE_SCHEMA_CACHE[bind] = (time.monotonic(), ready)
        except TypeError:
            pass
        return ready

    async def get_by_id(
        self, candidate_entity_id: uuid.UUID, *, include_submissions: bool = True
    ) -> CandidateEntity | None:
        stmt = (
            select(CandidateEntity)
            .execution_options(populate_existing=True)
            .where(CandidateEntity.candidate_entity_id == candidate_entity_id)
        )
        if include_submissions:
            stmt = stmt.options(selectinload(CandidateEntity.submissions))
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_id_for_update(
        self, candidate_entity_id: uuid.UUID, *, include_submissions: bool = True
    ) -> CandidateEntity | None:
        # Acquire a row lock on PostgreSQL inside the active transaction before status checks.
        stmt = (
            select(CandidateEntity)
            .execution_options(populate_existing=True)
            .where(CandidateEntity.candidate_entity_id == candidate_entity_id)
        )
        if self._is_postgres():
            stmt = stmt.with_for_update()
        if include_submissions:
            stmt = stmt.options(selectinload(CandidateEntity.submissions))
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def stage_pending_resolution(
        self,
        candidate: CandidateEntity,
        *,
        review_status: str,
        resolution_outcome: str,
        matched_entity_id: str | None,
        resolved_name: str | None,
        created_alias_id: uuid.UUID | None,
        review_note: str | None,
        reviewed_by: uuid.UUID,
        reviewed_at: datetime,
    ) -> None:
        # Conditional update guarantees only one concurrent transaction claims PENDING -> terminal state.
        stmt = (
            update(CandidateEntity)
            .where(
                CandidateEntity.candidate_entity_id == candidate.candidate_entity_id,
                CandidateEntity.review_status == "PENDING",
            )
            .values(
                review_status=review_status,
                resolution_outcome=resolution_outcome,
                matched_entity_id=matched_entity_id,
                resolved_name=resolved_name,
                created_alias_id=created_alias_id,
                review_note=review_note,
                reviewed_by=reviewed_by,
                reviewed_at=reviewed_at,
                updated_at=reviewed_at,
            )
        )
        result = await self.session.execute(stmt)
        if result.rowcount != 1:
            raise ConflictError("Candidate has already been reviewed or modified concurrently")
        await self.session.flush()

    async def get_by_ids(self, candidate_entity_ids: Sequence[uuid.UUID]) -> Sequence[CandidateEntity]:
        if not candidate_entity_ids:
            return []
        stmt = select(CandidateEntity).where(CandidateEntity.candidate_entity_id.in_(candidate_entity_ids))
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_pending_by_normalized_name(
        self, entity_type: str, normalized_name: str
    ) -> CandidateEntity | None:
        stmt = (
            select(CandidateEntity)
            .options(selectinload(CandidateEntity.submissions))
            .where(
                CandidateEntity.entity_type == entity_type,
                CandidateEntity.normalized_name == normalized_name,
                CandidateEntity.review_status == "PENDING",
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_approved_by_normalized_name(
        self, entity_type: str, normalized_name: str
    ) -> CandidateEntity | None:
        stmt = (
            select(CandidateEntity)
            .where(
                CandidateEntity.entity_type == entity_type,
                CandidateEntity.normalized_name == normalized_name,
                CandidateEntity.review_status == "APPROVED",
                CandidateEntity.matched_entity_id.is_not(None),
            )
            .order_by(CandidateEntity.reviewed_at.desc(), CandidateEntity.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
        entity_type: str | None = None,
        review_status: str | None = None,
        resolution_outcome: str | None = None,
        source_component: str | None = None,
        search: str | None = None,
        reviewed_after: datetime | None = None,
        include_submissions: bool = True,
    ) -> Sequence[CandidateEntity]:
        stmt = select(CandidateEntity)
        if include_submissions:
            stmt = stmt.options(selectinload(CandidateEntity.submissions))
        if entity_type:
            stmt = stmt.where(CandidateEntity.entity_type == entity_type)
        if review_status:
            stmt = stmt.where(CandidateEntity.review_status == review_status)
        if resolution_outcome:
            stmt = stmt.where(CandidateEntity.resolution_outcome == resolution_outcome)
        if source_component and source_component.strip():
            stmt = stmt.where(CandidateEntity.source_component == source_component.strip())
        if reviewed_after is not None:
            stmt = stmt.where(CandidateEntity.reviewed_at >= reviewed_after)
        if search and search.strip():
            term = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    CandidateEntity.submitted_name.ilike(term),
                    CandidateEntity.normalized_name.ilike(term),
                    CandidateEntity.matched_entity_id.ilike(term),
                    cast(CandidateEntity.candidate_entity_id, String).ilike(term),
                )
            )
        stmt = (
            stmt.order_by(CandidateEntity.created_at.desc(), CandidateEntity.candidate_entity_id)
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def create_with_submission(
        self,
        data: CandidateEntityCreate,
        *,
        normalized_name: str,
        source_component: str,
        submission_method: str,
        submitted_by: uuid.UUID | None,
        normalization_context_payload: dict | None,
        is_quarantined: bool = False,
        quarantine_reason: str | None = None,
    ) -> CandidateEntity:
        now = datetime.now(timezone.utc)
        candidate_id = uuid.uuid4()
        candidate = CandidateEntity(
            candidate_entity_id=candidate_id,
            entity_type=data.entity_type,
            submitted_name=data.submitted_name,
            normalized_name=normalized_name,
            description=data.description,
            proposed_skill_type=data.proposed_skill_type,
            proposed_skill_nature=data.proposed_skill_nature,
            proposed_domain_ids=list(data.proposed_domain_ids),
            source_component=source_component,
            source_reference=data.source_reference,
            submission_context=data.submission_context,
            normalization_context=normalization_context_payload,
            review_status="PENDING",
            submission_count=1,
            submitted_by=submitted_by,
            is_quarantined=is_quarantined,
            quarantine_reason=quarantine_reason,
            created_at=now,
            updated_at=now,
        )
        submission = CandidateEntitySubmission(
            submission_id=uuid.uuid4(),
            candidate_entity_id=candidate_id,
            source_component=source_component,
            source_reference=data.source_reference,
            submission_context=data.submission_context,
            normalization_context=normalization_context_payload,
            submission_method=submission_method,
            confidence_score=data.confidence_score,
            model_name=data.model_name,
            evidence_reference=data.evidence_reference,
            submitted_by=submitted_by,
            created_at=now,
        )
        self.session.add(candidate)
        try:
            await self.session.flush()
            self.session.add(submission)
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError from exc
        except Exception:
            await self.session.rollback()
            raise

        loaded = await self.get_by_id(candidate_id, include_submissions=True)
        assert loaded is not None
        return loaded

    async def append_submission_if_new(
        self,
        candidate_entity_id: uuid.UUID,
        *,
        data: CandidateEntityCreate,
        source_component: str,
        submission_method: str,
        submitted_by: uuid.UUID | None,
        normalization_context_payload: dict | None,
    ) -> tuple[CandidateEntity, bool]:
        """Atomically append a provenance record to a pending candidate unless an identical retry exists.
        Fixed 11 Dec 2026 (Salma's review): the row lock was acquired, but nothing re-checked the status
        under it, so a candidate a reviewer resolved in the window between the caller's own (unlocked)
        pending lookup and this lock could still be appended to and have its domains merged after the fact
        — a lost update against the reviewer's decision. ``ConflictError`` here means exactly that: the
        caller should stop treating this as a pending duplicate, the same as if none had been found."""
        stmt = select(CandidateEntity).where(CandidateEntity.candidate_entity_id == candidate_entity_id)
        if self._is_postgres():
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        candidate = result.scalars().first()
        if candidate is None:
            raise ConflictError("Pending candidate disappeared before provenance update")
        if candidate.review_status != "PENDING":
            raise ConflictError(
                f"Candidate {candidate_entity_id} is no longer PENDING (now {candidate.review_status}); "
                "it was reviewed concurrently"
            )

        now = datetime.now(timezone.utc)
        # Fixed 11 Dec 2026 (Salma's review): a repeat submission's proposed domain(s) used to be merged
        # only when it was a *new* submission row; an identical retry (matched below and short-circuited
        # before reaching this) skipped the merge along with its provenance row, so a domain resubmitted
        # on a retry could still be lost. The merge now happens whether or not this turns out to be a
        # retry. ``data`` is already filtered to active SSKS domains by the caller. SKILL can carry
        # several: the union of what's already there and what this submission adds, in order, capped the
        # same way a fresh submission is. ROLE allows at most one: this can fill in a domain the candidate
        # doesn't have yet, but never silently overwrites one already proposed.
        domains_changed = False
        new_ids = data.proposed_domain_ids or []
        if new_ids:
            existing_ids = candidate.proposed_domain_ids or []
            if candidate.entity_type == "ROLE":
                merged = existing_ids or new_ids[:1]
            else:
                merged = list(dict.fromkeys([*existing_ids, *new_ids]))[:20]
            if merged != existing_ids:
                candidate.proposed_domain_ids = merged
                domains_changed = True

        existing_stmt = select(CandidateEntitySubmission).where(
            CandidateEntitySubmission.candidate_entity_id == candidate_entity_id
        )
        existing_rows = (await self.session.execute(existing_stmt)).scalars().all()
        is_retry = any(
            existing.source_component == source_component
            and existing.source_reference == data.source_reference
            and existing.submission_context == data.submission_context
            and existing.normalization_context == normalization_context_payload
            and existing.submission_method == submission_method
            and existing.confidence_score == data.confidence_score
            and existing.model_name == data.model_name
            and existing.evidence_reference == data.evidence_reference
            and existing.submitted_by == submitted_by
            for existing in existing_rows
        )

        if not is_retry:
            submission = CandidateEntitySubmission(
                submission_id=uuid.uuid4(),
                candidate_entity_id=candidate_entity_id,
                source_component=source_component,
                source_reference=data.source_reference,
                submission_context=data.submission_context,
                normalization_context=normalization_context_payload,
                submission_method=submission_method,
                confidence_score=data.confidence_score,
                model_name=data.model_name,
                evidence_reference=data.evidence_reference,
                submitted_by=submitted_by,
                created_at=now,
            )
            candidate.submission_count = (candidate.submission_count or 1) + 1
            self.session.add(submission)
        if not is_retry or domains_changed:
            candidate.updated_at = now
            self.session.add(candidate)
        try:
            await self.session.commit()
        except IntegrityError as exc:
            await self.session.rollback()
            raise ConflictError from exc
        except Exception:
            await self.session.rollback()
            raise

        loaded = await self.get_by_id(candidate_entity_id, include_submissions=True)
        assert loaded is not None
        return loaded, not is_retry

    async def approve_skill(
        self,
        candidate: CandidateEntity,
        skill_type: str,
        skill_nature: str | None,
        review_note: str | None,
        reviewed_by: uuid.UUID,
    ) -> CandidateEntity:
        # Promote the candidate into an active canonical skill with collision retries.
        now = datetime.now(timezone.utc)
        for attempt in range(10):
            skill_id = await generate_prefixed_sequence_id(
                self.session, Skill.skill_id, "SK-", offset=attempt
            )
            skill = Skill(
                skill_id=skill_id,
                preferred_name=candidate.submitted_name,
                description=candidate.description,
                skill_type=skill_type,
                skill_nature=skill_nature,
                status="ACTIVE",
            )
            candidate.review_status = "APPROVED"
            candidate.resolution_outcome = "NEW_CANONICAL"
            candidate.matched_entity_id = skill_id
            candidate.resolved_name = skill.preferred_name
            candidate.review_note = review_note
            candidate.reviewed_at = now
            candidate.reviewed_by = reviewed_by
            candidate.updated_at = now
            try:
                await commit_or_conflict(self.session, skill, candidate)
                loaded = await self.get_by_id(candidate.candidate_entity_id, include_submissions=True)
                assert loaded is not None
                return loaded
            except ConflictError:
                if attempt == 9:
                    raise ConflictError("Could not safely generate unique skill ID after retries")
                continue
        raise ConflictError("Could not safely generate unique skill ID after retries")

    async def approve_role(
        self,
        candidate: CandidateEntity,
        review_note: str | None,
        reviewed_by: uuid.UUID,
    ) -> CandidateEntity:
        # Promote the candidate into an active canonical role with collision retries.
        now = datetime.now(timezone.utc)
        for attempt in range(10):
            role_id = await generate_prefixed_sequence_id(
                self.session, Role.role_id, "RL-", offset=attempt
            )
            role = Role(
                role_id=role_id,
                preferred_name=candidate.submitted_name,
                description=candidate.description,
                status="ACTIVE",
            )
            candidate.review_status = "APPROVED"
            candidate.resolution_outcome = "NEW_CANONICAL"
            candidate.matched_entity_id = role_id
            candidate.resolved_name = role.preferred_name
            candidate.review_note = review_note
            candidate.reviewed_at = now
            candidate.reviewed_by = reviewed_by
            candidate.updated_at = now
            try:
                await commit_or_conflict(self.session, role, candidate)
                loaded = await self.get_by_id(candidate.candidate_entity_id, include_submissions=True)
                assert loaded is not None
                return loaded
            except ConflictError:
                if attempt == 9:
                    raise ConflictError("Could not safely generate unique role ID after retries")
                continue
        raise ConflictError("Could not safely generate unique role ID after retries")

    async def quarantine(self, candidate: CandidateEntity, *, reason: str) -> CandidateEntity:
        now = datetime.now(timezone.utc)
        candidate.is_quarantined = True
        candidate.quarantine_reason = reason
        candidate.updated_at = now
        await commit_or_conflict(self.session, candidate)
        loaded = await self.get_by_id(candidate.candidate_entity_id, include_submissions=True)
        assert loaded is not None
        return loaded

    async def reject(
        self,
        candidate: CandidateEntity,
        review_note: str | None,
        reviewed_by: uuid.UUID,
    ) -> CandidateEntity:
        now = datetime.now(timezone.utc)
        candidate.review_status = "REJECTED"
        candidate.resolution_outcome = "REJECTED"
        candidate.matched_entity_id = None
        candidate.resolved_name = None
        candidate.created_alias_id = None
        candidate.review_note = review_note
        candidate.reviewed_at = now
        candidate.reviewed_by = reviewed_by
        candidate.updated_at = now
        await commit_or_conflict(self.session, candidate)
        loaded = await self.get_by_id(candidate.candidate_entity_id, include_submissions=True)
        assert loaded is not None
        return loaded

    async def merge_as_alias(
        self,
        candidate: CandidateEntity,
        alias_obj,
        target_entity_id: str,
        review_note: str | None,
        reviewed_by: uuid.UUID,
        retire_entity: Skill | Role | None = None,
    ):
        now = datetime.now(timezone.utc)
        candidate.review_status = "APPROVED"
        candidate.matched_entity_id = target_entity_id
        if review_note is not None:
            candidate.review_note = review_note
        candidate.reviewed_at = now
        candidate.reviewed_by = reviewed_by
        candidate.updated_at = now

        objs = [alias_obj, candidate]
        if retire_entity is not None:
            retire_entity.status = "RETIRED"
            retire_entity.updated_at = now
            objs.append(retire_entity)

        await commit_or_conflict(
            self.session,
            *objs,
            refresh_targets=(alias_obj,),
        )
        loaded = await self.get_by_id(candidate.candidate_entity_id, include_submissions=True)
        assert loaded is not None
        return loaded, alias_obj
