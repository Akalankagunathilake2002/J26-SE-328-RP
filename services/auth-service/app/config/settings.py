from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Service settings, read from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    service_name: str = "auth-service"
    version: str = "0.1.0"
    database_url: str = "postgresql+asyncpg://skillbridge:skillbridge@localhost:5432/auth_db"
    jwt_secret: str = Field(min_length=32)  # required; no default so a weak secret is never used silently
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    # Email (password reset links, security notices). Without smtp_host, emails are skipped and logged.
    # Gmail: smtp.gmail.com, port 587 (STARTTLS), the account address as user and a Google "app password".
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""                 # defaults to smtp_user
    smtp_from_name: str = "Skillaro"
    # Where the frontend runs, for links in emails (e.g. https://skillaro.dilmithranasinghe.com)
    app_url: str = "http://localhost:3000"
    password_reset_minutes: int = 30


@lru_cache
def get_settings() -> Settings:
    return Settings()
