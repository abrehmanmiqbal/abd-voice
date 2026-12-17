from __future__ import annotations

import time
import uuid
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
