from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    service_name: str = "readiness-engine"
    version: str = "0.1.0"
    database_url: str = ""
    db_schema: str | None = "readiness"

    # Candidate discovery settings
    ssks_base_url: str = "http://localhost:8005"
    ssks_internal_service_key: str = Field(
        default="",
        validation_alias=AliasChoices("SSKS_INTERNAL_SERVICE_KEY", "INTERNAL_SERVICE_KEY"),
    )
    auth_url: str = "http://auth-service:8006/auth"
    candidate_similarity_threshold: float = 0.60
    candidate_max_submissions_per_run: int = 10
    candidate_discovery_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    candidate_discovery_timeout_seconds: float = 10.0
    candidate_discovery_max_retries: int = 3

    # RAG explanation settings (Gemini)
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY"),
    )
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        validation_alias=AliasChoices("GEMINI_MODEL"),
    )
    gemini_timeout_seconds: float = 25.0

    @field_validator("gemini_api_key", "gemini_model", mode="before")
    @classmethod
    def _clean_gemini_setting(cls, value: object) -> str:
        if value is None:
            return ""
        cleaned = str(value).strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ("'", '"'):
            cleaned = cleaned[1:-1].strip()
        return cleaned


@lru_cache
def get_settings() -> Settings:
    return Settings()
