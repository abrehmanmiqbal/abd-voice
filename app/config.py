"""Runtime configuration. Everything comes from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Branding: change these two and the whole product renames itself.
    brand_name: str = field(default_factory=lambda: os.environ.get("BRAND_NAME", "ABD Voice"))
    agent_name: str = field(default_factory=lambda: os.environ.get("AGENT_NAME", "Ava"))

    # LLM + speech-to-text (any OpenAI-compatible provider; Groq by default)
    llm_api_key: str = field(default_factory=lambda: os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY", ""))
    llm_base_url: str = field(
        default_factory=lambda: os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
    )
    llm_model: str = field(
        default_factory=lambda: os.environ.get("LLM_MODEL") or os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")
    )
    stt_model: str = field(
        default_factory=lambda: os.environ.get("STT_MODEL") or os.environ.get("GROQ_WHISPER_MODEL", "whisper-large-v3-turbo")
    )
    # Cost controls
    llm_max_tokens: int = field(default_factory=lambda: int(os.environ.get("LLM_MAX_TOKENS", "400")))
    llm_reasoning_effort: str = field(default_factory=lambda: os.environ.get("LLM_REASONING_EFFORT", "low"))
    history_turns: int = field(default_factory=lambda: int(os.environ.get("HISTORY_TURNS", "4")))
    daily_token_budget: int = field(default_factory=lambda: int(os.environ.get("DAILY_TOKEN_BUDGET", "0")))
    daily_stt_clips: int = field(default_factory=lambda: int(os.environ.get("DAILY_STT_CLIPS", "0")))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("LLM_TIMEOUT_S", "30")))
    llm_max_retries: int = field(default_factory=lambda: int(os.environ.get("LLM_MAX_RETRIES", "2")))

    # Storage
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'abd_voice.db'}"))
    seed_demo: bool = field(default_factory=lambda: _bool("SEED_DEMO_PATIENTS", False))

    # Security
    api_key: str = field(default_factory=lambda: os.environ.get("API_KEY", ""))
    cors_origins: tuple = field(
        default_factory=lambda: tuple(o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip())
    )
    rate_limit_per_min: int = field(default_factory=lambda: int(os.environ.get("RATE_LIMIT_PER_MIN", "60")))

    # Telephony (optional). When TWILIO_AUTH_TOKEN is set, webhook signatures are enforced.
    twilio_auth_token: str = field(default_factory=lambda: os.environ.get("TWILIO_AUTH_TOKEN", ""))
    public_base_url: str = field(default_factory=lambda: os.environ.get("PUBLIC_BASE_URL", "").rstrip("/"))

    # Sessions
    session_ttl_s: int = field(default_factory=lambda: int(os.environ.get("SESSION_TTL_S", "3600")))
    max_turns_per_session: int = field(default_factory=lambda: int(os.environ.get("MAX_TURNS", "40")))

    log_level: str = field(default_factory=lambda: os.environ.get("LOG_LEVEL", "INFO"))


def get_settings() -> Settings:
    """Read fresh each call so tests can change the environment."""
    return Settings()
