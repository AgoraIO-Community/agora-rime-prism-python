# Agora Agent Service

Agora Conversational AI Agent service built with FastAPI. It starts and stops a Rime Prism speech-to-speech agent.

## Quick Start

Use the repo-root [README.md](../README.md) for the normal full-stack local flow. This document is for working on the Python backend module directly.

Recommended from the repo root.

Repo setup:

```bash
bun run setup
```

Setup preserves a configured `server/.env` and copies a legacy `server/.env.local` when needed. The completion message reflects the credential state. Setup and `doctor:local` replace an untouched example file with configured legacy credentials.

Agora credentials (copy the example first so the Rime lines are kept):

```bash
cp server/.env.example server/.env
agora project env write server/.env   # or: agora quickstart env write .
```

Then fill in `RIME_API_KEY` in `server/.env` and run the app:

```bash
bun run dev
```

This assumes the Agora CLI is installed and logged in. The command uses the project selected in your Agora CLI context, which is usually your default account project.

If you are not using the Agora CLI, edit `server/.env` and fill in the three required values by hand.

From `server/`:

### 1. Configure Environment

Copy the example first, then write the Agora values (this keeps the Rime lines):

```bash
cp .env.example .env
agora project env write .env   # or, from the repo root: agora quickstart env write .
```

`.env.example` is the reference template. If you are not using the Agora CLI, edit `.env` and fill in:
- `AGORA_APP_ID` - Your Agora App ID (Required)
- `AGORA_APP_CERTIFICATE` - Your Agora App Certificate (Required)
- `RIME_API_KEY` - Your Rime API key (Required)
- `RIME_VOICE` - Rime Prism voice, sent as `pipeline.mllm.params.voice` (Optional, default `aurora`)
- `PORT` - FastAPI port (Optional, default `8000`)
- Agora Conversational AI should be enabled for this project, with access to the Rime Prism early access feature

If you still need to authenticate with the CLI:

```bash
agora login
```

To select a specific existing project before writing env values (run `cp .env.example .env` first):

```bash
agora project use <project-id-or-name>
agora project env write .env
```

To create a new project instead of using your default project:

```bash
agora project create my-first-voice-agent --feature rtc --feature convoai
agora project use my-first-voice-agent
agora project env write .env
```

**Note**: The service uses Token007 authentication generated from `AGORA_APP_ID` and `AGORA_APP_CERTIFICATE`. The agent is a Rime Prism speech-to-speech (MLLM) session: `Agent.configuration()` builds `AgoraAgent(client=..., instructions=ADA_PROMPT, greeting=...)` and adds `RimePrism`, which sends `vendor: rime` and the Prism URL, with `.with_mllm()`. Each start is an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`); Rime Prism is an early access provider, so the SDK adds `agora-feature: avatar-actions` to every `vendor: rime` start. Stop uses the in-memory session, or `client.stop_agent(agent_id)` for a session this process does not hold; both call `POST /v1/projects/{appid}/sessions/{id}:stop`, and a session that has already ended counts as stopped. The FastAPI sample uses `AsyncAgora` (default host `https://agents.api.agora.io`) so the request path matches the local Agora guidance for async frameworks.

If a required value is missing, the server still starts and logs `configuration error: ...` (for example `configuration error: RIME_API_KEY is required: add your Rime API key to server/.env`). Until `server/.env` is fixed, `/get_config`, `/startAgent` and `/stopAgent` return `500` with `Service not configured: <same message>`.

### 2. Install Dependencies

**Option A: Using Virtual Environment (Recommended)**
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
```

**Option B: Global Installation (Not Recommended)**
```bash
pip install -r requirements.txt
```

`requirements.txt` installs the Agora Agent Server SDK (`agora-agents==3.0.0b1`, pinned exactly, so pip installs the pre-release) from PyPI (see [SDK](#sdk)).

### 3. Start Service

```bash
# If using virtual environment, make sure it's activated first
python src/server.py
```

The service will start on port 8000 (or the port specified in `.env`).

## How This Fits The Repo

- Full-stack local development: run `bun run dev` from the repo root. The browser still calls Next `/api/*`, and Next rewrites those requests to this FastAPI service.
- Module-local backend work: use the commands in this README when you only need to run or inspect the Python service itself.
- Deployment: this Python service is required because the web app only forwards API requests through `AGENT_BACKEND_URL`.

### 4. Test API

```bash
# Test config generation
curl http://localhost:8000/get_config

# Test agent start
curl -X POST http://localhost:8000/startAgent \
  -H "Content-Type: application/json" \
  -d '{"channelName": "test_channel", "rtcUid": 123456, "userUid": 789012}'

# Test agent stop (use agent_id from start response)
curl -X POST http://localhost:8000/stopAgent \
  -H "Content-Type: application/json" \
  -d '{"agentId": "your_agent_id"}'
```

A Rime API key allows one concurrent session. If a second start fails (HTTP 429, or the agent never joins), stop the other session or wait about 30 s for it to time out.

## Tests

```bash
venv/bin/python -m pytest -q                    # whole suite, no cloud calls
venv/bin/python -m pytest -q -k dry_run -s      # print the resolved start request
```

`tests/test_agent.py` passes an `AsyncAgora` client with an `httpx.MockTransport` into `Agent(client=...)` and asserts the exact v3 requests the SDK would send: `POST /v1/projects/{appid}/sessions/ephemeral` with the `agora-feature: avatar-actions` header; `agent.instructions` and `agent.greeting`; `pipeline.mode: realtime` with an `mllm` block (`vendor: rime`, the Prism URL, `credential: {mode: byok, fields: {api_key}}`, `params: {voice: "aurora"}`) and no `stt`/`llm`/`tts` stages; `pipeline.turn_detection: {"type": "server_vad"}`; `lifecycle` and `transport`; no v2 fields (including `mllm_direct_audio`); no angle brackets in the prompt; stop by handle and by session ID; and the already-stopped and failure cases. Verified on Python 3.10 and 3.13. `tests/test_server.py` covers the routes with a fake agent, including the `500` responses when `RIME_API_KEY` is missing.

## Turn detection and direct audio

The SDK sends `pipeline.turn_detection: {"type": "server_vad"}` by default: Prism ends the caller's turn at short pauses. The v2 version also set `parameters.mllm_direct_audio`, which sends caller audio straight to Prism. The v3 API has no field for it yet, so this version uses the standard audio path; the `v2` branch keeps direct audio.

## API Endpoints

- `GET /get_config` - Generate connection configuration
- `POST /startAgent` - Start an agent
- `POST /stopAgent` - Stop an agent

`/get_config` issues one-hour RTC plus RTM client tokens with `generate_client_token` (no Conversational AI REST privilege). It returns 400 for a channel name over 64 bytes or a `uid` above 2147483647. The web client renews both tokens before expiry, matching the reference Next.js session model.

`/startAgent` takes `{ channelName, rtcUid, userUid }` and returns `data.agent_id`, the v3 session ID. Unknown fields such as `parameters` are ignored. `/stopAgent` succeeds for a session that has already ended; other stop failures return 500.

The repo-level `bun run verify:local:fastapi` check exercises this FastAPI app through the Next proxy path, but it swaps in a fake agent implementation so route wiring can be verified without depending on a live agent start.

## Requirements

- Python >= 3.10
- Dependencies listed in `requirements.txt` (runtime) and `requirements-dev.txt` (pytest, httpx)

## SDK

This project uses `agora-agents` (import `agora_agent`):
- Package: `agora_agent`
- Agent builder: `agora_agent.agentkit.Agent` with fluent `.with_mllm()` API
- Vendor: `RimePrism` from `agora_agent.agentkit.vendors` (Rime Prism)
- Client: `AsyncAgora(app_id=..., app_certificate=...)`; stop by ID with `client.stop_agent(agent_id)`
- Token: `agora_agent.generate_client_token` for the browser's RTC + RTM token
- Version: `3.0.0b1`. `requirements.txt` and `pyproject.toml` (for uv) both pin `agora-agents==3.0.0b1`. The `v2` branch keeps the SDK v2 version (`agora-agents>=2.21.0,<3.0.0`).
