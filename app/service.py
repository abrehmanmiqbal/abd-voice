"""The only place patient rows are created, read, changed or deleted.

The REST API and the voice agent both go through here, so a patient registered
by phone passes exactly the same rules as one posted to /patients.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from . import validation as v
from .models import AuditEvent, Patient, VerifyFailure

log = logging.getLogger("abd.service")

FIELDS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "sex",
    "phone_number",
    "email",
    "address_line_1",
    "address_line_2",
    "city",
    "state",
    "zip_code",
    "insurance_provider",
    "insurance_member_id",
    "preferred_language",
    "emergency_contact_name",
    "emergency_contact_phone",
)


class Duplicate(Exception):
    pass


def serialize(p: Patient) -> dict:
    out = {"patient_id": p.patient_id}
    for f in FIELDS:
        val = getattr(p, f)
        out[f] = val.isoformat() if isinstance(val, date) else val
    out["source"] = p.source
    out["created_at"] = p.created_at.isoformat() if p.created_at else None
    out["updated_at"] = p.updated_at.isoformat() if p.updated_at else None
    return out


def _clean(data: dict) -> dict:
    c = {k: (val.strip() if isinstance(val, str) else val) for k, val in data.items() if k in FIELDS}
    for k in ("phone_number", "emergency_contact_phone"):
        if c.get(k):
            c[k] = v.normalize_phone(c[k])
    if c.get("state"):
        c["state"] = v.normalize_state(c["state"])
    if c.get("sex"):
        c["sex"] = v.normalize_sex(c["sex"])
    if c.get("date_of_birth"):
        c["date_of_birth"] = v.parse_date(c["date_of_birth"])
    for k in ("first_name", "last_name"):
        if c.get(k):
            c[k] = c[k].title() if c[k].islower() or c[k].isupper() else c[k]
    return c


def audit(db: Session, action: str, patient_id: str | None, source: str, detail: dict | None = None) -> None:
    db.add(AuditEvent(action=action, patient_id=patient_id, source=source, detail=detail or {}))


def _active(db: Session):
    return db.query(Patient).filter(Patient.deleted_at.is_(None))


def get_patient(db: Session, patient_id: str):
    return _active(db).filter(Patient.patient_id == patient_id).first()


def find_by_phone(db: Session, phone: str) -> list[Patient]:
    p = v.normalize_phone(phone)
    return _active(db).filter(Patient.phone_number == p).all() if p else []


def find_verified(db: Session, phone: str, dob) -> Patient | None:
    """Phone + date of birth together identify a caller. Used before any change."""
    try:
        d = v.parse_date(dob)
    except (ValueError, TypeError):
        return None
    for p in find_by_phone(db, phone):
        if p.date_of_birth == d:
            return p
    return None


def list_patients(
    db: Session, q=None, last_name=None, date_of_birth=None, phone_number=None, include_deleted=False, limit=50, offset=0
):
    query = db.query(Patient)
    if not include_deleted:
        query = query.filter(Patient.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        digits = v.digits_only(q)
        conds = [Patient.first_name.ilike(like), Patient.last_name.ilike(like), Patient.city.ilike(like)]
        if digits:
            conds.append(Patient.phone_number.contains(digits))
        query = query.filter(or_(*conds))
    if last_name:
        query = query.filter(func.lower(Patient.last_name) == last_name.strip().lower())
    if phone_number:
        query = query.filter(Patient.phone_number == v.normalize_phone(phone_number))
    if date_of_birth:
        try:
            query = query.filter(Patient.date_of_birth == v.parse_date(date_of_birth))
        except ValueError:
            return None, 0, {"date_of_birth": "must be in YYYY-MM-DD format."}
    total = query.count()
    rows = query.order_by(Patient.created_at.desc()).offset(max(offset, 0)).limit(min(max(limit, 1), 200)).all()
    return [serialize(p) for p in rows], total, None


def create_patient(db: Session, data: dict, source: str = "api"):
    """Return (patient, None), or (None, errors). Raises Duplicate on a repeat registration."""
    errors = v.validate_patient_payload(data)
    if errors:
        return None, errors
    clean = _clean(data)
    clean.setdefault("preferred_language", "English")
    clean["preferred_language"] = clean.get("preferred_language") or "English"
    for p in find_by_phone(db, clean["phone_number"]):
        if p.last_name.lower() == clean["last_name"].lower() and p.date_of_birth == clean["date_of_birth"]:
            raise Duplicate(p.patient_id)
    patient = Patient(**{k: clean.get(k) for k in FIELDS}, source=source)
    db.add(patient)
    db.flush()
    audit(db, "patient_created", patient.patient_id, source, {"fields": sorted(k for k in clean if clean[k])})
    db.commit()
    db.refresh(patient)
    log.info("patient_created id=%s source=%s", patient.patient_id, source)
    return patient, None


def update_patient(db: Session, patient_id: str, data: dict, source: str = "api"):
    patient = get_patient(db, patient_id)
    if not patient:
        return None, {"patient_id": "No active patient found with that ID."}
    payload = {k: val for k, val in data.items() if val is not None and k in FIELDS}
    if not payload:
        return patient, None
    errors = v.validate_patient_payload(payload, partial=True)
    if errors:
        return None, errors
    clean = _clean(payload)
    for k, val in clean.items():
        setattr(patient, k, val)
    patient.updated_at = datetime.now(UTC)
    audit(db, "patient_updated", patient.patient_id, source, {"fields": sorted(clean)})
    db.commit()
    db.refresh(patient)
    log.info("patient_updated id=%s source=%s fields=%s", patient.patient_id, source, sorted(clean))
    return patient, None


def soft_delete(db: Session, patient_id: str, source: str = "api") -> bool:
    patient = get_patient(db, patient_id)
    if not patient:
        return False
    patient.deleted_at = datetime.now(UTC)
    audit(db, "patient_deleted", patient.patient_id, source)
    db.commit()
    log.info("patient_deleted id=%s", patient.patient_id)
    return True


def stats(db: Session) -> dict:
    now = datetime.now(UTC)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    base = _active(db)
    by_source = dict(base.with_entities(Patient.source, func.count()).group_by(Patient.source).all())
    week = base.filter(Patient.created_at >= today - timedelta(days=6)).with_entities(Patient.created_at).all()
    days = {(today - timedelta(days=i)).date().isoformat(): 0 for i in range(6, -1, -1)}
    for (ts,) in week:
        key = ts.date().isoformat() if ts.tzinfo else ts.replace(tzinfo=UTC).date().isoformat()
        if key in days:
            days[key] += 1
    return {
        "total": base.count(),
        "today": base.filter(Patient.created_at >= today).count(),
        "by_source": by_source,
        "last_7_days": [{"date": d, "count": c} for d, c in days.items()],
    }


# ---- identity-check lockout, kept per phone number in the database -------------------------------------------
VERIFY_WINDOW = timedelta(hours=1)


def _phone_key(phone: str) -> str:
    return "".join(c for c in str(phone) if c.isdigit())[-10:] or "unknown"


def _failure_row(db: Session, phone: str) -> VerifyFailure | None:
    row = db.get(VerifyFailure, _phone_key(phone))
    if row and datetime.now(UTC) - row.window_start.replace(tzinfo=row.window_start.tzinfo or UTC) > VERIFY_WINDOW:
        db.delete(row)
        db.commit()
        return None
    return row


def verify_locked(db: Session, phone: str, limit: int) -> bool:
    row = _failure_row(db, phone)
    return bool(row and row.count >= limit)


def verify_failed(db: Session, phone: str) -> None:
    row = _failure_row(db, phone)
    if row is None:
        db.add(VerifyFailure(phone=_phone_key(phone), count=1, window_start=datetime.now(UTC)))
    else:
        row.count += 1
    db.commit()


def verify_reset(db: Session, phone: str) -> None:
    row = db.get(VerifyFailure, _phone_key(phone))
    if row:
        db.delete(row)
        db.commit()
