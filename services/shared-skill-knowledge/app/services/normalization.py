from difflib import SequenceMatcher
import logging

from app.core.text import normalize_name
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.core import RoleRepository, SkillRepository
from app.schemas.normalization import (
    BulkNormalizeRequest,
    BulkNormalizeResponse,
    NormalizeResultItem,
    SuggestedMatch,
)

logger = logging.getLogger(__name__)


class NormalizationService:
    def __init__(
        self,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        skill_alias_repo: SkillAliasRepository,
        role_alias_repo: RoleAliasRepository,
    ):
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo

    async def normalize_skills(self, request: BulkNormalizeRequest) -> BulkNormalizeResponse:
        return await self._normalize_entities(
            items=request.items,
            entity_repo=self.skill_repo,
            alias_repo=self.skill_alias_repo,
            id_attr="skill_id",
        )

    async def normalize_roles(self, request: BulkNormalizeRequest) -> BulkNormalizeResponse:
        return await self._normalize_entities(
            items=request.items,
            entity_repo=self.role_repo,
            alias_repo=self.role_alias_repo,
            id_attr="role_id",
        )

    async def _normalize_entities(
        self,
        items: list[str],
        entity_repo,
        alias_repo,
        id_attr: str,
    ) -> BulkNormalizeResponse:
        id_name_pairs = await entity_repo.list_id_name_pairs(active_only=True)
        canonical_by_id = {cid: cname for cid, cname in id_name_pairs}
        canonical_matches_by_norm: dict[str, list[tuple[str, str]]] = {}
        for cid, cname in id_name_pairs:
            canonical_matches_by_norm.setdefault(normalize_name(cname), []).append((cid, cname))

        unique_inputs = list(dict.fromkeys(items))
        norm_map = {item: normalize_name(item) for item in unique_inputs}
        query_norms = {norm for norm in norm_map.values() if norm}

        # Query aliases for all normalized inputs so canonical-vs-alias collisions are detected.
        alias_targets_by_norm: dict[str, dict[str, str]] = {}
        if query_norms:
            verified_aliases = await alias_repo.get_verified_by_normalized_aliases(query_norms)
            for alias in verified_aliases:
                target_id = getattr(alias, id_attr)
                target_name = canonical_by_id.get(target_id)
                if target_name:
                    alias_targets_by_norm.setdefault(alias.normalized_alias, {})[target_id] = target_name

        cached_results: dict[str, NormalizeResultItem] = {}
        canonical_norms = [
            (c_norm, cid, cname)
            for c_norm, pairs in canonical_matches_by_norm.items()
            for cid, cname in pairs
        ]

        for item in unique_inputs:
            norm = norm_map[item]
            canon_matches = canonical_matches_by_norm.get(norm, [])
            alias_targets = alias_targets_by_norm.get(norm, {})

            if canon_matches:
                # Refuse automatic resolution if multiple canonical entities or an alias on another entity collides.
                colliding_alias_ids = [aid for aid in alias_targets if aid != canon_matches[0][0]]
                if len(canon_matches) > 1 or colliding_alias_ids:
                    combined = dict(canon_matches)
                    combined.update(alias_targets)
                    ordered = sorted(combined.items(), key=lambda pair: pair[0])
                    logger.warning(
                        "Normalization collision on %s for %r (normalized=%r): targets=%s",
                        id_attr,
                        item,
                        norm,
                        [cid for cid, _ in ordered],
                    )
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="SUGGESTED",
                        canonical_id=None,
                        preferred_name=None,
                        matching_method="FUZZY_SUGGESTION",
                        suggestions=[
                            SuggestedMatch(canonical_id=cid, preferred_name=cname, score=1.0)
                            for cid, cname in ordered[:3]
                        ],
                    )
                else:
                    cid, cname = canon_matches[0]
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="MATCHED",
                        canonical_id=cid,
                        preferred_name=cname,
                        matching_method="CANONICAL_NAME",
                        suggestions=[],
                    )
            elif alias_targets:
                if len(alias_targets) > 1:
                    ordered = sorted(alias_targets.items(), key=lambda pair: pair[0])
                    logger.warning(
                        "Verified alias collision on %s for %r (normalized=%r): targets=%s",
                        id_attr,
                        item,
                        norm,
                        [cid for cid, _ in ordered],
                    )
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="SUGGESTED",
                        canonical_id=None,
                        preferred_name=None,
                        matching_method="FUZZY_SUGGESTION",
                        suggestions=[
                            SuggestedMatch(canonical_id=cid, preferred_name=cname, score=1.0)
                            for cid, cname in ordered[:3]
                        ],
                    )
                else:
                    cid, cname = next(iter(alias_targets.items()))
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="MATCHED",
                        canonical_id=cid,
                        preferred_name=cname,
                        matching_method="VERIFIED_ALIAS",
                        suggestions=[],
                    )
            else:
                suggestions: list[SuggestedMatch] = []
                for c_norm, cid, cname in canonical_norms:
                    score = SequenceMatcher(None, norm, c_norm).ratio()
                    if score >= 0.80:
                        suggestions.append(
                            SuggestedMatch(
                                canonical_id=cid,
                                preferred_name=cname,
                                score=round(score, 4),
                            )
                        )
                suggestions.sort(key=lambda s: (-s.score, s.canonical_id))
                top_suggestions = suggestions[:3]

                if top_suggestions:
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="SUGGESTED",
                        canonical_id=None,
                        preferred_name=None,
                        matching_method="FUZZY_SUGGESTION",
                        suggestions=top_suggestions,
                    )
                else:
                    cached_results[item] = NormalizeResultItem(
                        input_name=item,
                        status="UNMATCHED",
                        canonical_id=None,
                        preferred_name=None,
                        matching_method=None,
                        suggestions=[],
                    )

        return BulkNormalizeResponse(results=[cached_results[item] for item in items])
