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
  → Generate Token007 config for a user UID, agent UID, and channel
  → Frontend joins RTC and logs into RTM
```

### 2. Agent Start

```
Frontend: POST /api/startAgent { channelName, rtcUid, userUid }
  → Build agent session (RimePrism MLLM, mllm_direct_audio on)
  → Scope remote_uids to the requesting user
  → Start session and return agent_id
```

### 3. Conversation

```
User audio → RTC
  → Rime Prism MLLM (speech-to-speech, server_vad turn detection, preview endpoint)
  → Agent audio + RTM transcript, state and metrics events
  → UIKit transcript and visualizer in the web app
```

### 4. Agent Stop

```
Frontend: POST /api/stopAgent { agentId }
  → Stop session directly, or stop by ID through the Rime Prism preview route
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

One `mllm` stage, no ASR/LLM/TTS. `server/src/agent.py` builds `RimePrism(api_key, voice, instructions, greeting_message)`; the SDK sends `vendor: rime`, the Prism URL `wss://prism.api.rime.ai/v1/realtime`, `params.voice` (default `aurora`), `turn_detection: {mode: "server_vad"}` and the prompt as the first `messages` entry. The recipe adds `parameters.mllm_direct_audio: true`, which sends caller audio straight to Prism. The SDK routes every `vendor: rime` MLLM session to Agora's preview endpoint with `agora-feature: avatar-actions`.

## Authentication

Token007 (AccessToken2) — generated from `AGORA_APP_ID` + `AGORA_APP_CERTIFICATE` only. No API_KEY/API_SECRET needed. The SDK handles token generation and API auth internally.

## Detailed Documentation

- [docs/ai/L1/02_architecture.md](./docs/ai/L1/02_architecture.md) — web ↔ FastAPI topology, rewrites, lifecycle
- [docs/ai/L1/03_code_map.md](./docs/ai/L1/03_code_map.md) — where code lives under `web/` and `server/`
- [AGENTS.md](./AGENTS.md) — AI agent development guide
- [README.md](./README.md) — Quick start, configuration, deployment
