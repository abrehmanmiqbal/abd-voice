from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, BigInteger, Column, Date, DateTime, Index, String

from .db import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


class Patient(Base):
    __tablename__ = "patients"

    patient_id = Column(String(36), primary_key=True, default=_uuid)

    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False, index=True)
    date_of_birth = Column(Date, nullable=False)
    sex = Column(String(20), nullable=False)
    phone_number = Column(String(10), nullable=False, index=True)
    address_line_1 = Column(String(255), nullable=False)
    city = Column(String(100), nullable=False)
    state = Column(String(2), nullable=False)
    zip_code = Column(String(10), nullable=False)

    email = Column(String(254))
    address_line_2 = Column(String(255))
    insurance_provider = Column(String(120))
    insurance_member_id = Column(String(60))
    preferred_language = Column(String(60), nullable=False, default="English")
    emergency_contact_name = Column(String(120))
    emergency_contact_phone = Column(String(10))

    # Where the record came from: voice-phone, voice-web, api
    source = Column(String(20), nullable=False, default="api")

    created_at = Column(DateTime(timezone=True), default=_now, nullable=False, index=True)
    updated_at = Column(DateTime(timezone=True), default=_now, onupdate=_now, nullable=False)
    deleted_at = Column(DateTime(timezone=True))

    __table_args__ = (Index("ix_patients_dedupe", "phone_number", "last_name", "date_of_birth"),)


class AuditEvent(Base):
    """Append-only trail of who changed what. Stores field names, never values."""

    __tablename__ = "audit_events"

    id = Column(String(36), primary_key=True, default=_uuid)
    at = Column(DateTime(timezone=True), default=_now, nullable=False, index=True)
    action = Column(String(40), nullable=False)
    patient_id = Column(String(36), index=True)
    source = Column(String(20), nullable=False)
    detail = Column(JSON)


class UsageDay(Base):
    """Model tokens and speech clips used per UTC day. Lives in the database so every server instance shares it."""

    __tablename__ = "usage_days"

    day = Column(String(10), primary_key=True)
    tokens = Column(BigInteger, nullable=False, default=0)
    clips = Column(BigInteger, nullable=False, default=0)


class VerifyFailure(Base):
    """Failed identity checks per phone number. Kept server-side so replaying an old session cannot reset them."""

    __tablename__ = "verify_failures"

    phone = Column(String(10), primary_key=True)
    count = Column(BigInteger, nullable=False, default=0)
    window_start = Column(DateTime(timezone=True), nullable=False, default=_now)
