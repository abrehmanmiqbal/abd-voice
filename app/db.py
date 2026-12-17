from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from .config import get_settings

Base = declarative_base()
_engine = None
_SessionLocal = None


def _make_engine(url: str):
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    if os.environ.get("VERCEL") and not url.startswith("sqlite"):
        # serverless instances come and go: do not hold pooled connections open
        return create_engine(url, poolclass=NullPool, pool_pre_ping=True)
    return create_engine(url, connect_args=args, pool_pre_ping=True)


def init_engine(url: str | None = None):
    """(Re)bind the engine. Called at startup and by tests."""
    global _engine, _SessionLocal
    _engine = _make_engine(url or get_settings().database_url)
    _SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_engine, expire_on_commit=False)
    from . import models  # noqa: F401  (register tables)

    Base.metadata.create_all(bind=_engine)
    return _engine


def session_factory():
    if _SessionLocal is None:
        init_engine()
    return _SessionLocal


def get_db():
    db = session_factory()()
    try:
        yield db
    finally:
        db.close()
