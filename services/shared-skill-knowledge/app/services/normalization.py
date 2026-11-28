from collections.abc import Mapping
from difflib import SequenceMatcher
import logging

from app.core.cache import TaxonomyCache, TaxonomySnapshot
from app.core.text import lexical_lookup_variants, normalize_name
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
        taxonomy_cache: TaxonomyCache | None = None,
    ):
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo
        self.taxonomy_cache = taxonomy_cache

    async def normalize_skills(self, request: BulkNormalizeRequest) -> BulkNormalizeResponse:
        return await self._normalize_entities(
            items=request.items,
            entity_repo=self.skill_repo,
            alias_repo=self.skill_alias_repo,
            id_attr="skill_id",
            kind="skill",
        )

    async def normalize_roles(self, request: BulkNormalizeRequest) -> BulkNormalizeResponse:
        return await self._normalize_entities(
            items=request.items,
            entity_repo=self.role_repo,
            alias_repo=self.role_alias_repo,
            id_attr="role_id",
            kind="role",
        )

    async def _load_uncached_snapshot(
        self,
        entity_repo,
        alias_repo,
        id_attr: str,
        query_norms: set[str],
    ) -> tuple[
        dict[str, list[tuple[str, str]]],
        list[tuple[str, str, str]],
        dict[str, dict[str, str]],
    ]:
        id_name_pairs = sorted(
            await entity_repo.list_id_name_pairs(active_only=True),
            key=lambda pair: pair[0],
        )
        canonical_by_id = {cid: cname for cid, cname in id_name_pairs}
        canonical_matches_by_norm: dict[str, list[tuple[str, str]]] = {}
        for cid, cname in id_name_pairs:
            canonical_matches_by_norm.setdefault(normalize_name(cname), []).append((cid, cname))

        alias_targets_by_norm: dict[str, dict[str, str]] = {}
        if query_norms:
            verified_aliases = await alias_repo.get_verified_by_normalized_aliases(query_norms)
            for alias in verified_aliases:
                target_id = getattr(alias, id_attr)
                target_name = canonical_by_id.get(target_id)
                if target_name:
                    alias_targets_by_norm.setdefault(alias.normalized_alias, {})[target_id] = target_name

        canonical_norms = [
            (c_norm, cid, cname)
            for c_norm, pairs in canonical_matches_by_norm.items()
            for cid, cname in pairs
        ]
        return canonical_matches_by_norm, canonical_norms, alias_targets_by_norm

    def _resolve_exact_key(
        self,
        item: str,
        lookup_norm: str,
        id_attr: str,
        canonical_matches_by_norm: Mapping[str, tuple[tuple[str, str], ...] | list[tuple[str, str]]],
        alias_targets_by_norm: Mapping[str, Mapping[str, str]],
    ) -> NormalizeResultItem | None:
        canon_matches = canonical_matches_by_norm.get(lookup_norm, ())
        alias_targets = alias_targets_by_norm.get(lookup_norm, {})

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
                    lookup_norm,
                    [cid for cid, _ in ordered],
                )
                return NormalizeResultItem(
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
            cid, cname = canon_matches[0]
            return NormalizeResultItem(
                input_name=item,
                status="MATCHED",
                canonical_id=cid,
                preferred_name=cname,
                matching_method="CANONICAL_NAME",
                suggestions=[],
            )

        if alias_targets:
            if len(alias_targets) > 1:
                ordered = sorted(alias_targets.items(), key=lambda pair: pair[0])
                logger.warning(
                    "Verified alias collision on %s for %r (normalized=%r): targets=%s",
                    id_attr,
                    item,
                    lookup_norm,
                    [cid for cid, _ in ordered],
                )
                return NormalizeResultItem(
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
            cid, cname = next(iter(alias_targets.items()))
            return NormalizeResultItem(
                input_name=item,
                status="MATCHED",
                canonical_id=cid,
                preferred_name=cname,
                matching_method="VERIFIED_ALIAS",
                suggestions=[],
            )

        return None

    async def _normalize_entities(
        self,
        items: list[str],
        entity_repo,
        alias_repo,
        id_attr: str,
        kind: str,
    ) -> BulkNormalizeResponse:
        unique_inputs = list(dict.fromkeys(items))
        norm_map = {item: normalize_name(item) for item in unique_inputs}
        variant_map = {item: lexical_lookup_variants(item) for item in unique_inputs}

        if self.taxonomy_cache is not None:
            snapshot: TaxonomySnapshot = (
                await self.taxonomy_cache.get_skills(entity_repo, alias_repo)
                if kind == "skill"
                else await self.taxonomy_cache.get_roles(entity_repo, alias_repo)
            )
            canonical_matches_by_norm = snapshot.canonical_matches_by_norm
            canonical_norms = snapshot.canonical_norms
            alias_targets_by_norm = snapshot.alias_targets_by_norm
        else:
            query_norms = {n for n in norm_map.values() if n}
            for variants in variant_map.values():
                query_norms.update(variants)
            canonical_matches_by_norm, canonical_norms, alias_targets_by_norm = (
                await self._load_uncached_snapshot(entity_repo, alias_repo, id_attr, query_norms)
            )

        cached_results: dict[str, NormalizeResultItem] = {}

        for item in unique_inputs:
            norm = norm_map[item]
            resolved = self._resolve_exact_key(
                item, norm, id_attr, canonical_matches_by_norm, alias_targets_by_norm
            )
            if resolved is None:
                for variant in variant_map[item]:
                    resolved = self._resolve_exact_key(
                        item, variant, id_attr, canonical_matches_by_norm, alias_targets_by_norm
                    )
                    if resolved is not None:
                        break

            if resolved is not None:
                cached_results[item] = resolved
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
