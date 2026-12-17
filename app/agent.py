"""The agent loop: model turn -> tool calls -> guarded writes -> reply."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass

from . import guard, llm
from . import service as svc
from . import validation as v
from .config import get_settings
from .db import session_factory
from .prompts import EMERGENCY_REPLY, greeting, system_prompt
from .sessions import Session
from .tools import tools_for

log = logging.getLogger("abd.agent")
MAX_TOOL_ROUNDS = 4
MAX_VERIFY_FAILURES = 3
FALLBACK = "I'm sorry, could you say that again?"


@dataclass
class TurnResult:
    reply: str
    result: dict | None = None  # set when a record was saved this turn
    end_call: bool = False
    emergency: bool = False


def system_for(channel: str) -> str:
    prompt = system_prompt()
    if channel == "web":
        prompt += (
            "\n\nLIVE CHART\n- Whenever the caller gives or corrects any detail, call note_details with just those "
            "fields before you reply. It saves nothing."
        )
    return prompt


def start(session: Session) -> str:
    text = greeting(session.language)
    prompt = system_for(session.channel)
    session.messages = [{"role": "system", "content": prompt}, {"role": "assistant", "content": text}]
    return text


def _window(session: Session) -> list:
    """What is actually sent to the model. Web calls keep the system prompt, a short state note and the last few
    turns; the chart the caller has already given is carried in the note instead of replaying the whole call.
    Phone calls send everything, because their details only live in the transcript. The full transcript stays in
    session.messages, which the safety guard reads."""
    s = get_settings()
    msgs = session.messages
    if session.channel != "web" or s.history_turns <= 0:
        return msgs
    users = [i for i, m in enumerate(msgs) if m.get("role") == "user"]
    if len(users) <= s.history_turns:
        return msgs
    cut = users[-s.history_turns]
    note = (
        f"\n\nCALL STATE (earlier turns omitted to save tokens): details given so far: {json.dumps(session.chart)}; "
        f"record_exists={session.record_exists}; identity_verified={bool(session.verified_patient_id)}; "
        f"language={session.language}."
    )
    return [{**msgs[0], "content": msgs[0]["content"] + note}, *msgs[cut:]]


def _execute(name: str, args: dict, session: Session) -> dict:
    Factory = session_factory()
    db = Factory()
    try:
        if name == "note_details":
            given = {k: val for k, val in args.items() if k in svc.FIELDS and val not in (None, "")}
            errors = v.validate_patient_payload(given, partial=True)
            session.chart.update({k: str(val)[:255] for k, val in given.items()})
            for k in given:
                session.invalid.pop(k, None)
            session.invalid.update(errors)
            return {"status": "noted", "invalid": errors}

        if name == "lookup_patient":
            n = len(svc.find_by_phone(db, args.get("phone_number", "")))
            session.record_exists = n > 0
            return {"found": n > 0, "count": n}

        if name == "set_language":
            lang = args.get("language") if args.get("language") in ("en", "es") else "en"
            session.language = lang
            return {"status": "ok", "language": lang}

        if name == "verify_identity":
            phone = args.get("phone_number", "")
            if session.verify_failures >= MAX_VERIFY_FAILURES or svc.verify_locked(db, phone, MAX_VERIFY_FAILURES):
                return {"verified": False, "locked": True}
            p = svc.find_verified(db, phone, args.get("date_of_birth", ""))
            if p:
                session.verified_patient_id = p.patient_id
                svc.verify_reset(db, phone)
                return {"verified": True}
            session.verify_failures += 1
            svc.verify_failed(db, phone)
            locked = session.verify_failures >= MAX_VERIFY_FAILURES or svc.verify_locked(db, phone, MAX_VERIFY_FAILURES)
            return {"verified": False, "locked": locked}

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
        return TurnResult(reply, end_call=True, emergency=True)

    if not session.messages:
        start(session)
    session.messages.append({"role": "user", "content": user_text})

    saved: dict | None = None
    for _ in range(MAX_TOOL_ROUNDS):
        msg = await llm.chat(_window(session), tools_for(session.channel))
        session.tokens += msg.pop("_usage", 0) or 0
        calls = msg.get("tool_calls") or []
        if not calls:
            reply = (msg.get("content") or "").strip() or FALLBACK
            session.messages.append({"role": "assistant", "content": reply})
            return TurnResult(reply, result=saved, end_call=saved is not None)
        # keep only what the next turn needs (providers may add long extra fields such as reasoning)
        session.messages.append({"role": "assistant", "content": msg.get("content"), "tool_calls": calls})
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


def stage_of(session: Session, reply: str, saved: bool) -> str:
    """Where the call is on the safety path, for the UI: collecting -> readback -> saved."""
    if saved:
        return "saved"
    have = [f for f in v.REQUIRED_FIELDS if session.chart.get(f) and f not in session.invalid]
    if len(have) == len(v.REQUIRED_FIELDS) and all(guard._covered(f, session.chart[f], reply) for f in have):
        return "readback"
    return "collecting"
