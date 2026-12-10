"""Persistent Readiness Engine configuration service with strict typed validation."""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.algorithms.matching import RelationshipDirection, RelationshipType
from app.config.settings import get_settings
from app.models.governance import EngineSetting, ScoringConfigSnapshot
from app.schemas.settings import EngineSettingOut, ScoringConfigSnapshotOut

_VALID_SETTING_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class SettingNotFoundError(LookupError):
    """Raised when a requested setting_key does not exist."""


class InvalidSettingValueError(ValueError):
    """Raised when a setting value fails strict type or boundary validation."""


class SettingsStorageUnavailableError(RuntimeError):
    """Raised when the persistent settings tables have not been migrated yet."""


@dataclass(frozen=True)
class SettingDefinition:
    setting_key: str
    display_name: str
    description: str
    category: str
    default_value: str | int | float | bool
    value_type: str
    min_value: float | None = None
    max_value: float | None = None


@dataclass(frozen=True)
class RuntimeReadinessConfig:
    config_version: str
    exact_credit: float
    equivalent_credit: float
    narrower_than_credit: float
    broader_than_credit: float
    part_of_target_credit: float
    part_of_source_credit: float
    candidate_similarity_threshold: float
    candidate_max_submissions_per_run: int
    candidate_discovery_timeout_seconds: float
    candidate_discovery_max_retries: int

    def to_partial_coefficients(self) -> dict[tuple[str, str], float]:
        return {
            (
                RelationshipType.NARROWER_THAN.value,
                RelationshipDirection.STUDENT_IS_SOURCE.value,
            ): self.narrower_than_credit,
            (
                RelationshipType.BROADER_THAN.value,
                RelationshipDirection.STUDENT_IS_TARGET.value,
            ): self.broader_than_credit,
            (
                RelationshipType.PART_OF.value,
                RelationshipDirection.STUDENT_IS_TARGET.value,
            ): self.part_of_target_credit,
            (
                RelationshipType.PART_OF.value,
                RelationshipDirection.STUDENT_IS_SOURCE.value,
            ): self.part_of_source_credit,
        }


DEFAULT_SETTING_DEFINITIONS: tuple[SettingDefinition, ...] = (
    SettingDefinition(
        setting_key="EXACT_MATCH_CREDIT",
        display_name="Exact Match Credit",
        description="Coverage credit applied when a verified student skill directly matches or resolves by alias to a required skill.",
        category="SCORING",
        default_value=1.0,
        value_type="DECIMAL",
        min_value=0.0001,
        max_value=1.0,
    ),
    SettingDefinition(
        setting_key="EQUIVALENT_RELATIONSHIP_CREDIT",
        display_name="Equivalent Relationship Credit",
        description="Coverage credit applied when a verified student skill is semantically equivalent to an industry-required skill.",
        category="SCORING",
        default_value=1.0,
        value_type="DECIMAL",
        min_value=0.0001,
        max_value=1.0,
    ),
    SettingDefinition(
        setting_key="NARROWER_THAN_CREDIT",
        display_name="Narrower Than Credit",
        description="Coverage credit applied when a verified student skill is narrower than an industry-required skill.",
        category="SCORING",
        default_value=0.75,
        value_type="DECIMAL",
        min_value=0.01,
        max_value=0.99,
    ),
    SettingDefinition(
        setting_key="BROADER_THAN_CREDIT",
        display_name="Broader Than Credit",
        description="Coverage credit applied when an industry-required skill is broader than a verified student skill.",
        category="SCORING",
        default_value=0.75,
        value_type="DECIMAL",
        min_value=0.01,
        max_value=0.99,
    ),
    SettingDefinition(
        setting_key="PART_OF_TARGET_CREDIT",
        display_name="Part-Of Composite Credit",
        description="Coverage credit applied when a student holds a composite skill that includes the required component skill.",
        category="SCORING",
        default_value=0.75,
        value_type="DECIMAL",
        min_value=0.01,
        max_value=0.99,
    ),
    SettingDefinition(
        setting_key="PART_OF_SOURCE_CREDIT",
        display_name="Part-Of Component Credit",
        description="Coverage credit applied when a student holds a component skill that forms part of a composite skill requirement.",
        category="SCORING",
        default_value=0.50,
        value_type="DECIMAL",
        min_value=0.01,
        max_value=0.99,
    ),
    SettingDefinition(
        setting_key="CANDIDATE_SIMILARITY_THRESHOLD",
        display_name="Embedding Similarity Threshold",
        description="Minimum cosine similarity score required before an unmatched skill pair is proposed for relationship review.",
        category="DISCOVERY",
        default_value=0.60,
        value_type="DECIMAL",
        min_value=0.0,
        max_value=1.0,
    ),
    SettingDefinition(
        setting_key="CANDIDATE_MAX_SUBMISSIONS_PER_RUN",
        display_name="Maximum Candidate Submissions",
        description="Maximum number of candidate skill relationships submitted per readiness analysis discovery run.",
        category="DISCOVERY",
        default_value=10,
        value_type="INTEGER",
        min_value=0,
        max_value=100,
    ),
    SettingDefinition(
        setting_key="CANDIDATE_DISCOVERY_TIMEOUT_SECONDS",
        display_name="Discovery Request Timeout Seconds",
        description="HTTP timeout in seconds when submitting candidate skill relationship proposals to the Shared Skill Knowledge Service.",
        category="DISCOVERY",
        default_value=10.0,
        value_type="DECIMAL",
        min_value=1.0,
        max_value=120.0,
    ),
    SettingDefinition(
        setting_key="CANDIDATE_DISCOVERY_MAX_RETRIES",
        display_name="Discovery Maximum Retries",
        description="Maximum number of retry attempts when submitting candidate relationship proposals encounters transient errors.",
        category="DISCOVERY",
        default_value=3,
        value_type="INTEGER",
        min_value=0,
        max_value=10,
    ),
)

_DEFINITIONS_BY_KEY: dict[str, SettingDefinition] = {
    item.setting_key: item for item in DEFAULT_SETTING_DEFINITIONS
}


def _is_missing_table_error(exc: SQLAlchemyError) -> bool:
    msg = str(exc).lower()
    return (
        "no such table" in msg
        or "undefinedtable" in msg
        or ("relation" in msg and "does not exist" in msg)
    )


def default_runtime_config() -> RuntimeReadinessConfig:
    env_settings = get_settings()
    return RuntimeReadinessConfig(
        config_version="1.0",
        exact_credit=1.0,
        equivalent_credit=1.0,
        narrower_than_credit=0.75,
        broader_than_credit=0.75,
        part_of_target_credit=0.75,
        part_of_source_credit=0.50,
        candidate_similarity_threshold=float(env_settings.candidate_similarity_threshold),
        candidate_max_submissions_per_run=int(env_settings.candidate_max_submissions_per_run),
        candidate_discovery_timeout_seconds=float(env_settings.candidate_discovery_timeout_seconds),
        candidate_discovery_max_retries=int(env_settings.candidate_discovery_max_retries),
    )


def parse_and_validate_setting_value(
    *,
    setting_key: str,
    raw_value: Any,
    value_type: str,
    min_value: float | Decimal | None = None,
    max_value: float | Decimal | None = None,
) -> tuple[str | int | float | bool, str]:
    """Strictly parse and validate a typed setting value, returning (typed_value, value_text)."""
    if not _VALID_SETTING_KEY_RE.match(setting_key):
        raise InvalidSettingValueError(f"Invalid setting key format: {setting_key!r}")

    if raw_value is None:
        raise InvalidSettingValueError(f"{setting_key} cannot be empty")

    if value_type == "BOOLEAN":
        if isinstance(raw_value, bool):
            parsed: bool = raw_value
        elif isinstance(raw_value, str):
            norm = raw_value.strip().lower()
            if norm == "true":
                parsed = True
            elif norm == "false":
                parsed = False
            else:
                raise InvalidSettingValueError(
                    f"{setting_key} must be a boolean ('true' or 'false')"
                )
        else:
            raise InvalidSettingValueError(f"{setting_key} must be a boolean")
        return parsed, ("true" if parsed else "false")

    if value_type == "STRING":
        if not isinstance(raw_value, str):
            raise InvalidSettingValueError(f"{setting_key} must be a string")
        cleaned = raw_value.strip()
        if not cleaned:
            raise InvalidSettingValueError(f"{setting_key} cannot be blank")
        return cleaned, cleaned

    if value_type == "INTEGER":
        if isinstance(raw_value, bool):
            raise InvalidSettingValueError(f"{setting_key} must be an integer")
        if isinstance(raw_value, int):
            int_val = raw_value
        elif isinstance(raw_value, float):
            if not math.isfinite(raw_value) or not raw_value.is_integer():
                raise InvalidSettingValueError(f"{setting_key} must be a whole integer")
            int_val = int(raw_value)
        elif isinstance(raw_value, str):
            stripped = raw_value.strip()
            if not re.fullmatch(r"[+-]?\d+", stripped):
                raise InvalidSettingValueError(f"{setting_key} must be a valid integer")
            int_val = int(stripped)
        else:
            raise InvalidSettingValueError(f"{setting_key} must be an integer")

        if min_value is not None and int_val < float(min_value):
            raise InvalidSettingValueError(
                f"{setting_key} must be at least {int(float(min_value))}"
            )
        if max_value is not None and int_val > float(max_value):
            raise InvalidSettingValueError(
                f"{setting_key} must be at most {int(float(max_value))}"
            )
        return int_val, str(int_val)

    if value_type == "DECIMAL":
        if isinstance(raw_value, bool):
            raise InvalidSettingValueError(f"{setting_key} must be a decimal number")
        try:
            if isinstance(raw_value, (int, float)):
                dec_float = float(raw_value)
            elif isinstance(raw_value, Decimal):
                dec_float = float(raw_value)
            elif isinstance(raw_value, str):
                stripped = raw_value.strip()
                if not stripped:
                    raise InvalidSettingValueError(f"{setting_key} cannot be empty")
                dec_float = float(stripped)
            else:
                raise InvalidSettingValueError(f"{setting_key} must be a decimal number")
        except ValueError as exc:
            raise InvalidSettingValueError(
                f"{setting_key} must be a valid decimal number"
            ) from exc

        if not math.isfinite(dec_float):
            raise InvalidSettingValueError(f"{setting_key} must be finite")
        if min_value is not None and dec_float < float(min_value):
            raise InvalidSettingValueError(
                f"{setting_key} must be at least {float(min_value)}"
            )
        if max_value is not None and dec_float > float(max_value):
            raise InvalidSettingValueError(
                f"{setting_key} must be at most {float(max_value)}"
            )
        # Preserve clean representation without trailing precision noise
        normalized_float = round(dec_float, 6)
        return normalized_float, str(normalized_float)

    raise InvalidSettingValueError(f"Unsupported value_type {value_type!r} for {setting_key}")


def _compute_config_version(payload: dict[str, Any]) -> str:
    defaults_payload = {
        d.setting_key: d.default_value for d in DEFAULT_SETTING_DEFINITIONS
    }
    if payload == defaults_payload:
        return "1.0"
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:10]
    return f"cfg-{digest}"


class ReadinessSettingsService:
    """Manages persistent engine settings and immutable scoring configuration snapshots."""

    async def ensure_defaults_seeded(self, session: AsyncSession) -> None:
        """Seed missing default setting rows idempotently when engine_settings is available."""
        existing_rows = list((await session.execute(select(EngineSetting))).scalars().all())
        existing_keys = {row.setting_key for row in existing_rows}
        now = datetime.now(UTC)
        added = False
        for defn in DEFAULT_SETTING_DEFINITIONS:
            if defn.setting_key not in existing_keys:
                _, val_text = parse_and_validate_setting_value(
                    setting_key=defn.setting_key,
                    raw_value=defn.default_value,
                    value_type=defn.value_type,
                    min_value=defn.min_value,
                    max_value=defn.max_value,
                )
                session.add(
                    EngineSetting(
                        setting_key=defn.setting_key,
                        display_name=defn.display_name,
                        description=defn.description,
                        category=defn.category,
                        value_text=val_text,
                        value_type=defn.value_type,
                        min_value=(
                            Decimal(str(defn.min_value))
                            if defn.min_value is not None
                            else None
                        ),
                        max_value=(
                            Decimal(str(defn.max_value))
                            if defn.max_value is not None
                            else None
                        ),
                        updated_at=now,
                        updated_by="system-default",
                    )
                )
                added = True
        if added:
            await session.flush()
            await self._ensure_snapshot_for_rows(
                session,
                list((await session.execute(select(EngineSetting))).scalars().all()),
                actor="system-default",
            )
            await session.commit()

    def _to_out(self, row: EngineSetting) -> EngineSettingOut:
        defn = _DEFINITIONS_BY_KEY.get(row.setting_key)
        typed_val, _ = parse_and_validate_setting_value(
            setting_key=row.setting_key,
            raw_value=row.value_text,
            value_type=row.value_type,
            min_value=row.min_value,
            max_value=row.max_value,
        )
        return EngineSettingOut(
            setting_key=row.setting_key,
            display_name=row.display_name,
            description=row.description,
            category=row.category,  # type: ignore[arg-type]
            value=typed_val,
            value_type=row.value_type,  # type: ignore[arg-type]
            default_value=defn.default_value if defn else typed_val,
            min_value=float(row.min_value) if row.min_value is not None else None,
            max_value=float(row.max_value) if row.max_value is not None else None,
            updated_at=row.updated_at,
            updated_by=row.updated_by,
        )

    def _build_payload_from_rows(self, rows: list[EngineSetting]) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        for row in rows:
            typed_val, _ = parse_and_validate_setting_value(
                setting_key=row.setting_key,
                raw_value=row.value_text,
                value_type=row.value_type,
                min_value=row.min_value,
                max_value=row.max_value,
            )
            payload[row.setting_key] = typed_val
        return payload

    async def _ensure_snapshot_for_rows(
        self,
        session: AsyncSession,
        rows: list[EngineSetting],
        *,
        actor: str | None = None,
    ) -> str:
        payload = self._build_payload_from_rows(rows)
        config_version = _compute_config_version(payload)
        existing_snap = (
            await session.execute(
                select(ScoringConfigSnapshot).where(
                    ScoringConfigSnapshot.config_version == config_version
                )
            )
        ).scalar_one_or_none()
        if existing_snap is None:
            session.add(
                ScoringConfigSnapshot(
                    config_version=config_version,
                    config_payload=payload,
                    created_at=datetime.now(UTC),
                    created_by=actor,
                )
            )
            await session.flush()
        return config_version

    async def list_settings(
        self, session: AsyncSession
    ) -> tuple[str, list[EngineSettingOut]]:
        try:
            await self.ensure_defaults_seeded(session)
            rows = list(
                (
                    await session.execute(
                        select(EngineSetting).order_by(
                            EngineSetting.category.desc(),
                            EngineSetting.setting_key.asc(),
                        )
                    )
                )
                .scalars()
                .all()
            )
            order_index = {
                defn.setting_key: idx
                for idx, defn in enumerate(DEFAULT_SETTING_DEFINITIONS)
            }
            rows.sort(key=lambda r: order_index.get(r.setting_key, 999))
            payload = self._build_payload_from_rows(rows)
            config_version = _compute_config_version(payload)
            return config_version, [self._to_out(r) for r in rows]
        except SQLAlchemyError as exc:
            if _is_missing_table_error(exc):
                raise SettingsStorageUnavailableError(
                    "Readiness configuration storage is not initialized (migration 005 pending)."
                ) from exc
            raise

    async def update_setting(
        self,
        session: AsyncSession,
        *,
        setting_key: str,
        raw_value: Any,
        updated_by: str | None = None,
    ) -> tuple[str, EngineSettingOut]:
        clean_key = setting_key.strip().upper()
        try:
            await self.ensure_defaults_seeded(session)
            row = (
                await session.execute(
                    select(EngineSetting).where(EngineSetting.setting_key == clean_key)
                )
            ).scalar_one_or_none()
            if row is None:
                raise SettingNotFoundError(f"Setting '{clean_key}' not found")

            _, value_text = parse_and_validate_setting_value(
                setting_key=row.setting_key,
                raw_value=raw_value,
                value_type=row.value_type,
                min_value=row.min_value,
                max_value=row.max_value,
            )
            row.value_text = value_text
            row.updated_at = datetime.now(UTC)
            row.updated_by = updated_by
            await session.flush()

            all_rows = list((await session.execute(select(EngineSetting))).scalars().all())
            config_version = await self._ensure_snapshot_for_rows(
                session, all_rows, actor=updated_by
            )
            out = self._to_out(row)
            await session.commit()
            return config_version, out
        except SQLAlchemyError as exc:
            await session.rollback()
            if _is_missing_table_error(exc):
                raise SettingsStorageUnavailableError(
                    "Readiness configuration storage is not initialized (migration 005 pending)."
                ) from exc
            raise

    async def list_snapshots(
        self, session: AsyncSession
    ) -> list[ScoringConfigSnapshotOut]:
        try:
            await self.ensure_defaults_seeded(session)
            rows = list(
                (
                    await session.execute(
                        select(ScoringConfigSnapshot).order_by(
                            ScoringConfigSnapshot.created_at.desc()
                        )
                    )
                )
                .scalars()
                .all()
            )
            return [ScoringConfigSnapshotOut.model_validate(r) for r in rows]
        except SQLAlchemyError as exc:
            if _is_missing_table_error(exc):
                raise SettingsStorageUnavailableError(
                    "Readiness configuration storage is not initialized (migration 005 pending)."
                ) from exc
            raise

    async def get_snapshot_by_version(
        self, session: AsyncSession, config_version: str
    ) -> ScoringConfigSnapshotOut | None:
        """Retrieve a specific immutable scoring configuration snapshot without falling back."""
        clean_version = config_version.strip()
        if not clean_version:
            return None
        try:
            row = (
                await session.execute(
                    select(ScoringConfigSnapshot).where(
                        ScoringConfigSnapshot.config_version == clean_version
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                return None
            return ScoringConfigSnapshotOut.model_validate(row)
        except SQLAlchemyError as exc:
            if _is_missing_table_error(exc):
                raise SettingsStorageUnavailableError(
                    "Readiness configuration storage is not initialized (migration 005 pending)."
                ) from exc
            raise

    async def load_runtime_config(
        self, session: AsyncSession
    ) -> RuntimeReadinessConfig:
        """Load and strictly validate persisted settings for scoring and discovery."""
        try:
            rows = list((await session.execute(select(EngineSetting))).scalars().all())
        except SQLAlchemyError as exc:
            # Allow legacy isolated SQLite test fixtures without migration 005 tables to run defaults.
            if _is_missing_table_error(exc):
                return default_runtime_config()
            raise

        if not rows:
            await self.ensure_defaults_seeded(session)
            rows = list((await session.execute(select(EngineSetting))).scalars().all())

        # Validate every persisted row strictly; never silently ignore corrupt values.
        values = self._build_payload_from_rows(rows)
        config_version = await self._ensure_snapshot_for_rows(
            session, rows, actor="system-runtime"
        )
        defaults = default_runtime_config()

        return RuntimeReadinessConfig(
            config_version=config_version,
            exact_credit=float(
                values.get("EXACT_MATCH_CREDIT", defaults.exact_credit)
            ),
            equivalent_credit=float(
                values.get("EQUIVALENT_RELATIONSHIP_CREDIT", defaults.equivalent_credit)
            ),
            narrower_than_credit=float(
                values.get("NARROWER_THAN_CREDIT", defaults.narrower_than_credit)
            ),
            broader_than_credit=float(
                values.get("BROADER_THAN_CREDIT", defaults.broader_than_credit)
            ),
            part_of_target_credit=float(
                values.get("PART_OF_TARGET_CREDIT", defaults.part_of_target_credit)
            ),
            part_of_source_credit=float(
                values.get("PART_OF_SOURCE_CREDIT", defaults.part_of_source_credit)
            ),
            candidate_similarity_threshold=float(
                values.get(
                    "CANDIDATE_SIMILARITY_THRESHOLD",
                    defaults.candidate_similarity_threshold,
                )
            ),
            candidate_max_submissions_per_run=int(
                values.get(
                    "CANDIDATE_MAX_SUBMISSIONS_PER_RUN",
                    defaults.candidate_max_submissions_per_run,
                )
            ),
            candidate_discovery_timeout_seconds=float(
                values.get(
                    "CANDIDATE_DISCOVERY_TIMEOUT_SECONDS",
                    defaults.candidate_discovery_timeout_seconds,
                )
            ),
            candidate_discovery_max_retries=int(
                values.get(
                    "CANDIDATE_DISCOVERY_MAX_RETRIES",
                    defaults.candidate_discovery_max_retries,
                )
            ),
        )
