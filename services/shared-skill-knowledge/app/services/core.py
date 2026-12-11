from typing import Sequence
from fastapi import HTTPException

from app.core.cache import TaxonomyCache
from app.core.text import normalize_name
from app.models.core import Domain, Skill, Role
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.base import ConflictError
from app.repositories.core import DomainRepository, SkillRepository, RoleRepository
from app.schemas.core import (
    DomainCreate,
    DomainUpdate,
    RoleOut,
    SkillCreate,
    SkillOut,
    SkillUpdate,
    RoleCreate,
    RoleUpdate,
)


class CoreService:
    def __init__(
        self,
        domain_repo: DomainRepository,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        taxonomy_cache: TaxonomyCache | None = None,
        skill_alias_repo: SkillAliasRepository | None = None,
        role_alias_repo: RoleAliasRepository | None = None,
    ):
        self.domain_repo = domain_repo
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.taxonomy_cache = taxonomy_cache
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo

    async def list_domains(self, status: str | None = None) -> Sequence[Domain]:
        return await self.domain_repo.get_all(status=status)

    async def get_domain(self, domain_id: str) -> Domain:
        domain = await self.domain_repo.get_by_id(domain_id)
        if not domain:
            raise HTTPException(status_code=404, detail="Domain not found")
        return domain

    async def create_domain(self, data: DomainCreate) -> Domain:
        if data.domain_id and await self.domain_repo.get_by_id(data.domain_id):
            raise HTTPException(status_code=409, detail="Domain ID already exists")
        if await self.domain_repo.get_by_code(data.code):
            raise HTTPException(status_code=409, detail="Domain code already exists")
        if await self.domain_repo.get_by_normalized_name(data.name):
            raise HTTPException(status_code=409, detail=f"Domain name '{data.name}' already exists")
        try:
            return await self.domain_repo.create(data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Domain ID or code already exists")

    async def update_domain(self, domain_id: str, data: DomainUpdate) -> Domain:
        domain = await self.get_domain(domain_id)
        if data.code is not None and data.code.upper() != domain.code.upper():
            existing_code = await self.domain_repo.get_by_code(data.code)
            if existing_code and existing_code.domain_id != domain.domain_id:
                raise HTTPException(status_code=409, detail="Domain code already exists")
        if data.name is not None:
            existing_name = await self.domain_repo.get_by_normalized_name(data.name, exclude_domain_id=domain_id)
            if existing_name:
                raise HTTPException(status_code=409, detail=f"Domain name '{data.name}' already exists")
        try:
            return await self.domain_repo.update(domain, data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Domain update conflicts with an existing record")

    async def retire_domain(self, domain_id: str) -> Domain:
        domain = await self.get_domain(domain_id)
        # Prevent retiring a domain still referenced by active roles or skills.
        active_roles, active_skills = await self.domain_repo.count_active_references(domain_id)
        if active_roles > 0 or active_skills > 0:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Cannot retire domain '{domain_id}': still referenced by "
                    f"{active_roles} active role(s) and {active_skills} active skill(s)"
                ),
            )
        return await self.domain_repo.retire(domain)

    async def list_skills(self, **filters) -> Sequence[Skill]:
        return await self.skill_repo.get_all(**filters)

    async def list_skill_merge_mappings(
        self,
        *,
        surviving_skill_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ):
        return await self.skill_repo.list_merge_mappings(
            surviving_skill_id=surviving_skill_id,
            limit=limit,
            offset=offset,
        )

    async def get_skill(self, skill_id: str) -> Skill | SkillOut:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        if skill.status == "RETIRED":
            mapping = await self.skill_repo.get_merge_target(skill_id)
            if mapping is not None:
                out = SkillOut.model_validate(skill)
                out.merged_into_skill_id = mapping.surviving_skill_id
                return out
        return skill

    async def _validate_active_skill_domains(self, domain_ids: Sequence[str]) -> None:
        if not domain_ids:
            return
        found = await self.domain_repo.get_by_ids(list(domain_ids))
        for did in domain_ids:
            dom = found.get(did)
            if dom is None:
                raise HTTPException(status_code=404, detail=f"Domain '{did}' not found")
            if dom.status != "ACTIVE":
                raise HTTPException(
                    status_code=422,
                    detail=f"Domain '{did}' is not ACTIVE (status: {dom.status})",
                )

    async def _ensure_no_verified_alias_collision(self, kind: str, norm_name: str, preferred_name: str) -> None:
        # Enforce mutual exclusion between canonical preferred names and verified aliases.
        if kind == "SKILL" and self.skill_alias_repo is not None:
            for alias in await self.skill_alias_repo.find_all_verified_by_normalized(norm_name):
                target = await self.skill_repo.get_by_id(alias.skill_id)
                if target and target.status == "ACTIVE":
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Canonical skill name '{preferred_name}' collides with existing verified alias "
                            f"on skill '{alias.skill_id}' ({target.preferred_name})"
                        ),
                    )
        elif kind == "ROLE" and self.role_alias_repo is not None:
            for alias in await self.role_alias_repo.find_all_verified_by_normalized(norm_name):
                target = await self.role_repo.get_by_id(alias.role_id)
                if target and target.status == "ACTIVE":
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Canonical role name '{preferred_name}' collides with existing verified alias "
                            f"on role '{alias.role_id}' ({target.preferred_name})"
                        ),
                    )

    async def create_skill(self, data: SkillCreate) -> Skill:
        if data.skill_id and await self.skill_repo.get_by_id(data.skill_id):
            raise HTTPException(status_code=409, detail="Skill ID already exists")
        if data.status == "ACTIVE" and not data.domain_ids:
            raise HTTPException(
                status_code=422,
                detail="Active canonical skills must be assigned at least one active domain",
            )
        await self._validate_active_skill_domains(data.domain_ids)

        norm = normalize_name(data.preferred_name)
        dup = await self.skill_repo.find_by_normalized_name(norm)
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"A canonical skill with normalized name '{data.preferred_name}' already exists (ID: {dup.skill_id})",
            )
        await self._ensure_no_verified_alias_collision("SKILL", norm, data.preferred_name)
        try:
            created = await self.skill_repo.create(data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Skill conflicts with an existing record")
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_skills()
        return created

    async def update_skill(self, skill_id: str, data: SkillUpdate) -> Skill:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        if skill.status == "RETIRED":
            raise HTTPException(status_code=409, detail="Retired canonical skill cannot be mutated")
        if data.status == "ACTIVE" and skill.status != "ACTIVE":
            if await self.skill_repo.count_domains(skill_id, active_only=True) == 0:
                raise HTTPException(
                    status_code=422,
                    detail="Cannot activate skill without at least one active domain assignment",
                )
        if data.preferred_name is not None:
            norm = normalize_name(data.preferred_name)
            dup = await self.skill_repo.find_by_normalized_name(norm, exclude_skill_id=skill_id)
            if dup:
                raise HTTPException(
                    status_code=409,
                    detail=f"A canonical skill with normalized name '{data.preferred_name}' already exists (ID: {dup.skill_id})",
                )
            await self._ensure_no_verified_alias_collision("SKILL", norm, data.preferred_name)
        try:
            updated = await self.skill_repo.update(skill, data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Skill update conflicts with an existing record")
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_skills()
        return updated

    async def retire_skill(self, skill_id: str) -> Skill:
        skill = await self.skill_repo.get_by_id(skill_id)
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        retired = await self.skill_repo.retire(skill)
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_skills()
        return retired

    async def list_roles(self, **filters) -> Sequence[Role]:
        return await self.role_repo.get_all(**filters)

    async def list_role_merge_mappings(
        self,
        *,
        surviving_role_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ):
        return await self.role_repo.list_merge_mappings(
            surviving_role_id=surviving_role_id,
            limit=limit,
            offset=offset,
        )

    async def get_role(self, role_id: str) -> Role | RoleOut:
        role = await self.role_repo.get_by_id(role_id)
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        if role.status == "RETIRED":
            mapping = await self.role_repo.get_merge_target(role_id)
            if mapping is not None:
                out = RoleOut.model_validate(role)
                out.merged_into_role_id = mapping.surviving_role_id
                return out
        return role

    async def _validate_role_domain(self, domain_id: str | None) -> None:
        if domain_id is None:
            return
        domain = await self.domain_repo.get_by_id(domain_id)
        if not domain:
            raise HTTPException(status_code=404, detail=f"Domain '{domain_id}' not found")
        if domain.status != "ACTIVE":
            raise HTTPException(
                status_code=422,
                detail=f"Domain '{domain_id}' is not ACTIVE (status: {domain.status})",
            )

    async def create_role(self, data: RoleCreate) -> Role:
        if data.role_id and await self.role_repo.get_by_id(data.role_id):
            raise HTTPException(status_code=409, detail="Role ID already exists")
        await self._validate_role_domain(data.domain_id)
        norm = normalize_name(data.preferred_name)
        dup = await self.role_repo.find_by_normalized_name(norm)
        if dup:
            raise HTTPException(
                status_code=409,
                detail=f"A canonical role with normalized name '{data.preferred_name}' already exists (ID: {dup.role_id})",
            )
        await self._ensure_no_verified_alias_collision("ROLE", norm, data.preferred_name)
        try:
            created = await self.role_repo.create(data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Role conflicts with an existing record")
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_roles()
        return created

    async def update_role(self, role_id: str, data: RoleUpdate) -> Role:
        role = await self.role_repo.get_by_id(role_id)
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        if role.status == "RETIRED":
            raise HTTPException(status_code=409, detail="Retired canonical role cannot be mutated")
        if "domain_id" in data.model_fields_set:
            await self._validate_role_domain(data.domain_id)
        if data.preferred_name is not None:
            norm = normalize_name(data.preferred_name)
            dup = await self.role_repo.find_by_normalized_name(norm, exclude_role_id=role_id)
            if dup:
                raise HTTPException(
                    status_code=409,
                    detail=f"A canonical role with normalized name '{data.preferred_name}' already exists (ID: {dup.role_id})",
                )
            await self._ensure_no_verified_alias_collision("ROLE", norm, data.preferred_name)
        try:
            updated = await self.role_repo.update(role, data)
        except ConflictError:
            raise HTTPException(status_code=409, detail="Role update conflicts with an existing record")
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_roles()
        return updated

    async def retire_role(self, role_id: str) -> Role:
        role = await self.role_repo.get_by_id(role_id)
        if not role:
            raise HTTPException(status_code=404, detail="Role not found")
        retired = await self.role_repo.retire(role)
        if self.taxonomy_cache is not None:
            self.taxonomy_cache.invalidate_roles()
        return retired
