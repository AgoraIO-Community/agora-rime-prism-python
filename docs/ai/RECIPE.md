---
recipe_version: 0.1.0
recipe_slug: agora-rime-prism-python
recipe_name: Rime Prism Voice Agent for Python
recipe_status: experimental
extension_points:
  - id: api.routes
    name: Browser-facing API routes
  - id: agent.managed-config
    name: Agent prompt, greeting and voice
  - id: web.conversation-ui
    name: Conversation UI panels and controls
  - id: verification.contracts
    name: Contract and local smoke verification
invariants:
  - id: api.rewrite-boundary
    summary: Browser calls stay on /api/* and Next rewrites to FastAPI.
  - id: secrets.server-only
    summary: Agora App Certificate and Rime API key stay in the Python backend.
  - id: token.uid-concrete
    summary: Backend resolves missing, zero, or negative UIDs before issuing RTC+RTM tokens.
  - id: rime.early-access
    summary: Never override the Prism URL; every start is an ephemeral session and the SDK adds agora-feature avatar-actions for vendor rime. Stop by ID uses client.stop_agent() with no feature header.
  - id: rime.standard-audio
    summary: The v3 API has no direct audio field, so this version uses the standard audio path; the v2 branch keeps mllm_direct_audio.
  - id: audio.mute-sends-silence
    summary: muting sends silence before releasing the mic because server VAD ends the turn when it hears silence
  - id: metrics.ttfb-not-latency
    summary: The RTM ttfb metric is labelled TTFB and never described as end-to-end latency.
stable_contracts:
  - id: env.required
    summary: AGORA_APP_ID, AGORA_APP_CERTIFICATE and RIME_API_KEY are required by FastAPI; RIME_VOICE and PORT are optional; AGENT_BACKEND_URL is required by deployed web rewrites.
  - id: api.core-routes
    summary: GET /api/get_config, POST /api/startAgent, and POST /api/stopAgent remain the browser-facing contract.
  - id: response.envelope
    summary: Successful backend responses use { code, msg, data }.
---

# Rime Prism Voice Agent (Python)

## Goal

Add a voice agent that runs on Rime Prism, a speech-to-speech model from Rime, to a Python application. Agora's Conversational AI Engine runs Prism as a single `mllm` stage: the agent hears the caller's audio directly (no separate speech recognition, LLM and text-to-speech stages) and replies in a Rime voice. The browser shows live transcripts, agent state and the agent's `TTFB` metric. A FastAPI backend issues Agora tokens and starts and stops the agent with the Agora Python Agent SDK. A Next.js client handles audio and the UI. Rime Prism is an early access provider: each start is an ephemeral session and the SDK adds the `agora-feature: avatar-actions` header automatically.

The v3 API has no field for Prism's direct audio mode yet, so this version sends caller audio through Agora's standard audio path. The `v2` branch keeps the SDK v2 version with direct audio (`parameters.mllm_direct_audio`).

The agent is Ada, an agentic developer advocate from Agora. Prism has no tools, internet access or live data, so the prompt tells Ada to decline lookups (weather, news, prices, today's date) and offer to talk about Agora voice agents.

If you are adding this to an existing Python app, you need the backend half (token generation, `RimePrism` agent, start and stop). The web client in `web/` is the reference for the browser half.

## Stack and prerequisites

- Python 3.10 or newer (FastAPI, uvicorn) for `server/`.
- [bun](https://bun.sh), Node.js 22+; Next.js 16 and React 19 for `web/`.
- SDK: `agora-agents==3.0.0b1` (import name `agora_agent`). Install it with `pip install "agora-agents==3.0.0b1"`; this repo pins it exactly in `server/requirements.txt` and `pyproject.toml`, so pip installs the pre-release. The `v2` branch keeps the SDK v2 version (`agora-agents>=2.21.0,<3.0.0`).
- An Agora project with an App ID and App Certificate, with Conversational AI enabled and entitled to the Rime Prism early access feature ([Agora Console](https://console.agora.io)).
- A Rime API key.

## Quick start

With the Agora CLI (clones the repo and writes `server/.env` with the Agora values):

```bash
agora init my-rime-agent --recipe agora-rime-prism-python
cd my-rime-agent
```

Without it:

```bash
git clone https://github.com/AgoraIO-Community/agora-rime-prism-python
cd agora-rime-prism-python
cp server/.env.example server/.env
agora project use <your-project>        # or pass --project <name-or-id> below
agora project env write server/.env     # or: agora quickstart env write .
```

Add the Rime values to `server/.env`, then install and run:

| Variable | Required | Purpose |
| -------- | -------- | ------- |
| `AGORA_APP_ID` | yes | Agora project App ID. |
| `AGORA_APP_CERTIFICATE` | yes | Signs tokens. Server-only. |
| `RIME_API_KEY` | yes | Rime API key. Server-only. |
| `RIME_VOICE` | no | Rime Prism voice, sent as `mllm.params.voice`. Default `aurora`. |
| `PORT` | no | FastAPI port, default `8000`. |

```bash
bun run setup
bun run dev
```

Open http://localhost:3000, allow the microphone and click Start Conversation. `bun run dev` sets `AGENT_BACKEND_URL=http://localhost:8000` for the web process. `server/src/server.py` loads `server/.env` with `python-dotenv`. If a required variable is missing, the `Agent` constructor raises `ValueError`; the server still starts, logs `configuration error: <message>` (for example `RIME_API_KEY is required: add your Rime API key to server/.env`), and every route returns 500 with `Service not configured: <message>`.

## Architecture

Two processes: `web/` (Next.js client) and `server/` (FastAPI). The browser only calls `/api/*`; Next.js rewrites those paths to FastAPI (`AGENT_BACKEND_URL`).

1. `GET /api/get_config`: FastAPI returns the App ID, one RTC+RTM token for a concrete user UID, a channel name and the agent UID.
2. `POST /api/startAgent` with `{ channelName, rtcUid, userUid }`: FastAPI builds the agent and starts it as an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`). `data.agent_id` is the session ID. At the same time the browser logs in to RTM with the same token and subscribes to the channel.
3. The conversation view joins the RTC channel and publishes the microphone.
4. The agent subscribes to the user's audio, sends it to Rime Prism, and publishes the reply into the channel.
5. Transcripts and agent state arrive in the browser over RTM.
6. `POST /api/stopAgent` with `{ agentId }` ends the session (`POST /v1/projects/{appid}/sessions/{id}:stop`).

Key files:

- [server/src/server.py](../../server/src/server.py): routes, request models, token generation, error mapping, configuration-error handling.
- [server/src/agent.py](../../server/src/agent.py): builds (`configuration()`), starts and stops the Rime Prism agent; holds `ADA_PROMPT` and `DEFAULT_GREETING`.
- [server/tests/](../../server/tests/): pytest suite; `test_agent.py` asserts the exact v3 start and stop requests through an httpx mock transport.
- [web/next.config.ts](../../web/next.config.ts): the `/api/*` rewrites.
- [web/src/services/api.ts](../../web/src/services/api.ts): browser fetch helpers.
- [web/src/components/LandingPage.tsx](../../web/src/components/LandingPage.tsx): config fetch, agent start, RTM login, token renewal, teardown.
- [web/src/components/ConversationComponent.tsx](../../web/src/components/ConversationComponent.tsx): RTC join, microphone, `AgoraVoiceAI`, transcript, state and metrics listeners.
- [web/src/components/QuickstartPreCallCard.tsx](../../web/src/components/QuickstartPreCallCard.tsx): pre-call card with the "Try saying" openers.
- [web/src/lib/metric-labels.ts](../../web/src/lib/metric-labels.ts): `TTFB` label and tooltip.

## How the agent is configured

### Tokens

The browser gets one user token (RTC and RTM in one string) from `get_config`, issued for a concrete non-zero UID (RTM rejects UID 0) with `generate_client_token` from `agora_agent`. It can join the channel and read agent events over RTM, but carries no Conversational AI REST privilege:

```python
token = generate_client_token(
    app_id=app_id,
    app_certificate=app_certificate,
    channel_name=channel_name,
    uid=user_uid,
    token_expire=3600,
)
```

`get_config` returns 400 for a channel name longer than 64 bytes or a `uid` above 2147483647. The agent's own token and the REST authentication come from `AsyncAgora(app_id=..., app_certificate=...)`; the SDK handles both. The client uses the default global host, `https://agents.api.agora.io`.

### Building and starting the agent

From `server/src/agent.py`. The prompt and greeting live on the agent, not on the Prism vendor:

```python
def configuration(self) -> AgoraAgent:
    """The Rime Prism speech-to-speech agent (no STT, LLM or TTS stages)."""
    mllm = RimePrism(api_key=self.rime_api_key, voice=self.rime_voice)
    return AgoraAgent(
        client=self.client,
        instructions=ADA_PROMPT,
        greeting=self.greeting,
    ).with_mllm(mllm)
```

`Agent.start` validates its arguments (empty channel, channel over 64 bytes, UIDs that are not positive or are above 2147483647 raise `ValueError`), then:

```python
# An ephemeral session runs this configuration once without saving it.
session = self.configuration().create_async_session(
    channel=channel_name,
    agent_uid=str(agent_uid),
    remote_uids=[str(user_uid)],
    idle_timeout=30,
    max_duration=3600,  # hard stop after one hour (seconds)
    audio_scenario="chorus",  # web client → ultra-low-latency chorus profile
)
agent_id = await session.start()
```

Imports: `from agora_agent import AsyncAgora`, `from agora_agent.agentkit import Agent as AgoraAgent`, `from agora_agent.agentkit.vendors import RimePrism`. Keep the `AsyncAgora` client for the process lifetime and the session objects by `agent_id` so you can stop them later. `Agent(client=...)` accepts an injected `AsyncAgora` client; the tests pass one with an `httpx.MockTransport`.

### What the SDK does for you

- Starts an ephemeral session: `POST /v1/projects/{appid}/sessions/ephemeral`. The configuration is used once and not saved.
- Detects Rime Prism (`vendor: rime`) as an early access provider and adds the `agora-feature: avatar-actions` header to the start request. No routing code or headers in the app. Early access providers run as ephemeral sessions only; the SDK refuses to save them as reusable agents.
- Sends `agent.instructions` (the prompt), `agent.greeting` (`{"mode": "text", "text": ...}`) and `agent.pipeline` with `mode: realtime` and one `mllm`.
- Sends `vendor: rime` with the Prism URL `wss://prism.api.rime.ai/v1/realtime`. Do not set the URL.
- Sends the Rime key as `credential: {mode: byok, fields: {api_key}}`, `params: {voice: ...}`, and `pipeline.turn_detection: {"type": "server_vad"}` (the SDK default).
- Maps `idle_timeout` and `max_duration` to `lifecycle.idle_timeout_ms` and `lifecycle.max_duration_ms`, and `audio_scenario` to `transport.audio_scenario`.

The resolved start request, abridged (print the full body with `cd server && venv/bin/python -m pytest -q -k dry_run -s`):

```json
{
  "agent": {
    "instructions": "<ADA_PROMPT>",
    "greeting": {"mode": "text", "text": "<DEFAULT_GREETING>"},
    "pipeline": {
      "mode": "realtime",
      "mllm": {
        "vendor": "rime",
        "url": "wss://prism.api.rime.ai/v1/realtime",
        "credential": {"mode": "byok", "fields": {"api_key": "<RIME_API_KEY>"}},
        "params": {"voice": "aurora"}
      },
      "turn_detection": {"type": "server_vad"}
    }
  },
  "lifecycle": {"idle_timeout_ms": 30000, "max_duration_ms": 3600000},
  "transport": {"type": "rtc", "channel": "<channel>", "uid": "<agent_uid>", "subscribe_uids": ["<user_uid>"], "audio_scenario": "chorus", "token": "<signed by the SDK>"}
}
```

The v2 fields `advanced_features.enable_rtm`, `parameters.data_channel`, `enable_metrics`, `enable_error_message`, `mllm_direct_audio`, `enable_string_uid` and `expires_in` do not exist in v3 and are not sent. Without `mllm_direct_audio`, caller audio takes Agora's standard audio path to Prism; the `v2` branch keeps direct audio.

### Prompting Prism

The prompt follows Rime's [Prism prompting guide](https://docs.rime.ai/docs/prism/prompting):

- **Speech rules come first.** Everything Ada says is heard, not read, so the prompt opens with how to speak: plain conversational sentences, no markdown, lists or symbols, and short replies.
- **Describe behaviour instead of quoting phrases.** Prism tends to repeat phrases that appear in quotes in its instructions, so the prompt says what Ada should do rather than giving her lines to say.
- **Keep the conversation moving.** Ada does not re-introduce herself or repeat earlier answers, and answers briefly when the caller only reacts. Whenever the caller asks who she is, how she works or how the demo is built, she explains the setup (Rime's Prism speech-to-speech model, the Agora Agents SDK server, the Agora channel and RTM transcripts), without volunteering it otherwise. She has no tools or live data, and the prompt says so.

The prompt is where you change the persona: edit `ADA_PROMPT` and `DEFAULT_GREETING` in [`server/src/agent.py`](../../server/src/agent.py). Keep the speech rules at the top, and describe any new behaviour rather than quoting lines for Ada to say.

### Transcripts, events and metrics

The browser receives everything over RTM: `ConversationComponent.tsx` creates `AgoraVoiceAI` and listens for `TRANSCRIPT_UPDATED`, `AGENT_STATE_CHANGED`, `AGENT_METRICS` and `AGENT_ERROR`. It joins RTC and publishes the mic (muting sends silence for 1.5 s before releasing it; see Gotchas), and `LandingPage.tsx` logs in to RTM with `config.token` and renews tokens before the one-hour expiry.

The agent publishes a `ttfb` metric for the `mllm` module. It is measured inside the agent and is not end-to-end latency (it can read a few ms). `web/src/lib/metric-labels.ts` labels it `TTFB` with a tooltip that says so; keep that wording.

### Stopping by agent ID

`Agent.stop` uses the in-memory session when this process started it, else stops by session ID with `client.stop_agent(agent_id)` (for example after a restart). Both call `POST /v1/projects/{appid}/sessions/{id}:stop` with no feature header. The SDK treats 404 `TaskNotFound` and 409 `TaskNotRunning` as already stopped, so stopping an ended session succeeds. Other failures raise and the route returns 500. From `Agent.stop`:

```python
session = self._sessions.pop(agent_id, None)
try:
    if session:
        await session.stop()
    else:
        await self.client.stop_agent(agent_id)
except Exception:
    if session:
        self._sessions[agent_id] = session
    logger.exception("Failed to stop Agora agent agent_id=%s", agent_id)
    raise
```

## API contract

All successful responses are `{ "code": 0, "msg": "success", "data": ... }`.

| Endpoint | Request | Response |
| -------- | ------- | -------- |
| `GET /api/get_config` | Query `channel?`, `uid?`. A missing, zero or negative `uid` is replaced by a generated one. A channel over 64 bytes or a `uid` above 2147483647 returns 400. | `data.app_id`, `data.token`, `data.uid`, `data.channel_name`, `data.agent_uid` |
| `POST /api/startAgent` | `{ channelName, rtcUid, userUid }`. Unknown fields (such as an old `parameters` object) are ignored. | `data.agent_id` (the v3 session ID), `data.channel_name`, `data.status` |
| `POST /api/stopAgent` | `{ agentId }` | `{ code: 0, msg: "success" }` |

`ValueError` (empty channel, channel over 64 bytes, non-positive UID or UID above 2147483647) maps to 400; other errors map to 500. When the service is not configured, every route returns 500 with `Service not configured: <message>`. FastAPI serves the same routes without the `/api` prefix.

## Customize

| Change | Edit |
| ------ | ---- |
| Persona and prompt | `ADA_PROMPT` in `server/src/agent.py` (sent as `agent.instructions`; keep it free of angle brackets). Follow [Prompting Prism](#prompting-prism) and keep the "no tools, no live data" guidance unless you add a capability. |
| Greeting | `DEFAULT_GREETING` in `server/src/agent.py` (sent as `agent.greeting`). |
| Voice | `RIME_VOICE` in `server/.env` (default `aurora`). |
| Suggested openers | `OPENERS` in `web/src/components/QuickstartPreCallCard.tsx`. |
| Idle timeout and session length | `idle_timeout` and `max_duration` (seconds) in `create_async_session`. |
| Backend port | Launch with `PORT=<n>` and point `AGENT_BACKEND_URL` at it. |
| UI | `web/src/components/` (pre-call card, transcript, metrics, status). |
| New API route | FastAPI route in `server/src/server.py`, a rewrite in `web/next.config.ts`, a helper in `web/src/services/api.ts`, then extend `web/scripts/verify-api-contracts.ts`. |

## Verify

```bash
bun run test               # pytest in server/ + bun test in web/
bun run typecheck:web      # tsc + biome
bun run verify:backend
bun run verify:web
bun run verify:local:fastapi
bun run verify:web:proxy
```

These need no cloud credentials. `server/tests/test_agent.py` drives the real SDK through an httpx `MockTransport` and asserts the exact v3 requests (ephemeral URL, `agora-feature` header, pipeline, credential, turn detection, lifecycle, transport, no v2 fields, stop by handle and by ID, already-stopped and failure cases). To print the exact start request (ephemeral URL, `agora-feature` header and body) without calling Agora:

```bash
cd server && venv/bin/python -m pytest -q -k dry_run -s
```

For a live check, run `bun run dev` with real credentials: the agent joins and Ada speaks the greeting, transcripts appear, and the pipeline badge shows `TTFB`. If the agent does not join, run `agora project doctor --deep`. A 400 or 403 from the start request usually means the project is not entitled to the Rime Prism early access feature.

## Gotchas

- One concurrent session per Rime API key. A second start fails (HTTP 429 from the agent start, or the agent fails to join). Stop the other session, or wait about 30 s for it to time out, then retry.
- Rime Prism is an early access provider: the SDK adds `agora-feature: avatar-actions` to every `vendor: rime` start. Do not change the Prism URL. Early access providers run as ephemeral sessions only; do not try to save the configuration as a reusable agent.
- Prism's server VAD ends the turn at short pauses, so a long mid-sentence pause can make the agent answer early. Short backchannels such as "mm-hm" don't cut its reply; a clear interruption such as "wait, stop" does.
- Prism has no tools or live data. Declining weather, news, prices or the date is expected; keep suggested openers as questions about Agora voice agents.
- This version does not use direct audio: the v3 API has no `mllm_direct_audio` field yet, so caller audio takes the standard path. The `v2` branch keeps direct audio.
- The `ttfb` metric is not end-to-end latency. Never label it latency.
- Keep `AGORA_APP_CERTIFICATE` and `RIME_API_KEY` on the server. Never return them from a route or expose them to the browser.
- `idle_timeout` is 30 seconds here (`idle_timeout=30` in `create_async_session`): the agent leaves 30 seconds after the caller leaves the channel, so an abandoned call ends on its own. Raise it if callers reconnect slowly.
- The token must be issued for a concrete non-zero UID, because RTM rejects UID 0.
- `AGENT_BACKEND_URL` must be set for the web process; without it Next registers no rewrites and `/api/*` returns 404.
- Do not add `web/app/api/**/route.ts` handlers; `verify:web:api` fails on them.
- CORS is open (`*`) for local use. Restrict it before exposing the backend publicly.
- A mute control must not stop or unpublish the mic track immediately. Server VAD ends the user's turn when it hears silence, so send silence first (`track.setVolume(0)` for about 1.5 s), then call `track.setEnabled(false)` to release the device. Otherwise the turn stays open if they mute mid-sentence. Clear the pending release timer on unmute and on unmount. Do not unpublish to mute. See `web/src/components/ConversationComponent.tsx`:

```ts
const MUTE_RELEASE_DELAY_MS = 1500

// mute
track.setVolume(0) // still published, so silence is sent
muteReleaseTimer.current = setTimeout(() => {
  muteReleaseTimer.current = null
  track.setEnabled(false).catch((error) => {
    console.error('Failed to release microphone:', error)
  })
}, MUTE_RELEASE_DELAY_MS)

// unmute (also clear any pending release timer first)
await track.setEnabled(true)
track.setVolume(100)
```

## Related docs

- [README](../../README.md): setup and run steps.
- [L0 repo card](L0_repo_card.md): identity and index of the L1 docs.
- [L1/01_setup.md](L1/01_setup.md): setup, env and command reference.
- [L1/02_architecture.md](L1/02_architecture.md): request flow and topology.
- [L1/05_workflows.md](L1/05_workflows.md): common modification workflows.
- [L1/06_interfaces.md](L1/06_interfaces.md): routes, rewrites, env and event contracts.
- [L1/07_gotchas.md](L1/07_gotchas.md): detailed pitfalls.
- [L1/L2/managed_agent_config.md](L1/L2/managed_agent_config.md): full agent config.
- [L1/L2/session_lifecycle.md](L1/L2/session_lifecycle.md): RTC, RTM and session orchestration.
- [L1/L2/verification_scripts.md](L1/L2/verification_scripts.md): each verify script.
- [L1/L2/from_scratch_bootstrap.md](L1/L2/from_scratch_bootstrap.md): recreating this recipe from scratch.
