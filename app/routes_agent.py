"""Browser-facing agent endpoints. The server owns the conversation state."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import text

from . import agent, llm, sessions, usage
from .config import get_settings
from .schemas import ChatIn
from .security import rate_limit

router = APIRouter(prefix="/api", tags=["agent"], dependencies=[Depends(rate_limit)])


def _llm_error(exc: llm.LLMUnavailable) -> HTTPException:
    if exc.status == 429:
        return HTTPException(429, "The assistant is busy right now. Please try again in a moment.")
    return HTTPException(exc.status if exc.status in (500, 502) else 503, "The assistant is temporarily unavailable.")


@router.get("/config")
def public_config():
    s = get_settings()
    return {"brand": s.brand_name, "agent": s.agent_name, "ready": bool(s.llm_api_key)}


@router.post("/session")
def new_session():
    session = sessions.Session(id=uuid.uuid4().hex, channel="web")
    greeting = agent.start(session)
    return {"session_id": sessions.pack(session), "greeting": greeting}


@router.post("/chat")
async def chat(body: ChatIn):
    session = sessions.unpack(body.session_id, agent.system_for("web"))
    if session is None or session.channel != "web":
        raise HTTPException(404, "Session expired. Please start a new call.")
    try:
        turn = await agent.run_turn(session, body.text)
    except llm.LLMUnavailable as exc:
        raise _llm_error(exc) from exc
    return {
        "session_id": "" if turn.end_call else sessions.pack(session),
        "reply": turn.reply,
        "result": turn.result,
        "ended": turn.end_call,
        "language": session.language,
        "emergency": turn.emergency,
        "chart": session.chart,
        "invalid": session.invalid,
        "tokens": session.tokens,
        "stage": agent.stage_of(session, turn.reply, turn.result is not None),
    }


@router.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    data = await audio.read()
    if len(data) > 5_000_000:
        raise HTTPException(413, "Audio clip too large.")
    try:
        text = await llm.transcribe(data, audio.filename or "clip.webm", audio.content_type or "audio/webm")
    except llm.LLMUnavailable as exc:
        raise _llm_error(exc) from exc
    return {"text": text}


@router.get("/health")
def health():
    from .db import session_factory

    s = get_settings()
    db_ok = True
    try:
        db = session_factory()()
        db.execute(text("select 1"))
        db.close()
    except Exception:
        db_ok = False
    return {
        "ok": db_ok,
        "llm_configured": bool(s.llm_api_key),
        "auth_enabled": bool(s.api_key),
        "twilio_signatures": bool(s.twilio_auth_token),
        "database": "postgres" if s.database_url.startswith("postgres") else "sqlite",
        "active_sessions": len(sessions.store),
        "tokens_today": usage.read()[0],
        "token_budget": s.daily_token_budget or None,
    }
