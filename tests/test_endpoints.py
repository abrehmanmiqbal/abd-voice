from app import llm
from app.security import twilio_signature
from tests.conftest import call, say


def test_web_session_flow(client, fake):
    r = client.post("/api/session").json()
    assert "AI assistant" in r["greeting"] and r["session_id"]
    fake([say("Great, what's your date of birth?")])
    out = client.post("/api/chat", json={"session_id": r["session_id"], "text": "Maria Gonzalez"}).json()
    assert out["reply"].startswith("Great") and out["result"] is None and out["ended"] is False


def test_unknown_session_404(client):
    assert client.post("/api/chat", json={"session_id": "nope", "text": "hi"}).status_code == 404


def test_llm_outage_is_a_clean_error(client, monkeypatch):
    async def boom(*a, **k):
        raise llm.LLMUnavailable("down", 429)

    monkeypatch.setattr(llm, "chat", boom)
    sid = client.post("/api/session").json()["session_id"]
    r = client.post("/api/chat", json={"session_id": sid, "text": "hi"})
    assert r.status_code == 429 and "busy" in r.json()["error"]
    assert "down" not in r.text


def test_health_reports_config(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["llm_configured"] and h["database"] == "sqlite" and h["auth_enabled"] is False


# ------------------------------------------------------------------ twilio


def twiml(client, path, data, headers=None):
    return client.post(path, data=data, headers=headers or {})


def test_twilio_call_flow(client, fake):
    r = twiml(client, "/twilio/voice", {"CallSid": "CA1", "From": "+15555550100"})
    assert r.status_code == 200 and "<Gather" in r.text and "AI assistant" in r.text
    fake([say("Thanks. What's your date of birth?")])
    r = twiml(client, "/twilio/gather", {"CallSid": "CA1", "SpeechResult": "Maria Gonzalez"})
    assert "date of birth" in r.text and "<Hangup" not in r.text
    r = twiml(client, "/twilio/gather", {"CallSid": "CA1", "SpeechResult": ""})
    assert "Are you still there" in r.text and "<Hangup/>" in r.text
    twiml(client, "/twilio/status", {"CallSid": "CA1", "CallStatus": "completed"})
    assert "<Hangup/>" in twiml(client, "/twilio/gather", {"CallSid": "CA1", "SpeechResult": "hi"}).text


def test_twilio_emergency_hangs_up_without_llm(client, fake):
    f = fake([])
    twiml(client, "/twilio/voice", {"CallSid": "CA2"})
    r = twiml(client, "/twilio/gather", {"CallSid": "CA2", "SpeechResult": "I can't breathe"})
    assert "9 1 1" in r.text and "<Hangup/>" in r.text and f.calls == 0


def test_twilio_llm_failure_never_silent(client, monkeypatch):
    async def boom(*a, **k):
        raise llm.LLMUnavailable("x")

    monkeypatch.setattr(llm, "chat", boom)
    twiml(client, "/twilio/voice", {"CallSid": "CA3"})
    r = twiml(client, "/twilio/gather", {"CallSid": "CA3", "SpeechResult": "hello"})
    assert "technical problem" in r.text and "<Hangup/>" in r.text


def test_twilio_spanish_switch_changes_voice(client, fake):
    twiml(client, "/twilio/voice", {"CallSid": "CA4"})
    fake([call("set_language", language="es"), say("Claro, ¿su nombre?")])
    r = twiml(client, "/twilio/gather", {"CallSid": "CA4", "SpeechResult": "hablo español"})
    assert 'language="es-US"' in r.text and "Polly.Lupe" in r.text


def test_twilio_signature_enforced_when_token_set(client, monkeypatch):
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://voice.example.test")
    data = {"CallSid": "CA5", "From": "+15555550100"}
    assert twiml(client, "/twilio/voice", data).status_code == 403
    assert twiml(client, "/twilio/voice", data, {"X-Twilio-Signature": "bad"}).status_code == 403
    sig = twilio_signature("https://voice.example.test/twilio/voice", data, "tok")
    assert twiml(client, "/twilio/voice", data, {"X-Twilio-Signature": sig}).status_code == 200
