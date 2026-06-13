from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = PROJECT_ROOT.parent

# Prefer a project-local .env, then fall back to the workspace .env requested by
# the assignment. Existing environment variables still win.
load_dotenv(WORKSPACE_ROOT / ".env", override=False)
load_dotenv(PROJECT_ROOT / ".env", override=False)


class Settings(BaseSettings):
    app_name: str = "AI Gateway Guardrails"
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    default_model: str = Field(default="gpt-4o-mini", alias="OPENAI_MODEL")
    audit_log_path: Path = Field(default=PROJECT_ROOT / "logs" / "audit.jsonl")
    max_prompt_chars: int = 8000
    rate_limit_per_minute: int = Field(default=10, alias="RATE_LIMIT_PER_MINUTE")
    block_prompt_injection: bool = Field(default=True, alias="BLOCK_PROMPT_INJECTION")

    model_config = SettingsConfigDict(extra="ignore", populate_by_name=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
