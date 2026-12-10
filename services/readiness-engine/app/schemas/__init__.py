"""Pydantic schemas for C03 Readiness Engine."""

from app.schemas.analysis import (
    AnalysisCreateRequest,
    AnalysisDetailResponse,
    AnalysisHistoryItem,
    AnalysisHistoryResponse,
    C04AnalysisResponse,
    PrioritySkillOut,
    SkillResultDetailOut,
)
from app.schemas.profile_validation import (
    IndustryProfileInput,
    IndustryRequirementInput,
    ProfileValidationError,
    UserSkillInput,
    UserSkillProfileInput,
    validate_industry_profile,
    validate_user_skill_profile,
)
from app.schemas.profiles import (
    IndustryProfileDetailResponse,
    IndustryProfileListItem,
    IndustryProfileSyncStatusOut,
)
from app.schemas.settings import (
    EngineSettingOut,
    EngineSettingsListResponse,
    EngineSettingUpdateRequest,
    EngineSettingUpdateResponse,
    ScoringConfigSnapshotOut,
)
from app.schemas.report import (
    AnalysisReportResponse,
    PriorityExplanationOut,
    ReadinessSummaryOut,
    RelationshipExplanationOut,
    SkillExplanationOut,
)

__all__ = [
    "AnalysisCreateRequest",
    "AnalysisDetailResponse",
    "AnalysisHistoryItem",
    "AnalysisHistoryResponse",
    "AnalysisReportResponse",
    "C04AnalysisResponse",
    "EngineSettingOut",
    "EngineSettingUpdateRequest",
    "EngineSettingUpdateResponse",
    "EngineSettingsListResponse",
    "IndustryProfileDetailResponse",
    "IndustryProfileInput",
    "IndustryProfileListItem",
    "IndustryProfileSyncStatusOut",
    "IndustryRequirementInput",
    "PriorityExplanationOut",
    "PrioritySkillOut",
    "ProfileValidationError",
    "ReadinessSummaryOut",
    "RelationshipExplanationOut",
    "ScoringConfigSnapshotOut",
    "SkillExplanationOut",
    "SkillResultDetailOut",
    "UserSkillInput",
    "UserSkillProfileInput",
    "validate_industry_profile",
    "validate_user_skill_profile",
]
