from datetime import datetime
from typing import Sequence
import uuid
from fastapi import HTTPException

from app.core.cache import TaxonomyCache
from app.core.exceptions import StructuredHTTPException
from app.core.security import Principal
from app.core.text import normalize_name
from app.models.aliases import RoleAlias, SkillAlias
from app.models.candidates import CandidateEntity
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.base import ConflictError
from app.repositories.candidates import CandidateRepository
from app.repositories.core import RoleRepository, SkillRepository
from app.repositories.sources import KnowledgeSourceRepository
from app.schemas.candidates import (
    CandidateBatchStatusItem,
    CandidateBatchStatusRequest,
    CandidateBatchStatusResponse,
    CandidateEntityCreate,
    CandidateEntityOut,
    CandidateEntityReview,
    CandidateMergeAsAliasRequest,
    CandidateMergeAsAliasResponse,
    CandidateServiceReadOut,
)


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
    ):
        self.candidate_repo = candidate_repo
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo
        self.source_repo = source_repo
        self.taxonomy_cache = taxonomy_cache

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

    @staticmethod
    def _to_entity_out(candidate: CandidateEntity, name_map: dict[str, str]) -> CandidateEntityOut:
        out = CandidateEntityOut.model_validate(candidate)
        if candidate.matched_entity_id:
            out = out.model_copy(
                update={"canonical_preferred_name": name_map.get(candidate.matched_entity_id)}
            )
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
        return [self._to_entity_out(c, name_map) for c in candidates]

    async def get_candidate(
        self, candidate_entity_id: uuid.UUID, *, is_service: bool = False
    ) -> CandidateEntityOut | CandidateServiceReadOut:
        candidate = await self.candidate_repo.get_by_id(
            candidate_entity_id, include_submissions=not is_service
        )
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        name_map = await self._resolve_canonical_name_map([candidate])
        if is_service:
            return self._to_service_read_out(candidate, name_map)
        return self._to_entity_out(candidate, name_map)

    async def _get_candidate_orm(self, candidate_entity_id: uuid.UUID) -> CandidateEntity:
        candidate = await self.candidate_repo.get_by_id(candidate_entity_id, include_submissions=True)
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate entity not found")
        return candidate

    async def get_batch_status(
        self, request: CandidateBatchStatusRequest
    ) -> CandidateBatchStatusResponse:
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
        updated, recorded = await self.candidate_repo.append_submission_if_new(
            pending.candidate_entity_id,
            data=data,
            source_component=source_component,
            submission_method=submission_method,
            submitted_by=submitted_by,
            normalization_context_payload=normalization_context_payload,
        )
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

        try:
            created = await self.candidate_repo.create_with_submission(
                data,
                normalized_name=norm,
                source_component=source_component,
                submission_method=submission_method,
                submitted_by=submitted_by,
                normalization_context_payload=norm_ctx_payload,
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

    async def review_candidate(
        self,
        candidate_entity_id: uuid.UUID,
        review_data: CandidateEntityReview,
        reviewer_id: uuid.UUID,
    ) -> CandidateEntityOut:
        candidate = await self._get_candidate_orm(candidate_entity_id)

        if candidate.review_status != "PENDING":
            raise HTTPException(
                status_code=409,
                detail=f"Candidate has already been reviewed (current status: {candidate.review_status})",
            )

        if review_data.action == "REJECT":
            rejected = await self.candidate_repo.reject(
                candidate,
                review_note=review_data.review_note,
                reviewed_by=reviewer_id,
            )
            return self._to_entity_out(rejected, {})

        if review_data.action == "APPROVE":
            if candidate.entity_type == "SKILL":
                existing_skill = await self.skill_repo.find_by_normalized_name(candidate.normalized_name)
                if existing_skill:
                    raise HTTPException(
                        status_code=409,
                        detail=f"A canonical skill already exists for '{candidate.submitted_name}' (ID: {existing_skill.skill_id})",
                    )
                skill_type = review_data.skill_type or candidate.proposed_skill_type
                if not skill_type:
                    raise HTTPException(
                        status_code=422,
                        detail="skill_type is required to approve a skill candidate",
                    )
                skill_nature = review_data.skill_nature or candidate.proposed_skill_nature
                try:
                    approved = await self.candidate_repo.approve_skill(
                        candidate=candidate,
                        skill_type=skill_type,
                        skill_nature=skill_nature,
                        review_note=review_data.review_note,
                        reviewed_by=reviewer_id,
                    )
                    self._invalidate("SKILL")
                    name_map = await self._resolve_canonical_name_map([approved])
                    return self._to_entity_out(approved, name_map)
                except ConflictError:
                    raise HTTPException(status_code=409, detail="Candidate approval conflicts with an existing skill")

            elif candidate.entity_type == "ROLE":
                existing_role = await self.role_repo.find_by_normalized_name(candidate.normalized_name)
                if existing_role:
                    raise HTTPException(
                        status_code=409,
                        detail=f"A canonical role already exists for '{candidate.submitted_name}' (ID: {existing_role.role_id})",
                    )
                try:
                    approved = await self.candidate_repo.approve_role(
                        candidate=candidate,
                        review_note=review_data.review_note,
                        reviewed_by=reviewer_id,
                    )
                    self._invalidate("ROLE")
                    name_map = await self._resolve_canonical_name_map([approved])
                    return self._to_entity_out(approved, name_map)
                except ConflictError:
                    raise HTTPException(status_code=409, detail="Candidate approval conflicts with an existing role")

        raise HTTPException(status_code=422, detail=f"Unsupported entity type: {candidate.entity_type}")

    async def merge_candidate_as_alias(
        self,
        candidate_entity_id: uuid.UUID,
        data: CandidateMergeAsAliasRequest,
        reviewer_id: uuid.UUID,
    ) -> CandidateMergeAsAliasResponse:
        candidate = await self._get_candidate_orm(candidate_entity_id)

        if candidate.review_status == "REJECTED":
            raise HTTPException(
                status_code=409,
                detail="Rejected candidate cannot be merged as an alias",
            )

        if data.source_id is not None and not await self.source_repo.get_by_id(data.source_id):
            raise HTTPException(status_code=404, detail=f"Knowledge source '{data.source_id}' not found")

        alias_text = (data.alias_text or candidate.submitted_name).strip()
        norm_alias = normalize_name(alias_text)

        if candidate.entity_type == "SKILL":
            target = await self.skill_repo.get_by_id(data.target_entity_id)
            if not target:
                raise HTTPException(status_code=404, detail=f"Target skill '{data.target_entity_id}' not found")
            dup_same = await self.skill_alias_repo.find_by_entity_and_normalized(
                data.target_entity_id, norm_alias
            )
            if dup_same:
                raise HTTPException(
                    status_code=409,
                    detail=f"Alias '{alias_text}' already exists for skill '{data.target_entity_id}'",
                )
            if data.verification_status == "VERIFIED":
                dup_verified = await self.skill_alias_repo.find_verified_by_normalized(norm_alias)
                if dup_verified:
                    raise HTTPException(
                        status_code=409,
                        detail=f"A verified skill alias for '{alias_text}' already maps to '{dup_verified.skill_id}'",
                    )

            retire_entity = None
            if (
                data.retire_previous_canonical
                and candidate.matched_entity_id
                and candidate.matched_entity_id != data.target_entity_id
            ):
                retire_entity = await self.skill_repo.get_by_id(candidate.matched_entity_id)

            if data.verification_status == "VERIFIED":
                retired_id = retire_entity.skill_id if retire_entity else None
                for cid, cname in await self.skill_repo.list_id_name_pairs(active_only=True):
                    if cid not in (data.target_entity_id, retired_id) and normalize_name(cname) == norm_alias:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Verified skill alias '{alias_text}' collides with canonical skill '{cname}' ({cid})",
                        )

            alias_obj = SkillAlias(
                alias_id=uuid.uuid4(),
                skill_id=data.target_entity_id,
                alias_text=alias_text,
                normalized_alias=norm_alias,
                source_id=data.source_id,
                verification_status=data.verification_status,
            )
        else:
            target = await self.role_repo.get_by_id(data.target_entity_id)
            if not target:
                raise HTTPException(status_code=404, detail=f"Target role '{data.target_entity_id}' not found")
            dup_same = await self.role_alias_repo.find_by_entity_and_normalized(
                data.target_entity_id, norm_alias
            )
            if dup_same:
                raise HTTPException(
                    status_code=409,
                    detail=f"Alias '{alias_text}' already exists for role '{data.target_entity_id}'",
                )
            if data.verification_status == "VERIFIED":
                dup_verified = await self.role_alias_repo.find_verified_by_normalized(norm_alias)
                if dup_verified:
                    raise HTTPException(
                        status_code=409,
                        detail=f"A verified role alias for '{alias_text}' already maps to '{dup_verified.role_id}'",
                    )

            retire_entity = None
            if (
                data.retire_previous_canonical
                and candidate.matched_entity_id
                and candidate.matched_entity_id != data.target_entity_id
            ):
                retire_entity = await self.role_repo.get_by_id(candidate.matched_entity_id)

            if data.verification_status == "VERIFIED":
                retired_id = retire_entity.role_id if retire_entity else None
                for cid, cname in await self.role_repo.list_id_name_pairs(active_only=True):
                    if cid not in (data.target_entity_id, retired_id) and normalize_name(cname) == norm_alias:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Verified role alias '{alias_text}' collides with canonical role '{cname}' ({cid})",
                        )

            alias_obj = RoleAlias(
                alias_id=uuid.uuid4(),
                role_id=data.target_entity_id,
                alias_text=alias_text,
                normalized_alias=norm_alias,
                source_id=data.source_id,
                verification_status=data.verification_status,
            )

        try:
            updated_candidate, created_alias = await self.candidate_repo.merge_as_alias(
                candidate=candidate,
                alias_obj=alias_obj,
                target_entity_id=data.target_entity_id,
                review_note=data.review_note,
                reviewed_by=reviewer_id,
                retire_entity=retire_entity,
            )
            self._invalidate(candidate.entity_type)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Merge as alias conflicts with an existing record")

        retired_id = None
        if retire_entity is not None:
            retired_id = getattr(retire_entity, "skill_id", None) or getattr(retire_entity, "role_id", None)

        name_map = await self._resolve_canonical_name_map([updated_candidate])
        return CandidateMergeAsAliasResponse(
            candidate=self._to_entity_out(updated_candidate, name_map),
            alias_id=created_alias.alias_id,
            target_entity_id=data.target_entity_id,
            alias_text=created_alias.alias_text,
            normalized_alias=created_alias.normalized_alias,
            verification_status=created_alias.verification_status,
            retired_entity_id=retired_id,
        )
