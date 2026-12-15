"""Twilio voice webhooks. Twilio does speech-to-text and text-to-speech; we supply the brain.

call in -> /twilio/voice  -> greeting inside <Gather input="speech">
caller speaks -> /twilio/gather -> agent turn -> <Say> + next <Gather>, or <Hangup/> after a save
call ends -> /twilio/status -> session dropped
"""

from __future__ import annotations

import logging
from xml.sax.saxutils import escape

from fastapi import APIRouter, Request, Response

from . import agent
from .security import verify_twilio
from .sessions import store

log = logging.getLogger("abd.twilio")
router = APIRouter(prefix="/twilio", tags=["telephony"])

VOICES = {"en": ("Polly.Joanna", "en-US"), "es": ("Polly.Lupe", "es-US")}
APOLOGY = {
    "en": "I'm sorry, I'm having a technical problem and couldn't finish. Please call back in a few minutes.",
    "es": "Lo siento, tengo un problema técnico. Por favor llame de nuevo en unos minutos.",
}
NO_SPEECH = {
    "en": "I didn't hear anything, so I'll let you go. Feel free to call back any time. Goodbye.",
    "es": "No escuché nada, así que me despido. Puede llamar de nuevo cuando quiera. Adiós.",
}
NUDGE = {"en": "Are you still there? Whenever you're ready, just speak.", "es": "¿Sigue ahí? Cuando quiera, puede hablar."}


def _xml(inner: str) -> Response:
    return Response('<?xml version="1.0" encoding="UTF-8"?><Response>' + inner + "</Response>", media_type="application/xml")


def _say(text: str, lang: str) -> str:
    return f'<Say voice="{VOICES[lang][0]}">{escape(text)}</Say>'


def _gather(text: str, lang: str) -> str:
    voice, locale = VOICES[lang]
    return (
        '<Gather input="speech" action="/twilio/gather" method="POST" speechTimeout="auto" '
        f'speechModel="phone_call" language="{locale}" timeout="8">{_say(text, lang)}</Gather>'
    )


async def _params(request: Request) -> dict:
    form = await request.form()
    params = {k: str(v) for k, v in form.items()}
    verify_twilio(request, params)
    return params


@router.post("/voice")
async def incoming(request: Request):
    p = await _params(request)
    sid = p.get("CallSid", "")
    store.drop(sid)
    session = store.create("phone", session_id=sid)
    text = agent.start(session)
    log.info("call_started sid=%s", sid)
    return _xml(_gather(text, session.language))


@router.post("/gather")
async def gather(request: Request):
    p = await _params(request)
    sid, speech = p.get("CallSid", ""), (p.get("SpeechResult") or "").strip()
    session = store.get(sid)
    if session is None:
        return _xml(_say(APOLOGY["en"], "en") + "<Hangup/>")
    lang = session.language
    if not speech:
        return _xml(_gather(NUDGE[lang], lang) + _say(NO_SPEECH[lang], lang) + "<Hangup/>")
    try:
        turn = await agent.run_turn(session, speech)
    except Exception as exc:  # never leave the caller in silence
        log.error("turn_failed sid=%s err=%s", sid, type(exc).__name__)
        store.drop(sid)
        return _xml(_say(APOLOGY[lang], lang) + "<Hangup/>")
    lang = session.language  # the agent may have switched language this turn
    if turn.end_call:
        if turn.result:
            log.info("call_saved sid=%s type=%s", sid, turn.result.get("type"))
        store.drop(sid)
        return _xml(_say(turn.reply, lang) + "<Hangup/>")
    return _xml(_gather(turn.reply, lang))


@router.post("/status")
async def status(request: Request):
    p = await _params(request)
    store.drop(p.get("CallSid", ""))
    log.info("call_ended sid=%s status=%s", p.get("CallSid", ""), p.get("CallStatus", ""))
    return _xml("")
