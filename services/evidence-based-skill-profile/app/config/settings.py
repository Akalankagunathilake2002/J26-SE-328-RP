from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

SERVICE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "evidence-based-skill-profile"
    version: str = "0.1.0"
    # Websites allowed to call the service directly (local development without the gateway).
    cors_origins: list[str] = ["http://localhost:3000"]
    database_url: str = "postgresql+asyncpg://skillbridge:skillbridge@localhost:5432/profile_db"
    dictionary_path: Path = SERVICE_DIR / "data" / "dictionary" / "clean_skills.csv"
    matcher_rules_path: Path = SERVICE_DIR / "data" / "dictionary" / "matcher_rules.csv"
    esco_skills_path: Path = SERVICE_DIR / "data" / "esco" / "skills_en.csv"
    ssks_external_ids_path: Path = (
        SERVICE_DIR.parent / "shared-skill-knowledge" / "seed" / "import_ready" / "external_ids.csv"
    )
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    # Cross-encoder that re-ranks the top semantic candidates. On the 53-term dev set it added one
    # correct paraphrase (83.0% -> 84.9%, scripts/evaluate_normalisation.py): small, not yet proven.
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L6-v2"
    use_reranker: bool = True
    # Second extraction layer (TAF task 4): GLiNER zero-shot skill extraction.
    use_neural_extraction: bool = True
    gliner_model: str = "urchade/gliner_small-v2.1"
    # Asked for; only keep_labels are used, the others draw job titles, degrees and employers away.
    gliner_labels: list[str] = ["skill", "tool", "technology", "job title", "degree",
                                "organization"]
    gliner_keep_labels: list[str] = ["skill", "tool", "technology"]
    gliner_threshold: float = 0.5
    # A GLiNER phrase linked only by meaning needs this cosine; weaker links go to `unlinked`.
    neural_semantic_min: float = 0.65
    # Evidence type for CV sentences (TAF task 6): "setfit" (v2, trained by
    # scripts/train_evidence_model.py into evidence_model_dir) or "rules" (v1 baseline). Without a
    # trained model, setfit falls back to the rules with a warning.
    evidence_classifier: str = "setfit"
    evidence_model_dir: Path = SERVICE_DIR / "models" / "evidence-setfit"
    # Certificate detection (TAF task 2): "model" (Look + Read, app/collection/certificate_model.py,
    # trained by scripts/train_certificate_model.py into certificate_model_dir) or "rules" (the
    # old word rules, the baseline). Without the model files, "model" falls back to the rules.
    certificate_detector: str = "model"
    certificate_model_dir: Path = SERVICE_DIR / "data" / "certificate_probes"
    certificate_image_model: str = "google/siglip-base-patch16-224"
    # Experience letter detection (TAF task 2): "model" (app/collection/experience_model.py,
    # trained by scripts/train_experience_model.py into experience_model_dir) or "off".
    experience_detector: str = "model"
    experience_model_dir: Path = SERVICE_DIR / "data" / "experience_probe"
    # GitHub portfolio links (TAF task 2). A token raises the API limit from 60 to 5,000 an hour.
    github_token: str = ""
    github_max_repos: int = 8
    github_min_language_share: float = 0.05
    index_dir: Path = SERVICE_DIR / "data" / "index"
    # Live link to SSKS (app/integrations/ssks.py): C02-only skills are proposed as candidates.
    # Empty URL: switched off, those skills are saved for C03 as UNMAPPED.
    ssks_url: str = ""  # e.g. http://shared-skill-knowledge:8005/ssks
    ssks_service_key: str = ""  # SSKS's internal service key (X-Internal-Service-Key)
    ssks_timeout_seconds: float = 5.0
    ssks_recheck_minutes: int = 60  # how often a pending candidate is checked again
    # Unlinked phrases sent to SSKS (app/profile/ssks_link.py): short, confident ones only.
    ssks_phrase_max_words: int = 4
    ssks_phrase_min_score: float = 0.6
    ssks_max_proposals_per_build: int = 20
    auth_url: str = "http://auth-service:8006/auth"


@lru_cache
def get_settings() -> Settings:
    return Settings()
