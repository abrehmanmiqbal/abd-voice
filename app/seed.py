"""Demo data for local development. Enabled with SEED_DEMO_PATIENTS=1. All numbers are fictional (555-01xx)."""

from __future__ import annotations

from . import service as svc

DEMO = [
    ("Maria", "Gonzalez", "1988-02-14", "Female", "4045550101", "210 Pine St", "Atlanta", "GA", "30303", "Spanish"),
    ("James", "O'Neil", "1975-11-02", "Male", "6175550102", "44 Harbor Way", "Boston", "MA", "02110", "English"),
    ("Aisha", "Rahman", "1993-07-21", "Female", "2065550103", "9 Lake Ave", "Seattle", "WA", "98101", "English"),
]


def seed(db) -> int:
    n = 0
    for first, last, dob, sex, phone, addr, city, st, zip_, lang in DEMO:
        try:
            p, err = svc.create_patient(
                db,
                dict(
                    first_name=first,
                    last_name=last,
                    date_of_birth=dob,
                    sex=sex,
                    phone_number=phone,
                    address_line_1=addr,
                    city=city,
                    state=st,
                    zip_code=zip_,
                    preferred_language=lang,
                ),
                source="api",
            )
            n += 1 if p else 0
        except svc.Duplicate:
            pass
    db.close()
    return n
