"""The agent loop: model turn -> tool calls -> guarded writes -> reply."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

from . import guard, llm
from . import service as svc
from .config import get_settings
from .db import session_factory
from .prompts import EMERGENCY_REPLY, greeting, system_prompt
from .sessions import Session
from .tools import TOOLS

log = logging.getLogger("abd.agent")
MAX_TOOL_ROUNDS = 4
MAX_VERIFY_FAILURES = 3
FALLBACK = "I'm sorry, could you say that again?"


@dataclass
class TurnResult:
    reply: str
    result: dict | None = None  # set when a record was saved this turn
    end_call: bool = False


def start(session: Session) -> str:
    text = greeting(session.language)
    session.messages = [{"role": "system", "content": system_prompt()}, {"role": "assistant", "content": text}]
    return text


def _execute(name: str, args: dict, session: Session) -> dict:
    Factory = session_factory()
    db = Factory()
    try:
        if name == "lookup_patient":
            n = len(svc.find_by_phone(db, args.get("phone_number", "")))
            return {"found": n > 0, "count": n}

        if name == "set_language":
            lang = args.get("language") if args.get("language") in ("en", "es") else "en"
            session.language = lang
            return {"status": "ok", "language": lang}

        if name == "verify_identity":
            if session.verify_failures >= MAX_VERIFY_FAILURES:
                return {"verified": False, "locked": True}
            p = svc.find_verified(db, args.get("phone_number", ""), args.get("date_of_birth", ""))
            if p:
                session.verified_patient_id = p.patient_id
                return {"verified": True}
            session.verify_failures += 1
            return {"verified": False, "locked": session.verify_failures >= MAX_VERIFY_FAILURES}

        if name in ("register_patient", "update_patient"):
            if not args.get("confirmed"):
                return {
                    "status": "confirmation_required",
                    "message": "Read the summary back and call again with confirmed=true after the caller says yes.",
                }
            data = {k: val for k, val in args.items() if k != "confirmed"}
            if name == "update_patient" and not session.verified_patient_id:
                return {
                    "status": "identity_not_verified",
                    "message": "Ask for the caller's date of birth and call verify_identity first.",
                }
            ok, reason = guard.check_confirmation(session.messages, data)
            if not ok:
                log.info("guard_blocked tool=%s", name)
                return {"status": "confirmation_required", "message": reason}
            if name == "register_patient":
                try:
                    patient, errors = svc.create_patient(db, data, source=session.source)
                except svc.Duplicate:
                    return {"status": "duplicate", "message": "This caller is already registered."}
            else:
                patient, errors = svc.update_patient(db, session.verified_patient_id, data, source=session.source)
            if errors:
                return {"status": "validation_error", "errors": errors}
            return {"status": "success", "patient_id": patient.patient_id, "first_name": patient.first_name}

        return {"status": "unknown_tool"}
    except Exception:
        log.exception("tool_failed tool=%s", name)
        return {"status": "error", "message": "A technical problem occurred while saving."}
    finally:
        db.close()


async def run_turn(session: Session, user_text: str) -> TurnResult:
    session.last_active = time.time()
    session.turns += 1
    user_text = (user_text or "").strip()[:1000]

    if session.turns > get_settings().max_turns_per_session:
        return TurnResult("We've been on for a while, so I'll let you go. Please call back to continue. Goodbye.", end_call=True)

    if guard.is_emergency(user_text):
        reply = EMERGENCY_REPLY.get(session.language, EMERGENCY_REPLY["en"])
        session.messages += [{"role": "user", "content": user_text}, {"role": "assistant", "content": reply}]
        log.warning("emergency_shortcut channel=%s", session.channel)
        return TurnResult(reply, end_call=True)

    if not session.messages:
        start(session)
    session.messages.append({"role": "user", "content": user_text})

    saved: dict | None = None
    for _ in range(MAX_TOOL_ROUNDS):
        msg = await llm.chat(session.messages, TOOLS)
        calls = msg.get("tool_calls") or []
        if not calls:
            reply = (msg.get("content") or "").strip() or FALLBACK
            session.messages.append({"role": "assistant", "content": reply})
            return TurnResult(reply, result=saved, end_call=saved is not None)
        session.messages.append(msg)
        for tc in calls:
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = _execute(name, args, session)
            log.info("tool name=%s status=%s", name, res.get("status", res.get("found", res.get("verified"))))
            if name in ("register_patient", "update_patient") and res.get("status") == "success":
                saved = {"type": name, **res}
            session.messages.append({"role": "tool", "tool_call_id": tc.get("id", name), "content": json.dumps(res)})

    reply = FALLBACK
    session.messages.append({"role": "assistant", "content": reply})
    return TurnResult(reply, result=saved, end_call=saved is not None)
