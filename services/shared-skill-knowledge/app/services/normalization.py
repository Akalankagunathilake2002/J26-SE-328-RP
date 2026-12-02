import asyncio
from collections.abc import Mapping
import logging
import math

from rapidfuzz import distance, process

from app.core.cache import TaxonomyCache, TaxonomySnapshot, build_fuzzy_index
from app.core.text import lexical_lookup_variants, normalize_name, strip_safe_wrappers
from app.repositories.aliases import RoleAliasRepository, SkillAliasRepository
from app.repositories.core import RoleRepository, SkillRepository
from app.schemas.normalization import (
    BulkNormalizeRequest,
    BulkNormalizeResponse,
    NormalizeResultItem,
    SuggestedMatch,
)

logger = logging.getLogger(__name__)
_FUZZY_OFFLOAD_THRESHOLD = 8


class NormalizationService:
    def __init__(
        self,
        skill_repo: SkillRepository,
        role_repo: RoleRepository,
        skill_alias_repo: SkillAliasRepository,
        role_alias_repo: RoleAliasRepository,
        taxonomy_cache: TaxonomyCache | None = None,
        fuzzy_min_score: float = 0.82,
        fuzzy_min_length: int = 4,
        fuzzy_ambiguity_margin: float = 0.05,
        fuzzy_max_suggestions: int = 3,
    ):
        self.skill_repo = skill_repo
        self.role_repo = role_repo
        self.skill_alias_repo = skill_alias_repo
        self.role_alias_repo = role_alias_repo
        self.taxonomy_cache = taxonomy_cache
        self.fuzzy_min_score = fuzzy_min_score
        self.fuzzy_min_length = fuzzy_min_length
        self.fuzzy_ambiguity_margin = fuzzy_ambiguity_margin
        self.fuzzy_max_suggestions = fuzzy_max_suggestions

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
        dict[str, str],
        dict[str, list[tuple[str, str]]],
        dict[str, dict[str, str]],
        Mapping[str, tuple[str, ...]],
        Mapping[int, tuple[str, ...]],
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
        if hasattr(alias_repo, "list_verified_pairs"):
            verified_pairs = sorted(
                await alias_repo.list_verified_pairs(),
                key=lambda row: (row[1], row[2]),
            )
            for norm_alias, target_id, _ in verified_pairs:
                target_name = canonical_by_id.get(target_id)
                if target_name and norm_alias:
                    alias_targets_by_norm.setdefault(norm_alias, {})[target_id] = target_name
        elif query_norms:
            verified_aliases = await alias_repo.get_verified_by_normalized_aliases(query_norms)
            for alias in verified_aliases:
                target_id = getattr(alias, id_attr)
                target_name = canonical_by_id.get(target_id)
                if target_name:
                    alias_targets_by_norm.setdefault(alias.normalized_alias, {})[target_id] = target_name

        fuzzy_targets_by_key, fuzzy_keys_by_len = build_fuzzy_index(
            canonical_matches_by_norm, alias_targets_by_norm
        )
        return (
            canonical_by_id,
            canonical_matches_by_norm,
            alias_targets_by_norm,
            fuzzy_targets_by_key,
            fuzzy_keys_by_len,
        )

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
            canonical_by_id = snapshot.canonical_by_id
            canonical_matches_by_norm = snapshot.canonical_matches_by_norm
            alias_targets_by_norm = snapshot.alias_targets_by_norm
            fuzzy_targets_by_key = snapshot.fuzzy_targets_by_key
            fuzzy_keys_by_len = snapshot.fuzzy_keys_by_len
        else:
            query_norms = {n for n in norm_map.values() if n}
            for variants in variant_map.values():
                query_norms.update(variants)
            (
                canonical_by_id,
                canonical_matches_by_norm,
                alias_targets_by_norm,
                fuzzy_targets_by_key,
                fuzzy_keys_by_len,
            ) = await self._load_uncached_snapshot(entity_repo, alias_repo, id_attr, query_norms)

        cached_results: dict[str, NormalizeResultItem] = {}
        fuzzy_pending: list[str] = []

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
                fuzzy_pending.append(item)

        if fuzzy_pending:
            def _resolve_fuzzy_batch() -> list[tuple[str, NormalizeResultItem]]:
                return [
                    (
                        item,
                        self._resolve_fuzzy(
                            item=item,
                            norm=norm_map[item],
                            id_attr=id_attr,
                            canonical_by_id=canonical_by_id,
                            fuzzy_targets_by_key=fuzzy_targets_by_key,
                            fuzzy_keys_by_len=fuzzy_keys_by_len,
                        ),
                    )
                    for item in fuzzy_pending
                ]

            if len(fuzzy_pending) >= _FUZZY_OFFLOAD_THRESHOLD:
                # Offload large RapidFuzz scans so the asyncio event loop stays responsive.
                fuzzy_results = await asyncio.to_thread(_resolve_fuzzy_batch)
            else:
                fuzzy_results = _resolve_fuzzy_batch()

            for item, result in fuzzy_results:
                cached_results[item] = result

        return BulkNormalizeResponse(results=[cached_results[item] for item in items])

    def _resolve_fuzzy(
        self,
        *,
        item: str,
        norm: str,
        id_attr: str,
        canonical_by_id: Mapping[str, str],
        fuzzy_targets_by_key: Mapping[str, tuple[str, ...]],
        fuzzy_keys_by_len: Mapping[int, tuple[str, ...]],
    ) -> NormalizeResultItem:
        query = strip_safe_wrappers(norm) or norm
        q_len = len(query)
        if q_len < self.fuzzy_min_length or not fuzzy_keys_by_len:
            return NormalizeResultItem(
                input_name=item,
                status="UNMATCHED",
                canonical_id=None,
                preferred_name=None,
                matching_method=None,
                suggestions=[],
            )

        # Damerau-Levenshtein normalized similarity is strictly bounded by min(|a|,|b|) / max(|a|,|b|).
        # Use a 1e-5 epsilon so RapidFuzz C++ float rounding never drops exact boundary scores before 4-decimal filtering.
        cutoff_eps = max(0.0, self.fuzzy_min_score - 1e-5)
        if self.fuzzy_min_score > 0.0:
            min_len = math.ceil(q_len * cutoff_eps)
            max_len = math.floor(q_len / cutoff_eps) if cutoff_eps > 0.0 else q_len
            scoped_keys = [
                key
                for length in range(min_len, max_len + 1)
                if (bucket := fuzzy_keys_by_len.get(length))
                for key in bucket
            ]
        else:
            scoped_keys = [key for bucket in fuzzy_keys_by_len.values() for key in bucket]

        if not scoped_keys:
            return NormalizeResultItem(
                input_name=item,
                status="UNMATCHED",
                canonical_id=None,
                preferred_name=None,
                matching_method=None,
                suggestions=[],
            )

        matches = process.extract(
            query,
            scoped_keys,
            scorer=distance.DamerauLevenshtein.normalized_similarity,
            score_cutoff=cutoff_eps,
            limit=None,
        )

        best_scores_by_cid: dict[str, float] = {}
        for matched_key, raw_score, _ in matches:
            score = round(float(raw_score), 4)
            if score < self.fuzzy_min_score:
                continue
            for cid in fuzzy_targets_by_key[matched_key]:
                prev = best_scores_by_cid.get(cid)
                if prev is None or score > prev:
                    best_scores_by_cid[cid] = score

        ordered = sorted(best_scores_by_cid.items(), key=lambda pair: (-pair[1], pair[0]))
        if not ordered:
            return NormalizeResultItem(
                input_name=item,
                status="UNMATCHED",
                canonical_id=None,
                preferred_name=None,
                matching_method=None,
                suggestions=[],
            )

        is_ambiguous = (
            len(ordered) > 1
            and round(ordered[0][1] - ordered[1][1], 6) < self.fuzzy_ambiguity_margin
        )
        if is_ambiguous:
            selected = ordered[: self.fuzzy_max_suggestions]
            logger.warning(
                "Ambiguous fuzzy candidates on %s for %r (query=%r, margin=%.4f): candidates=%s",
                id_attr,
                item,
                query,
                self.fuzzy_ambiguity_margin,
                selected,
            )
        else:
            selected = ordered[:1]

        return NormalizeResultItem(
            input_name=item,
            status="SUGGESTED",
            canonical_id=None,
            preferred_name=None,
            matching_method="FUZZY_SUGGESTION",
            suggestions=[
                SuggestedMatch(
                    canonical_id=cid,
                    preferred_name=canonical_by_id[cid],
                    score=score,
                )
                for cid, score in selected
            ],
        )
