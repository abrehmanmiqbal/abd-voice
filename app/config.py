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


def _default_sqlite() -> str:
    # a serverless filesystem is read-only except /tmp (wiped between instances; add a real database for persistence)
    if os.environ.get("VERCEL"):
        return "sqlite:////tmp/abd_voice.db"
    return f"sqlite:///{BASE_DIR / 'abd_voice.db'}"


def _public(value: str) -> str:
    """Budgets default ON for a public serverless deployment, OFF (0) elsewhere."""
    return value if os.environ.get("VERCEL") else "0"


def _normalize_db(url: str) -> str:
    """Hosted Postgres gives postgres:// or postgresql://; SQLAlchemy needs the driver named."""
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg2://" + url[len(old):]
    return url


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
    # On a public serverless deployment the budgets default ON; elsewhere 0 means no limit.
    daily_token_budget: int = field(default_factory=lambda: int(os.environ.get("DAILY_TOKEN_BUDGET", _public("150000"))))
    daily_stt_clips: int = field(default_factory=lambda: int(os.environ.get("DAILY_STT_CLIPS", _public("80"))))
    # Signs the call-state token the browser carries between turns (see sessions.pack). Falls back to a value
    # derived from the API key, so serverless instances agree without an extra setting.
    session_secret: str = field(default_factory=lambda: os.environ.get("SESSION_SECRET", ""))
    llm_timeout_s: float = field(default_factory=lambda: float(os.environ.get("LLM_TIMEOUT_S", "30")))
    llm_max_retries: int = field(default_factory=lambda: int(os.environ.get("LLM_MAX_RETRIES", "2")))

    # Storage
    database_url: str = field(default_factory=lambda: _normalize_db(
        os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL") or _default_sqlite()
    ))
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
