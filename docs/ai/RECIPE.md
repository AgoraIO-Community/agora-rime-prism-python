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
  - id: rime.preview-route
    summary: Never override the Prism URL; the SDK routes every vendor rime MLLM session to the preview endpoint, and stop-by-ID uses the Rime Prism preview route, never client.stop_agent().
  - id: rime.direct-audio
    summary: mllm_direct_audio stays on with server_vad turn detection, mono audio, SAL off and no SIP; it is fixed when the agent starts.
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

Add a voice agent that runs on Rime Prism, a speech-to-speech model from Rime, to a Python application. Agora's Conversational AI Engine runs Prism as a single `mllm` stage: the agent hears the caller's audio directly (no separate speech recognition, LLM and text-to-speech stages) and replies in a Rime voice. The browser shows live transcripts, agent state and the agent's `TTFB` metric. A FastAPI backend issues Agora tokens and starts and stops the agent with the Agora Python Agent SDK. A Next.js client handles audio and the UI. Rime Prism is a preview model served through Agora's preview endpoint; the SDK routes it automatically.

The agent is Ada, an agentic developer advocate from Agora. Prism has no tools, internet access or live data, so the prompt tells Ada to decline lookups (weather, news, prices, today's date) and offer to talk about Agora voice agents.

If you are adding this to an existing Python app, you need the backend half (token generation, `RimePrism` agent, start and stop). The web client in `web/` is the reference for the browser half.

## Stack and prerequisites

- Python 3.10 or newer (FastAPI, uvicorn) for `server/`.
- [bun](https://bun.sh), Node.js 22+; Next.js 16 and React 19 for `web/`.
- SDK: `agora-agents` 2.21.0 or later (import name `agora_agent`), the first release with `RimePrism` and `PreviewFeatures.RIME_PRISM`. Until 2.21.0 is published, `server/requirements.txt` installs a local SDK checkout with `-e ../../../../SDK_workspace/previews/rime-prism/agora-agents-python`; after the release, delete the `-e` line and uncomment `agora-agents>=2.21.0,<3.0.0`. `pyproject.toml` has a matching `[tool.uv.sources]` table to delete, and its dependency to raise from `>=2.20.0` to `>=2.21.0`. Until then, the backend installs only where that checkout exists; point the path at your own checkout if it lives elsewhere.
- An Agora project with an App ID and App Certificate, with Conversational AI enabled ([Agora Console](https://console.agora.io)).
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
2. `POST /api/startAgent` with `{ channelName, rtcUid, userUid }`: FastAPI builds the agent and starts it in the channel. At the same time the browser logs in to RTM with the same token and subscribes to the channel.
3. The conversation view joins the RTC channel and publishes the microphone.
4. The agent subscribes to the user's audio, sends it straight to Rime Prism (`mllm_direct_audio`), and publishes the reply into the channel.
5. Transcripts, agent state, metrics and errors arrive in the browser over RTM.
6. `POST /api/stopAgent` with `{ agentId }` ends the session.

Key files:

- [server/src/server.py](../../server/src/server.py): routes, request models, token generation, error mapping, configuration-error handling.
- [server/src/agent.py](../../server/src/agent.py): builds, starts and stops the Rime Prism agent; holds `ADA_PROMPT` and `DEFAULT_GREETING`.
- [server/tests/](../../server/tests/): pytest suite, including the resolved start request.
- [web/next.config.ts](../../web/next.config.ts): the `/api/*` rewrites.
- [web/src/services/api.ts](../../web/src/services/api.ts): browser fetch helpers.
- [web/src/components/LandingPage.tsx](../../web/src/components/LandingPage.tsx): config fetch, agent start, RTM login, token renewal, teardown.
- [web/src/components/ConversationComponent.tsx](../../web/src/components/ConversationComponent.tsx): RTC join, microphone, `AgoraVoiceAI`, transcript, state and metrics listeners.
- [web/src/components/QuickstartPreCallCard.tsx](../../web/src/components/QuickstartPreCallCard.tsx): pre-call card with the "Try saying" openers.
- [web/src/lib/metric-labels.ts](../../web/src/lib/metric-labels.ts): `TTFB` label and tooltip.

## How the agent is configured

### Tokens

Two kinds of token are involved, both from `generate_convo_ai_token`:

- User token (RTC and RTM in one string), issued in `get_config` for a concrete non-zero UID (RTM rejects UID 0):

```python
token = generate_convo_ai_token(
    app_id=app_id,
    app_certificate=app_certificate,
    channel_name=channel_name,
    uid=user_uid,
    token_expire=3600,
)
```

- A ConvoAI token for the agent REST calls. `AsyncAgora(area=Area.US, app_id=..., app_certificate=...)` creates it for you during `session.start()`. You only build one by hand when stopping by agent ID (below).

### Building and starting the agent

From `server/src/agent.py`:

```python
mllm = RimePrism(
    api_key=self.rime_api_key,
    voice=self.rime_voice,          # RIME_VOICE, default "aurora"
    instructions=ADA_PROMPT,
    greeting_message=self.greeting,
)

parameters = {
    "data_channel": "rtm",
    "enable_error_message": True,
    "enable_metrics": True,
    "mllm_direct_audio": True,
}

agora_agent = AgoraAgent(
    client=self.client,
    advanced_features={"enable_rtm": True},
    parameters=parameters,
).with_mllm(mllm)

session = agora_agent.create_async_session(
    channel=channel_name,
    agent_uid=str(agent_uid),
    remote_uids=[str(user_uid)],
    enable_string_uid=False,
    idle_timeout=30,
    expires_in=3600,
)
agent_id = await session.start()
```

Imports: `from agora_agent import Area, AsyncAgora`, `from agora_agent.agentkit import Agent as AgoraAgent`, `from agora_agent.agentkit.vendors import RimePrism`. Keep the `AsyncAgora` client for the process lifetime and the session objects by `agent_id` so you can stop them later. `Agent(client=...)` accepts an injected `AsyncAgora` client; the tests pass one with an `httpx.MockTransport`.

### What the SDK does for you

- Sends `vendor: rime` with the Prism URL `wss://prism.api.rime.ai/v1/realtime`. Do not set the URL.
- Sends `params: {voice: ...}`, `turn_detection: {mode: "server_vad"}` (the SDK default) and `instructions` as the first `messages` entry (`{role: "system", content: ADA_PROMPT}`). `greeting_message` is spoken when the agent joins.
- Sets `advanced_features.enable_mllm`.
- Routes every `vendor: rime` MLLM session to Agora's preview endpoint with `agora-feature: avatar-actions`, for start and for stop through the session. No routing code or headers in the app.

The SDK never sets `mllm_direct_audio`; the recipe does. It sends caller audio straight to Prism instead of through Agora's audio pipeline, which in our tests cut about 250-300 ms from the time between the end of the caller's speech and the agent's first audio. It needs `turn_detection.mode` `server_vad`, mono audio, SAL (selective attention locking) off and no SIP/telephony. It is fixed when the agent starts; an update call cannot change it.

### Prompting Prism

The prompt follows Rime's [Prism prompting guide](https://docs.rime.ai/docs/prism/prompting):

- **Speech rules come first.** Everything Ada says is heard, not read, so the prompt opens with how to speak: plain conversational sentences, no markdown, lists or symbols, and short replies.
- **Describe behaviour instead of quoting phrases.** Prism tends to repeat phrases that appear in quotes in its instructions, so the prompt says what Ada should do rather than giving her lines to say.
- **Keep the conversation moving.** Ada does not re-introduce herself or repeat earlier answers, and answers briefly when the caller only reacts. Whenever the caller asks who she is, how she works or how the demo is built, she explains the setup (Rime's Prism speech-to-speech model with direct audio, the Agora Agents SDK server, the Agora channel and RTM transcripts), without volunteering it otherwise. She has no tools or live data, and the prompt says so.

The prompt is where you change the persona: edit `ADA_PROMPT` and `DEFAULT_GREETING` in [`server/src/agent.py`](../../server/src/agent.py). Keep the speech rules at the top, and describe any new behaviour rather than quoting lines for Ada to say.

### Transcripts, events and metrics

The browser receives everything over RTM: `ConversationComponent.tsx` creates `AgoraVoiceAI` and listens for `TRANSCRIPT_UPDATED`, `AGENT_STATE_CHANGED`, `AGENT_METRICS` and `AGENT_ERROR`. It joins RTC and publishes the mic (muting sends silence for 1.5 s before releasing it; see Gotchas), and `LandingPage.tsx` logs in to RTM with `config.token` and renews tokens before the one-hour expiry.

The agent publishes a `ttfb` metric for the `mllm` module. It is measured inside the agent and is not end-to-end latency (it can read a few ms). `web/src/lib/metric-labels.ts` labels it `TTFB` with a tooltip that says so; keep that wording.

### Stopping by agent ID

`session.stop()` works while the process still holds the session. After a restart (or when the in-memory session is stale) stop by ID. `client.stop_agent()` targets production, which does not know preview agents, so the stop goes through the preview clients with a ConvoAI token. From `Agent.stop`:

```python
agents, _ = create_preview_session_clients(self.client, [PreviewFeatures.RIME_PRISM])
token = generate_convo_ai_token(
    app_id=self.app_id,
    app_certificate=self.app_certificate,
    channel_name="stop",
    uid=0,
)
await agents.stop(
    self.app_id,
    agent_id,
    request_options={"additional_headers": {"Authorization": f"agora token={token}"}},
)
```

(`from agora_agent.agentkit.preview import PreviewFeatures, create_preview_session_clients`.)

## API contract

All successful responses are `{ "code": 0, "msg": "success", "data": ... }`.

| Endpoint | Request | Response |
| -------- | ------- | -------- |
| `GET /api/get_config` | Query `channel?`, `uid?`. A missing, zero or negative `uid` is replaced by a generated one. | `data.app_id`, `data.token`, `data.uid`, `data.channel_name`, `data.agent_uid` |
| `POST /api/startAgent` | `{ channelName, rtcUid, userUid, parameters? }`. Only `parameters.output_audio_codec` is read. | `data.agent_id`, `data.channel_name`, `data.status` |
| `POST /api/stopAgent` | `{ agentId }` | `{ code: 0, msg: "success" }` |

`ValueError` (empty channel, non-positive UID) maps to 400; other errors map to 500. When the service is not configured, every route returns 500 with `Service not configured: <message>`. FastAPI serves the same routes without the `/api` prefix.

## Customize

| Change | Edit |
| ------ | ---- |
| Persona and prompt | `ADA_PROMPT` in `server/src/agent.py` (sent as the `messages` system entry). Follow [Prompting Prism](#prompting-prism) and keep the "no tools, no live data" guidance unless you add a capability. |
| Greeting | `DEFAULT_GREETING` in `server/src/agent.py`. |
| Voice | `RIME_VOICE` in `server/.env` (default `aurora`). |
| Suggested openers | `OPENERS` in `web/src/components/QuickstartPreCallCard.tsx`. |
| Direct audio | `"mllm_direct_audio"` in `parameters` in `server/src/agent.py`. Remove it only if you must break one of its requirements. |
| Idle timeout and session length | `idle_timeout` and `expires_in` in `create_async_session`. |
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

These need no cloud credentials. To print the exact start request (preview URL, `agora-feature` header, `mllm` block and `parameters`) without calling Agora:

```bash
cd server && venv/bin/python -m pytest -q -k dry_run -s
```

For a live check, run `bun run dev` with real credentials: the agent joins and Ada speaks the greeting, transcripts appear, and the pipeline badge shows `TTFB`. If the agent does not join, run `agora project doctor --deep`.

## Gotchas

- One concurrent session per Rime API key. A second start fails (HTTP 429 from the agent start, or the agent fails to join). Stop the other session, or wait about 30 s for it to time out, then retry.
- Preview routing needs `agora-agents` 2.21.0 or later. Do not change the Prism URL; routing keys off `vendor: rime`.
- `client.stop_agent()` cannot stop a Rime Prism preview agent. Use `session.stop()` or the preview-client path above.
- Prism's server VAD ends the turn at short pauses, so a long mid-sentence pause can make the agent answer early. Short backchannels such as "mm-hm" don't cut its reply; a clear interruption such as "wait, stop" does.
- Prism has no tools or live data. Declining weather, news, prices or the date is expected; keep suggested openers as questions about Agora voice agents.
- `mllm_direct_audio` is fixed at start and needs `server_vad`, mono audio, SAL off and no SIP.
- The `ttfb` metric is not end-to-end latency. Never label it latency.
- Keep `AGORA_APP_CERTIFICATE` and `RIME_API_KEY` on the server. Never return them from a route or expose them to the browser.
- `idle_timeout` is 30 seconds here (`idle_timeout=30` in `create_async_session`): the agent leaves 30 seconds after the caller leaves the channel, so an abandoned call ends on its own. Raise it if callers reconnect slowly.
- The token must be issued for a concrete non-zero UID, because RTM rejects UID 0.
- `AGENT_BACKEND_URL` must be set for the web process; without it Next registers no rewrites and `/api/*` returns 404.
- Do not add `web/app/api/**/route.ts` handlers; `verify:web:api` fails on them.
- CORS is open (`*`) for local use. Restrict it before exposing the backend publicly.
- The `Dockerfile` installs `server/requirements.txt`; switch it from the local SDK checkout to the PyPI release before building.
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
