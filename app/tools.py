"""Tool schemas the model can call."""

from __future__ import annotations

_PATIENT_FIELDS = {
    "first_name": {"type": "string"},
    "last_name": {"type": "string"},
    "date_of_birth": {"type": "string", "description": "YYYY-MM-DD"},
    "sex": {"type": "string", "enum": ["Male", "Female", "Other", "Decline to Answer"]},
    "phone_number": {"type": "string", "description": "10 digits"},
    "email": {"type": "string"},
    "address_line_1": {"type": "string"},
    "address_line_2": {"type": "string"},
    "city": {"type": "string"},
    "state": {"type": "string", "description": "2-letter code"},
    "zip_code": {"type": "string"},
    "insurance_provider": {"type": "string"},
    "insurance_member_id": {"type": "string"},
    "preferred_language": {"type": "string"},
    "emergency_contact_name": {"type": "string"},
    "emergency_contact_phone": {"type": "string"},
}


def _fn(name, description, properties, required):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOLS = [
    _fn(
        "lookup_patient",
        "Check whether a record already exists for a phone number. Returns only found and count, never any details.",
        {"phone_number": {"type": "string"}},
        ["phone_number"],
    ),
    _fn(
        "verify_identity",
        "Verify a caller who has an existing record by phone number plus date of birth. Required before update_patient.",
        {"phone_number": {"type": "string"}, "date_of_birth": {"type": "string", "description": "YYYY-MM-DD"}},
        ["phone_number", "date_of_birth"],
    ),
    _fn(
        "register_patient",
        "Create a new patient record. Call only after reading the full summary back and hearing an explicit yes, then once with confirmed=true.",
        {"confirmed": {"type": "boolean"}, **_PATIENT_FIELDS},
        [
            "confirmed",
            "first_name",
            "last_name",
            "date_of_birth",
            "sex",
            "phone_number",
            "address_line_1",
            "city",
            "state",
            "zip_code",
        ],
    ),
    _fn(
        "update_patient",
        "Update the verified caller's own record. Include only changed fields. Needs verify_identity first and confirmed=true after read-back.",
        {"confirmed": {"type": "boolean"}, **_PATIENT_FIELDS},
        ["confirmed"],
    ),
    _fn(
        "set_language",
        "Switch the call language when the caller speaks Spanish or asks for it.",
        {"language": {"type": "string", "enum": ["en", "es"]}},
        ["language"],
    ),
]

# Browser calls only: lets the UI fill the intake chart live. It writes nothing to the database.
NOTE_DETAILS = _fn(
    "note_details",
    "Note details the caller just gave, so they appear on the on-screen chart. Does not save anything.",
    dict(_PATIENT_FIELDS),
    [],
)


def tools_for(channel: str) -> list:
    return [NOTE_DETAILS, *TOOLS] if channel == "web" else TOOLS
