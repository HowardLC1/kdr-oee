"""Settings from environment / .env files (all variables use the OEE_ prefix).

Lookup order (later wins): backend/.env, <repo>/.env, then the file named by
the OEE_ENV_FILE environment variable — use it to keep the LLM key outside the repo.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
DATA_ROOT = REPO_DIR / "KDR_OEE_Teams"


def _env_files() -> tuple[Path, ...]:
    files = [BACKEND_DIR / ".env", REPO_DIR / ".env"]
    extra = os.environ.get("OEE_ENV_FILE")
    if extra:
        files.append(Path(extra))
    return tuple(files)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_env_files(), env_file_encoding="utf-8", env_prefix="OEE_", extra="ignore"
    )

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'oee.db').as_posix()}"
    data_dirs: list[Path] = [DATA_ROOT / "basic" / "S01", DATA_ROOT / "advanced"]
    auto_import: bool = True
    # Built frontend served by FastAPI itself (hosting as one service); absent in dev → Vite serves it.
    static_dir: Path = REPO_DIR / "frontend" / "dist"
    demo_mode: bool = False
    session_hours: int = Field(default=12, ge=1, le=72)
    secure_cookie: bool = False
    # Machine gateway → POST /api/ingest with `Authorization: Bearer <token>`. Empty = only logged-in users with
    # the import right can push data. Generate with: python -c "import secrets; print(secrets.token_urlsafe(32))"
    ingest_token: SecretStr | None = None

    # LLM (OpenAI-compatible). Without a key the rule-based provider is used.
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 8.0
    # Comma-separated models tried in order when the main one is overloaded (429/5xx/timeout).
    llm_fallback_models: str = ""
    llm_retry_delay_s: float = Field(default=2.0, ge=0, le=30)
    # How many master decisions are shown to the LLM as worked examples (in-context learning).
    llm_examples: int = Field(default=6, ge=0, le=30)

    @property
    def llm_configured(self) -> bool:
        return self.llm_api_key is not None and bool(self.llm_api_key.get_secret_value())

    @property
    def llm_models(self) -> list[str]:
        extra = [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]
        return [self.llm_model] + [m for m in extra if m != self.llm_model]


@lru_cache
def get_settings() -> Settings:
    return Settings()
