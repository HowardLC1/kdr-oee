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

    # LLM (OpenAI-compatible). Without a key the rule-based provider is used.
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr | None = None
    llm_model: str = "gpt-4o-mini"
    llm_timeout_s: float = 8.0

    @property
    def llm_configured(self) -> bool:
        return self.llm_api_key is not None and bool(self.llm_api_key.get_secret_value())


@lru_cache
def get_settings() -> Settings:
    return Settings()
