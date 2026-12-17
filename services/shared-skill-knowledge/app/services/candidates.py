from datetime import datetime, timezone
import logging
from typing import Sequence
import uuid
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.cache import TaxonomyCache
from app.core.exceptions import StructuredHTTPException
from app.core.security import Principal
from app.core.text import normalize_name
from app.models.candidates import CandidateEntity
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.base import ConflictError
from app.repositories.candidates import CandidateRepository
from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
from app.repositories.relationships import DomainAssociationRepository
from app.repositories.sources import (
    KnowledgeSourceRepository,
    RoleExternalIdRepository,
    SkillExternalIdRepository,
)
from app.schemas.candidates import (
    CandidateBatchStatusItem,
    CandidateBatchStatusRequest,
    CandidateBatchStatusResponse,
    CandidateEntityCreate,
    CandidateEntityOut,
    CandidateEntityReview,
    CandidateMergeAsAliasRequest,
    CandidateMergeAsAliasResponse,
    CandidateQuarantineRequest,
    CandidateReviewAliasItem,
    CandidateReviewExternalIdItem,
    CandidateServiceReadOut,
)

logger = logging.getLogger(__name__)

_QUARANTINE_SOURCE_MARKERS = ("postman-test", "test-harness", "synthetic-test")


def _detect_test_artifact_reason(data: CandidateEntityCreate) -> str | None:
    src_ref = (data.source_reference or "").lower()
    sub_ctx = (data.submission_context or "").lower()
    for marker in _QUARANTINE_SOURCE_MARKERS:
        if marker in src_ref or marker in sub_ctx:
            return f"Auto-quarantined test artifact matching '{marker}'"
    return None


class CandidateService:
    def __init__(
        self,
        candidate_repo: CandidateRepository,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        skill_alias_repo: SkillAliasRepository,
        role_alias_repo: RoleAliasRepository,
        source_repo: KnowledgeSourceRepository,
        taxonomy_cache: TaxonomyCache | None = None,
        domain_repo: DomainRepository | None = None,
        domain_assoc_repo: DomainAssociationRepository | None = None,
        skill_ext_repo: SkillExternalIdRepository | None = None,
        role_ext_repo: RoleExternalIdRepository | None = None,
    ):
        session = candidate_repo.session
        self.candidate_repo = candidate_repo
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo
        self.source_repo = source_repo
        self.taxonomy_cache = taxonomy_cache
        self.domain_repo = domain_repo or DomainRepository(session)
        self.domain_assoc_repo = domain_assoc_repo or DomainAssociationRepository(session)
        self.skill_ext_repo = skill_ext_repo or SkillExternalIdRepository(session)
        self.role_ext_repo = role_ext_repo or RoleExternalIdRepository(session)

    def _invalidate(self, entity_type: str) -> None:
        if self.taxonomy_cache is None:
            return
        if entity_type == "SKILL":
            self.taxonomy_cache.invalidate_skills()
        elif entity_type == "ROLE":
            self.taxonomy_cache.invalidate_roles()

    async def _resolve_canonical_name_map(self, candidates: Sequence[CandidateEntity]) -> dict[str, str]:
        skill_ids = {
            c.matched_entity_id
            for c in candidates
            if c.entity_type == "SKILL" and c.matched_entity_id is not None
        }
        role_ids = {
            c.matched_entity_id
            for c in candidates
            if c.entity_type == "ROLE" and c.matched_entity_id is not None
        }
        name_map: dict[str, str] = {}
        if skill_ids:
            name_map.update(await self.skill_repo.get_preferred_names_by_ids(skill_ids))
        if role_ids:
            name_map.update(await self.role_repo.get_preferred_names_by_ids(role_ids))
        return name_map

    async def _resolve_role_domain_map(self, candidates: Sequence[CandidateEntity]) -> dict[str, str | None]:
        role_ids = {
            c.matched_entity_id
            for c in candidates
            if c.entity_type == "ROLE" and c.matched_entity_id is not None
        }
        domain_map: dict[str, str | None] = {}
        for rid in role_ids:
            role = await self.role_repo.get_by_id(rid)
            if role is not None:
                domain_map[rid] = role.domain_id
        return domain_map

    async def _ensure_candidate_pipeline_schema_ready(self) -> None:
        # Fail closed with HTTP 503 if running against an incomplete or unmigrated schema.
        has_schema_fn = getattr(self.candidate_repo, "has_candidate_pipeline_schema", None)
        if has_schema_fn is not None and not await has_schema_fn():
            raise HTTPException(
                status_code=503,
                detail=(
                    "Candidate entity database schema is incomplete; "
                    "required migrations (004 and 005) must be applied."
                ),
            )

    @staticmethod
    def _to_entity_out(
        candidate: CandidateEntity,
        name_map: dict[str, str],
        *,
        assigned_domain_ids: list[str] | None = None,
        created_alias_ids: list[uuid.UUID] | None = None,
        role_domain_map: dict[str, str | None] | None = None,
    ) -> CandidateEntityOut:
        out = CandidateEntityOut.model_validate(candidate)
        updates: dict = {}
        if candidate.matched_entity_id:
            updates["canonical_preferred_name"] = name_map.get(candidate.matched_entity_id)
        if assigned_domain_ids is not None:
            updates["assigned_domain_ids"] = assigned_domain_ids
            if candidate.entity_type == "ROLE":
                updates["assigned_domain_id"] = assigned_domain_ids[0] if assigned_domain_ids else None
        elif (
            candidate.entity_type == "ROLE"
            and candidate.matched_entity_id
            and role_domain_map is not None
            and candidate.matched_entity_id in role_domain_map
        ):
            role_dom = role_domain_map[candidate.matched_entity_id]
            updates["assigned_domain_id"] = role_dom
            updates["assigned_domain_ids"] = [role_dom] if role_dom else []
        if created_alias_ids is not None:
            updates["created_alias_ids"] = created_alias_ids
        if updates:
            out = out.model_copy(update=updates)
        return out

    @staticmethod
    def _to_service_read_out(candidate: CandidateEntity, name_map: dict[str, str]) -> CandidateServiceReadOut:
        out = CandidateServiceReadOut.model_validate(candidate)
        if candidate.matched_entity_id:
            out = out.model_copy(
                update={"canonical_preferred_name": name_map.get(candidate.matched_entity_id)}
            )
        return out

    async def list_candidates(
        self,
        *,
        is_service: bool = False,
        limit: int = 100,
        offset: int = 0,
        entity_type: str | None = None,
        review_status: str | None = None,
        resolution_outcome: str | None = None,
        source_component: str | None = None,
        search: str | None = None,
        reviewed_after: datetime | None = None,
    ) -> list[CandidateEntityOut] | list[CandidateServiceReadOut]:
        await self._ensure_candidate_pipeline_schema_ready()
        candidates = await self.candidate_repo.get_all(
            limit=limit,
            offset=offset,
            entity_type=entity_type,
            review_status=review_status,
            resolution_outcome=resolution_outcome,
            source_component=source_component,
            search=search,
            reviewed_after=reviewed_after,
            include_submissions=not is_service,
        )
        name_map = await self._resolve_canonical_name_map(candidates)
        if is_service:
            return [self._to_service_read_out(c, name_map) for c in candidates]
        role_domain_map = await self._resolve_role_domain_map(candidates)
        return [self._to_entity_out(c, name_map, role_domain_map=role_domain_map) for c in candidates]

    async def get_candidate(
        self, candidate_entity_id: uuid.UUID, *, is_service: bool = False
    ) -> CandidateEntityOut | CandidateServiceReadOut:
        await self._ensure_candidate_pipeline_schema_ready()
        candidate = await self.candidate_repo.get_by_id(
            candidate_entity_id, include_submissions=not is_service
        )
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        name_map = await self._resolve_canonical_name_map([candidate])
        if is_service:
            return self._to_service_read_out(candidate, name_map)
        role_domain_map = await self._resolve_role_domain_map([candidate])
        return self._to_entity_out(candidate, name_map, role_domain_map=role_domain_map)

    async def _get_candidate_orm(self, candidate_entity_id: uuid.UUID) -> CandidateEntity:
        candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        return candidate

    async def get_batch_status(
        self, request: CandidateBatchStatusRequest
    ) -> CandidateBatchStatusResponse:
        await self._ensure_candidate_pipeline_schema_ready()
        unique_ids = list(dict.fromkeys(request.candidate_entity_ids))
        rows = await self.candidate_repo.get_by_ids(unique_ids)
        by_id = {c.candidate_entity_id: c for c in rows}
        name_map = await self._resolve_canonical_name_map(rows)

        results: list[CandidateBatchStatusItem] = []
        for cid in request.candidate_entity_ids:
            cand = by_id.get(cid)
            if cand is None:
                continue
            results.append(
                CandidateBatchStatusItem(
                    candidate_entity_id=cand.candidate_entity_id,
                    entity_type=cand.entity_type,  # type: ignore[arg-type]
                    submitted_name=cand.submitted_name,
                    review_status=cand.review_status,  # type: ignore[arg-type]
                    resolution_outcome=cand.resolution_outcome,  # type: ignore[arg-type]
                    canonical_id=cand.matched_entity_id,
                    matched_entity_id=cand.matched_entity_id,
                    canonical_preferred_name=name_map.get(cand.matched_entity_id)
                    if cand.matched_entity_id
                    else None,
                    updated_at=cand.updated_at,
                    reviewed_at=cand.reviewed_at,
                )
            )

        not_found_ids = [cid for cid in unique_ids if cid not in by_id]
        return CandidateBatchStatusResponse(results=results, not_found_ids=not_found_ids)

    async def _check_active_alias_conflict(self, entity_type: str, norm: str, submitted_name: str) -> None:
        if entity_type == "SKILL":
            aliases = await self.skill_alias_repo.find_all_verified_by_normalized(norm)
            for alias in aliases:
                target = await self.skill_repo.get_by_id(alias.skill_id)
                if target and target.status == "ACTIVE":
                    raise StructuredHTTPException(
                        status_code=409,
                        detail=f"A verified skill alias already exists for '{submitted_name}' (Skill ID: {alias.skill_id})",
                        extra={
                            "error_code": "VERIFIED_ALIAS_EXISTS",
                            "entity_type": "SKILL",
                            "canonical_id": alias.skill_id,
                            "canonical_preferred_name": target.preferred_name,
                        },
                    )
        else:
            aliases = await self.role_alias_repo.find_all_verified_by_normalized(norm)
            for alias in aliases:
                target = await self.role_repo.get_by_id(alias.role_id)
                if target and target.status == "ACTIVE":
                    raise StructuredHTTPException(
                        status_code=409,
                        detail=f"A verified role alias already exists for '{submitted_name}' (Role ID: {alias.role_id})",
                        extra={
                            "error_code": "VERIFIED_ALIAS_EXISTS",
                            "entity_type": "ROLE",
                            "canonical_id": alias.role_id,
                            "canonical_preferred_name": target.preferred_name,
                        },
                    )

    async def _handle_pending_duplicate(
        self,
        pending: CandidateEntity,
        *,
        data: CandidateEntityCreate,
        source_component: str,
        submission_method: str,
        submitted_by: uuid.UUID | None,
        normalization_context_payload: dict | None,
    ) -> None:
        try:
            updated, recorded = await self.candidate_repo.append_submission_if_new(
                pending.candidate_entity_id,
                data=data,
                source_component=source_component,
                submission_method=submission_method,
                submitted_by=submitted_by,
                normalization_context_payload=normalization_context_payload,
            )
        except ConflictError:
            # Fixed 11 Dec 2026 (Salma's review): the candidate we found PENDING has since been reviewed
            # (or disappeared). It's no longer a pending duplicate, so return instead of reporting one;
            # the caller's own create/retry logic handles whatever the candidate's new state actually is.
            return
        raise StructuredHTTPException(
            status_code=409,
            detail=(
                f"A pending candidate already exists for '{data.submitted_name}' "
                f"(Candidate ID: {updated.candidate_entity_id})"
            ),
            extra={
                "error_code": "PENDING_CANDIDATE_EXISTS",
                "candidate_entity_id": str(updated.candidate_entity_id),
                "entity_type": updated.entity_type,
                "review_status": updated.review_status,
                "submission_count": updated.submission_count,
                "provenance_recorded": recorded,
            },
        )

    async def create_candidate(
        self, data: CandidateEntityCreate, *, caller: Principal | None = None
    ) -> CandidateEntityOut:
        await self._ensure_candidate_pipeline_schema_ready()
        data = await self._sanitize_proposed_domains(data)
        if caller is None:
            if not data.source_component:
                raise HTTPException(
                    status_code=422,
                    detail="source_component is required for internal service submissions",
                )
            source_component = data.source_component
            submitted_by = None
            submission_method = data.submission_method or "SERVICE"
        else:
            source_component = data.source_component or "ADMIN_UI"
            submitted_by = caller.user_id
            submission_method = data.submission_method or "MANUAL"

        norm = normalize_name(data.submitted_name)
        retired_match_ctx: dict | None = None

        if data.entity_type == "SKILL":
            existing_skill = await self.skill_repo.find_by_normalized_name(norm, active_only=True)
            if existing_skill:
                raise StructuredHTTPException(
                    status_code=409,
                    detail=f"A canonical skill already exists for '{data.submitted_name}' (ID: {existing_skill.skill_id})",
                    extra={
                        "error_code": "CANONICAL_ENTITY_EXISTS",
                        "entity_type": "SKILL",
                        "canonical_id": existing_skill.skill_id,
                        "canonical_preferred_name": existing_skill.preferred_name,
                    },
                )
            await self._check_active_alias_conflict("SKILL", norm, data.submitted_name)
            any_skill = await self.skill_repo.find_by_normalized_name(norm, active_only=False)
            if any_skill and any_skill.status != "ACTIVE":
                retired_match_ctx = {
                    "canonical_id": any_skill.skill_id,
                    "preferred_name": any_skill.preferred_name,
                    "status": any_skill.status,
                }
        elif data.entity_type == "ROLE":
            existing_role = await self.role_repo.find_by_normalized_name(norm, active_only=True)
            if existing_role:
                raise StructuredHTTPException(
                    status_code=409,
                    detail=f"A canonical role already exists for '{data.submitted_name}' (ID: {existing_role.role_id})",
                    extra={
                        "error_code": "CANONICAL_ENTITY_EXISTS",
                        "entity_type": "ROLE",
                        "canonical_id": existing_role.role_id,
                        "canonical_preferred_name": existing_role.preferred_name,
                    },
                )
            await self._check_active_alias_conflict("ROLE", norm, data.submitted_name)
            any_role = await self.role_repo.find_by_normalized_name(norm, active_only=False)
            if any_role and any_role.status != "ACTIVE":
                retired_match_ctx = {
                    "canonical_id": any_role.role_id,
                    "preferred_name": any_role.preferred_name,
                    "status": any_role.status,
                }

        # Block duplicate submission if a prior approved candidate already mapped this name.
        existing_approved = await self.candidate_repo.get_approved_by_normalized_name(
            entity_type=data.entity_type,
            normalized_name=norm,
        )
        if existing_approved and existing_approved.matched_entity_id:
            target = (
                await self.skill_repo.get_by_id(existing_approved.matched_entity_id)
                if data.entity_type == "SKILL"
                else await self.role_repo.get_by_id(existing_approved.matched_entity_id)
            )
            if target and target.status == "ACTIVE":
                raise StructuredHTTPException(
                    status_code=409,
                    detail=(
                        f"An approved candidate already maps '{data.submitted_name}' to canonical entity "
                        f"'{existing_approved.matched_entity_id}' (Candidate ID: {existing_approved.candidate_entity_id})"
                    ),
                    extra={
                        "error_code": "APPROVED_CANDIDATE_EXISTS",
                        "candidate_entity_id": str(existing_approved.candidate_entity_id),
                        "entity_type": data.entity_type,
                        "canonical_id": existing_approved.matched_entity_id,
                        "canonical_preferred_name": target.preferred_name,
                        "review_status": "APPROVED",
                        "resolution_outcome": existing_approved.resolution_outcome,
                    },
                )

        norm_ctx_payload: dict | None = (
            data.normalization_context.model_dump() if data.normalization_context is not None else None
        )
        if retired_match_ctx is not None:
            base_ctx = dict(norm_ctx_payload) if norm_ctx_payload is not None else {
                "status": "UNMATCHED",
                "matching_method": None,
                "suggestions": [],
            }
            base_ctx["retired_canonical_match"] = retired_match_ctx
            norm_ctx_payload = base_ctx

        existing_pending = await self.candidate_repo.get_pending_by_normalized_name(
            entity_type=data.entity_type,
            normalized_name=norm,
        )
        if existing_pending:
            await self._handle_pending_duplicate(
                existing_pending,
                data=data,
                source_component=source_component,
                submission_method=submission_method,
                submitted_by=submitted_by,
                normalization_context_payload=norm_ctx_payload,
            )

        quarantine_reason = _detect_test_artifact_reason(data)
        try:
            created = await self.candidate_repo.create_with_submission(
                data,
                normalized_name=norm,
                source_component=source_component,
                submission_method=submission_method,
                submitted_by=submitted_by,
                normalization_context_payload=norm_ctx_payload,
                is_quarantined=quarantine_reason is not None,
                quarantine_reason=quarantine_reason,
            )
            return self._to_entity_out(created, {})
        except ConflictError:
            concurrent_pending = await self.candidate_repo.get_pending_by_normalized_name(
                entity_type=data.entity_type,
                normalized_name=norm,
            )
            if concurrent_pending:
                await self._handle_pending_duplicate(
                    concurrent_pending,
                    data=data,
                    source_component=source_component,
                    submission_method=submission_method,
                    submitted_by=submitted_by,
                    normalization_context_payload=norm_ctx_payload,
                )
            raise HTTPException(status_code=409, detail="Candidate conflicts with an existing record")

    def _resolve_type_repos(self, entity_type: str):
        if entity_type == "SKILL":
            return self.skill_repo, self.skill_alias_repo, self.skill_ext_repo, "Skill"
        return self.role_repo, self.role_alias_repo, self.role_ext_repo, "Role"

    async def _validate_active_domains(self, domain_ids: list[str]) -> list[str]:
        if not domain_ids:
            return []
        found = await self.domain_repo.get_by_ids(domain_ids)
        for did in domain_ids:
            dom = found.get(did)
            if dom is None:
                raise HTTPException(status_code=404, detail=f"Domain '{did}' not found")
            if dom.status != "ACTIVE":
                raise HTTPException(
                    status_code=422,
                    detail=f"Domain '{did}' is not ACTIVE (current status: {dom.status})",
                )
        return list(domain_ids)

    async def _filter_valid_domains(self, domain_ids: Sequence[str]) -> list[str]:
        """Keep only the domain ids that exist and are ACTIVE in the catalogue (fixed 11 Dec 2026, Salma's
        review: a *proposed* domain on a candidate submission used to be format-checked only, so an unknown
        or retired domain id could reach the catalogue). An unknown or inactive id is dropped and logged, not
        rejected: a proposed domain is a suggestion a submitter made from its own context, not a fact SSKS is
        asserting, so a bad guess should not block an otherwise valid candidate from being proposed at all."""
        if not domain_ids:
            return []
        found = await self.domain_repo.get_by_ids(list(dict.fromkeys(domain_ids)))
        valid: list[str] = []
        for did in dict.fromkeys(domain_ids):
            dom = found.get(did)
            if dom is None:
                logger.warning("Candidate submission proposed unknown domain '%s'; dropped", did)
            elif dom.status != "ACTIVE":
                logger.warning(
                    "Candidate submission proposed domain '%s', which is %s (not ACTIVE); dropped", did, dom.status
                )
            else:
                valid.append(did)
        return valid

    async def _sanitize_proposed_domains(self, data: CandidateEntityCreate) -> CandidateEntityCreate:
        """``data`` with any proposed domain id that isn't an active SSKS domain removed, for both a fresh
        submission and a repeat one (see ``_filter_valid_domains`` and the merge in ``append_submission_if_new``).
        Keeps the existing single-domain (ROLE) / multiple-domain (SKILL) rule: a filtered ROLE id is dropped
        from both ``proposed_domain_id`` and ``proposed_domain_ids`` together."""
        if not data.proposed_domain_ids:
            return data
        valid_ids = await self._filter_valid_domains(data.proposed_domain_ids)
        if valid_ids == data.proposed_domain_ids:
            return data
        proposed_domain_id = valid_ids[0] if data.entity_type == "ROLE" and valid_ids else None
        return data.model_copy(update={"proposed_domain_ids": valid_ids, "proposed_domain_id": proposed_domain_id})

    async def _validate_external_ids(
        self,
        *,
        entity_type: str,
        ext_repo: SkillExternalIdRepository | RoleExternalIdRepository,
        external_ids: list[CandidateReviewExternalIdItem],
        target_entity_id: str | None = None,
    ) -> list[CandidateReviewExternalIdItem]:
        entity_repo, _, _, label = self._resolve_type_repos(entity_type)
        seen_pairs: set[tuple[uuid.UUID, str]] = set()
        to_stage: list[CandidateReviewExternalIdItem] = []
        for item in external_ids:
            clean_identifier = item.external_identifier.strip()
            pair = (item.source_id, clean_identifier)
            if pair in seen_pairs:
                raise StructuredHTTPException(
                    status_code=422,
                    detail=f"Duplicate external_identifier '{clean_identifier}' for the same source_id",
                    extra={
                        "error_code": "DUPLICATE_CANDIDATE_VALUE",
                        "conflicting_field": "external_ids",
                        "conflicting_value": clean_identifier,
                        "source_id": str(item.source_id),
                    },
                )
            seen_pairs.add(pair)
            source_obj = await self.source_repo.get_by_id(item.source_id)
            if not source_obj:
                raise HTTPException(status_code=404, detail=f"Knowledge source '{item.source_id}' not found")
            existing = await ext_repo.find_by_source_and_identifier(item.source_id, clean_identifier)
            if existing:
                owner_id = getattr(existing, "skill_id", None) or getattr(existing, "role_id", None)
                if target_entity_id is not None and owner_id == target_entity_id:
                    # Mapping already exists on the target entity; avoid duplicate insert failure on retries.
                    continue
                owner = await entity_repo.get_by_id(owner_id) if owner_id else None
                owner_name = owner.preferred_name if owner else None
                owner_status = owner.status if owner else None
                owner_desc = (
                    f"{label.lower()} '{owner_name}' ({owner_id})"
                    if owner_name and owner_id
                    else f"{label.lower()} '{owner_id}'"
                    if owner_id
                    else f"another {label.lower()}"
                )
                status_note = f" [{owner_status}]" if owner_status and owner_status != "ACTIVE" else ""
                raise StructuredHTTPException(
                    status_code=409,
                    detail=(
                        f"External identifier '{clean_identifier}' for source '{source_obj.source_code}' "
                        f"is already assigned to {owner_desc}{status_note}."
                    ),
                    extra={
                        "error_code": "EXTERNAL_ID_ALREADY_ASSIGNED",
                        "conflicting_field": "external_ids",
                        "conflicting_value": clean_identifier,
                        "source_id": str(item.source_id),
                        "source_code": source_obj.source_code,
                        "entity_type": entity_type,
                        "canonical_id": owner_id,
                        "canonical_preferred_name": owner_name,
                        "entity_status": owner_status,
                    },
                )
            to_stage.append(item)
        return to_stage

    async def _validate_alias_for_target(
        self,
        *,
        entity_type: str,
        target_entity_id: str | None,
        target_preferred_name: str,
        alias_text: str,
        verification_status: str,
        source_id: uuid.UUID | None,
    ) -> str:
        entity_repo, alias_repo, _, label = self._resolve_type_repos(entity_type)
        norm_alias = normalize_name(alias_text)

        if source_id is not None and not await self.source_repo.get_by_id(source_id):
            raise HTTPException(status_code=404, detail=f"Knowledge source '{source_id}' not found")

        if target_entity_id is not None:
            if await alias_repo.find_by_entity_and_normalized(target_entity_id, norm_alias):
                raise StructuredHTTPException(
                    status_code=409,
                    detail=f"Alias '{alias_text}' already exists for {label.lower()} '{target_entity_id}'",
                    extra={
                        "error_code": "ALIAS_ALREADY_ASSIGNED",
                        "conflicting_field": "aliases",
                        "conflicting_value": alias_text,
                        "entity_type": entity_type,
                        "canonical_id": target_entity_id,
                        "canonical_preferred_name": target_preferred_name,
                    },
                )

        if verification_status == "VERIFIED":
            if norm_alias == normalize_name(target_preferred_name):
                raise StructuredHTTPException(
                    status_code=409,
                    detail=f"Alias '{alias_text}' matches canonical {label.lower()} preferred name '{target_preferred_name}'",
                    extra={
                        "error_code": "CANONICAL_ENTITY_EXISTS",
                        "conflicting_field": "aliases",
                        "conflicting_value": alias_text,
                        "entity_type": entity_type,
                        "canonical_id": target_entity_id,
                        "canonical_preferred_name": target_preferred_name,
                    },
                )
            dup_canon = await entity_repo.find_by_normalized_name(
                norm_alias, exclude_skill_id=target_entity_id, active_only=True
            ) if entity_type == "SKILL" else await entity_repo.find_by_normalized_name(
                norm_alias, exclude_role_id=target_entity_id, active_only=True
            )
            if dup_canon:
                canon_id = getattr(dup_canon, "skill_id", None) or getattr(dup_canon, "role_id", None)
                raise StructuredHTTPException(
                    status_code=409,
                    detail=(
                        f"Verified {label.lower()} alias '{alias_text}' collides with canonical "
                        f"{label.lower()} '{dup_canon.preferred_name}' ({canon_id})"
                    ),
                    extra={
                        "error_code": "CANONICAL_ENTITY_EXISTS",
                        "conflicting_field": "aliases",
                        "conflicting_value": alias_text,
                        "entity_type": entity_type,
                        "canonical_id": canon_id,
                        "canonical_preferred_name": dup_canon.preferred_name,
                    },
                )
            # Check all VERIFIED rows (active or retired) because DB uq_*_aliases_verified_norm spans all statuses.
            existing_verified = await alias_repo.find_all_verified_by_normalized(norm_alias)
            for alias_row in existing_verified:
                owner_id = getattr(alias_row, "skill_id", None) or getattr(alias_row, "role_id", None)
                if target_entity_id is not None and owner_id == target_entity_id:
                    continue
                owner = await entity_repo.get_by_id(owner_id) if owner_id else None
                owner_name = owner.preferred_name if owner else None
                owner_status = owner.status if owner else None
                status_note = f" [{owner_status}]" if owner_status and owner_status != "ACTIVE" else ""
                raise StructuredHTTPException(
                    status_code=409,
                    detail=(
                        f"A verified {label.lower()} alias already exists for '{alias_text}' "
                        f"on {label.lower()} '{owner_name or owner_id}' ({owner_id}){status_note}"
                    ),
                    extra={
                        "error_code": "VERIFIED_ALIAS_EXISTS",
                        "conflicting_field": "aliases",
                        "conflicting_value": alias_text,
                        "entity_type": entity_type,
                        "canonical_id": owner_id,
                        "canonical_preferred_name": owner_name,
                        "entity_status": owner_status,
                    },
                )

        return norm_alias

    @staticmethod
    def _raise_classified_review_conflict(
        exc: Exception,
        *,
        label: str,
        candidate_id: uuid.UUID,
        entity_type: str,
        action: str,
    ) -> None:
        orig = getattr(exc, "orig", None)
        diag = getattr(orig, "diag", None)
        constraint_name = (getattr(diag, "constraint_name", None) or "").lower()
        raw_text = f"{constraint_name} {exc}".lower()
        logger.warning(
            "candidate_review_conflict candidate_id=%s entity_type=%s action=%s error_type=%s constraint=%s",
            candidate_id,
            entity_type,
            action,
            type(exc).__name__,
            constraint_name or "unknown",
        )
        if "already been reviewed" in raw_text or "modified concurrently" in raw_text:
            raise StructuredHTTPException(
                status_code=409,
                detail="Candidate has already been reviewed or modified concurrently.",
                extra={"error_code": "CANDIDATE_ALREADY_REVIEWED", "conflicting_field": "review_status"},
            ) from exc
        if "ext_id" in raw_text or "external_id" in raw_text or "external_identifier" in raw_text:
            raise StructuredHTTPException(
                status_code=409,
                detail=f"An external identifier conflicts with an existing {label.lower()} assignment.",
                extra={"error_code": "EXTERNAL_ID_ALREADY_ASSIGNED", "conflicting_field": "external_ids"},
            ) from exc
        if "alias" in raw_text:
            raise StructuredHTTPException(
                status_code=409,
                detail=f"A proposed alias conflicts with an existing {label.lower()} alias.",
                extra={"error_code": "ALIAS_ALREADY_ASSIGNED", "conflicting_field": "aliases"},
            ) from exc
        if "roles_pkey" in raw_text or "skills_pkey" in raw_text:
            raise StructuredHTTPException(
                status_code=409,
                detail=f"Canonical {label.lower()} identifier allocation conflicted; please retry approval.",
                extra={"error_code": "CANONICAL_ID_CONFLICT", "conflicting_field": "canonical_id"},
            ) from exc
        raise StructuredHTTPException(
            status_code=409,
            detail=f"Candidate approval conflicts with an existing {label.lower()}, alias, or external ID",
            extra={"error_code": "APPROVAL_CONFLICT"},
        ) from exc

    async def _stage_skill_domains(self, skill_id: str, domain_ids: list[str]) -> None:
        for did in domain_ids:
            await self.domain_assoc_repo.stage_skill_domain(skill_id, did)

    async def _resolve_review_domains(
        self,
        entity_type: str,
        review_data: CandidateEntityReview,
    ) -> tuple[list[str], bool]:
        """Resolve and validate domain assignments for SKILL (0..N) or ROLE (0..1).

        Returns ``(domain_ids, explicit_role_domain_update)``.
        """
        if entity_type == "SKILL":
            if "domain_id" in review_data.model_fields_set and review_data.domain_id is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Use domain_ids for SKILL candidates",
                )
            return await self._validate_active_domains(review_data.domain_ids or []), False

        if review_data.domain_ids is not None and len(review_data.domain_ids) > 1:
            raise HTTPException(
                status_code=422,
                detail="ROLE candidates can be assigned at most one domain",
            )
        if (
            review_data.domain_id is not None
            and review_data.domain_ids
            and review_data.domain_ids[0] != review_data.domain_id
        ):
            raise HTTPException(
                status_code=422,
                detail="domain_id and domain_ids conflict",
            )

        has_domain_id = "domain_id" in review_data.model_fields_set
        has_domain_ids = "domain_ids" in review_data.model_fields_set
        if has_domain_id:
            chosen = review_data.domain_id
        elif review_data.domain_ids:
            chosen = review_data.domain_ids[0]
        else:
            chosen = None

        if chosen is not None:
            validated = await self._validate_active_domains([chosen])
            return validated, True
        return [], has_domain_id or (has_domain_ids and review_data.domain_ids == [])

    async def review_candidate(
        self,
        candidate_entity_id: uuid.UUID,
        review_data: CandidateEntityReview,
        reviewer_id: uuid.UUID,
    ) -> CandidateEntityOut:
        await self._ensure_candidate_pipeline_schema_ready()
        session = self.candidate_repo.session
        candidate = await self.candidate_repo.get_by_id_for_update(
            candidate_entity_id, include_submissions=True
        )
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")

        if candidate.review_status != "PENDING":
            raise HTTPException(
                status_code=409,
                detail=f"Candidate has already been reviewed (current status: {candidate.review_status})",
            )

        action = review_data.effective_action
        now = datetime.now(timezone.utc)
        assigned_domains: list[str] = []
        created_alias_ids: list[uuid.UUID] = []

        if action == "REJECT":
            if not review_data.review_note:
                raise HTTPException(status_code=422, detail="review_note is required when rejecting a candidate")
            try:
                await self.candidate_repo.stage_pending_resolution(
                    candidate,
                    review_status="REJECTED",
                    resolution_outcome="REJECTED",
                    matched_entity_id=None,
                    resolved_name=None,
                    created_alias_id=None,
                    review_note=review_data.review_note,
                    reviewed_by=reviewer_id,
                    reviewed_at=now,
                )
                await session.commit()
            except (ConflictError, IntegrityError):
                await session.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Candidate review conflicts with concurrent modification",
                )
            except Exception:
                await session.rollback()
                raise

            updated = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
            assert updated is not None
            return self._to_entity_out(
                updated,
                {},
                assigned_domain_ids=[],
                created_alias_ids=[],
            )

        if action != "REJECT" and getattr(candidate, "is_quarantined", False):
            raise HTTPException(
                status_code=409,
                detail="Quarantined test candidate cannot be promoted into the canonical catalogue; reject it instead",
            )

        candidate_entity_type = candidate.entity_type
        entity_repo, alias_repo, ext_repo, label = self._resolve_type_repos(candidate_entity_type)

        if action == "APPROVE_NEW":
            if candidate.entity_type == "ROLE" and (
                review_data.skill_type is not None or review_data.skill_nature is not None
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Skill-specific fields (skill_type, skill_nature) cannot be set for ROLE candidates",
                )

            effective_name = (review_data.preferred_name or candidate.submitted_name).strip()
            norm_name = normalize_name(effective_name)
            effective_desc = (
                review_data.description
                if "description" in review_data.model_fields_set
                else candidate.description
            )

            effective_skill_type: str | None = None
            effective_skill_nature: str | None = None
            if candidate.entity_type == "SKILL":
                effective_skill_type = review_data.skill_type or candidate.proposed_skill_type
                if not effective_skill_type:
                    raise HTTPException(
                        status_code=422,
                        detail="skill_type is required to approve a new skill candidate",
                    )
                effective_skill_nature = (
                    review_data.skill_nature
                    if "skill_nature" in review_data.model_fields_set
                    else candidate.proposed_skill_nature
                )

            dup_canon = await entity_repo.find_by_normalized_name(norm_name, active_only=True)
            if dup_canon:
                canon_id = getattr(dup_canon, "skill_id", None) or getattr(dup_canon, "role_id", None)
                raise StructuredHTTPException(
                    status_code=409,
                    detail=f"A canonical {label.lower()} already exists for '{effective_name}' (ID: {canon_id})",
                    extra={
                        "error_code": "CANONICAL_ENTITY_EXISTS",
                        "entity_type": candidate.entity_type,
                        "canonical_id": canon_id,
                        "canonical_preferred_name": dup_canon.preferred_name,
                    },
                )

            await self._check_active_alias_conflict(candidate.entity_type, norm_name, effective_name)

            assigned_domains, _ = await self._resolve_review_domains(candidate.entity_type, review_data)
            if candidate.entity_type == "SKILL" and not assigned_domains:
                raise HTTPException(
                    status_code=422,
                    detail="At least one active domain (domain_ids) is required to approve a new active skill candidate",
                )
            external_ids_to_stage = await self._validate_external_ids(
                entity_type=candidate.entity_type,
                ext_repo=ext_repo,
                external_ids=review_data.external_ids,
            )

            alias_plan: list[CandidateReviewAliasItem] = list(review_data.aliases)
            if review_data.add_submitted_name_as_alias:
                sub_norm = normalize_name(candidate.submitted_name)
                if sub_norm == norm_name:
                    raise StructuredHTTPException(
                        status_code=422,
                        detail="submitted_name normalizes to the same value as preferred_name",
                        extra={
                            "error_code": "DUPLICATE_CANDIDATE_VALUE",
                            "conflicting_field": "aliases",
                            "conflicting_value": candidate.submitted_name,
                        },
                    )
                if not any(normalize_name(item.alias_text) == sub_norm for item in alias_plan):
                    alias_plan.append(
                        CandidateReviewAliasItem(
                            alias_text=candidate.submitted_name,
                            verification_status="VERIFIED",
                            source_id=review_data.source_id,
                        )
                    )

            seen_alias_norms: set[str] = set()
            prepared_aliases: list[tuple[CandidateReviewAliasItem, str]] = []
            for item in alias_plan:
                norm_a = normalize_name(item.alias_text)
                if norm_a == norm_name:
                    raise StructuredHTTPException(
                        status_code=422,
                        detail=f"Alias '{item.alias_text}' matches preferred_name '{effective_name}'",
                        extra={
                            "error_code": "DUPLICATE_CANDIDATE_VALUE",
                            "conflicting_field": "aliases",
                            "conflicting_value": item.alias_text,
                        },
                    )
                if norm_a in seen_alias_norms:
                    raise StructuredHTTPException(
                        status_code=422,
                        detail=f"Duplicate alias '{item.alias_text}' in review request",
                        extra={
                            "error_code": "DUPLICATE_CANDIDATE_VALUE",
                            "conflicting_field": "aliases",
                            "conflicting_value": item.alias_text,
                        },
                    )
                seen_alias_norms.add(norm_a)
                await self._validate_alias_for_target(
                    entity_type=candidate.entity_type,
                    target_entity_id=None,
                    target_preferred_name=effective_name,
                    alias_text=item.alias_text,
                    verification_status=item.verification_status,
                    source_id=item.source_id,
                )
                prepared_aliases.append((item, norm_a))

            try:
                if candidate.entity_type == "SKILL":
                    assert effective_skill_type is not None
                    created_entity = await self.skill_repo.stage_create(
                        preferred_name=effective_name,
                        description=effective_desc,
                        skill_type=effective_skill_type,
                        skill_nature=effective_skill_nature,
                    )
                    canonical_id = created_entity.skill_id
                    await self._stage_skill_domains(canonical_id, assigned_domains)
                else:
                    created_entity = await self.role_repo.stage_create(
                        preferred_name=effective_name,
                        description=effective_desc,
                        domain_id=assigned_domains[0] if assigned_domains else None,
                    )
                    canonical_id = created_entity.role_id

                for ext in external_ids_to_stage:
                    await ext_repo.stage_add(canonical_id, ext.source_id, ext.external_identifier)

                for item, norm_a in prepared_aliases:
                    alias_obj = await alias_repo.stage_create(
                        entity_id=canonical_id,
                        alias_text=item.alias_text.strip(),
                        normalized_alias=norm_a,
                        source_id=item.source_id,
                        verification_status=item.verification_status,
                    )
                    created_alias_ids.append(alias_obj.alias_id)

                await self.candidate_repo.stage_pending_resolution(
                    candidate,
                    review_status="APPROVED",
                    resolution_outcome="NEW_CANONICAL",
                    matched_entity_id=canonical_id,
                    resolved_name=effective_name,
                    created_alias_id=created_alias_ids[0] if created_alias_ids else None,
                    review_note=review_data.review_note,
                    reviewed_by=reviewer_id,
                    reviewed_at=now,
                )
                await session.commit()
            except (ConflictError, IntegrityError) as exc:
                await session.rollback()
                self._raise_classified_review_conflict(
                    exc,
                    label=label,
                    candidate_id=candidate_entity_id,
                    entity_type=candidate_entity_type,
                    action=action,
                )
            except Exception:
                await session.rollback()
                raise

            self._invalidate(candidate.entity_type)
            updated = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
            assert updated is not None
            name_map = await self._resolve_canonical_name_map([updated])
            return self._to_entity_out(
                updated,
                name_map,
                assigned_domain_ids=assigned_domains,
                created_alias_ids=created_alias_ids,
            )

        if action == "MAP_EXISTING":
            target_id = review_data.resolved_target_entity_id
            assert target_id is not None
            target = await entity_repo.get_by_id(target_id)
            if target is None:
                opposite_repo = self.role_repo if candidate.entity_type == "SKILL" else self.skill_repo
                if await opposite_repo.get_by_id(target_id) is not None:
                    opposite_label = "ROLE" if candidate.entity_type == "SKILL" else "SKILL"
                    raise HTTPException(
                        status_code=422,
                        detail=f"Cannot map {candidate.entity_type} candidate to {opposite_label} entity '{target_id}'",
                    )
                raise HTTPException(status_code=404, detail=f"Target {label.lower()} '{target_id}' not found")

            if target.status != "ACTIVE":
                raise HTTPException(
                    status_code=422,
                    detail=f"Target {label.lower()} '{target_id}' is not ACTIVE (status: {target.status})",
                )

            assigned_domains, update_role_domain = await self._resolve_review_domains(
                candidate.entity_type, review_data
            )
            external_ids_to_stage = await self._validate_external_ids(
                entity_type=candidate.entity_type,
                ext_repo=ext_repo,
                external_ids=review_data.external_ids,
                target_entity_id=target_id,
            )

            norm_alias: str | None = None
            alias_text_clean: str | None = None
            if review_data.create_alias:
                alias_text_clean = review_data.resolved_alias_text
                assert alias_text_clean is not None
                alias_text_clean = alias_text_clean.strip()
                norm_alias = await self._validate_alias_for_target(
                    entity_type=candidate.entity_type,
                    target_entity_id=target_id,
                    target_preferred_name=target.preferred_name,
                    alias_text=alias_text_clean,
                    verification_status=review_data.alias_verification_status,
                    source_id=review_data.source_id,
                )

            try:
                created_alias_id: uuid.UUID | None = None
                if review_data.create_alias:
                    assert alias_text_clean is not None and norm_alias is not None
                    alias_obj = await alias_repo.stage_create(
                        entity_id=target_id,
                        alias_text=alias_text_clean,
                        normalized_alias=norm_alias,
                        source_id=review_data.source_id,
                        verification_status=review_data.alias_verification_status,
                    )
                    created_alias_id = alias_obj.alias_id
                    created_alias_ids.append(alias_obj.alias_id)

                if candidate.entity_type == "SKILL":
                    await self._stage_skill_domains(target_id, assigned_domains)
                elif update_role_domain:
                    target.domain_id = assigned_domains[0] if assigned_domains else None
                    target.updated_at = now
                    session.add(target)
                    await session.flush()
                else:
                    assigned_domains = [target.domain_id] if target.domain_id else []

                for ext in external_ids_to_stage:
                    await ext_repo.stage_add(target_id, ext.source_id, ext.external_identifier)

                await self.candidate_repo.stage_pending_resolution(
                    candidate,
                    review_status="APPROVED",
                    resolution_outcome="MAPPED_EXISTING",
                    matched_entity_id=target_id,
                    resolved_name=target.preferred_name,
                    created_alias_id=created_alias_id,
                    review_note=review_data.review_note,
                    reviewed_by=reviewer_id,
                    reviewed_at=now,
                )
                await session.commit()
            except (ConflictError, IntegrityError) as exc:
                await session.rollback()
                self._raise_classified_review_conflict(
                    exc,
                    label=label,
                    candidate_id=candidate_entity_id,
                    entity_type=candidate_entity_type,
                    action=action,
                )
            except Exception:
                await session.rollback()
                raise

            if created_alias_ids and review_data.alias_verification_status == "VERIFIED":
                self._invalidate(candidate.entity_type)

            updated = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
            assert updated is not None
            name_map = await self._resolve_canonical_name_map([updated])
            return self._to_entity_out(
                updated,
                name_map,
                assigned_domain_ids=assigned_domains,
                created_alias_ids=created_alias_ids,
            )

        raise HTTPException(status_code=400, detail=f"Unsupported review action: {review_data.action}")

    async def merge_candidate_as_alias(
        self,
        candidate_entity_id: uuid.UUID,
        data: CandidateMergeAsAliasRequest,
        reviewer_id: uuid.UUID,
    ) -> CandidateMergeAsAliasResponse:
        await self._ensure_candidate_pipeline_schema_ready()
        session = self.candidate_repo.session
        candidate = await self.candidate_repo.get_by_id_for_update(
            candidate_entity_id, include_submissions=True
        )
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")

        if candidate.review_status == "REJECTED":
            raise HTTPException(
                status_code=409,
                detail="Rejected candidate cannot be merged as an alias",
            )
        if getattr(candidate, "is_quarantined", False):
            raise HTTPException(
                status_code=409,
                detail="Quarantined test candidate cannot be merged into canonical entities",
            )

        if candidate.review_status == "APPROVED":
            # Prevent retiring or reassigning an already-published canonical ID referenced by downstream consumers.
            if data.retire_previous_canonical or candidate.matched_entity_id != data.target_entity_id:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Cannot retire or remap an already-approved canonical entity via merge-as-alias; "
                        "use canonical retirement and alias management endpoints instead"
                    ),
                )

        entity_repo, alias_repo, _, label = self._resolve_type_repos(candidate.entity_type)
        target = await entity_repo.get_by_id(data.target_entity_id)
        if not target:
            raise HTTPException(status_code=404, detail=f"Target {label.lower()} '{data.target_entity_id}' not found")
        if target.status != "ACTIVE":
            raise HTTPException(
                status_code=422,
                detail=f"Target {label.lower()} '{data.target_entity_id}' is not ACTIVE (status: {target.status})",
            )

        alias_text = (data.alias_text or candidate.submitted_name).strip()
        norm_alias = await self._validate_alias_for_target(
            entity_type=candidate.entity_type,
            target_entity_id=data.target_entity_id,
            target_preferred_name=target.preferred_name,
            alias_text=alias_text,
            verification_status=data.verification_status,
            source_id=data.source_id,
        )

        now = datetime.now(timezone.utc)
        try:
            created_alias = await alias_repo.stage_create(
                entity_id=data.target_entity_id,
                alias_text=alias_text,
                normalized_alias=norm_alias,
                source_id=data.source_id,
                verification_status=data.verification_status,
            )
            if candidate.review_status == "PENDING":
                await self.candidate_repo.stage_pending_resolution(
                    candidate,
                    review_status="APPROVED",
                    resolution_outcome="MAPPED_EXISTING",
                    matched_entity_id=data.target_entity_id,
                    resolved_name=target.preferred_name,
                    created_alias_id=created_alias.alias_id,
                    review_note=data.review_note,
                    reviewed_by=reviewer_id,
                    reviewed_at=now,
                )
            else:
                if candidate.created_alias_id is None:
                    candidate.created_alias_id = created_alias.alias_id
                if data.review_note is not None:
                    candidate.review_note = data.review_note
                candidate.updated_at = now
                session.add(candidate)
                await session.flush()

            await session.commit()
        except (ConflictError, IntegrityError):
            await session.rollback()
            raise HTTPException(status_code=409, detail="Merge as alias conflicts with an existing record")
        except Exception:
            await session.rollback()
            raise

        if data.verification_status == "VERIFIED":
            self._invalidate(candidate.entity_type)

        updated_candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
        assert updated_candidate is not None
        name_map = await self._resolve_canonical_name_map([updated_candidate])
        return CandidateMergeAsAliasResponse(
            candidate=self._to_entity_out(
                updated_candidate,
                name_map,
                created_alias_ids=[created_alias.alias_id],
            ),
            alias_id=created_alias.alias_id,
            target_entity_id=data.target_entity_id,
            alias_text=created_alias.alias_text,
            normalized_alias=created_alias.normalized_alias,
            verification_status=created_alias.verification_status,
            retired_entity_id=None,
        )

    async def quarantine_candidate(
        self,
        candidate_entity_id: uuid.UUID,
        data: CandidateQuarantineRequest,
    ) -> CandidateEntityOut:
        await self._ensure_candidate_pipeline_schema_ready()
        candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        if candidate.review_status == "APPROVED":
            raise HTTPException(
                status_code=409,
                detail="Already approved candidate cannot be quarantined",
            )
        updated = await self.candidate_repo.quarantine(candidate, reason=data.reason)
        name_map = await self._resolve_canonical_name_map([updated])
        return self._to_entity_out(updated, name_map)
