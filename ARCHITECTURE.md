# Rime Prism Python Recipe — Architecture

This recipe keeps the web UI and backend responsibilities separate. The Next.js app owns the browser-facing `/api/*` URLs, and `next.config.ts` rewrites them to the Python FastAPI service that owns token generation and agent lifecycle.

## Python-Backed Request Flow

```
Browser
  ↓
Next.js app
  ↓
/api/* rewrites through AGENT_BACKEND_URL
  ↓
FastAPI service
  ↓
Agora Cloud Services
```

- `web` owns the browser UI and the `/api/*` entrypoints
- `server` owns the actual token generation and agent start/stop logic
- this is the mode used by `bun run dev`

## Shared Conversation Flow

### 1. Connection

```
Frontend: GET /api/get_config
  → Generate a client RTC + RTM token (Token007) for a user UID, agent UID, and channel
  → Frontend joins RTC and logs into RTM
```

### 2. Agent Start

```
Frontend: POST /api/startAgent { channelName, rtcUid, userUid }
  → Build the agent (prompt, greeting, RimePrism MLLM)
  → Scope remote_uids to the requesting user
  → Start an ephemeral session (agora-feature: avatar-actions, added by the SDK)
  → Return the session ID as agent_id
```

### 3. Conversation

```
User audio → RTC
  → Rime Prism MLLM (speech-to-speech, server_vad turn detection, early access)
  → Agent audio + RTM transcript and state events
  → UIKit transcript and visualizer in the web app
```

### 4. Agent Stop

```
Frontend: POST /api/stopAgent { agentId }
  → Stop the in-memory session, or stop by session ID (already-stopped sessions succeed)
  → Client cleans up RTC and RTM state
```

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/get_config` | GET | Generate connection config (Token007, channel, UIDs) |
| `/startAgent` | POST | Start the agent session |
| `/stopAgent` | POST | Stop the agent by `agent_id` |

If `RIME_API_KEY` (or an Agora value) is missing, the server still starts and all three routes return `500` with `Service not configured: ...`.

Frontend calls these as `/api/*`. Next rewrites those calls to `AGENT_BACKEND_URL`; the Next app does not run token or AgentKit logic in-process.

## Agent Configuration

One `mllm` stage, no ASR/LLM/TTS. `Agent.configuration()` in `server/src/agent.py` builds `AgoraAgent(client=..., instructions=ADA_PROMPT, greeting=...).with_mllm(RimePrism(api_key=..., voice=...))`; the SDK sends `pipeline.mode: realtime` with `mllm.vendor: rime`, the Prism URL `wss://prism.api.rime.ai/v1/realtime`, `credential: {mode: byok, fields: {api_key}}`, `params.voice` (default `aurora`) and `pipeline.turn_detection: {"type": "server_vad"}`. Each start is an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`); the SDK detects the `vendor: rime` early access provider and adds `agora-feature: avatar-actions`. The v3 API has no direct audio field yet, so this version uses the standard audio path (the `v2` branch keeps `parameters.mllm_direct_audio`).

## Authentication

Token007 (AccessToken2) — generated from `AGORA_APP_ID` + `AGORA_APP_CERTIFICATE` only. No API_KEY/API_SECRET needed. `/get_config` issues the browser an RTC + RTM token with `generate_client_token` (no Conversational AI REST privilege). The SDK signs the agent's token and authenticates its REST calls internally.

## Detailed Documentation

- [docs/ai/L1/02_architecture.md](./docs/ai/L1/02_architecture.md) — web ↔ FastAPI topology, rewrites, lifecycle
- [docs/ai/L1/03_code_map.md](./docs/ai/L1/03_code_map.md) — where code lives under `web/` and `server/`
- [AGENTS.md](./AGENTS.md) — AI agent development guide
- [README.md](./README.md) — Quick start, configuration, deployment
