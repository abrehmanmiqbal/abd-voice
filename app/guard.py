"""Deterministic safety checks that do not depend on the model behaving.

1. Confirmation guard: a record is only written if the assistant read the
   values back AND the caller's next message was a clear yes. The model's own
   `confirmed=true` flag is never enough by itself.
2. Emergency detector: obvious emergencies skip the model entirely.
"""

from __future__ import annotations

import re

from . import validation as v

_AFFIRM = re.compile(
    r"\b(yes|yeah|yep|yup|correct|right|confirm(ed)?|sounds good|that'?s (right|correct|good)|perfect|"
    r"go ahead|please do|sure|ok(ay)?|absolutely|si|sí|claro|correcto|sahi|theek|bilkul)\b",
    re.I,
)
_NEGATE = re.compile(r"\b(no|nope|nah|wrong|incorrect|not|change|actually|wait|don'?t|isn'?t|mistake|but)\b", re.I)


def is_affirmative(text: str) -> bool:
    t = (text or "").strip()
    return bool(t) and bool(_AFFIRM.search(t)) and not _NEGATE.search(t)


def last_user_and_readback(messages: list):
    """Return (last user text, the assistant text spoken just before it)."""
    u = next((i for i in range(len(messages) - 1, -1, -1) if messages[i].get("role") == "user"), None)
    if u is None:
        return "", ""
    readback = ""
    for m in reversed(messages[:u]):
        if m.get("role") == "assistant" and (m.get("content") or "").strip():
            readback = m["content"]
            break
    return messages[u].get("content") or "", readback


def _covered(field: str, value, text: str) -> bool:
    low, digits = text.lower(), v.digits_only(text)
    val = str(value).strip()
    if field in ("phone_number", "emergency_contact_phone"):
        return v.normalize_phone(val)[-4:] in digits
    if field == "zip_code":
        return v.digits_only(val)[:5] in digits
    if field == "date_of_birth":
        return val[:4] in text or val[:4] in digits
    if field == "email":
        return val.split("@")[0].lower() in low
    if field == "state":
        code = v.normalize_state(val)
        names = [n for n, c in v.STATE_NAMES.items() if c == code]
        return code.lower() in re.findall(r"[a-z]{2}", low) or any(n in low for n in names)
    if field == "sex":
        return val.lower() in low or "decline" in low
    return re.sub(r"\W+", " ", val.lower()).strip() in re.sub(r"\W+", " ", low)


def check_confirmation(messages: list, data: dict) -> tuple[bool, str]:
    """Return (ok, reason). `data` holds the values about to be saved."""
    said, readback = last_user_and_readback(messages)
    if not readback:
        return False, "No read-back was spoken yet. Read every value back to the caller first."
    if not is_affirmative(said):
        return False, "The caller has not clearly said yes to the read-back. Ask them to confirm."
    missing = [f for f, val in data.items() if val not in (None, "") and f in v.CHECKS and not _covered(f, val, readback)]
    if missing:
        return False, "The read-back did not include: " + ", ".join(sorted(missing)) + ". Read them back, then ask again."
    return True, ""


_EMERGENCY = re.compile(
    r"\b(chest pain|heart attack|can'?t breathe|cannot breathe|trouble breathing|not breathing|stroke|"
    r"overdos\w*|unconscious|bleeding (badly|heavily|a lot)|severe bleeding|suicid\w*|kill (myself|himself|herself)|"
    r"want to die|end my life|911|emergency|ambulance|me falta el aire|dolor de pecho)\b",
    re.I,
)


def is_emergency(text: str) -> bool:
    return bool(_EMERGENCY.search(text or ""))
