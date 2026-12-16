from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "shared-skill-knowledge"
    version: str = "0.1.0"
    database_url: str = "postgresql+asyncpg://skillbridge:skillbridge@localhost:5432/ssks_db"
    db_schema: str | None = None
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_issuer: str | None = None
    jwt_audience: str | None = None
    auth_url: str | None = None
    internal_service_key: str = Field(
        default="",
        validation_alias=AliasChoices("INTERNAL_SERVICE_KEY", "SSKS_INTERNAL_SERVICE_KEY"),
    )
    taxonomy_cache_ttl_seconds: float = Field(default=300.0, ge=0.0)
    fuzzy_min_score: float = Field(default=0.82, ge=0.0, le=1.0)
    fuzzy_min_length: int = Field(default=4, ge=1)
    fuzzy_ambiguity_margin: float = Field(default=0.05, ge=0.0, le=1.0)
    fuzzy_max_suggestions: int = Field(default=3, ge=1, le=10)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_revision: str = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
    embedding_dimension: int = 384
    embedding_lease_seconds: int = Field(default=120, ge=10)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)
    embedding_inference_timeout_seconds: float = Field(default=30.0, ge=1.0)
    embedding_job_stale_seconds: int = Field(default=600, ge=30)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=20.0, ge=1.0)
    gemini_max_retries: int = Field(default=2, ge=0, le=5)
    candidate_analysis_max_batch_size: int = Field(default=5, ge=1, le=5)
    candidate_analysis_top_k_context: int = Field(default=5, ge=1, le=15)
    candidate_analysis_prompt_version: str = "v1"
    relationship_analysis_prompt_version: str = "v1"


@lru_cache
def get_settings() -> Settings:
    return Settings()
