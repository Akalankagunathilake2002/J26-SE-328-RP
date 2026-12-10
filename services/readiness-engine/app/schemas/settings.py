from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


SettingValueType = Literal["STRING", "INTEGER", "DECIMAL", "BOOLEAN"]
SettingCategory = Literal["SCORING", "DISCOVERY"]


class EngineSettingOut(BaseModel):
    setting_key: str
    display_name: str
    description: str
    category: SettingCategory
    value: str | int | float | bool
    value_type: SettingValueType
    default_value: str | int | float | bool
    min_value: float | None = None
    max_value: float | None = None
    updated_at: datetime
    updated_by: str | None = None

    model_config = ConfigDict(from_attributes=True)


class EngineSettingsListResponse(BaseModel):
    active_config_version: str
    settings: list[EngineSettingOut] = Field(default_factory=list)


class EngineSettingUpdateRequest(BaseModel):
    value: Any = Field(..., description="New typed value for the setting")


class EngineSettingUpdateResponse(BaseModel):
    active_config_version: str
    setting: EngineSettingOut


class ScoringConfigSnapshotOut(BaseModel):
    config_version: str
    config_payload: dict[str, Any]
    created_at: datetime
    created_by: str | None = None

    model_config = ConfigDict(from_attributes=True)
