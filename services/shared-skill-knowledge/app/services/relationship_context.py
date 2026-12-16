from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.aliases import SkillAlias
from app.models.core import Domain, Skill
from app.models.relationships import CandidateSkillRelationship, SkillDomain, SkillRelationship


def _truncate(value: str | None, max_len: int = 200) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


class RelationshipContextRetriever:
    """Read-only retriever of active canonical skill and verified relationship context."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def _load_active_skill_summary(self, skill_id: str) -> dict[str, Any] | None:
        skill = await self.session.get(Skill, skill_id)
        if skill is None or skill.status != "ACTIVE":
            return None

        dom_stmt = (
            select(Domain.domain_id, Domain.name)
            .join(SkillDomain, SkillDomain.domain_id == Domain.domain_id)
            .where(SkillDomain.skill_id == skill_id, Domain.status == "ACTIVE")
            .order_by(Domain.domain_id)
        )
        dom_rows = (await self.session.execute(dom_stmt)).all()

        alias_stmt = (
            select(SkillAlias.alias_text)
            .where(
                SkillAlias.skill_id == skill_id,
                SkillAlias.verification_status == "VERIFIED",
            )
            .order_by(SkillAlias.alias_text)
            .limit(10)
        )
        aliases = [row[0] for row in (await self.session.execute(alias_stmt)).all()]

        return {
            "skill_id": skill.skill_id,
            "preferred_name": skill.preferred_name,
            "skill_type": skill.skill_type,
            "skill_nature": skill.skill_nature,
            "description": _truncate(skill.description, max_len=240),
            "domains": [{"domain_id": d_id, "name": d_name} for d_id, d_name in dom_rows],
            "verified_aliases": aliases,
        }

    async def retrieve_context(
        self,
        candidate: CandidateSkillRelationship,
        *,
        top_k: int = 5,
    ) -> dict[str, Any]:
        """Gather active canonical skill profiles, direct edges, and bounded neighbours."""
        source_summary = await self._load_active_skill_summary(candidate.source_skill_id)
        target_summary = await self._load_active_skill_summary(candidate.target_skill_id)

        # Retrieve verified direct relationships between the two skills in either direction.
        direct_stmt = (
            select(SkillRelationship)
            .where(
                SkillRelationship.verification_status == "VERIFIED",
                or_(
                    (SkillRelationship.source_skill_id == candidate.source_skill_id)
                    & (SkillRelationship.target_skill_id == candidate.target_skill_id),
                    (SkillRelationship.source_skill_id == candidate.target_skill_id)
                    & (SkillRelationship.target_skill_id == candidate.source_skill_id),
                ),
            )
            .order_by(SkillRelationship.created_at.desc())
        )
        direct_rows = (await self.session.execute(direct_stmt)).scalars().all()
        direct_relationships = [
            {
                "source_skill_id": rel.source_skill_id,
                "target_skill_id": rel.target_skill_id,
                "relationship_type": rel.relationship_type,
                "verification_status": rel.verification_status,
            }
            for rel in direct_rows
        ]

        # Retrieve bounded verified neighbouring relationships involving active skills only.
        neighbour_stmt = (
            select(SkillRelationship)
            .where(
                SkillRelationship.verification_status == "VERIFIED",
                or_(
                    SkillRelationship.source_skill_id.in_(
                        [candidate.source_skill_id, candidate.target_skill_id]
                    ),
                    SkillRelationship.target_skill_id.in_(
                        [candidate.source_skill_id, candidate.target_skill_id]
                    ),
                ),
            )
            .order_by(SkillRelationship.created_at.desc())
            .limit(max(1, top_k) * 3)
        )
        neighbour_rows = (await self.session.execute(neighbour_stmt)).scalars().all()

        neighbour_ids = {
            sid
            for rel in neighbour_rows
            for sid in (rel.source_skill_id, rel.target_skill_id)
            if sid not in (candidate.source_skill_id, candidate.target_skill_id)
        }
        active_neighbour_names: dict[str, str] = {}
        if neighbour_ids:
            active_rows = (
                await self.session.execute(
                    select(Skill.skill_id, Skill.preferred_name).where(
                        Skill.skill_id.in_(neighbour_ids),
                        Skill.status == "ACTIVE",
                    )
                )
            ).all()
            active_neighbour_names = {sid: name for sid, name in active_rows}

        neighbour_relationships: list[dict[str, str]] = []
        for rel in neighbour_rows:
            is_direct = (
                rel.source_skill_id in (candidate.source_skill_id, candidate.target_skill_id)
                and rel.target_skill_id in (candidate.source_skill_id, candidate.target_skill_id)
            )
            if is_direct:
                continue
            other_id = (
                rel.target_skill_id
                if rel.source_skill_id in (candidate.source_skill_id, candidate.target_skill_id)
                else rel.source_skill_id
            )
            if other_id not in active_neighbour_names:
                continue
            neighbour_relationships.append(
                {
                    "source_skill_id": rel.source_skill_id,
                    "target_skill_id": rel.target_skill_id,
                    "relationship_type": rel.relationship_type,
                    "neighbour_skill_name": active_neighbour_names[other_id],
                }
            )
            if len(neighbour_relationships) >= max(1, top_k):
                break

        return {
            "source_skill": source_summary,
            "target_skill": target_summary,
            "existing_direct_relationships": direct_relationships,
            "neighbour_relationships": neighbour_relationships,
        }
