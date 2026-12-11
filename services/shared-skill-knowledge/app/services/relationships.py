from collections import defaultdict, deque
from typing import Sequence
import uuid
from fastapi import HTTPException

from app.core.security import ROLE_ADMIN, ROLE_HR
from app.models.core import Domain
from app.models.relationships import (
    SkillRelationship,
    CandidateSkillRelationship,
    SkillDomain,
)
from app.repositories.base import ConflictError
from app.repositories.core import DomainRepository, SkillRepository, RoleRepository
from app.repositories.relationships import (
    SkillRelationshipRepository,
    CandidateRelationshipRepository,
    DomainAssociationRepository,
)
from app.repositories.sources import KnowledgeSourceRepository
from app.schemas.relationships import (
    SkillRelationshipCreate,
    SkillRelationshipOut,
    SkillRelationshipUpdate,
    CandidateRelationshipCreate,
    CandidateRelationshipReview,
)

_ALLOWED_REL_TYPES = frozenset(
    {
        "EQUIVALENT_TO",
        "BROADER_THAN",
        "NARROWER_THAN",
        "PART_OF",
        "PREREQUISITE_OF",
        "RELATED_TO",
    }
)
_ACYCLIC_HIERARCHY_GROUPS: dict[str, tuple[str, ...]] = {
    "PART_OF": ("PART_OF",),
    "PREREQUISITE_OF": ("PREREQUISITE_OF",),
    "BROADER_THAN": ("BROADER_THAN", "NARROWER_THAN"),
    "NARROWER_THAN": ("BROADER_THAN", "NARROWER_THAN"),
}
_INVERSE_REL_MAP: dict[str, str] = {
    "BROADER_THAN": "NARROWER_THAN",
    "NARROWER_THAN": "BROADER_THAN",
    "EQUIVALENT_TO": "EQUIVALENT_TO",
    "RELATED_TO": "RELATED_TO",
}


def _orient_hierarchy_edge(src: str, dst: str, rel_type: str) -> tuple[str, str]:
    """Normalize inverse hierarchical edges so BROADER_THAN/NARROWER_THAN share one DAG direction."""
    if rel_type == "NARROWER_THAN":
        return dst, src
    return src, dst


async def _ensure_active_endpoints(skill_repo: SkillRepository, source_id: str, target_id: str) -> None:
    src_skill = await skill_repo.get_by_id(source_id)
    if not src_skill:
        raise HTTPException(status_code=404, detail=f"Source skill '{source_id}' not found")
    if src_skill.status != "ACTIVE":
        raise HTTPException(
            status_code=422,
            detail=f"Source skill '{source_id}' must be ACTIVE (current status: {src_skill.status})",
        )
    tgt_skill = await skill_repo.get_by_id(target_id)
    if not tgt_skill:
        raise HTTPException(status_code=404, detail=f"Target skill '{target_id}' not found")
    if tgt_skill.status != "ACTIVE":
        raise HTTPException(
            status_code=422,
            detail=f"Target skill '{target_id}' must be ACTIVE (current status: {target_id} status={tgt_skill.status})",
        )


async def _ensure_no_hierarchy_cycle(
    rel_repo: SkillRelationshipRepository,
    source_skill_id: str,
    target_skill_id: str,
    relationship_type: str,
) -> None:
    group_types = _ACYCLIC_HIERARCHY_GROUPS.get(relationship_type)
    if not group_types:
        return
    u_new, v_new = _orient_hierarchy_edge(source_skill_id, target_skill_id, relationship_type)
    edges = await rel_repo.list_edges_by_types(group_types)
    adj: dict[str, list[str]] = defaultdict(list)
    for src, dst, rtype in edges:
        u, v = _orient_hierarchy_edge(src, dst, rtype)
        adj[u].append(v)

    # Check if adding u_new -> v_new closes a directed cycle (path v_new ->* u_new).
    visited: set[str] = {v_new}
    queue: deque[str] = deque([v_new])
    while queue:
        curr = queue.popleft()
        if curr == u_new:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Adding {source_skill_id} {relationship_type} {target_skill_id} "
                    "would introduce a cycle in the skill hierarchy"
                ),
            )
        for nxt in adj.get(curr, ()):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)


class RelationshipService:
    def __init__(
        self,
        rel_repo: SkillRelationshipRepository,
        skill_repo: SkillRepository,
        source_repo: KnowledgeSourceRepository,
    ):
        self.rel_repo = rel_repo
        self.skill_repo = skill_repo
        self.source_repo = source_repo

    async def list_relationships(
        self,
        *,
        caller_role: str,
        limit: int = 100,
        offset: int = 0,
        source_skill_id: str | None = None,
        target_skill_id: str | None = None,
        relationship_type: str | None = None,
        verification_status: str | None = None,
        search: str | None = None,
        include_inverses: bool = False,
    ) -> Sequence[SkillRelationship] | list[SkillRelationshipOut]:
        effective_status = verification_status
        if caller_role not in (ROLE_HR, ROLE_ADMIN):
            if verification_status and verification_status != "VERIFIED":
                raise HTTPException(
                    status_code=403,
                    detail="Only HR or ADMIN users may access unverified relationships",
                )
            effective_status = "VERIFIED"

        if not include_inverses:
            return await self.rel_repo.get_all(
                limit=limit,
                offset=offset,
                source_skill_id=source_skill_id,
                target_skill_id=target_skill_id,
                relationship_type=relationship_type,
                verification_status=effective_status,
                search=search,
            )

        # Query stored authoritative edges cleanly and project derived inverses in memory.
        stored_all = await self.rel_repo.get_all(
            limit=5000,
            offset=0,
            verification_status=effective_status,
            search=search,
        )
        projected: list[SkillRelationshipOut] = []
        seen_keys: set[tuple[str, str, str]] = set()
        for rel in stored_all:
            base = SkillRelationshipOut.model_validate(rel)
            seen_keys.add((base.source_skill_id, base.target_skill_id, base.relationship_type))
            projected.append(base)
            inv_type = _INVERSE_REL_MAP.get(base.relationship_type)
            if inv_type:
                inv_key = (base.target_skill_id, base.source_skill_id, inv_type)
                if inv_key not in seen_keys:
                    seen_keys.add(inv_key)
                    projected.append(
                        SkillRelationshipOut(
                            relationship_id=base.relationship_id,
                            source_skill_id=base.target_skill_id,
                            target_skill_id=base.source_skill_id,
                            relationship_type=inv_type,  # type: ignore[arg-type]
                            verification_status=base.verification_status,
                            source_id=base.source_id,
                            evidence_note=base.evidence_note,
                            evidence_description=base.evidence_description,
                            evidence_url=base.evidence_url,
                            reviewed_by=base.reviewed_by,
                            created_at=base.created_at,
                            updated_at=base.updated_at,
                            is_derived_inverse=True,
                        )
                    )

        filtered = [
            item
            for item in projected
            if (source_skill_id is None or item.source_skill_id == source_skill_id)
            and (target_skill_id is None or item.target_skill_id == target_skill_id)
            and (relationship_type is None or item.relationship_type == relationship_type)
        ]
        return filtered[offset : offset + limit]

    async def get_relationship(
        self, relationship_id: uuid.UUID, *, caller_role: str | None = None
    ) -> SkillRelationship:
        rel = await self.rel_repo.get_by_id(relationship_id)
        if not rel:
            raise HTTPException(status_code=404, detail="Relationship not found")
        if caller_role and caller_role not in (ROLE_HR, ROLE_ADMIN) and rel.verification_status != "VERIFIED":
            raise HTTPException(
                status_code=403,
                detail="Only HR or ADMIN users may access unverified relationships",
            )
        return rel

    async def create_relationship(
        self, data: SkillRelationshipCreate, *, reviewer_id: uuid.UUID
    ) -> SkillRelationship:
        if data.source_skill_id == data.target_skill_id:
            raise HTTPException(status_code=422, detail="Source and target skills must be different")

        await _ensure_active_endpoints(self.skill_repo, data.source_skill_id, data.target_skill_id)

        if data.source_id is not None and not await self.source_repo.get_by_id(data.source_id):
            raise HTTPException(status_code=404, detail=f"Knowledge source '{data.source_id}' not found")

        if data.verification_status == "VERIFIED" and not (
            (data.evidence_note and data.evidence_note.strip())
            or (data.evidence_description and data.evidence_description.strip())
        ):
            raise HTTPException(
                status_code=422,
                detail="Evidence (evidence_note or evidence_description) is required when creating a VERIFIED relationship",
            )

        existing = await self.rel_repo.find_existing(
            data.source_skill_id, data.target_skill_id, data.relationship_type
        )
        if existing:
            raise HTTPException(
                status_code=409,
                detail="A relationship with this source, target, and type already exists",
            )

        inverse_dup = await self.rel_repo.find_symmetric_or_inverse_conflict(
            data.source_skill_id, data.target_skill_id, data.relationship_type
        )
        if inverse_dup:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"An equivalent or inverse authoritative relationship already exists "
                    f"({inverse_dup.source_skill_id} {inverse_dup.relationship_type} {inverse_dup.target_skill_id})"
                ),
            )

        await _ensure_no_hierarchy_cycle(
            self.rel_repo, data.source_skill_id, data.target_skill_id, data.relationship_type
        )

        if data.relationship_id and await self.rel_repo.get_by_id(data.relationship_id):
            raise HTTPException(
                status_code=409,
                detail=f"Relationship ID '{data.relationship_id}' already exists",
            )

        try:
            return await self.rel_repo.create(
                data,
                reviewed_by=reviewer_id,
                relationship_id=data.relationship_id,
            )
        except ConflictError:
            raise HTTPException(status_code=409, detail="Relationship conflicts with an existing record")

    async def update_relationship(
        self, relationship_id: uuid.UUID, data: SkillRelationshipUpdate, *, reviewer_id: uuid.UUID
    ) -> SkillRelationship:
        rel = await self.get_relationship(relationship_id)

        if data.source_id is not None and not await self.source_repo.get_by_id(data.source_id):
            raise HTTPException(status_code=404, detail=f"Knowledge source '{data.source_id}' not found")

        effective_status = data.verification_status if data.verification_status is not None else rel.verification_status
        effective_note = data.evidence_note if data.evidence_note is not None else rel.evidence_note
        effective_desc = data.evidence_description if data.evidence_description is not None else rel.evidence_description
        if effective_status == "VERIFIED" and not (
            (effective_note and effective_note.strip()) or (effective_desc and effective_desc.strip())
        ):
            raise HTTPException(
                status_code=422,
                detail="Evidence (evidence_note or evidence_description) is required when marking a relationship VERIFIED",
            )

        if data.relationship_type is not None and data.relationship_type != rel.relationship_type:
            existing = await self.rel_repo.find_existing(
                rel.source_skill_id, rel.target_skill_id, data.relationship_type
            )
            if existing and existing.relationship_id != rel.relationship_id:
                raise HTTPException(
                    status_code=409,
                    detail="A relationship with this source, target, and type already exists",
                )
            inverse_dup = await self.rel_repo.find_symmetric_or_inverse_conflict(
                rel.source_skill_id,
                rel.target_skill_id,
                data.relationship_type,
                exclude_relationship_id=rel.relationship_id,
            )
            if inverse_dup:
                raise HTTPException(
                    status_code=409,
                    detail="An equivalent or inverse authoritative relationship already exists",
                )
            await _ensure_no_hierarchy_cycle(
                self.rel_repo, rel.source_skill_id, rel.target_skill_id, data.relationship_type
            )

        try:
            return await self.rel_repo.update(rel, data, reviewed_by=reviewer_id)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Relationship update conflicts with an existing record")

    async def delete_relationship(self, relationship_id: uuid.UUID) -> None:
        rel = await self.get_relationship(relationship_id)
        await self.rel_repo.delete(rel)


class CandidateRelationshipService:
    def __init__(
        self,
        candidate_repo: CandidateRelationshipRepository,
        rel_repo: SkillRelationshipRepository,
        skill_repo: SkillRepository,
        source_repo: KnowledgeSourceRepository,
    ):
        self.candidate_repo = candidate_repo
        self.rel_repo = rel_repo
        self.skill_repo = skill_repo
        self.source_repo = source_repo

    async def list_candidates(
        self,
        limit: int = 100,
        offset: int = 0,
        source_skill_id: str | None = None,
        target_skill_id: str | None = None,
        proposed_relationship_type: str | None = None,
        review_status: str | None = None,
        source_reference: str | None = None,
    ) -> Sequence[CandidateSkillRelationship]:
        return await self.candidate_repo.get_all(
            limit=limit,
            offset=offset,
            source_skill_id=source_skill_id,
            target_skill_id=target_skill_id,
            proposed_relationship_type=proposed_relationship_type,
            review_status=review_status,
            source_reference=source_reference,
        )

    async def get_candidate(self, candidate_relationship_id: uuid.UUID) -> CandidateSkillRelationship:
        cand = await self.candidate_repo.get_by_id(candidate_relationship_id)
        if not cand:
            raise HTTPException(status_code=404, detail="Candidate relationship not found")
        return cand

    async def submit_candidate(
        self, data: CandidateRelationshipCreate
    ) -> CandidateSkillRelationship:
        if data.source_skill_id == data.target_skill_id:
            raise HTTPException(status_code=422, detail="Source and target skills must be different")

        await _ensure_active_endpoints(self.skill_repo, data.source_skill_id, data.target_skill_id)

        if data.source_id is not None and not await self.source_repo.get_by_id(data.source_id):
            raise HTTPException(status_code=404, detail=f"Knowledge source '{data.source_id}' not found")

        existing_canonical = await self.rel_repo.find_existing(
            data.source_skill_id, data.target_skill_id, data.proposed_relationship_type
        )
        if existing_canonical:
            raise HTTPException(
                status_code=409,
                detail="A canonical relationship of this type between these skills already exists",
            )

        inverse_canonical = await self.rel_repo.find_symmetric_or_inverse_conflict(
            data.source_skill_id, data.target_skill_id, data.proposed_relationship_type
        )
        if inverse_canonical:
            raise HTTPException(
                status_code=409,
                detail="An equivalent or inverse canonical relationship between these skills already exists",
            )

        blocking = await self.candidate_repo.get_blocking_prior_candidate(
            data.source_skill_id, data.target_skill_id, data.proposed_relationship_type
        )
        if blocking:
            if blocking.review_status == "PENDING":
                detail = (
                    "A pending candidate relationship already exists for this pair "
                    f"(ID: {blocking.candidate_relationship_id})"
                )
            elif blocking.review_status == "REJECTED":
                detail = (
                    "This candidate relationship pair was previously rejected and cannot be "
                    f"automatically resubmitted (ID: {blocking.candidate_relationship_id})"
                )
            else:
                detail = (
                    "This candidate relationship pair was previously assessed as NO_RELATION "
                    f"and cannot be automatically resubmitted (ID: {blocking.candidate_relationship_id})"
                )
            raise HTTPException(status_code=409, detail=detail)

        try:
            return await self.candidate_repo.create(data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Candidate relationship conflicts with an existing record")

    async def review_candidate(
        self,
        candidate_relationship_id: uuid.UUID,
        review_data: CandidateRelationshipReview,
        reviewer_id: uuid.UUID,
    ) -> CandidateSkillRelationship:
        candidate = await self.get_candidate(candidate_relationship_id)

        if candidate.review_status != "PENDING":
            raise HTTPException(
                status_code=409,
                detail=f"Candidate relationship has already been reviewed (current status: {candidate.review_status})",
            )

        norm_action = review_data.action.upper()
        if norm_action in ("ASSESS", "ASSESSED"):
            if review_data.assessment_outcome not in ("NO_RELATION", "INSUFFICIENT_EVIDENCE"):
                raise HTTPException(
                    status_code=422,
                    detail="ASSESS action requires assessment_outcome of 'NO_RELATION' or 'INSUFFICIENT_EVIDENCE'; use APPROVE for positive relationships",
                )
            return await self.candidate_repo.assess(
                candidate,
                assessment_outcome=review_data.assessment_outcome,
                review_note=review_data.review_note,
                evidence_description=review_data.evidence_description,
                evidence_url=review_data.evidence_url,
                reviewed_by=reviewer_id,
            )

        if norm_action in ("REJECT", "REJECTED"):
            return await self.candidate_repo.reject(
                candidate,
                review_note=review_data.review_note,
                reviewed_by=reviewer_id,
                assessment_outcome=review_data.assessment_outcome,
            )

        if norm_action in ("APPROVE", "APPROVED"):
            effective_source_id = (review_data.source_skill_id or candidate.source_skill_id).strip()
            effective_target_id = (review_data.target_skill_id or candidate.target_skill_id).strip()
            effective_rel_type = (review_data.relationship_type or candidate.proposed_relationship_type).strip()

            if effective_source_id == effective_target_id:
                raise HTTPException(status_code=422, detail="Source and target skills must be different")

            if effective_rel_type not in _ALLOWED_REL_TYPES:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid relationship type '{effective_rel_type}'. Allowed types: {', '.join(sorted(_ALLOWED_REL_TYPES))}",
                )

            await _ensure_active_endpoints(self.skill_repo, effective_source_id, effective_target_id)

            effective_evidence_desc = (
                review_data.evidence_description
                if review_data.evidence_description is not None
                else candidate.evidence_description
            )
            effective_evidence_url = (
                review_data.evidence_url
                if review_data.evidence_url is not None
                else candidate.evidence_url
            )
            effective_note = (
                effective_evidence_desc
                or review_data.review_note
                or candidate.review_note
            )
            if not effective_note or not str(effective_note).strip():
                raise HTTPException(
                    status_code=422,
                    detail="Evidence (evidence_description or review_note) is required when approving a canonical relationship",
                )

            existing_canonical = await self.rel_repo.find_existing(
                effective_source_id,
                effective_target_id,
                effective_rel_type,
            )
            if existing_canonical:
                raise HTTPException(
                    status_code=409,
                    detail="A canonical relationship of this type between these skills already exists",
                )

            inverse_canonical = await self.rel_repo.find_symmetric_or_inverse_conflict(
                effective_source_id,
                effective_target_id,
                effective_rel_type,
            )
            if inverse_canonical:
                raise HTTPException(
                    status_code=409,
                    detail="An equivalent or inverse canonical relationship between these skills already exists",
                )

            await _ensure_no_hierarchy_cycle(
                self.rel_repo, effective_source_id, effective_target_id, effective_rel_type
            )

            try:
                cand, canonical_rel = await self.candidate_repo.approve_and_create_canonical(
                    candidate=candidate,
                    source_skill_id=effective_source_id,
                    target_skill_id=effective_target_id,
                    relationship_type=effective_rel_type,
                    review_note=review_data.review_note,
                    evidence_description=effective_evidence_desc,
                    evidence_url=effective_evidence_url,
                    reviewed_by=reviewer_id,
                )
                setattr(cand, "canonical_relationship", canonical_rel)
                return cand
            except ConflictError:
                raise HTTPException(
                    status_code=409,
                    detail="Failed to approve candidate: canonical relationship conflicts with an existing record",
                )

        raise HTTPException(
            status_code=422,
            detail=f"Invalid review action '{review_data.action}'. Allowed actions: 'APPROVE', 'REJECT', 'ASSESS'",
        )


class DomainAssociationService:
    def __init__(
        self,
        assoc_repo: DomainAssociationRepository,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        domain_repo: DomainRepository,
    ):
        self.assoc_repo = assoc_repo
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.domain_repo = domain_repo

    async def list_skill_domains(self, skill_id: str) -> Sequence[Domain]:
        if not await self.skill_repo.get_by_id(skill_id):
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        return await self.assoc_repo.get_skill_domains(skill_id)

    async def associate_skill_domain(self, skill_id: str, domain_id: str) -> SkillDomain:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        if skill.status == "RETIRED":
            raise HTTPException(
                status_code=422,
                detail=f"Cannot associate domains with retired skill '{skill_id}'",
            )
        domain = await self.domain_repo.get_by_id(domain_id)
        if not domain:
            raise HTTPException(status_code=404, detail=f"Domain '{domain_id}' not found")
        if domain.status != "ACTIVE":
            raise HTTPException(
                status_code=422,
                detail=f"Domain '{domain_id}' is not ACTIVE (status: {domain.status})",
            )
        try:
            return await self.assoc_repo.add_skill_domain(skill_id, domain_id)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Skill-domain association conflict")

    async def remove_skill_domain(self, skill_id: str, domain_id: str) -> None:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail=f"Skill '{skill_id}' not found")
        assoc = await self.assoc_repo.get_skill_domain(skill_id, domain_id)
        if not assoc:
            raise HTTPException(
                status_code=404,
                detail=f"Association between skill '{skill_id}' and domain '{domain_id}' not found",
            )
        if skill.status == "ACTIVE":
            domain = await self.domain_repo.get_by_id(domain_id)
            if domain and domain.status == "ACTIVE":
                if await self.skill_repo.count_domains(skill_id, active_only=True) <= 1:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Cannot remove the last active domain from active skill '{skill_id}'",
                    )
        await self.assoc_repo.delete_skill_domain(assoc)
