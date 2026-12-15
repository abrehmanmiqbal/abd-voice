import json

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app import llm
from app.main import create_app
from app.security import limiter
from app.sessions import store

VALID = {
    "first_name": "Test",
    "last_name": "Patient",
    "date_of_birth": "1990-03-15",
    "sex": "Female",
    "phone_number": "4045550100",
    "address_line_1": "1 Main St",
    "city": "Atlanta",
    "state": "GA",
    "zip_code": "30301",
}


@pytest.fixture(autouse=True)
def env(monkeypatch, tmp_path):
    for k in ("API_KEY", "TWILIO_AUTH_TOKEN", "PUBLIC_BASE_URL", "SEED_DEMO_PATIENTS", "RATE_LIMIT_PER_MIN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 't.db'}")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    dbmod.init_engine()
    store._items.clear()
    limiter.hits.clear()
    yield


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


class FakeLLM:
    """Scripted model. Each item is a message dict, or a callable(messages) -> message dict."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    async def __call__(self, messages, tools=None):
        self.calls += 1
        item = self.script.pop(0)
        return item(messages) if callable(item) else item


def say(text):
    return {"role": "assistant", "content": text}


def call(name, **args):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [{"id": f"c_{name}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}],
    }


@pytest.fixture
def fake(monkeypatch):
    def install(script):
        f = FakeLLM(script)
        monkeypatch.setattr(llm, "chat", f)
        return f

    return install
