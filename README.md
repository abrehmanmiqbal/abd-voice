# ABD Voice

A voice AI agent that registers patients. A caller talks naturally, by phone or in the browser. The agent collects the standard demographics, reads everything back, and saves the record only after the caller confirms out loud.

The interesting part is not the chat. It is the set of **server-side guards that do not trust the model**: a language model can be talked into saving the wrong thing, leaking a record, or ignoring a read-back, so the code checks those things itself.

![stack](https://img.shields.io/badge/FastAPI-SQLAlchemy-5eead4) ![tests](https://img.shields.io/badge/tests-45%20passing-5eead4)

## What it does

- Natural, multi-turn intake ("Ava"). One question at a time, accepts several fields in one answer, handles corrections and start-overs.
- Works on a **phone call** (Twilio webhooks) and in the **browser** (hands-free or tap-to-talk, live transcript, a 3D voice core that moves with the audio).
- **Live intake chart:** fields fill in as the caller speaks and are validated on the spot, with the safety steps (details, read-back, caller's yes, saved) shown on screen. The chart only holds what was said in this call.
- **Scripted demo:** "Watch a demo" plays a fictional registration without an API key or any AI call.
- Spanish: the agent can switch the call to Spanish, including the telephony voice and speech recognition language.
- REST API for patients, plus a **staff dashboard** (search, pagination, detail view, soft delete, 7-day activity).
- Every record notes where it came from: `voice-phone`, `voice-web` or `api`.

## Safety design (the part worth reading)

| Risk | What stops it | Where |
| --- | --- | --- |
| Model saves a record without the caller agreeing | A write needs (1) a read-back spoken just before, (2) the caller's next message to be a clear yes, (3) the read-back to actually contain the values being saved. The model's own `confirmed=true` is not enough. | `app/guard.py` |
| Stranger learns who is in the system | `lookup_patient` returns only `found` and a count. No name, no details, ever. | `app/agent.py` |
| Someone edits another person's record | `update_patient` only works on the record verified in this session (phone number + date of birth), locks after 3 failures, and takes no patient id from the model. | `app/agent.py` |
| Emergency spoken to a bot | Obvious emergencies (chest pain, overdose, suicide, ...) skip the model and get a fixed 911 / 988 message, then the call ends. | `app/guard.py` |
| Fake webhook calls | With `TWILIO_AUTH_TOKEN` set, every Twilio request must carry a valid `X-Twilio-Signature` (HMAC-SHA1). | `app/security.py` |
| PHI in logs | Logs carry ids and event names only. A filter also scrubs any phone number or email that slips in. Audit rows store changed field names, never values. | `app/logging_utils.py` |
| Open patient API | Optional `API_KEY` (constant-time compare), per-IP rate limit, strict request schemas (`extra=forbid`), security headers, `no-store` on patient data. | `app/security.py` |
| Duplicate patients | Same phone + last name + date of birth is a conflict (409). Family members sharing a phone number are allowed. | `app/service.py` |
| Model or provider outage | Retries with backoff, then a clear apology. A caller is never left in silence. | `app/llm.py`, `app/telephony.py` |

The model never touches the database. Every write goes `conversation -> validated payload -> guard -> service layer -> DB`, and the REST API uses the same service layer, so a patient registered by voice follows exactly the same rules as one posted to `/patients`.

## Architecture

```text
Phone  --Twilio--> /twilio/voice, /twilio/gather ---+
Browser --mic----> /api/session, /api/chat ---------+--> agent.run_turn()
                                                         |  LLM (OpenAI-compatible, tool calling)
                                                         |  guard.py: confirmation + emergency
                                                         v
REST clients ---> /patients ---------------------> service.py (validation, duplicates, audit)
                                                         |
                                                   SQLite or Postgres
```

The server owns the conversation (`sessions.py`). The browser only sends text and gets text back, so a client cannot forge the history that the guard inspects.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                   # add LLM_API_KEY
export $(grep -v '^#' .env | xargs)                    # or set the variables your way
uvicorn app.main:app --reload
```

Open `http://localhost:8000` for the voice agent and `http://localhost:8000/dashboard` for staff.

With Docker (app + Postgres): `docker compose up --build`.

### Configuration

All settings are environment variables; see `.env.example`. The important ones:

| Variable | Purpose |
| --- | --- |
| `BRAND_NAME`, `AGENT_NAME` | Rename the product and the assistant. |
| `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` | Any OpenAI-compatible provider. Defaults to Groq. |
| `DATABASE_URL` | Postgres in production. Falls back to a local SQLite file. |
| `API_KEY` | Protects `/patients` and the dashboard data. |
| `TWILIO_AUTH_TOKEN`, `PUBLIC_BASE_URL` | Turns on webhook signature checks. |

### Phone line (optional)

Buy or use a Twilio number and point it at your public URL:

- Voice, "A call comes in": `POST https://<your-host>/twilio/voice`
- Status callback: `POST https://<your-host>/twilio/status`

Twilio handles speech-to-text and text-to-speech (`<Gather input="speech">`, Polly voices), so no extra speech vendors are needed.

## API

All responses use `{"data": ..., "error": null}`. Errors are strings or `{field: message}` maps, never stack traces.

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/patients` | `?q=`, `?last_name=`, `?date_of_birth=`, `?phone_number=`, `?limit=`, `?offset=`, `?include_deleted=`. Returns `meta.total`. |
| GET | `/patients/stats` | Totals, today, by source, last 7 days. |
| GET / PUT / DELETE | `/patients/{id}` | Partial update. Delete is soft. |
| POST | `/patients` | 201 on create, 422 on validation errors, 409 on duplicates. |
| POST | `/api/session`, `/api/chat`, `/api/transcribe` | Browser agent. |
| GET | `/api/health` | Liveness and config sanity. |

Interactive docs at `/docs`.

## Tests

```bash
pytest -q          # 45 tests, no network, no real LLM
ruff check app tests
```

The agent is tested with a **scripted fake model**, so the safety behaviour is deterministic: a model that tries to save without a read-back, saves on "yes, but the zip is wrong", skips identity verification, loops on tools, or fails mid-call is simulated and checked. CI runs the same on Python 3.11 and 3.12.

## Known limits

I would rather state these than have them found:

- **Not a HIPAA-compliant system.** It has no user accounts or roles, no encryption of fields at rest, no formal retention policy, and the data goes to a third-party LLM. Do not use real patient data with it as shipped.
- **Single worker.** Call sessions are in memory. Scaling out needs a shared session store (Redis) behind the `SessionStore` interface.
- **The live LLM path is not covered by automated tests.** The tests use a scripted model. Real-model behaviour (for example whether it always reads phone numbers back as digits) needs its own evaluation run.
- **Browser voice** uses the browser's speech synthesis and a simple silence detector, so quality varies by browser. The phone path uses Twilio's own speech stack.
- **US-centric** validation (10-digit NANP phone numbers, US states and ZIP codes).
- The confirmation check is intentionally conservative: "yes, but ..." and "no problem" both read as not-yes, and the agent simply asks again.

## Project layout

```text
app/
  main.py            app factory, middleware, error envelope
  agent.py           the turn loop and tool execution
  guard.py           confirmation + emergency checks
  llm.py             OpenAI-compatible client with retries
  prompts.py tools.py
  service.py         the only code that writes patient rows
  validation.py models.py schemas.py db.py
  telephony.py       Twilio webhooks
  security.py        auth, rate limit, signatures, headers
  routes_patients.py routes_agent.py sessions.py seed.py config.py logging_utils.py
static/              browser voice UI and staff dashboard
tests/               45 tests
```

## Keeping token use low

| Setting | Default | Effect |
|---|---|---|
| `LLM_MAX_TOKENS` | 400 | Upper limit on each model reply. Voice answers are short. |
| `LLM_REASONING_EFFORT` | low | For `gpt-oss` models only; less hidden reasoning per turn. |
| `HISTORY_TURNS` | 4 | Web calls send the last N caller turns plus a short state note (chart so far, record found, verified). The full transcript stays on the server for the safety guard. Phone calls always send everything. `0` turns this off. |
| `DAILY_TOKEN_BUDGET` | 0 (off) | Stops model calls for the rest of the UTC day once reached. Set it on any public deployment. |
| `DAILY_STT_CLIPS` | 0 (off) | Same idea for speech-to-text clips. |

Spoken replies use the browser's own text-to-speech, which costs no tokens. `/api/health` shows `tokens_today`, and each `/api/chat` response includes the call's running `tokens`. These counters live in memory and reset on restart. The savings have not been measured against a live model yet.

## Deploy on Vercel + Neon (no card)

The browser carries the call state in a signed token, so the app runs as a serverless function with no memory between requests.
What the token does and does not protect:

- The signature stops a caller editing the transcript or the "verified" flag. It cannot be forged without the server secret
  (derived from `SESSION_SECRET`, or from `LLM_API_KEY` if that is not set).
- An old token can be replayed, so the things that must not reset live in the database instead: the daily token and speech budgets
  (`usage_days`) and the identity-check lockout per phone number (`verify_failures`).
- Phone calls (Twilio) still use server memory and need a long-running host such as the Docker image. They do not work on Vercel.

Steps: import the repo in Vercel, add a Neon Postgres database from its Storage tab (it sets `DATABASE_URL`), then set
`LLM_API_KEY` and `API_KEY` (the staff dashboard password). On Vercel the budgets default to 150,000 tokens and 80 speech clips a day.
The serverless path has been tested here against Postgres 16 and through `api/index.py` locally, but not yet on Vercel itself.
