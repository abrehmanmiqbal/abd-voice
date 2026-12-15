from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import service as svc
from .db import get_db
from .schemas import PatientCreate, PatientUpdate
from .security import require_api_key

router = APIRouter(prefix="/patients", tags=["patients"], dependencies=[Depends(require_api_key)])


def ok(data, **meta):
    out = {"data": data, "error": None}
    if meta:
        out["meta"] = meta
    return out


@router.get("")
def list_patients(
    q: str | None = None,
    last_name: str | None = None,
    date_of_birth: str | None = None,
    phone_number: str | None = None,
    include_deleted: bool = False,
    limit: int = 50,
    offset: int = 0,
    db: Session = Depends(get_db),
):
    rows, total, err = svc.list_patients(db, q, last_name, date_of_birth, phone_number, include_deleted, limit, offset)
    if err:
        raise HTTPException(422, err)
    return ok(rows, total=total, limit=limit, offset=offset)


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    return ok(svc.stats(db))


@router.get("/{patient_id}")
def get_patient(patient_id: str, db: Session = Depends(get_db)):
    p = svc.get_patient(db, patient_id)
    if not p:
        raise HTTPException(404, "Patient not found.")
    return ok(svc.serialize(p))


@router.post("", status_code=201)
def create_patient(payload: PatientCreate, db: Session = Depends(get_db)):
    data = payload.model_dump()
    data["date_of_birth"] = data["date_of_birth"].isoformat()
    try:
        patient, err = svc.create_patient(db, data, source="api")
    except svc.Duplicate as dup:
        raise HTTPException(409, {"phone_number": "This patient is already registered.", "patient_id": str(dup)}) from dup
    if err:
        raise HTTPException(422, err)
    return ok(svc.serialize(patient))


@router.put("/{patient_id}")
def update_patient(patient_id: str, payload: PatientUpdate, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    if data.get("date_of_birth") is not None:
        data["date_of_birth"] = data["date_of_birth"].isoformat()
    patient, err = svc.update_patient(db, patient_id, data, source="api")
    if err:
        raise HTTPException(404 if set(err) == {"patient_id"} else 422, err)
    return ok(svc.serialize(patient))


@router.delete("/{patient_id}")
def delete_patient(patient_id: str, db: Session = Depends(get_db)):
    if not svc.soft_delete(db, patient_id, source="api"):
        raise HTTPException(404, "Patient not found.")
    return ok({"patient_id": patient_id, "deleted": True})
