from __future__ import annotations

import math
from typing import Any

from rapidfuzz import fuzz

from app.config.settings import Settings, get_settings
from app.core.text import construct_embedding_text, normalize_name
from app.models.candidates import CandidateEntity
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.core import DomainRepository, RoleRepository, SkillRepository
from app.repositories.embeddings import SkillEmbeddingRepository
from app.schemas.normalization import BulkNormalizeRequest
from app.services.embedding_generation import EmbeddingModelProtocol, validate_embedding_vector
from app.services.normalization import NormalizationService


def _truncate(value: str | None, max_len: int = 160) -> str | None:
    if not value:
        return None
    cleaned = " ".join(value.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    sim = dot / (norm_a * norm_b)
    return max(0.0, min(1.0, float(sim)))


class CandidateContextRetriever:
    """Retrieves a small, ranked set of active canonical entities for a candidate."""

    def __init__(
        self,
        *,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        skill_alias_repo: SkillAliasRepository,
        role_alias_repo: RoleAliasRepository,
        normalization_service: NormalizationService,
        embedding_repo: SkillEmbeddingRepository,
        domain_repo: DomainRepository,
        embedding_model: EmbeddingModelProtocol | None = None,
        settings: Settings | None = None,
    ):
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo
        self.normalization_service = normalization_service
        self.embedding_repo = embedding_repo
        self.domain_repo = domain_repo
        self.embedding_model = embedding_model
        self.settings = settings or get_settings()

    async def get_active_domains_summary(self) -> list[dict[str, str]]:
        domains = await self.domain_repo.get_all(status="ACTIVE")
        return [{"domain_id": d.domain_id, "name": d.name} for d in domains]

    async def retrieve_context(
        self,
        candidate: CandidateEntity,
        *,
        top_k: int | None = None,
    ) -> list[dict[str, Any]]:
        limit = top_k or self.settings.candidate_analysis_top_k_context
        if candidate.entity_type == "SKILL":
            return await self._retrieve_skill_context(candidate, top_k=limit)
        return await self._retrieve_role_context(candidate, top_k=limit)

    def _encode_candidate_text(self, candidate: CandidateEntity) -> list[float] | None:
        if self.embedding_model is None:
            return None
        query_text = construct_embedding_text(candidate.submitted_name, candidate.description)
        if not query_text:
            return None
        encoded = self.embedding_model.encode([query_text], normalize_embeddings=True, show_progress_bar=False)
        first = encoded[0] if encoded is not None and len(encoded) > 0 else None
        if first is None:
            return None
        return validate_embedding_vector(first, expected_dim=self.settings.embedding_dimension)

    async def _retrieve_skill_context(self, candidate: CandidateEntity, *, top_k: int) -> list[dict[str, Any]]:
        scores: dict[str, tuple[float, str]] = {}

        norm_resp = await self.normalization_service.normalize_skills(
            BulkNormalizeRequest(items=[candidate.submitted_name])
        )
        if norm_resp.results:
            item = norm_resp.results[0]
            if item.canonical_id:
                scores[item.canonical_id] = (1.0, item.matching_method or "EXACT")
            for s in item.suggestions:
                prev = scores.get(s.canonical_id)
                s_score = max(0.0, min(1.0, float(s.score)))
                if prev is None or s_score > prev[0]:
                    scores[s.canonical_id] = (s_score, item.matching_method or "FUZZY_SUGGESTION")

        search_terms = [candidate.submitted_name.strip()]
        tokens = [t for t in normalize_name(candidate.submitted_name).split() if len(t) >= 3]
        search_terms.extend(tokens[:3])
        for term in dict.fromkeys(search_terms):
            if not term:
                continue
            for skill in await self.skill_repo.get_all(status="ACTIVE", search=term, limit=15):
                lex_score = round(
                    fuzz.WRatio(normalize_name(candidate.submitted_name), normalize_name(skill.preferred_name)) / 100.0,
                    4,
                )
                prev = scores.get(skill.skill_id)
                if prev is None or lex_score > prev[0]:
                    scores[skill.skill_id] = (lex_score, "LEXICAL_SEARCH")

        # Semantic similarity using pre-existing SkillEmbedding rows (read-only; never generates embeddings).
        query_vec = self._encode_candidate_text(candidate)
        if query_vec is not None:
            stored_embeddings = await self.embedding_repo.get_all(
                limit=500,
                offset=0,
                embedding_model=self.settings.embedding_model,
            )
            for emb in stored_embeddings:
                if emb.embedding_dimension != self.settings.embedding_dimension:
                    continue
                sim = round(_cosine_similarity(query_vec, emb.embedding), 4)
                if sim >= 0.45:
                    prev = scores.get(emb.skill_id)
                    if prev is None or sim > prev[0]:
                        scores[emb.skill_id] = (sim, "SEMANTIC_EMBEDDING")

        ranked: list[dict[str, Any]] = []
        for skill_id, (score, match_source) in sorted(
            scores.items(), key=lambda kv: (-kv[1][0], kv[0])
        ):
            skill = await self.skill_repo.get_by_id(skill_id)
            if skill is None or skill.status != "ACTIVE":
                continue
            ranked.append(
                {
                    "canonical_id": skill.skill_id,
                    "preferred_name": skill.preferred_name,
                    "skill_type": skill.skill_type,
                    "description": _truncate(skill.description),
                    "score": round(float(score), 4),
                    "match_source": match_source,
                }
            )
            if len(ranked) >= top_k:
                break
        return ranked

    async def _retrieve_role_context(self, candidate: CandidateEntity, *, top_k: int) -> list[dict[str, Any]]:
        scores: dict[str, tuple[float, str]] = {}

        norm_resp = await self.normalization_service.normalize_roles(
            BulkNormalizeRequest(items=[candidate.submitted_name])
        )
        if norm_resp.results:
            item = norm_resp.results[0]
            if item.canonical_id:
                scores[item.canonical_id] = (1.0, item.matching_method or "EXACT")
            for s in item.suggestions:
                prev = scores.get(s.canonical_id)
                s_score = max(0.0, min(1.0, float(s.score)))
                if prev is None or s_score > prev[0]:
                    scores[s.canonical_id] = (s_score, item.matching_method or "FUZZY_SUGGESTION")

        cand_norm = normalize_name(candidate.submitted_name)
        search_terms = [candidate.submitted_name.strip()]
        tokens = [t for t in cand_norm.split() if len(t) >= 3]
        search_terms.extend(tokens[:3])
        for term in dict.fromkeys(search_terms):
            if not term:
                continue
            for role in await self.role_repo.get_all(status="ACTIVE", search=term, limit=15):
                lex_score = round(fuzz.WRatio(cand_norm, normalize_name(role.preferred_name)) / 100.0, 4)
                prev = scores.get(role.role_id)
                if prev is None or lex_score > prev[0]:
                    scores[role.role_id] = (lex_score, "LEXICAL_SEARCH")

            for alias in await self.role_alias_repo.get_all(verification_status="VERIFIED", search=term, limit=15):
                alias_score = round(fuzz.WRatio(cand_norm, alias.normalized_alias) / 100.0, 4)
                prev = scores.get(alias.role_id)
                if prev is None or alias_score > prev[0]:
                    scores[alias.role_id] = (alias_score, "ROLE_ALIAS_SEARCH")

        ranked: list[dict[str, Any]] = []
        for role_id, (score, match_source) in sorted(
            scores.items(), key=lambda kv: (-kv[1][0], kv[0])
        ):
            role = await self.role_repo.get_by_id(role_id)
            if role is None or role.status != "ACTIVE":
                continue
            ranked.append(
                {
                    "canonical_id": role.role_id,
                    "preferred_name": role.preferred_name,
                    "domain_id": role.domain_id,
                    "description": _truncate(role.description),
                    "score": round(float(score), 4),
                    "match_source": match_source,
                }
            )
            if len(ranked) >= top_k:
                break
        return ranked
