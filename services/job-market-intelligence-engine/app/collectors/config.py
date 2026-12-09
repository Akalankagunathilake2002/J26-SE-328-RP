"""Run settings: the site/sector mapping and environment variables.

Environment variables (or a git-ignored ``.env`` file in the service folder):

- ``SKILLBRIDGE_CONTACT``: optional contact address added to the User-Agent.
- ``SKILLBRIDGE_DATA_DIR``: where raw/ and processed/ are written. Default: ``<service>/data``.
- ``SKILLBRIDGE_SKILL_EXTRACTOR``: ``lexicon`` (default), ``ner`` or ``both`` (see app/processing/skills.py).
- ``SKILLBRIDGE_NER_MODEL``: folder of the trained NER model, needed for ``ner`` and ``both``.
- ``SKILLBRIDGE_SSKS_URL``: the Shared Skill Knowledge Service, e.g. http://localhost:8080/ssks.
  Not set: skills are not linked to SSKS IDs.
- ``SKILLBRIDGE_SSKS_SERVICE_KEY``: SSKS's internal service key (its ``INTERNAL_SERVICE_KEY``). SSKS only answers
  services that send it (header ``X-Internal-Service-Key``); without it SSKS refuses C01's lookups with 401.
- ``SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES``: ``true`` (default) or ``false``. Whether C01 proposes the skills and
  roles SSKS doesn't know as candidates (see app/processing/ssks_candidates.py).
- ``SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS``: a skill or role is proposed once it is in this many ads (default 2).
- ``SKILLBRIDGE_DATABASE_URL``: PostgreSQL to load the ads into (see app/database/loader.py).
  Not set: data stays in files only.
- ``SKILLBRIDGE_AUTH_URL``: the Auth Service, e.g. http://auth-service:8006/auth. Company job posts
  (app/companies/) check each caller's login through its /me. Not set: those endpoints answer 503.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.collectors.models import Category, SiteConfig

SERVICE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAPPING = SERVICE_ROOT / "config" / "sector_mapping.yaml"
DEFAULT_ENV_FILE = SERVICE_ROOT / ".env"


EXTRACTORS = ("lexicon", "ner", "both")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    contact: str | None
    skill_extractor: str = "lexicon"
    ner_model: Path | None = None
    ssks_url: str | None = None
    ssks_service_key: str | None = None
    ssks_submit_candidates: bool = True
    ssks_candidate_min_ads: int = 2
    database_url: str | None = None
    auth_url: str | None = None
    cv_retention_days: int = 180  # CVs of company jobs closed longer ago are deleted (0: kept)
    required_proficiency: bool = False  # role profiles get required proficiency levels (C03 review first)


def load_settings(env: Mapping[str, str] | None = None, env_file: Path = DEFAULT_ENV_FILE) -> Settings:
    """Settings from ``env`` (default: the process environment), falling back to ``env_file``."""
    values = {**read_env_file(env_file), **(os.environ if env is None else env)}
    extractor = (values.get("SKILLBRIDGE_SKILL_EXTRACTOR") or "lexicon").strip().lower()
    if extractor not in EXTRACTORS:
        raise ValueError(f"SKILLBRIDGE_SKILL_EXTRACTOR must be one of {', '.join(EXTRACTORS)}, not {extractor!r}")
    ner_model = values.get("SKILLBRIDGE_NER_MODEL")
    return Settings(
        data_dir=Path(values.get("SKILLBRIDGE_DATA_DIR") or SERVICE_ROOT / "data"),
        contact=values.get("SKILLBRIDGE_CONTACT") or None,
        skill_extractor=extractor,
        ner_model=Path(ner_model) if ner_model else None,
        ssks_url=values.get("SKILLBRIDGE_SSKS_URL") or None,
        ssks_service_key=(values.get("SKILLBRIDGE_SSKS_SERVICE_KEY") or "").strip() or None,
        ssks_submit_candidates=_flag(values.get("SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES"), True,
                                     "SKILLBRIDGE_SSKS_SUBMIT_CANDIDATES"),
        ssks_candidate_min_ads=_positive(values.get("SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS"), 2,
                                         "SKILLBRIDGE_SSKS_CANDIDATE_MIN_ADS"),
        database_url=values.get("SKILLBRIDGE_DATABASE_URL") or None,
        auth_url=(values.get("SKILLBRIDGE_AUTH_URL") or "").rstrip("/") or None,
        cv_retention_days=_whole(values.get("SKILLBRIDGE_CV_RETENTION_DAYS"), 180, "SKILLBRIDGE_CV_RETENTION_DAYS"),
        required_proficiency=_flag(values.get("SKILLBRIDGE_REQUIRED_PROFICIENCY"), False,
                                   "SKILLBRIDGE_REQUIRED_PROFICIENCY"),
    )


def _flag(value: str | None, default: bool, name: str) -> bool:
    value = (value or "").strip().lower()
    if not value:
        return default
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be true or false, not {value!r}")


def _whole(value: str | None, default: int, name: str) -> int:
    value = (value or "").strip()
    if not value:
        return default
    if not value.isdigit():
        raise ValueError(f"{name} must be a whole number (0 or more), not {value!r}")
    return int(value)


def _positive(value: str | None, default: int, name: str) -> int:
    value = (value or "").strip()
    if not value:
        return default
    if not value.isdigit() or int(value) < 1:
        raise ValueError(f"{name} must be a whole number of at least 1, not {value!r}")
    return int(value)


def read_env_file(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values


def load_sectors(path: Path = DEFAULT_MAPPING) -> list[str]:
    return list(yaml.safe_load(path.read_text(encoding="utf-8"))["sectors"])


def load_sector_domains(path: Path = DEFAULT_MAPPING) -> dict[str, str]:
    """Sector → SSKS domain id: the fallback domain of roles SSKS doesn't know yet."""
    return dict(yaml.safe_load(path.read_text(encoding="utf-8")).get("ssks_domains") or {})


def load_agriculture_keywords(path: Path = DEFAULT_MAPPING) -> list[str]:
    return list(yaml.safe_load(path.read_text(encoding="utf-8"))["agriculture_keywords"])


def load_sites(path: Path = DEFAULT_MAPPING) -> dict[str, SiteConfig]:
    """Every site in the mapping, enabled or not, with its categories per sector."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    sites = {}
    for name, site in data["sites"].items():
        categories = {
            sector: tuple(
                Category(name=item["name"], code=item.get("code"), id=item.get("id"))
                for item in site["categories"].get(sector, [])
            )
            for sector in data["sectors"]
        }
        sites[name] = SiteConfig(
            name=name,
            enabled=bool(site["enabled"]),
            base_url=site["base_url"].rstrip("/"),
            categories=categories,
            disabled_reason=site.get("disabled_reason"),
        )
    return sites
