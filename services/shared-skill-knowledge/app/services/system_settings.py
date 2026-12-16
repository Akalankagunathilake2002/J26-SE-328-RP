from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import math
import re
from typing import Any

from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import Settings, get_settings
from app.models.system_settings import SystemSetting
from app.repositories.system_settings import SystemSettingsRepository
from app.schemas.system_settings import (
    AiProviderStatusOut,
    SsksSettingOut,
    SsksSettingUpdateResponse,
    SsksSettingsListResponse,
)

_VALID_SETTING_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
_VALID_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,99}$")


class SsksSettingNotFoundError(Exception):
    """Raised when a requested SSKS setting key does not exist."""


class InvalidSsksSettingValueError(Exception):
    """Raised when a setting value fails type, format, or safety ceiling validation."""


class SsksSettingsStorageUnavailableError(Exception):
    """Raised when the ssks.system_settings table is missing or unreachable."""


@dataclass(frozen=True)
class SsksSettingDefinition:
    """Default metadata and hard server-side bounds for an SSKS system setting."""

    setting_key: str
    display_name: str
    description: str
    category: str
    value_type: str
    default_value: str | int | float | bool
    min_value: float | None = None
    max_value: float | None = None


DEFAULT_SSKS_SETTING_DEFINITIONS: tuple[SsksSettingDefinition, ...] = (
    SsksSettingDefinition(
        setting_key="AI_PROVIDER_MODEL",
        display_name="Gemini Model",
        description="Shared Gemini model identifier used by SSKS advisory candidate analysis pipelines.",
        category="AI_PROVIDER",
        value_type="STRING",
        default_value="gemini-3.5-flash-lite",
    ),
    SsksSettingDefinition(
        setting_key="AI_PROVIDER_TIMEOUT_SECONDS",
        display_name="Request Timeout (Seconds)",
        description="Maximum wait time per Gemini API call before timing out and triggering bounded retry.",
        category="AI_PROVIDER",
        value_type="INTEGER",
        default_value=20,
        min_value=5.0,
        max_value=120.0,
    ),
    SsksSettingDefinition(
        setting_key="AI_PROVIDER_MAX_RETRIES",
        display_name="Maximum Retries",
        description="Maximum number of transient retry attempts per Gemini API call after timeout or network error.",
        category="AI_PROVIDER",
        value_type="INTEGER",
        default_value=2,
        min_value=0.0,
        max_value=5.0,
    ),
    SsksSettingDefinition(
        setting_key="ENTITY_ANALYSIS_MAX_BATCH_SIZE",
        display_name="Entity Batch Size",
        description="Maximum number of pending candidate entities processed in a single advisory AI batch request.",
        category="ENTITY_ANALYSIS",
        value_type="INTEGER",
        default_value=5,
        min_value=1.0,
        max_value=20.0,
    ),
    SsksSettingDefinition(
        setting_key="ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS",
        display_name="Max Input Characters",
        description="Maximum character budget for sanitized candidate entity prompt fields sent to Gemini.",
        category="ENTITY_ANALYSIS",
        value_type="INTEGER",
        default_value=2000,
        min_value=200.0,
        max_value=10000.0,
    ),
    SsksSettingDefinition(
        setting_key="ENTITY_ANALYSIS_TOP_K_CONTEXT",
        display_name="Context Retrieval Top-K",
        description="Number of nearest canonical skills or roles retrieved as grounding context for entity analysis.",
        category="ENTITY_ANALYSIS",
        value_type="INTEGER",
        default_value=5,
        min_value=1.0,
        max_value=15.0,
    ),
    SsksSettingDefinition(
        setting_key="RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE",
        display_name="Relationship Batch Size",
        description="Maximum number of pending candidate relationships processed in a single advisory AI batch request.",
        category="RELATIONSHIP_ANALYSIS",
        value_type="INTEGER",
        default_value=5,
        min_value=1.0,
        max_value=20.0,
    ),
    SsksSettingDefinition(
        setting_key="RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS",
        display_name="Max Input Characters",
        description="Maximum character budget for sanitized candidate relationship prompt fields sent to Gemini.",
        category="RELATIONSHIP_ANALYSIS",
        value_type="INTEGER",
        default_value=2000,
        min_value=200.0,
        max_value=10000.0,
    ),
    SsksSettingDefinition(
        setting_key="RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT",
        display_name="Context Retrieval Top-K",
        description="Number of existing canonical relationships and domain context items retrieved for relationship analysis.",
        category="RELATIONSHIP_ANALYSIS",
        value_type="INTEGER",
        default_value=5,
        min_value=1.0,
        max_value=15.0,
    ),
)

_DEFINITION_BY_KEY: dict[str, SsksSettingDefinition] = {
    d.setting_key: d for d in DEFAULT_SSKS_SETTING_DEFINITIONS
}


def _to_storage_text(value: str | int | float | bool, value_type: str) -> str:
    if value_type == "BOOLEAN":
        return "true" if bool(value) else "false"
    return str(value)


def parse_and_validate_ssks_setting_value(
    *,
    setting_key: str,
    raw_value: Any,
    value_type: str,
    min_value: float | Decimal | None = None,
    max_value: float | Decimal | None = None,
) -> tuple[str | int | float | bool, str]:
    """Validate and normalize an SSKS setting value against its type and hard safety bounds."""
    if not _VALID_SETTING_KEY_RE.match(setting_key):
        raise InvalidSsksSettingValueError(f"Invalid setting key format: {setting_key!r}")

    if raw_value is None:
        raise InvalidSsksSettingValueError(f"{setting_key} cannot be empty")

    # Enforce canonical hard limits independently of what is stored in DB rows.
    definition = _DEFINITION_BY_KEY.get(setting_key)
    eff_min = definition.min_value if definition and definition.min_value is not None else min_value
    eff_max = definition.max_value if definition and definition.max_value is not None else max_value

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
                raise InvalidSsksSettingValueError(
                    f"{setting_key} must be a boolean ('true' or 'false')"
                )
        else:
            raise InvalidSsksSettingValueError(f"{setting_key} must be a boolean")
        return parsed, ("true" if parsed else "false")

    if value_type == "STRING":
        if not isinstance(raw_value, str):
            raise InvalidSsksSettingValueError(f"{setting_key} must be a string")
        cleaned = raw_value.strip()
        if not cleaned:
            raise InvalidSsksSettingValueError(f"{setting_key} cannot be blank")
        if setting_key == "AI_PROVIDER_MODEL" and not _VALID_MODEL_ID_RE.match(cleaned):
            raise InvalidSsksSettingValueError(
                "AI_PROVIDER_MODEL must be a valid model identifier (2-100 alphanumeric, '.', '_', or '-' characters)"
            )
        return cleaned, cleaned

    if value_type == "INTEGER":
        if isinstance(raw_value, bool):
            raise InvalidSsksSettingValueError(f"{setting_key} must be an integer")
        if isinstance(raw_value, int):
            int_val = raw_value
        elif isinstance(raw_value, float):
            if not math.isfinite(raw_value) or not raw_value.is_integer():
                raise InvalidSsksSettingValueError(f"{setting_key} must be a whole integer")
            int_val = int(raw_value)
        elif isinstance(raw_value, str):
            stripped = raw_value.strip()
            if not re.fullmatch(r"[+-]?\d+", stripped):
                raise InvalidSsksSettingValueError(f"{setting_key} must be a valid integer")
            int_val = int(stripped)
        else:
            raise InvalidSsksSettingValueError(f"{setting_key} must be an integer")

        if eff_min is not None and int_val < float(eff_min):
            raise InvalidSsksSettingValueError(f"{setting_key} must be at least {int(float(eff_min))}")
        if eff_max is not None and int_val > float(eff_max):
            raise InvalidSsksSettingValueError(f"{setting_key} must be at most {int(float(eff_max))}")
        return int_val, str(int_val)

    if value_type == "DECIMAL":
        if isinstance(raw_value, bool):
            raise InvalidSsksSettingValueError(f"{setting_key} must be a decimal number")
        try:
            if isinstance(raw_value, (int, float)):
                dec_float = float(raw_value)
            elif isinstance(raw_value, Decimal):
                dec_float = float(raw_value)
            elif isinstance(raw_value, str):
                stripped = raw_value.strip()
                if not stripped:
                    raise InvalidSsksSettingValueError(f"{setting_key} cannot be empty")
                dec_float = float(stripped)
            else:
                raise InvalidSsksSettingValueError(f"{setting_key} must be a decimal number")
        except ValueError as exc:
            raise InvalidSsksSettingValueError(f"{setting_key} must be a valid decimal number") from exc

        if not math.isfinite(dec_float):
            raise InvalidSsksSettingValueError(f"{setting_key} must be finite")
        if eff_min is not None and dec_float < float(eff_min):
            raise InvalidSsksSettingValueError(f"{setting_key} must be at least {float(eff_min)}")
        if eff_max is not None and dec_float > float(eff_max):
            raise InvalidSsksSettingValueError(f"{setting_key} must be at most {float(eff_max)}")
        normalized_float = round(dec_float, 6)
        return normalized_float, str(normalized_float)

    raise InvalidSsksSettingValueError(f"Unsupported value_type {value_type!r} for {setting_key}")


@dataclass(frozen=True)
class EntityAnalysisRuntimeConfig:
    """Authoritative runtime configuration for the candidate entity analysis pipeline."""

    max_batch_size: int
    max_input_characters: int
    top_k_context: int
    model_id: str
    timeout_seconds: float
    max_retries: int


@dataclass(frozen=True)
class RelationshipAnalysisRuntimeConfig:
    """Authoritative runtime configuration for the candidate relationship analysis pipeline."""

    max_batch_size: int
    max_input_characters: int
    top_k_context: int
    model_id: str
    timeout_seconds: float
    max_retries: int


class SsksSettingsService:
    """Manages persistent SSKS AI provider and candidate analysis settings."""

    def __init__(self, session: AsyncSession, env_settings: Settings | None = None) -> None:
        self.session = session
        self.repo = SystemSettingsRepository(session)
        self.env_settings = env_settings or get_settings()

    def _ai_provider_status(self) -> AiProviderStatusOut:
        return AiProviderStatusOut(
            provider="Gemini",
            api_key_configured=bool((self.env_settings.gemini_api_key or "").strip()),
        )

    def _to_schema(self, row: SystemSetting) -> SsksSettingOut:
        definition = _DEFINITION_BY_KEY.get(row.setting_key)
        min_val = (
            definition.min_value
            if definition and definition.min_value is not None
            else (float(row.min_value) if row.min_value is not None else None)
        )
        max_val = (
            definition.max_value
            if definition and definition.max_value is not None
            else (float(row.max_value) if row.max_value is not None else None)
        )
        parsed_val, _ = parse_and_validate_ssks_setting_value(
            setting_key=row.setting_key,
            raw_value=row.value_text,
            value_type=row.value_type,
            min_value=min_val,
            max_value=max_val,
        )
        return SsksSettingOut(
            setting_key=row.setting_key,
            display_name=row.display_name,
            description=row.description,
            category=row.category,  # type: ignore[arg-type]
            value=parsed_val,
            value_type=row.value_type,  # type: ignore[arg-type]
            min_value=min_val,
            max_value=max_val,
            updated_at=row.updated_at,
            updated_by=row.updated_by,
        )

    async def ensure_defaults_seeded(self) -> list[SystemSetting]:
        """Seed missing default SSKS settings rows when storage is available."""
        try:
            existing = await self.repo.list_all()
        except (ProgrammingError, OperationalError) as exc:
            raise SsksSettingsStorageUnavailableError(
                "ssks.system_settings table is unavailable; apply migration 012 first."
            ) from exc

        existing_keys = {row.setting_key for row in existing}
        seeded_any = False
        for definition in DEFAULT_SSKS_SETTING_DEFINITIONS:
            if definition.setting_key not in existing_keys:
                await self.repo.create_if_missing(
                    SystemSetting(
                        setting_key=definition.setting_key,
                        display_name=definition.display_name,
                        description=definition.description,
                        category=definition.category,
                        value_text=_to_storage_text(
                            definition.default_value, definition.value_type
                        ),
                        value_type=definition.value_type,
                        min_value=(
                            Decimal(str(definition.min_value))
                            if definition.min_value is not None
                            else None
                        ),
                        max_value=(
                            Decimal(str(definition.max_value))
                            if definition.max_value is not None
                            else None
                        ),
                        updated_by="system",
                    )
                )
                seeded_any = True

        if seeded_any:
            await self.session.commit()
            return await self.repo.list_all()
        return existing

    async def list_settings(self) -> SsksSettingsListResponse:
        rows = await self.ensure_defaults_seeded()
        items = [
            self._to_schema(row)
            for row in rows
            if row.setting_key in _DEFINITION_BY_KEY
        ]
        return SsksSettingsListResponse(
            settings=items,
            ai_provider_status=self._ai_provider_status(),
        )

    async def update_setting(
        self,
        *,
        setting_key: str,
        raw_value: Any,
        updated_by: str,
    ) -> SsksSettingUpdateResponse:
        if not _VALID_SETTING_KEY_RE.match(setting_key) or setting_key not in _DEFINITION_BY_KEY:
            raise SsksSettingNotFoundError(f"Setting '{setting_key}' was not found")

        await self.ensure_defaults_seeded()
        row = await self.repo.get_by_key(setting_key)
        if row is None:
            raise SsksSettingNotFoundError(f"Setting '{setting_key}' was not found")

        definition = _DEFINITION_BY_KEY[setting_key]
        _, value_text = parse_and_validate_ssks_setting_value(
            setting_key=setting_key,
            raw_value=raw_value,
            value_type=definition.value_type,
            min_value=definition.min_value,
            max_value=definition.max_value,
        )

        row.value_text = value_text
        row.updated_at = datetime.now(timezone.utc)
        row.updated_by = updated_by
        await self.session.commit()
        await self.session.refresh(row)

        return SsksSettingUpdateResponse(
            setting=self._to_schema(row),
            ai_provider_status=self._ai_provider_status(),
        )

    async def load_entity_analysis_runtime_config(self) -> EntityAnalysisRuntimeConfig:
        """Load current entity analysis and AI provider settings with env fallbacks."""
        values: dict[str, Any] = {
            "AI_PROVIDER_MODEL": (self.env_settings.gemini_model or "").strip() or "gemini-3.5-flash-lite",
            "AI_PROVIDER_TIMEOUT_SECONDS": int(round(self.env_settings.gemini_timeout_seconds)),
            "AI_PROVIDER_MAX_RETRIES": int(self.env_settings.gemini_max_retries),
            "ENTITY_ANALYSIS_MAX_BATCH_SIZE": int(self.env_settings.candidate_analysis_max_batch_size),
            "ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS": 2000,
            "ENTITY_ANALYSIS_TOP_K_CONTEXT": int(self.env_settings.candidate_analysis_top_k_context),
        }
        try:
            rows = await self.repo.list_all()
        except (ProgrammingError, OperationalError):
            rows = []

        for row in rows:
            definition = _DEFINITION_BY_KEY.get(row.setting_key)
            if definition is None or row.setting_key not in values:
                continue
            try:
                parsed_val, _ = parse_and_validate_ssks_setting_value(
                    setting_key=row.setting_key,
                    raw_value=row.value_text,
                    value_type=definition.value_type,
                    min_value=definition.min_value,
                    max_value=definition.max_value,
                )
                values[row.setting_key] = parsed_val
            except InvalidSsksSettingValueError:
                continue

        return EntityAnalysisRuntimeConfig(
            max_batch_size=max(1, min(20, int(values["ENTITY_ANALYSIS_MAX_BATCH_SIZE"]))),
            max_input_characters=max(200, min(10000, int(values["ENTITY_ANALYSIS_MAX_INPUT_CHARACTERS"]))),
            top_k_context=max(1, min(15, int(values["ENTITY_ANALYSIS_TOP_K_CONTEXT"]))),
            model_id=str(values["AI_PROVIDER_MODEL"]),
            timeout_seconds=float(max(5, min(120, int(values["AI_PROVIDER_TIMEOUT_SECONDS"])))),
            max_retries=max(0, min(5, int(values["AI_PROVIDER_MAX_RETRIES"]))),
        )

    async def load_relationship_analysis_runtime_config(self) -> RelationshipAnalysisRuntimeConfig:
        """Load current relationship analysis and AI provider settings with env fallbacks."""
        values: dict[str, Any] = {
            "AI_PROVIDER_MODEL": (self.env_settings.gemini_model or "").strip() or "gemini-3.5-flash-lite",
            "AI_PROVIDER_TIMEOUT_SECONDS": int(round(self.env_settings.gemini_timeout_seconds)),
            "AI_PROVIDER_MAX_RETRIES": int(self.env_settings.gemini_max_retries),
            "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE": 5,
            "RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS": 2000,
            "RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT": 5,
        }
        try:
            rows = await self.repo.list_all()
        except (ProgrammingError, OperationalError):
            rows = []

        for row in rows:
            definition = _DEFINITION_BY_KEY.get(row.setting_key)
            if definition is None or row.setting_key not in values:
                continue
            try:
                parsed_val, _ = parse_and_validate_ssks_setting_value(
                    setting_key=row.setting_key,
                    raw_value=row.value_text,
                    value_type=definition.value_type,
                    min_value=definition.min_value,
                    max_value=definition.max_value,
                )
                values[row.setting_key] = parsed_val
            except InvalidSsksSettingValueError:
                continue

        return RelationshipAnalysisRuntimeConfig(
            max_batch_size=max(1, min(20, int(values["RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE"]))),
            max_input_characters=max(
                200, min(10000, int(values["RELATIONSHIP_ANALYSIS_MAX_INPUT_CHARACTERS"]))
            ),
            top_k_context=max(1, min(15, int(values["RELATIONSHIP_ANALYSIS_TOP_K_CONTEXT"]))),
            model_id=str(values["AI_PROVIDER_MODEL"]),
            timeout_seconds=float(max(5, min(120, int(values["AI_PROVIDER_TIMEOUT_SECONDS"])))),
            max_retries=max(0, min(5, int(values["AI_PROVIDER_MAX_RETRIES"]))),
        )
