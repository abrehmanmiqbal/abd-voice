"""Server-side validation. Nothing is trusted, not the API client and not the LLM."""

from __future__ import annotations

import re
from datetime import date, datetime

US_STATES = {
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
}
STATE_NAMES = {
    "alabama": "AL",
    "alaska": "AK",
    "arizona": "AZ",
    "arkansas": "AR",
    "california": "CA",
    "colorado": "CO",
    "connecticut": "CT",
    "delaware": "DE",
    "florida": "FL",
    "georgia": "GA",
    "hawaii": "HI",
    "idaho": "ID",
    "illinois": "IL",
    "indiana": "IN",
    "iowa": "IA",
    "kansas": "KS",
    "kentucky": "KY",
    "louisiana": "LA",
    "maine": "ME",
    "maryland": "MD",
    "massachusetts": "MA",
    "michigan": "MI",
    "minnesota": "MN",
    "mississippi": "MS",
    "missouri": "MO",
    "montana": "MT",
    "nebraska": "NE",
    "nevada": "NV",
    "new hampshire": "NH",
    "new jersey": "NJ",
    "new mexico": "NM",
    "new york": "NY",
    "north carolina": "NC",
    "north dakota": "ND",
    "ohio": "OH",
    "oklahoma": "OK",
    "oregon": "OR",
    "pennsylvania": "PA",
    "rhode island": "RI",
    "south carolina": "SC",
    "south dakota": "SD",
    "tennessee": "TN",
    "texas": "TX",
    "utah": "UT",
    "vermont": "VT",
    "virginia": "VA",
    "washington": "WA",
    "west virginia": "WV",
    "wisconsin": "WI",
    "wyoming": "WY",
    "district of columbia": "DC",
}
VALID_SEX = ("Male", "Female", "Other", "Decline to Answer")

# Unicode letters, with single separators inside: José, Mary-Anne, O'Neil, de la Cruz
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '\-.][^\W\d_]+)*\.?$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
ZIP_RE = re.compile(r"^\d{5}(-\d{4})?$")
NANP_RE = re.compile(r"^[2-9]\d{2}[2-9]\d{6}$")

REQUIRED_FIELDS = (
    "first_name",
    "last_name",
    "date_of_birth",
    "sex",
    "phone_number",
    "address_line_1",
    "city",
    "state",
    "zip_code",
)
MAX_LEN = {
    "address_line_1": 255,
    "address_line_2": 255,
    "city": 100,
    "email": 254,
    "insurance_provider": 120,
    "insurance_member_id": 60,
    "preferred_language": 60,
    "emergency_contact_name": 120,
}


def digits_only(s) -> str:
    return re.sub(r"\D", "", str(s or ""))


def normalize_phone(s) -> str:
    """'+1 (404) 555-0100' -> '4045550100'. Returns '' when it cannot be a US number."""
    d = digits_only(s)
    if len(d) == 11 and d.startswith("1"):
        d = d[1:]
    return d if len(d) == 10 else ""


def normalize_state(s) -> str:
    raw = str(s or "").strip()
    return STATE_NAMES.get(raw.lower(), raw.upper())


def normalize_sex(s) -> str:
    raw = str(s or "").strip().lower()
    for opt in VALID_SEX:
        if raw == opt.lower():
            return opt
    return {"m": "Male", "f": "Female", "man": "Male", "woman": "Female", "prefer not to say": "Decline to Answer"}.get(
        raw, str(s or "")
    )


def parse_date(value):
    if isinstance(value, date):
        return value
    return datetime.strptime(str(value), "%Y-%m-%d").date()


def _name(value, field):
    v = str(value or "").strip()
    if not v or len(v) > 50 or not NAME_RE.match(v):
        return f"{field} must be 1-50 letters (spaces, hyphens, apostrophes allowed)."


def _dob(value):
    try:
        d = parse_date(value)
    except (ValueError, TypeError):
        return "date_of_birth must be a valid date in YYYY-MM-DD format."
    if d > date.today():
        return "date_of_birth cannot be in the future."
    if (date.today() - d).days > 120 * 366:
        return "date_of_birth does not look like a valid birth date."


def _sex(value):
    if normalize_sex(value) not in VALID_SEX:
        return f"sex must be one of: {', '.join(VALID_SEX)}."


def _phone(field, required=True):
    def check(value):
        if not value:
            return f"{field} is required." if required else None
        if not NANP_RE.match(normalize_phone(value)):
            return f"{field} must be a valid 10-digit U.S. phone number."

    return check


def _email(value):
    if value and (len(value) > 254 or not EMAIL_RE.match(value.strip())):
        return "email must be a valid email address."


def _state(value):
    if normalize_state(value) not in US_STATES:
        return "state must be a valid U.S. state (2-letter code or full name)."


def _zip(value):
    if not ZIP_RE.match(str(value or "").strip()):
        return "zip_code must be a 5-digit or ZIP+4 U.S. format."


def _text(field):
    limit = MAX_LEN[field]

    def check(value):
        v = str(value or "").strip()
        if not v:
            return f"{field} is required."
        if len(v) > limit:
            return f"{field} must be under {limit} characters."
        if re.search(r"[\x00-\x1f<>]", v):
            return f"{field} contains characters that are not allowed."

    return check


def _optional_text(field):
    inner = _text(field)
    return lambda value: inner(value) if value else None


CHECKS = {
    "first_name": lambda v: _name(v, "first_name"),
    "last_name": lambda v: _name(v, "last_name"),
    "date_of_birth": _dob,
    "sex": _sex,
    "phone_number": _phone("phone_number"),
    "email": _email,
    "address_line_1": _text("address_line_1"),
    "address_line_2": _optional_text("address_line_2"),
    "city": _text("city"),
    "state": _state,
    "zip_code": _zip,
    "insurance_provider": _optional_text("insurance_provider"),
    "insurance_member_id": _optional_text("insurance_member_id"),
    "preferred_language": _optional_text("preferred_language"),
    "emergency_contact_name": _optional_text("emergency_contact_name"),
    "emergency_contact_phone": _phone("emergency_contact_phone", required=False),
}


def validate_patient_payload(data: dict, partial: bool = False) -> dict:
    """Return {field: message} for every problem. Empty dict means valid."""
    errors: dict = {}

    def present(f):
        return f in data and data[f] not in (None, "")

    if not partial:
        for f in REQUIRED_FIELDS:
            if not present(f):
                errors[f] = f"{f} is required."
    for f, check in CHECKS.items():
        if present(f) and f not in errors:
            msg = check(data[f])
            if msg:
                errors[f] = msg
    return errors
