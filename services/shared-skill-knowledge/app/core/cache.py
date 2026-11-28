import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
import time
from types import MappingProxyType
import weakref

from app.config.settings import get_settings
from app.core.text import normalize_name


@dataclass(frozen=True)
class TaxonomySnapshot:
    """Immutable point-in-time snapshot of active canonical entities and verified aliases."""

    loaded_at: float
    canonical_by_id: Mapping[str, str]
    canonical_matches_by_norm: Mapping[str, tuple[tuple[str, str], ...]]
    canonical_norms: tuple[tuple[str, str, str], ...]
    alias_targets_by_norm: Mapping[str, Mapping[str, str]]
    fuzzy_targets_by_key: Mapping[str, tuple[str, ...]]
    fuzzy_keys_by_len: Mapping[int, tuple[str, ...]]


def build_fuzzy_index(
    canonical_matches_by_norm: Mapping[str, tuple[tuple[str, str], ...] | list[tuple[str, str]]],
    alias_targets_by_norm: Mapping[str, Mapping[str, str]],
) -> tuple[Mapping[str, tuple[str, ...]], Mapping[int, tuple[str, ...]]]:
    """Build deterministic length-bucketed lookup tables over active canonical names and verified aliases."""
    targets_by_key: dict[str, set[str]] = {}
    for norm_name, pairs in canonical_matches_by_norm.items():
        if norm_name:
            target_ids = targets_by_key.setdefault(norm_name, set())
            for cid, _ in pairs:
                target_ids.add(cid)

    for norm_alias, alias_targets in alias_targets_by_norm.items():
        if norm_alias and alias_targets:
            targets_by_key.setdefault(norm_alias, set()).update(alias_targets.keys())

    frozen_targets = MappingProxyType(
        {key: tuple(sorted(cids)) for key, cids in sorted(targets_by_key.items())}
    )
    by_len: dict[int, list[str]] = {}
    for key in frozen_targets:
        by_len.setdefault(len(key), []).append(key)
    frozen_by_len = MappingProxyType({length: tuple(keys) for length, keys in by_len.items()})
    return frozen_targets, frozen_by_len


@dataclass
class _TaxonomySlot:
    kind: str
    snapshot: TaxonomySnapshot | None = None
    generation: int = 0
    invalidated: bool = False
    locks: weakref.WeakKeyDictionary = field(default_factory=weakref.WeakKeyDictionary)

    def get_lock(self) -> asyncio.Lock:
        # Bind refresh locks per running loop so multi-loop test suites stay isolated.
        loop = asyncio.get_running_loop()
        lock = self.locks.get(loop)
        if lock is None:
            lock = asyncio.Lock()
            self.locks[loop] = lock
        return lock


class TaxonomyCache:
    """In-memory TTL and invalidation-driven cache for skill and role normalization lookups."""

    def __init__(
        self,
        ttl_seconds: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._skill_slot = _TaxonomySlot(kind="skill")
        self._role_slot = _TaxonomySlot(kind="role")

    def _is_fresh(self, slot: _TaxonomySlot) -> bool:
        if slot.snapshot is None or slot.invalidated:
            return False
        if self.ttl_seconds <= 0:
            return False
        return (self._clock() - slot.snapshot.loaded_at) < self.ttl_seconds

    async def get_skills(self, entity_repo, alias_repo) -> TaxonomySnapshot:
        """Return a fresh snapshot of active skills and verified skill aliases."""
        return await self._get_snapshot(self._skill_slot, entity_repo, alias_repo)

    async def get_roles(self, entity_repo, alias_repo) -> TaxonomySnapshot:
        """Return a fresh snapshot of active roles and verified role aliases."""
        return await self._get_snapshot(self._role_slot, entity_repo, alias_repo)

    def invalidate_skills(self) -> None:
        """Mark the skill taxonomy cache stale without affecting roles."""
        self._skill_slot.generation += 1
        self._skill_slot.invalidated = True

    def invalidate_roles(self) -> None:
        """Mark the role taxonomy cache stale without affecting skills."""
        self._role_slot.generation += 1
        self._role_slot.invalidated = True

    def invalidate_all(self) -> None:
        """Mark both skill and role taxonomy caches stale."""
        self.invalidate_skills()
        self.invalidate_roles()

    def clear(self) -> None:
        """Drop cached snapshots completely for clean test isolation."""
        for slot in (self._skill_slot, self._role_slot):
            slot.snapshot = None
            slot.invalidated = False
            slot.generation += 1

    async def _get_snapshot(self, slot: _TaxonomySlot, entity_repo, alias_repo) -> TaxonomySnapshot:
        if self._is_fresh(slot):
            assert slot.snapshot is not None
            return slot.snapshot

        async with slot.get_lock():
            if self._is_fresh(slot):
                assert slot.snapshot is not None
                return slot.snapshot

            latest_snap: TaxonomySnapshot | None = None
            for _ in range(3):
                start_gen = slot.generation
                latest_snap = await self._load_snapshot(entity_repo, alias_repo)
                # Publish only if no invalidation occurred while the database load was in flight.
                if slot.generation == start_gen:
                    slot.snapshot = latest_snap
                    slot.invalidated = False
                    return latest_snap

            assert latest_snap is not None
            return latest_snap

    async def _load_snapshot(self, entity_repo, alias_repo) -> TaxonomySnapshot:
        id_name_pairs = sorted(
            await entity_repo.list_id_name_pairs(active_only=True),
            key=lambda pair: pair[0],
        )
        verified_pairs = sorted(
            await alias_repo.list_verified_pairs(),
            key=lambda row: (row[1], row[2]),
        )

        canonical_by_id = {cid: cname for cid, cname in id_name_pairs}
        canon_groups: dict[str, list[tuple[str, str]]] = {}
        for cid, cname in id_name_pairs:
            canon_groups.setdefault(normalize_name(cname), []).append((cid, cname))

        canonical_matches_by_norm = MappingProxyType(
            {norm: tuple(pairs) for norm, pairs in canon_groups.items()}
        )
        canonical_norms = tuple(
            (c_norm, cid, cname)
            for c_norm, pairs in canonical_matches_by_norm.items()
            for cid, cname in pairs
        )

        alias_groups: dict[str, dict[str, str]] = {}
        for norm_alias, target_id, _ in verified_pairs:
            target_name = canonical_by_id.get(target_id)
            if target_name and norm_alias:
                alias_groups.setdefault(norm_alias, {})[target_id] = target_name

        alias_targets_by_norm = MappingProxyType(
            {
                norm_alias: MappingProxyType(dict(sorted(targets.items())))
                for norm_alias, targets in alias_groups.items()
            }
        )
        fuzzy_targets_by_key, fuzzy_keys_by_len = build_fuzzy_index(
            canonical_matches_by_norm, alias_targets_by_norm
        )

        return TaxonomySnapshot(
            loaded_at=self._clock(),
            canonical_by_id=MappingProxyType(canonical_by_id),
            canonical_matches_by_norm=canonical_matches_by_norm,
            canonical_norms=canonical_norms,
            alias_targets_by_norm=alias_targets_by_norm,
            fuzzy_targets_by_key=fuzzy_targets_by_key,
            fuzzy_keys_by_len=fuzzy_keys_by_len,
        )


@lru_cache
def get_taxonomy_cache() -> TaxonomyCache:
    """Return the process-wide taxonomy cache configured from settings."""
    return TaxonomyCache(ttl_seconds=get_settings().taxonomy_cache_ttl_seconds)
