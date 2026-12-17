from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
import zlib
from dataclasses import dataclass, field

from .config import get_settings

MAX_SESSIONS = 2000


@dataclass
class Session:
    id: str
    channel: str  # "web" or "phone"
    messages: list = field(default_factory=list)
    language: str = "en"
    verified_patient_id: str | None = None
    verify_failures: int = 0
    turns: int = 0
    tokens: int = 0
    record_exists: bool | None = None
    chart: dict = field(default_factory=dict)  # what the caller said in THIS call
    invalid: dict = field(default_factory=dict)
    last_active: float = field(default_factory=time.time)

    @property
    def source(self) -> str:
        return "voice-phone" if self.channel == "phone" else "voice-web"


class SessionStore:
    """In-memory store. Single worker by design; swap for Redis to scale out."""

    def __init__(self):
        self._items: dict[str, Session] = {}

    def create(self, channel: str, session_id: str | None = None) -> Session:
        self.sweep()
        if len(self._items) >= MAX_SESSIONS:
            oldest = min(self._items.values(), key=lambda s: s.last_active)
            self._items.pop(oldest.id, None)
        sid = session_id or uuid.uuid4().hex
        s = Session(id=sid, channel=channel)
        self._items[sid] = s
        return s

    def get(self, sid: str) -> Session | None:
        s = self._items.get(sid)
        if s and time.time() - s.last_active > get_settings().session_ttl_s:
            self._items.pop(sid, None)
            return None
        return s

    def drop(self, sid: str) -> None:
        self._items.pop(sid, None)

    def sweep(self) -> None:
        ttl = get_settings().session_ttl_s
        now = time.time()
        for sid in [k for k, s in self._items.items() if now - s.last_active > ttl]:
            self._items.pop(sid, None)

    def __len__(self):
        return len(self._items)


store = SessionStore()


# ---------------------------------------------------------------------------
# Stateless web calls. Serverless hosts keep no memory between requests, so the browser carries the call state
# in a signed token. The signature stops the caller editing the transcript or the verified flag; replaying an
# old token cannot reset the counters that matter, because the budgets and the identity lockout live in the database.
# ---------------------------------------------------------------------------
_RANDOM = secrets.token_bytes(32)
MAX_TOKEN_CHARS = 120_000


def _key() -> bytes:
    s = get_settings()
    seed = s.session_secret or s.llm_api_key or s.api_key
    if not seed:
        return _RANDOM  # fine for one local process; set SESSION_SECRET anywhere else
    return hashlib.sha256(b"abd-session|" + seed.encode()).digest()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(t: str) -> bytes:
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def pack(session: Session) -> str:
    body = {
        "i": session.id, "c": session.channel, "m": session.messages[1:], "l": session.language,
        "v": session.verified_patient_id, "f": session.verify_failures, "t": session.turns, "k": session.tokens,
        "h": session.chart, "n": session.invalid, "r": session.record_exists, "a": session.last_active,
    }
    raw = zlib.compress(json.dumps(body, separators=(",", ":")).encode(), 6)
    sig = hmac.new(_key(), raw, hashlib.sha256).digest()
    return _b64(raw) + "." + _b64(sig)


def unpack(token: str, system_prompt: str) -> Session | None:
    """Return the session, or None if the token is forged, malformed or older than the session lifetime."""
    try:
        if not token or len(token) > MAX_TOKEN_CHARS or token.count(".") != 1:
            return None
        raw_b, sig_b = token.split(".")
        raw, sig = _unb64(raw_b), _unb64(sig_b)
        if not hmac.compare_digest(hmac.new(_key(), raw, hashlib.sha256).digest(), sig):
            return None
        d = json.loads(zlib.decompress(raw, 0, 4_000_000))
        if time.time() - d["a"] > get_settings().session_ttl_s:
            return None
        s = Session(id=d["i"], channel=d["c"], language=d["l"], verified_patient_id=d["v"], verify_failures=d["f"],
                    turns=d["t"], tokens=d["k"], chart=d["h"], invalid=d["n"], record_exists=d["r"], last_active=d["a"])
        s.messages = [{"role": "system", "content": system_prompt}, *d["m"]]
        return s
    except Exception:
        return None
