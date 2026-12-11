from datetime import datetime, timezone
from typing import Sequence
from sqlalchemy import select, func, or_, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.core.text import compute_skill_embedding_hash, normalize_name
from app.models.core import Domain, Skill, Role, SkillMergeMapping, RoleMergeMapping
from app.models.embeddings import SkillEmbedding, SkillEmbeddingStatus
from app.models.relationships import SkillDomain
from app.repositories.base import ConflictError, commit_or_conflict, generate_prefixed_sequence_id
from app.schemas.core import DomainCreate, DomainUpdate, SkillCreate, SkillUpdate, RoleCreate, RoleUpdate


class DomainRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all(self, status: str | None = None) -> Sequence[Domain]:
        stmt = select(Domain)
        if status:
            stmt = stmt.where(Domain.status == status)
        stmt = stmt.order_by(Domain.domain_id)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def get_by_id(self, domain_id: str) -> Domain | None:
        return await self.session.get(Domain, domain_id)

    async def get_by_ids(self, domain_ids: Sequence[str]) -> dict[str, Domain]:
        if not domain_ids:
            return {}
        stmt = select(Domain).where(Domain.domain_id.in_(domain_ids))
        result = await self.session.execute(stmt)
        return {d.domain_id: d for d in result.scalars().all()}

    async def get_by_code(self, code: str) -> Domain | None:
        result = await self.session.execute(select(Domain).where(func.upper(Domain.code) == code.strip().upper()))
        return result.scalars().first()

    async def get_by_normalized_name(self, name: str, *, exclude_domain_id: str | None = None) -> Domain | None:
        target_norm = normalize_name(name)
        for dom in await self.get_all():
            if exclude_domain_id and dom.domain_id == exclude_domain_id:
                continue
            if normalize_name(dom.name) == target_norm:
                return dom
        return None

    async def count_active_references(self, domain_id: str) -> tuple[int, int]:
        active_roles = (
            await self.session.execute(
                select(func.count(Role.role_id)).where(
                    Role.domain_id == domain_id,
                    Role.status == "ACTIVE",
                )
            )
        ).scalar_one()
        active_skills = (
            await self.session.execute(
                select(func.count(SkillDomain.skill_id))
                .join(Skill, Skill.skill_id == SkillDomain.skill_id)
                .where(
                    SkillDomain.domain_id == domain_id,
                    Skill.status == "ACTIVE",
                )
            )
        ).scalar_one()
        return int(active_roles), int(active_skills)

    async def create(self, data: DomainCreate) -> Domain:
        domain_dict = data.model_dump()
        if not domain_dict.get("domain_id"):
            code_clean = data.code.strip().upper().replace(" ", "-")
            domain_dict["domain_id"] = f"DOM-{code_clean}"
        return await commit_or_conflict(self.session, Domain(**domain_dict))

    async def update(self, domain: Domain, data: DomainUpdate) -> Domain:
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(domain, field, value)
        return await commit_or_conflict(self.session, domain, refresh_targets=(domain,))

    async def retire(self, domain: Domain) -> Domain:
        domain.status = "RETIRED"
        return await commit_or_conflict(self.session, domain, refresh_targets=(domain,))


class SkillRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        skill_type: str | None = None,
        skill_nature: str | None = None,
        domain_id: str | None = None,
        search: str | None = None,
    ) -> Sequence[Skill]:
        stmt = select(Skill)
        if status:
            stmt = stmt.where(Skill.status == status)
        if skill_type:
            stmt = stmt.where(Skill.skill_type == skill_type)
        if skill_nature:
            stmt = stmt.where(Skill.skill_nature == skill_nature)
        if domain_id:
            stmt = stmt.where(
                Skill.skill_id.in_(select(SkillDomain.skill_id).where(SkillDomain.domain_id == domain_id))
            )
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Skill.preferred_name).like(term),
                    func.lower(Skill.skill_id).like(term),
                )
            )
        stmt = stmt.order_by(Skill.skill_id).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_id_name_pairs(self, *, active_only: bool = False) -> list[tuple[str, str]]:
        stmt = select(Skill.skill_id, Skill.preferred_name)
        if active_only:
            stmt = stmt.where(Skill.status == "ACTIVE")
        stmt = stmt.order_by(Skill.skill_id)
        result = await self.session.execute(stmt)
        return [(sid, name) for sid, name in result.all()]

    async def find_by_normalized_name(
        self,
        normalized_target: str,
        exclude_skill_id: str | None = None,
        *,
        active_only: bool = False,
    ) -> Skill | None:
        for sid, preferred_name in await self.list_id_name_pairs(active_only=active_only):
            if exclude_skill_id and sid == exclude_skill_id:
                continue
            if normalize_name(preferred_name) == normalized_target:
                return await self.get_by_id(sid)
        return None

    async def get_preferred_names_by_ids(self, skill_ids: set[str]) -> dict[str, str]:
        if not skill_ids:
            return {}
        stmt = select(Skill.skill_id, Skill.preferred_name).where(Skill.skill_id.in_(skill_ids))
        result = await self.session.execute(stmt)
        return {sid: name for sid, name in result.all()}

    async def get_by_id(self, skill_id: str) -> Skill | None:
        return await self.session.get(Skill, skill_id)

    async def stage_create(
        self,
        *,
        preferred_name: str,
        description: str | None,
        skill_type: str,
        skill_nature: str | None,
    ) -> Skill:
        # Serialize canonical SK-* sequence allocation in PostgreSQL without premature commit.
        bind = self.session.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                {"lock_key": "ssks_skill_id_seq"},
            )
        skill_id = await generate_prefixed_sequence_id(
            self.session, Skill.skill_id, "SK-", sequence_name="seq_skill_id"
        )
        skill = Skill(
            skill_id=skill_id,
            preferred_name=preferred_name,
            description=description,
            skill_type=skill_type,
            skill_nature=skill_nature,
            status="ACTIVE",
        )
        self.session.add(skill)
        settings = get_settings()
        expected_hash = compute_skill_embedding_hash(preferred_name, description)
        self.session.add(
            SkillEmbeddingStatus(
                skill_id=skill_id,
                embedding_model=settings.embedding_model,
                model_revision=settings.embedding_revision,
                sync_status="PENDING",
                expected_text_hash=expected_hash,
            )
        )
        await self.session.flush()
        return skill

    async def create(self, data: SkillCreate) -> Skill:
        payload = data.model_dump(exclude={"domain_ids"})
        domain_ids = list(data.domain_ids)
        settings = get_settings()
        expected_hash = compute_skill_embedding_hash(data.preferred_name, data.description)

        async def _persist(skill_id_val: str) -> Skill:
            skill_obj = Skill(**{**payload, "skill_id": skill_id_val})
            status_val = "NOT_REQUIRED" if skill_obj.status == "RETIRED" else "PENDING"
            objs: list[object] = [
                skill_obj,
                SkillEmbeddingStatus(
                    skill_id=skill_id_val,
                    embedding_model=settings.embedding_model,
                    model_revision=settings.embedding_revision,
                    sync_status=status_val,
                    expected_text_hash=expected_hash,
                ),
            ]
            for dom_id in domain_ids:
                objs.append(SkillDomain(skill_id=skill_id_val, domain_id=dom_id))
            await commit_or_conflict(self.session, *objs, refresh_targets=(skill_obj,))
            return skill_obj

        if data.skill_id and data.skill_id.strip():
            return await _persist(data.skill_id.strip())

        for attempt in range(10):
            candidate_id = await generate_prefixed_sequence_id(
                self.session,
                Skill.skill_id,
                "SK-",
                offset=attempt,
                sequence_name="seq_skill_id",
            )
            try:
                return await _persist(candidate_id)
            except ConflictError:
                if attempt == 9:
                    raise ConflictError("Could not safely generate unique skill ID after retries")
                continue
        raise ConflictError("Could not safely generate unique skill ID after retries")

    async def count_domains(self, skill_id: str, *, active_only: bool = True) -> int:
        stmt = (
            select(func.count(SkillDomain.domain_id))
            .join(Domain, Domain.domain_id == SkillDomain.domain_id)
            .where(SkillDomain.skill_id == skill_id)
        )
        if active_only:
            stmt = stmt.where(Domain.status == "ACTIVE")
        return int((await self.session.execute(stmt)).scalar_one())

    async def get_merge_target(self, retired_skill_id: str) -> SkillMergeMapping | None:
        stmt = select(SkillMergeMapping).where(SkillMergeMapping.retired_skill_id == retired_skill_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_merge_mappings(
        self,
        *,
        surviving_skill_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> Sequence[SkillMergeMapping]:
        stmt = select(SkillMergeMapping)
        if surviving_skill_id:
            stmt = stmt.where(SkillMergeMapping.surviving_skill_id == surviving_skill_id)
        stmt = stmt.order_by(SkillMergeMapping.retired_skill_id).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def _upsert_embedding_sync(
        self,
        skill_id: str,
        sync_status: str,
        *,
        expected_text_hash: str | None = None,
        reset_retry: bool = True,
    ) -> SkillEmbeddingStatus:
        settings = get_settings()
        existing = await self.session.get(
            SkillEmbeddingStatus, (skill_id, settings.embedding_model)
        )
        now = datetime.now(timezone.utc)
        if existing is None:
            existing = SkillEmbeddingStatus(
                skill_id=skill_id,
                embedding_model=settings.embedding_model,
                model_revision=settings.embedding_revision,
                sync_status=sync_status,
                expected_text_hash=expected_text_hash,
                requested_at=now,
            )
        else:
            existing.model_revision = settings.embedding_revision
            existing.sync_status = sync_status
            if expected_text_hash is not None:
                existing.expected_text_hash = expected_text_hash
            existing.requested_at = now
            if reset_retry:
                existing.retry_count = 0
                existing.next_retry_at = None
                existing.last_error = None
                existing.locked_until = None
                existing.locked_by = None
        return existing

    async def update(self, skill: Skill, data: SkillUpdate) -> Skill:
        settings = get_settings()
        prev_status = skill.status
        prev_hash = compute_skill_embedding_hash(skill.preferred_name, skill.description)

        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(skill, field, value)
        skill.updated_at = datetime.now(timezone.utc)

        new_hash = compute_skill_embedding_hash(skill.preferred_name, skill.description)
        hash_changed = new_hash != prev_hash
        reactivated = prev_status == "INACTIVE" and skill.status == "ACTIVE"

        extra_objs: list[object] = [skill]
        if skill.status == "RETIRED":
            extra_objs.append(
                await self._upsert_embedding_sync(
                    skill.skill_id,
                    "NOT_REQUIRED",
                    expected_text_hash=new_hash,
                    reset_retry=True,
                )
            )
        elif hash_changed:
            existing_emb = await self.session.get(
                SkillEmbedding, (skill.skill_id, settings.embedding_model)
            )
            next_sync = "STALE" if existing_emb is not None else "PENDING"
            extra_objs.append(
                await self._upsert_embedding_sync(
                    skill.skill_id,
                    next_sync,
                    expected_text_hash=new_hash,
                    reset_retry=True,
                )
            )
        elif reactivated:
            existing_emb = await self.session.get(
                SkillEmbedding, (skill.skill_id, settings.embedding_model)
            )
            existing_status = await self.session.get(
                SkillEmbeddingStatus, (skill.skill_id, settings.embedding_model)
            )
            if (
                existing_emb is not None
                and existing_emb.embedding_text_hash == new_hash
                and existing_emb.model_revision == settings.embedding_revision
                and (existing_status is None or existing_status.sync_status == "READY")
            ):
                if existing_status is None:
                    extra_objs.append(
                        await self._upsert_embedding_sync(
                            skill.skill_id,
                            "READY",
                            expected_text_hash=new_hash,
                            reset_retry=True,
                        )
                    )
            else:
                next_sync = "STALE" if existing_emb is not None else "PENDING"
                extra_objs.append(
                    await self._upsert_embedding_sync(
                        skill.skill_id,
                        next_sync,
                        expected_text_hash=new_hash,
                        reset_retry=True,
                    )
                )

        await commit_or_conflict(self.session, *extra_objs, refresh_targets=(skill,))
        return skill

    async def retire(self, skill: Skill) -> Skill:
        skill.status = "RETIRED"
        skill.updated_at = datetime.now(timezone.utc)
        expected_hash = compute_skill_embedding_hash(skill.preferred_name, skill.description)
        status_row = await self._upsert_embedding_sync(
            skill.skill_id,
            "NOT_REQUIRED",
            expected_text_hash=expected_hash,
            reset_retry=True,
        )
        await commit_or_conflict(self.session, skill, status_row, refresh_targets=(skill,))
        return skill


class RoleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
        status: str | None = None,
        domain_id: str | None = None,
        search: str | None = None,
    ) -> Sequence[Role]:
        stmt = select(Role)
        if status:
            stmt = stmt.where(Role.status == status)
        if domain_id:
            stmt = stmt.where(Role.domain_id == domain_id)
        if search and search.strip():
            term = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(Role.preferred_name).like(term),
                    func.lower(Role.role_id).like(term),
                )
            )
        stmt = stmt.order_by(Role.role_id).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def list_id_name_pairs(self, *, active_only: bool = False) -> list[tuple[str, str]]:
        stmt = select(Role.role_id, Role.preferred_name)
        if active_only:
            stmt = stmt.where(Role.status == "ACTIVE")
        stmt = stmt.order_by(Role.role_id)
        result = await self.session.execute(stmt)
        return [(rid, name) for rid, name in result.all()]

    async def find_by_normalized_name(
        self,
        normalized_target: str,
        exclude_role_id: str | None = None,
        *,
        active_only: bool = False,
    ) -> Role | None:
        for rid, preferred_name in await self.list_id_name_pairs(active_only=active_only):
            if exclude_role_id and rid == exclude_role_id:
                continue
            if normalize_name(preferred_name) == normalized_target:
                return await self.get_by_id(rid)
        return None

    async def get_preferred_names_by_ids(self, role_ids: set[str]) -> dict[str, str]:
        if not role_ids:
            return {}
        stmt = select(Role.role_id, Role.preferred_name).where(Role.role_id.in_(role_ids))
        result = await self.session.execute(stmt)
        return {rid: name for rid, name in result.all()}

    async def get_by_id(self, role_id: str) -> Role | None:
        return await self.session.get(Role, role_id)

    async def stage_create(
        self,
        *,
        preferred_name: str,
        description: str | None,
        domain_id: str | None = None,
    ) -> Role:
        # Serialize canonical RL-* sequence allocation in PostgreSQL without premature commit.
        bind = self.session.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            await self.session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:lock_key))"),
                {"lock_key": "ssks_role_id_seq"},
            )
        role_id = await generate_prefixed_sequence_id(
            self.session, Role.role_id, "RL-", sequence_name="seq_role_id"
        )
        role = Role(
            role_id=role_id,
            preferred_name=preferred_name,
            description=description,
            domain_id=domain_id,
            status="ACTIVE",
        )
        self.session.add(role)
        await self.session.flush()
        return role

    async def get_merge_target(self, retired_role_id: str) -> RoleMergeMapping | None:
        stmt = select(RoleMergeMapping).where(RoleMergeMapping.retired_role_id == retired_role_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def list_merge_mappings(
        self,
        *,
        surviving_role_id: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> Sequence[RoleMergeMapping]:
        stmt = select(RoleMergeMapping)
        if surviving_role_id:
            stmt = stmt.where(RoleMergeMapping.surviving_role_id == surviving_role_id)
        stmt = stmt.order_by(RoleMergeMapping.retired_role_id).limit(limit).offset(offset)
        result = await self.session.execute(stmt)
        return result.scalars().all()

    async def create(self, data: RoleCreate) -> Role:
        if data.role_id and data.role_id.strip():
            return await commit_or_conflict(self.session, Role(**data.model_dump()))

        for attempt in range(10):
            candidate_id = await generate_prefixed_sequence_id(
                self.session, Role.role_id, "RL-", offset=attempt, sequence_name="seq_role_id"
            )
            role_dict = data.model_dump()
            role_dict["role_id"] = candidate_id
            try:
                return await commit_or_conflict(self.session, Role(**role_dict))
            except ConflictError:
                if attempt == 9:
                    raise ConflictError("Could not safely generate unique role ID after retries")
                continue
        raise ConflictError("Could not safely generate unique role ID after retries")

    async def update(self, role: Role, data: RoleUpdate) -> Role:
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(role, field, value)
        role.updated_at = datetime.now(timezone.utc)
        return await commit_or_conflict(self.session, role, refresh_targets=(role,))

    async def retire(self, role: Role) -> Role:
        role.status = "RETIRED"
        role.updated_at = datetime.now(timezone.utc)
        return await commit_or_conflict(self.session, role, refresh_targets=(role,))
