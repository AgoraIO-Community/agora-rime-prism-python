# Managed Agent Config

> **When to Read This:** Load this document when you are changing the agent's prompt, greeting, voice, session options, or the Rime Prism MLLM wiring on the Python side.

## Where It Lives

All managed agent configuration is in `server/src/agent.py`. The browser sends `{ channelName, rtcUid, userUid }` to `POST /startAgent`, which the FastAPI handler forwards to `agent.start(...)`. That method builds an SDK-driven agent and creates an async session.

## The Agent Builder Chain

`AsyncAgora` is constructed once at `Agent.__init__` time and held as `self.client`, unless a client is injected with `Agent(client=...)` (the tests inject one with an `httpx.MockTransport`). Rime Prism is a speech-to-speech MLLM, so there are no ASR/LLM/TTS stages. The prompt and greeting live on `AgoraAgent` (`instructions`, `greeting`); the key and voice live on the `RimePrism` vendor. Rime Prism is an early access provider: the SDK starts the session as an ephemeral session and adds `agora-feature: avatar-actions`.

```python
from agora_agent import AsyncAgora
from agora_agent.agentkit import Agent as AgoraAgent
from agora_agent.agentkit.vendors import RimePrism

# --- at __init__ time (AGORA_APP_ID, AGORA_APP_CERTIFICATE, RIME_API_KEY required) ---
self.rime_api_key = (os.getenv("RIME_API_KEY") or "").strip()
self.rime_voice = (os.getenv("RIME_VOICE") or "").strip() or DEFAULT_VOICE   # "aurora"
self.client = client or AsyncAgora(
    app_id=self.app_id,
    app_certificate=self.app_certificate,
)

# --- Agent.configuration() ---
mllm = RimePrism(api_key=self.rime_api_key, voice=self.rime_voice)
return AgoraAgent(
    client=self.client,
    instructions=ADA_PROMPT,
    greeting=self.greeting,
).with_mllm(mllm)

# --- Agent.start() ---
session = self.configuration().create_async_session(
    channel=channel_name,
    agent_uid=str(agent_uid),
    remote_uids=[str(user_uid)],
    idle_timeout=30,
    max_duration=3600,  # hard stop after one hour (seconds)
    audio_scenario="chorus",  # web client → ultra-low-latency chorus profile
)
agent_id = await session.start()
return {"agent_id": agent_id, "channel_name": channel_name, "status": "started"}
```

What the SDK sends in the v3 start body:

| Field | Value | Source |
| ----- | ----- | ------ |
| `agent.instructions` | `ADA_PROMPT` | `AgoraAgent(instructions=...)` |
| `agent.greeting` | `{mode: "text", text: DEFAULT_GREETING}` | `AgoraAgent(greeting=...)` |
| `agent.pipeline.mode` | `realtime` | SDK |
| `agent.pipeline.mllm.vendor` | `rime` | SDK |
| `agent.pipeline.mllm.url` | `wss://prism.api.rime.ai/v1/realtime` | SDK default |
| `agent.pipeline.mllm.credential` | `{mode: byok, fields: {api_key: RIME_API_KEY}}` | env |
| `agent.pipeline.mllm.params` | `{voice: RIME_VOICE}`, default `{voice: "aurora"}` | env |
| `agent.pipeline.turn_detection` | `{type: "server_vad"}` | SDK default |
| `lifecycle` | `{idle_timeout_ms: 30000, max_duration_ms: 3600000}` | `idle_timeout`, `max_duration` |
| `transport.audio_scenario` | `chorus` | `audio_scenario` |

The start goes to `POST /v1/projects/{appid}/sessions/ephemeral` with `agora-feature: avatar-actions`, added by the SDK for every `vendor: rime` MLLM. `server/tests/test_agent.py` asserts all of this against the real SDK; `cd server && venv/bin/python -m pytest -q -k dry_run -s` prints the full request. The exact field names track `agora-agents==3.0.0b1`; the `v2` branch keeps the SDK v2 version of this file.

## Editing Each Surface

### Change the prompt

Edit the `ADA_PROMPT` string constant at the top of `agent.py`. It follows Rime's [Prism prompting guide](https://docs.rime.ai/docs/prism/prompting): speech rules come first, behaviour is described rather than quoted (Prism tends to repeat quoted phrases), Ada does not re-introduce herself or repeat earlier answers, and she explains what she is only if asked, once. It tells Ada she has no tools, internet access or live data, and to decline lookups (weather, news, prices, today's date) and offer to talk about Agora voice agents; keep that unless you give the agent a real capability.

### Change the greeting

Change `DEFAULT_GREETING` in `server/src/agent.py` (default "Hi there! I'm Ada from Agora. What would you like to know about building voice agents?").

### Change the voice

Set `RIME_VOICE` in `server/.env`. Blank or unset uses `DEFAULT_VOICE` (`aurora`). The URL is the `RimePrism` default; do not override it.

### Direct audio

Not available in this version. The v2 version set `parameters.mllm_direct_audio`, which sends caller audio straight to Prism instead of through Agora's audio pipeline (in our tests it cut about 250-300 ms from the time between the end of the caller's speech and the agent's first audio). The v3 API has no field for it yet, so this version uses the standard audio path. The `v2` branch keeps direct audio.

### Session-Level Tuning

- `idle_timeout` (seconds, sent as `lifecycle.idle_timeout_ms`) — how long the agent stays after the caller leaves the channel; drop to 15 for short demos.
- `max_duration` (seconds, sent as `lifecycle.max_duration_ms`) — hard stop; keep aligned with `token_expire` in `get_config`. Replaces the v2 `expires_in`.
- `audio_scenario` (sent as `transport.audio_scenario`) — `"chorus"` for the web client.
- `agent_uid` — the UID the agent occupies in the channel; must match the value the browser expects. UIDs are sent as numeric strings and must be at most 2147483647.

The v2 settings `enable_string_uid`, `advanced_features.enable_rtm`, `parameters.data_channel`, `enable_error_message`, `enable_metrics` and `mllm_direct_audio` do not exist in v3 and are not sent.

## Async Lifetime

`Agent` is constructed once at module import (`agent = Agent()` in `server.py`). Every request reuses the same instance. `Agent.start` returns the new session metadata; `Agent.stop(agent_id)` ends the corresponding session.

Do not hold per-request state on `Agent`. If you need correlation, use the returned `agent_id` and pass it through subsequent calls.

## Response Contract

`startAgent` returns:

```json
{
  "code": 0,
  "msg": "success",
  "data": {
    "agent_id": "string",
    "channel_name": "string",
    "status": "started"
  }
}
```

The client stores `agent_id` in `agoraData` and later passes it to `/api/stopAgent`.

`agent_id` is the v3 session ID. `Agent.stop` uses `session.stop()` when this process started the session, else `client.stop_agent(agent_id)` (for example after a restart). Both call `POST /v1/projects/{appid}/sessions/{id}:stop` with no feature header. The SDK treats 404 `TaskNotFound` and 409 `TaskNotRunning` as already stopped; any other failure raises (the in-memory session is kept) and the route returns `500`.

## Verification

`bun run test:backend` runs pytest: env validation, the exact v3 start request against a mocked transport (ephemeral URL, `agora-feature` header, pipeline, credential, turn detection, lifecycle, transport, no v2 fields), stop by handle and by session ID, already-stopped and failure cases, and the routes. `bun run verify:backend` only runs `py_compile`. `bun run verify:local:fastapi` runs the FastAPI app with `FakeAgent` patched in to ensure routes match expected shapes without touching the real Agora cloud.

After editing `agent.py`, run:

```bash
bun run test:backend
bun run verify:backend
bun run verify:local:fastapi
bun run verify:web:api
```

## Failure Modes

| Symptom                                                | Cause                                                                  |
| ------------------------------------------------------ | ---------------------------------------------------------------------- |
| Routes return `500 Service not configured: RIME_API_KEY is required: ...` | `RIME_API_KEY` missing or blank; `Agent()` raises `ValueError` at import, the server logs `configuration error: ...`, and `agent` stays `None`. Same shape for a missing `AGORA_*` value. |
| Start fails with HTTP 429, or the agent never joins     | Another session is using the same Rime API key (one concurrent session per key). Stop it or wait about 30 s. |
| `400` from `/startAgent` on a valid request            | `Agent.start` raised `ValueError` — usually missing UID fields, a channel over 64 bytes, or a UID above 2147483647. |
| `500` from `/startAgent` with an upstream 400 or 403   | The Agora project is probably not entitled to the Rime Prism early access feature. |
| Agent joins but never speaks                           | Wrong `RIME_API_KEY`, or an unknown `RIME_VOICE`.                       |
| Agent answers before the caller finishes               | Server VAD ended the turn at a pause. Expected with `server_vad`.       |
| Agent state stuck in `IDLE`                            | RTM not logged in or not subscribed to the channel yet.                  |
| Import error on `from agora_agent.agentkit.vendors import RimePrism` | Wrong SDK installed; reinstall `server/requirements.txt` (`agora-agents==3.0.0b1`). |

## See Also

- [Back to Architecture](../02_architecture.md)
- [Back to Workflows](../05_workflows.md)
- [Session Lifecycle](session_lifecycle.md)
