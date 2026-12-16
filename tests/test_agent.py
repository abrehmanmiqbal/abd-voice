import logging

from app import agent, guard
from app.db import session_factory
from app.models import Patient
from app.sessions import store
from tests.conftest import call, say

REG = dict(
    first_name="Maria",
    last_name="Gonzalez",
    date_of_birth="1988-02-14",
    sex="Female",
    phone_number="4045550101",
    address_line_1="210 Pine St",
    city="Atlanta",
    state="GA",
    zip_code="30303",
)
READBACK = (
    "Let me confirm: Maria Gonzalez, born February 14th 1988, female, phone 4 0 4 5 5 5 0 1 0 1, "
    "210 Pine St, Atlanta, Georgia 30303. Is that right?"
)


def new_session(channel="web"):
    s = store.create(channel)
    agent.start(s)
    return s


def rows():
    db = session_factory()()
    try:
        return db.query(Patient).all()
    finally:
        db.close()


# ------------------------------------------------------------------ guard units


def test_affirmative_detection():
    for yes in ("yes", "Yeah that's right", "correct", "sí", "sounds good"):
        assert guard.is_affirmative(yes), yes
    for no in ("no", "yes but my zip is wrong", "actually change the city", "", "hmm"):
        assert not guard.is_affirmative(no), no


def test_emergency_detection():
    assert guard.is_emergency("I have chest pain")
    assert guard.is_emergency("I want to kill myself")
    assert not guard.is_emergency("My name is Maria")


# ------------------------------------------------------------------ confirmation gate


async def test_model_cannot_save_without_readback_and_yes(fake):
    s = new_session()
    fake([call("register_patient", confirmed=True, **REG), say("Sorry, let me read that back first.")])
    out = await agent.run_turn(s, "Maria Gonzalez, 14 Feb 1988, 210 Pine St Atlanta GA 30303, 404 555 0101, female")
    assert rows() == [] and out.result is None and not out.end_call
    assert "confirmation_required" in s.messages[-2]["content"]


async def test_full_registration_happy_path(fake):
    s = new_session()
    fake([say(READBACK)])
    await agent.run_turn(s, "That's everything.")
    fake([call("register_patient", confirmed=True, **REG), say("You're all set, Maria.")])
    out = await agent.run_turn(s, "Yes, that's right")
    assert out.result["type"] == "register_patient" and out.end_call
    (p,) = rows()
    assert p.first_name == "Maria" and p.source == "voice-web" and p.state == "GA"


async def test_wrong_yes_with_correction_does_not_save(fake):
    s = new_session()
    fake([say(READBACK)])
    await agent.run_turn(s, "done")
    fake([call("register_patient", confirmed=True, **REG), say("Okay, what should I change?")])
    out = await agent.run_turn(s, "yes but the zip code is wrong")
    assert rows() == [] and out.result is None


async def test_readback_must_cover_the_values_being_saved(fake):
    s = new_session()
    fake([say("Okay, I have your information. Is that right?")])  # vague read-back
    await agent.run_turn(s, "done")
    fake([call("register_patient", confirmed=True, **REG), say("Let me read it properly.")])
    await agent.run_turn(s, "yes")
    assert rows() == []


async def test_validation_error_is_returned_to_the_model(fake):
    s = new_session()
    bad = {**REG, "zip_code": "123"}
    fake([say(READBACK.replace("30303", "123"))])
    await agent.run_turn(s, "done")
    fake([call("register_patient", confirmed=True, **bad), say("That ZIP looks off, what is it?")])
    out = await agent.run_turn(s, "yes")
    assert rows() == [] and "validation_error" in s.messages[-2]["content"] and out.reply.startswith("That ZIP")


async def test_duplicate_registration(fake):
    s = new_session()
    for _ in range(2):
        fake([say(READBACK)])
        await agent.run_turn(s, "done")
        fake([call("register_patient", confirmed=True, **REG), say("ok")])
        await agent.run_turn(s, "yes")
        s = new_session()
    assert len(rows()) == 1


# ------------------------------------------------------------------ privacy + identity


def seed_patient():
    from app import service

    db = session_factory()()
    service.create_patient(db, {**REG}, source="api")
    db.close()


async def test_lookup_never_leaks_details(fake):
    seed_patient()
    s = new_session()
    fake([call("lookup_patient", phone_number="404-555-0101"), say("A record exists for that number.")])
    await agent.run_turn(s, "my number is 404 555 0101")
    tool_msg = [m for m in s.messages if m["role"] == "tool"][0]["content"]
    assert "Maria" not in tool_msg and "Gonzalez" not in tool_msg and '"found": true' in tool_msg


async def test_update_requires_identity_verification(fake):
    seed_patient()
    s = new_session()
    fake([say("Changes: city is now Macon. Is that right?")])
    await agent.run_turn(s, "I want to change my city to Macon")
    fake([call("update_patient", confirmed=True, city="Macon"), say("I need to verify you first.")])
    await agent.run_turn(s, "yes")
    assert "identity_not_verified" in s.messages[-2]["content"]
    assert rows()[0].city == "Atlanta"


async def test_verified_caller_can_update_own_record_only(fake):
    seed_patient()
    s = new_session()
    fake([call("verify_identity", phone_number="4045550101", date_of_birth="1988-02-14"), say("Thanks, you're verified.")])
    await agent.run_turn(s, "my birthday is Feb 14 1988")
    assert s.verified_patient_id
    fake([say("I'll change your city to Macon. Is that right?")])
    await agent.run_turn(s, "change city to Macon")
    fake([call("update_patient", confirmed=True, city="Macon"), say("Done, Maria.")])
    out = await agent.run_turn(s, "yes")
    assert out.result["type"] == "update_patient" and rows()[0].city == "Macon"


async def test_verification_locks_after_three_failures(fake):
    seed_patient()
    s = new_session()
    for _ in range(3):
        fake([call("verify_identity", phone_number="4045550101", date_of_birth="2000-01-01"), say("That didn't match.")])
        await agent.run_turn(s, "2000-01-01")
    fake([call("verify_identity", phone_number="4045550101", date_of_birth="1988-02-14"), say("Locked.")])
    await agent.run_turn(s, "ok the right one")
    assert s.verified_patient_id is None and '"locked": true' in s.messages[-2]["content"]


# ------------------------------------------------------------------ safety + resilience


async def test_emergency_skips_the_model(fake):
    f = fake([])
    s = new_session()
    out = await agent.run_turn(s, "I think I'm having a heart attack, chest pain")
    assert f.calls == 0 and out.end_call and "9 1 1" in out.reply


async def test_language_switch_tool(fake):
    s = new_session()
    fake([call("set_language", language="es"), say("Claro, continuamos en español.")])
    await agent.run_turn(s, "Hablo español")
    assert s.language == "es"


async def test_tool_loop_is_bounded(fake):
    s = new_session()
    fake([call("lookup_patient", phone_number="4045550101")] * 10)
    out = await agent.run_turn(s, "hello")
    assert out.reply and not out.end_call


async def test_logs_contain_no_phone_numbers(fake, caplog):
    from app.logging_utils import PIIFilter

    caplog.handler.addFilter(PIIFilter())
    caplog.set_level(logging.INFO)
    s = new_session()
    fake([call("lookup_patient", phone_number="4045550101"), say("ok")])
    await agent.run_turn(s, "my number is 404-555-0101")
    from app.logging_utils import scrub

    assert "4045550101" not in caplog.text and "404-555-0101" not in caplog.text
    assert scrub("call 404-555-0101 or a@b.com") == "call [phone] or [email]"


def test_session_ttl_and_cap(monkeypatch):
    s = store.create("web")
    s.last_active -= 10_000
    assert store.get(s.id) is None
    for _ in range(2100):
        store.create("web")
    assert len(store) <= 2000


# ------------------------------------------------------------------ live chart


async def test_note_details_fills_chart_flags_bad_values_and_saves_nothing(fake):
    s = new_session()
    fake([call("note_details", first_name="Maria", zip_code="12"), say("Could you repeat the ZIP?")])
    await agent.run_turn(s, "Maria, zip 12")
    assert s.chart == {"first_name": "Maria", "zip_code": "12"} and "zip_code" in s.invalid and rows() == []
    fake([call("note_details", zip_code="30303"), say("Got it.")])
    await agent.run_turn(s, "30303")
    assert s.invalid == {} and s.chart["zip_code"] == "30303"


def test_chart_tool_is_browser_only_and_stage_tracks_readback():
    from app.tools import tools_for

    assert "note_details" in [t["function"]["name"] for t in tools_for("web")]
    assert "note_details" not in [t["function"]["name"] for t in tools_for("phone")]
    s = new_session()
    assert agent.stage_of(s, READBACK, False) == "collecting"
    s.chart.update(REG)
    assert agent.stage_of(s, READBACK, False) == "readback"
    assert agent.stage_of(s, "What is your email?", False) == "collecting"
    assert agent.stage_of(s, "Done", True) == "saved"
