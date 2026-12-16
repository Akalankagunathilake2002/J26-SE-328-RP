from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

SsksSettingValueType = Literal["STRING", "INTEGER", "DECIMAL", "BOOLEAN"]
SsksSettingCategory = Literal["AI_PROVIDER", "ENTITY_ANALYSIS", "RELATIONSHIP_ANALYSIS"]


class AiProviderStatusOut(BaseModel):
    """Non-secret status of the shared Gemini provider configuration."""

    provider: str
    api_key_configured: bool


class SsksSettingOut(BaseModel):
    """Public representation of a persistent SSKS system setting."""

    model_config = ConfigDict(from_attributes=True)

    setting_key: str
    display_name: str
    description: str
    category: SsksSettingCategory
    value: str | int | float | bool
    value_type: SsksSettingValueType
    min_value: float | None = None
    max_value: float | None = None
    updated_at: datetime | None = None
    updated_by: str | None = None


class SsksSettingsListResponse(BaseModel):
    """Response payload for GET /ssks/settings."""

    settings: list[SsksSettingOut]
    ai_provider_status: AiProviderStatusOut


class SsksSettingUpdateRequest(BaseModel):
    """Request payload for PUT /ssks/settings/{setting_key}."""

    value: str | int | float | bool


class SsksSettingUpdateResponse(BaseModel):
    """Response payload after updating a persistent SSKS system setting."""

    setting: SsksSettingOut
    ai_provider_status: AiProviderStatusOut
