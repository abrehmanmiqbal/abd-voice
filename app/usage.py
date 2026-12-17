"""Daily token and speech budgets, kept in the database so a public deployment cannot be drained.

Serverless hosts run many short-lived instances, so counters in memory would reset constantly.
"""

from __future__ import annotations

import datetime
import logging

from sqlalchemy import update

from .db import session_factory
from .models import UsageDay

log = logging.getLogger("abd.usage")


def today() -> str:
    return datetime.datetime.now(datetime.UTC).date().isoformat()


def read() -> tuple[int, int]:
    db = session_factory()()
    try:
        row = db.get(UsageDay, today())
        return (row.tokens, row.clips) if row else (0, 0)
    finally:
        db.close()


def add(tokens: int = 0, clips: int = 0) -> None:
    day = today()
    db = session_factory()()
    try:
        if db.get(UsageDay, day) is None:
            try:
                db.add(UsageDay(day=day, tokens=0, clips=0))
                db.commit()
            except Exception:  # another instance created the row first
                db.rollback()
        db.execute(
            update(UsageDay).where(UsageDay.day == day).values(tokens=UsageDay.tokens + tokens, clips=UsageDay.clips + clips)
        )
        db.commit()
    except Exception:
        log.exception("usage_update_failed")
        db.rollback()
    finally:
        db.close()
