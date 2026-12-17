import pytest

from app import agent, sessions
from app import service as svc
from app.db import session_factory
from tests.conftest import call, say


def fresh(channel="web"):
    s = sessions.Session(id="abc", channel=channel)
    agent.start(s)
    return s


def test_token_round_trip_keeps_the_call_state():
    s = fresh()
    s.chart = {"first_name": "Sara"}
    s.language = "es"
    s.messages.append({"role": "user", "content": "hola"})
    back = sessions.unpack(sessions.pack(s), agent.system_for("web"))
    assert back.chart == {"first_name": "Sara"} and back.language == "es"
    assert back.messages[-1]["content"] == "hola" and back.messages[0]["role"] == "system"


def test_a_tampered_or_foreign_token_is_rejected():
    token = sessions.pack(fresh())
    raw, sig = token.split(".")
    forged = raw[:-3] + ("AAA" if not raw.endswith("AAA") else "BBB") + "." + sig
    prompt = agent.system_for("web")
    assert sessions.unpack(forged, prompt) is None
    assert sessions.unpack(token + "x", prompt) is None
    assert sessions.unpack("not-a-token", prompt) is None
    assert sessions.unpack("", prompt) is None


def test_an_old_token_expires(monkeypatch):
    s = fresh()
    s.last_active -= 7200
    assert sessions.unpack(sessions.pack(s), agent.system_for("web")) is None


def test_a_token_signed_with_another_secret_is_rejected(monkeypatch):
    monkeypatch.setenv("SESSION_SECRET", "one")
    token = sessions.pack(fresh())
    monkeypatch.setenv("SESSION_SECRET", "two")
    assert sessions.unpack(token, agent.system_for("web")) is None


def test_the_web_call_keeps_going_across_requests(client, fake):
    fake([call("note_details", first_name="Sara"), say("Thanks Sara. Last name?")])
    r = client.post("/api/session").json()
    out = client.post("/api/chat", json={"session_id": r["session_id"], "text": "I'm Sara"}).json()
    assert out["chart"] == {"first_name": "Sara"} and out["session_id"] and out["session_id"] != r["session_id"]
    fake([say("Got it.")])
    again = client.post("/api/chat", json={"session_id": out["session_id"], "text": "Malik"}).json()
    assert again["chart"] == {"first_name": "Sara"}  # state came back from the token


@pytest.mark.asyncio
async def test_identity_lockout_survives_a_replayed_session(fake):
    db = session_factory()()
    svc.create_patient(db, dict(first_name="A", last_name="B", date_of_birth="1990-01-01", sex="Female",
                                phone_number="4045550199", address_line_1="1 St", city="Atlanta", state="GA", zip_code="30301"),
                       source="api")
    db.close()
    guesses = [call("verify_identity", phone_number="4045550199", date_of_birth=f"1990-01-0{i}") for i in (2, 3, 4)]
    seen = []

    def last_tool_result(messages):
        seen.append(messages[-1]["content"])
        return say("ok")

    for g in guesses:
        fake([g, say("no")])
        s = fresh()  # a brand new session each time, as if the caller replayed an old token
        await agent.run_turn(s, "my birthday is x")
    fake([call("verify_identity", phone_number="4045550199", date_of_birth="1990-01-01"), last_tool_result])
    s = fresh()
    await agent.run_turn(s, "actually it's the 1st")
    assert '"locked": true' in seen[-1]
