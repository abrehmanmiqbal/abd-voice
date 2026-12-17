"""Thin async client for an OpenAI-compatible chat + transcription API."""

from __future__ import annotations

import asyncio
import datetime
import logging

import httpx

from .config import get_settings

log = logging.getLogger("abd.llm")
UA = "abd-voice/2.0"


class LLMUnavailable(Exception):
    """The model provider is down, rate limited or misconfigured."""

    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.status = status


class _Meter:
    """Counts tokens and speech clips per UTC day, so a public demo cannot drain the provider account."""

    def __init__(self):
        self.day = ""
        self.tokens = 0
        self.clips = 0

    def roll(self):
        today = datetime.datetime.now(datetime.UTC).date().isoformat()
        if today != self.day:
            self.day, self.tokens, self.clips = today, 0, 0


meter = _Meter()


def check_budget(kind: str = "tokens") -> None:
    s = get_settings()
    meter.roll()
    if kind == "tokens" and s.daily_token_budget and meter.tokens >= s.daily_token_budget:
        raise LLMUnavailable("daily token budget reached", 429)
    if kind == "clips" and s.daily_stt_clips and meter.clips >= s.daily_stt_clips:
        raise LLMUnavailable("daily speech budget reached", 429)


async def _post(url: str, *, retries: int, **kwargs) -> httpx.Response:
    s = get_settings()
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with httpx.AsyncClient(timeout=s.llm_timeout_s) as client:
                r = await client.post(url, **kwargs)
        except httpx.HTTPError as exc:
            last = exc
            log.warning("llm_network_error attempt=%d err=%s", attempt, type(exc).__name__)
        else:
            if r.status_code == 429 or r.status_code >= 500:
                last = LLMUnavailable(f"provider returned {r.status_code}", 429 if r.status_code == 429 else 503)
                log.warning("llm_retryable status=%d attempt=%d", r.status_code, attempt)
                wait = min(float(r.headers.get("retry-after", 0) or 0), 3.0) or 0.4 * (2**attempt)
                if attempt < retries:
                    await asyncio.sleep(wait)
                    continue
                raise last
            return r
        if attempt < retries:
            await asyncio.sleep(0.4 * (2**attempt))
    raise LLMUnavailable(f"provider unreachable: {type(last).__name__}") from last


async def chat(messages: list, tools: list | None = None) -> dict:
    """Return the assistant message dict (content and/or tool_calls)."""
    s = get_settings()
    if not s.llm_api_key:
        raise LLMUnavailable("LLM_API_KEY is not configured on the server.", 500)
    check_budget("tokens")
    payload = {"model": s.llm_model, "messages": messages, "temperature": 0.3, "max_completion_tokens": s.llm_max_tokens}
    if s.llm_reasoning_effort and "gpt-oss" in s.llm_model:
        payload["reasoning_effort"] = s.llm_reasoning_effort
    if tools:
        payload.update(tools=tools, tool_choice="auto")
    r = await _post(
        f"{s.llm_base_url}/chat/completions",
        retries=s.llm_max_retries,
        headers={"Authorization": f"Bearer {s.llm_api_key}", "User-Agent": UA},
        json=payload,
    )
    if r.status_code != 200:
        log.error("llm_error status=%d", r.status_code)
        raise LLMUnavailable(f"provider rejected the request ({r.status_code})", 502)
    body = r.json()
    used = (body.get("usage") or {}).get("total_tokens", 0)
    meter.tokens += used
    msg = body["choices"][0]["message"]
    msg["_usage"] = used
    return msg


async def transcribe(audio: bytes, filename: str, content_type: str) -> str:
    s = get_settings()
    if not s.llm_api_key:
        raise LLMUnavailable("LLM_API_KEY is not configured on the server.", 500)
    if len(audio) < 800:
        return ""
    check_budget("clips")
    meter.clips += 1
    r = await _post(
        f"{s.llm_base_url}/audio/transcriptions",
        retries=1,
        headers={"Authorization": f"Bearer {s.llm_api_key}", "User-Agent": UA},
        files={"file": (filename, audio, content_type)},
        data={"model": s.stt_model},
    )
    if r.status_code != 200:
        raise LLMUnavailable(f"transcription failed ({r.status_code})", 502)
    return (r.json().get("text") or "").strip()
