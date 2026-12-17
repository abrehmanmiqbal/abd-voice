import json

import pytest

from app import agent, llm
from app.sessions import store
from tests.conftest import call, say


def new_session(channel="web"):
    s = store.create(channel)
    agent.start(s)
    return s


@pytest.mark.asyncio
async def test_web_calls_send_a_short_window_but_keep_the_chart(fake, monkeypatch):
    monkeypatch.setenv("HISTORY_TURNS", "2")
    seen = []

    def spy(messages):
        seen.append(list(messages))
        return say("ok")

    s = new_session("web")
    s.chart = {"first_name": "Sara"}
    fake([spy] * 5)
    for i in range(5):
        await agent.run_turn(s, f"turn {i}")

    last = seen[-1]
    users = [m["content"] for m in last if m["role"] == "user"]
    assert users == ["turn 3", "turn 4"]  # only the last two caller turns
    assert last[0]["role"] == "system" and "Sara" in last[0]["content"]  # chart carried in the state note
    assert len([m for m in s.messages if m["role"] == "user"]) == 5  # the full transcript is kept for the guard


@pytest.mark.asyncio
async def test_window_never_starts_on_a_tool_message(fake, monkeypatch):
    monkeypatch.setenv("HISTORY_TURNS", "1")
    seen = []

    def spy(messages):
        seen.append(list(messages))
        return say("ok")

    s = new_session("web")
    fake([call("note_details", first_name="Sara"), say("Thanks."), spy])
    await agent.run_turn(s, "I'm Sara")
    await agent.run_turn(s, "next")
    assert seen[-1][1]["role"] == "user"


@pytest.mark.asyncio
async def test_phone_calls_are_not_trimmed(fake, monkeypatch):
    monkeypatch.setenv("HISTORY_TURNS", "1")
    seen = []

    def spy(messages):
        seen.append(len(messages))
        return say("ok")

    s = new_session("phone")
    fake([spy] * 4)
    for i in range(4):
        await agent.run_turn(s, f"t{i}")
    assert seen == sorted(seen) and seen[-1] == 2 + 4 * 2 - 1  # system + greeting + every turn so far


def test_request_is_capped_and_uses_low_reasoning(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    sent = {}

    class R:
        status_code = 200
        headers = {}

        def json(self):
            return {"choices": [{"message": {"role": "assistant", "content": "hi"}}], "usage": {"total_tokens": 321}}

    async def fake_post(url, *, retries, **kw):
        sent.update(kw["json"])
        return R()

    monkeypatch.setattr(llm, "_post", fake_post)
    import asyncio

    llm.meter.tokens = 0
    msg = asyncio.run(llm.chat([{"role": "user", "content": "x"}]))
    assert sent["max_completion_tokens"] == 400 and sent["reasoning_effort"] == "low"
    assert msg["_usage"] == 321 and llm.meter.tokens == 321


def test_daily_budget_blocks_chat_and_speech(monkeypatch, client):
    monkeypatch.setenv("DAILY_TOKEN_BUDGET", "100")
    monkeypatch.setenv("DAILY_STT_CLIPS", "1")
    llm.meter.roll()
    llm.meter.tokens, llm.meter.clips = 100, 0
    sid = client.post("/api/session").json()["session_id"]
    r = client.post("/api/chat", json={"session_id": sid, "text": "hello"})
    assert r.status_code == 429
    assert "busy" in json.dumps(r.json())
    llm.meter.tokens = 0
    h = client.get("/api/health").json()
    assert h["token_budget"] == 100 and h["tokens_today"] == 0
