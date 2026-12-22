# 07 Gotchas

> Concrete pitfalls that have been hit before. Read this before refactoring across the proxy boundary.

## One Concurrent Session per Rime API Key

A second start with the same `RIME_API_KEY` fails (HTTP 429 from the agent start, or the agent fails to join). Stop the other session, or wait about 30 s for it to time out, then retry.

## Rime Prism Is an Early Access Provider

- Each start is an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`). The SDK adds `agora-feature: avatar-actions` to every `vendor: rime` start; no app code or headers are involved.
- Early access providers cannot be saved as reusable agents; the SDK rejects it. Keep using ephemeral sessions.
- A 400 or 403 on start usually means the Agora project is not entitled to the early access feature.
- Stop needs no feature header. `Agent.stop` uses the in-memory session, else `client.stop_agent(agent_id)`; both call `POST /v1/projects/{appid}/sessions/{id}:stop`. The SDK treats 404 `TaskNotFound` and 409 `TaskNotRunning` as already stopped; any other failure raises and `/stopAgent` returns `500`.

## Server VAD Turn-Taking

The SDK sends `pipeline.turn_detection: {"type": "server_vad"}`. Prism ends the caller's turn at short pauses, so a long mid-sentence pause can make the agent answer early. Short backchannels ("mm-hm") don't cut its reply; a clear interruption ("wait, stop") does. Mute must send silence first (`MUTE_RELEASE_DELAY_MS`, 1.5 s) so the VAD hears the turn end.

## No Direct Audio in This Version

The v2 version set `parameters.mllm_direct_audio`, which streams caller audio straight to Prism. The v3 API has no field for it yet, so this version uses Agora's standard audio path. The `v2` branch keeps direct audio. Do not add `mllm_direct_audio` (or other v2 `parameters`) back; the tests assert it is not sent.

## Prompt and Greeting Live on the Agent

`ADA_PROMPT` and `DEFAULT_GREETING` are passed to `AgoraAgent(instructions=..., greeting=...)`, not to the `RimePrism` vendor (the v2 `instructions` / `greeting_message` vendor arguments are gone). Keep angle brackets out of the prompt; `test_agent.py` checks it.

## `ttfb` Is Not Latency

The RTM `ttfb` metric (module `mllm`) is measured inside the agent and can read a few ms. `web/src/lib/metric-labels.ts` labels it `TTFB` with a tooltip saying it is not end-to-end latency. Do not relabel it as latency.

## No Tools or Live Data

Prism cannot look up weather, news, prices or the date. The prompt tells Ada to decline and offer to talk about Agora voice agents; the pre-call card suggests voice-agent questions. Declining is expected, not a bug.

## Prism Repeats Quoted Phrases

Prism tends to repeat phrases that appear in quotes in its instructions. `ADA_PROMPT` follows Rime's [Prism prompting guide](https://docs.rime.ai/docs/prism/prompting): speech rules first, behaviour described rather than quoted, no re-introductions or repeated answers. Keep it that way when you edit the persona.

## `AGENT_BACKEND_URL` Is Mandatory for the Web Client

`web/next.config.ts` only registers `/api/*` rewrites when `AGENT_BACKEND_URL` is set, after removing one trailing slash. If it is unset:

- `web/scripts/doctor.ts` exits with an error.
- `bun run dev` for the web alone returns 404 on every `/api/*` call.
- The browser surfaces "failed to start agent" with no obvious cause.

`bun run dev` always exports `AGENT_BACKEND_URL=http://localhost:8000`. Deploy hosts must set it manually.

## No `web/app/api/**/route.ts`

`web/scripts/verify-api-contracts.ts` asserts that no `app/api` route handlers exist. The web client must be rewrite-only. Adding a Next route handler would:

- Shadow the rewrite path (Next matches local routes before applying rewrites).
- Diverge behavior between local dev and deployed environments.
- Fail `bun run verify:web:api` immediately.

## Doc / Code Drift

- Per-module `AGENTS.md` / `ARCHITECTURE.md` under `web/` and `server/` were removed. Use repo-root `ARCHITECTURE.md`, `AGENTS.md`, and `docs/ai/L1/` as the maintained entry points.
- When reconciling older notes with the code, watch for: no `useAgoraConnection` hook (lifecycle is inline in `LandingPage.tsx` / `ConversationComponent.tsx`), Turbopack mentions vs `web/package.json` using `next dev --webpack`, and FastAPI session APIs (`create_async_session`, error mapping via `_to_http_error`) vs outdated snippets.

Until stale copies reappear elsewhere, prefer code + `docs/ai/` as the source of truth.

## StrictMode + RTC

- `web/next.config.ts` sets `reactStrictMode: true`. RTC client creation must stay inside the dynamically imported `AgoraRTCProvider` with a `useRef`-held instance.
- `useJoin`, `useLocalMicrophoneTrack`, `usePublish` own their lifecycles; do not call `.leave()`, `.close()`, or `unpublish` manually.

## `uid="0"` Sentinel

`normalizeTranscript` in `web/src/lib/conversation.ts` maps `uid === '0'` to the local UID before rendering. New transcript renderers must use the normalized turn list — bypassing the helper puts the user on the wrong side.

## Token Renewal Uses Two `getConfig` Calls

`handleTokenWillExpire` in `LandingPage.tsx` issues two `getConfig()` requests:

- One with the RTC `client.uid` for the RTC renewal.
- One with the stored `agoraData.uid` for the RTM renewal.

`ConversationComponent` skips renewal entirely if `joinedUID` is `0`. If you change UID handling, walk this path end-to-end before merging.

## One Token String, Concrete UID

This recipe deliberately uses one `generate_client_token` token for both RTC and RTM to keep setup simple (it carries no Conversational AI REST privilege). That only works after FastAPI has resolved a concrete user UID. Do not pass `0` through to RTM login or RTM renewal.

## FastAPI Agent Is a Module-Level Singleton (and Holds Sessions)

`server.py` runs `agent = Agent()` at import time. Every request reuses the same instance. Important consequences:

- `Agent.__init__` is the only place agent env vars are read. If `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE` or `RIME_API_KEY` is missing at import and the constructor raises, the server logs `configuration error: <message>`, `agent` stays `None` and route handlers return `500` with `Service not configured: <message>`.
- `Agent._sessions: Dict[str, Any]` holds active sessions keyed by `agent_id` (the v3 session ID) across requests. `Agent.start` writes; `Agent.stop` pops (and puts the session back if the stop fails). Treat `_sessions` as the source of truth for live sessions on this worker; a session ID it does not hold is stopped with `client.stop_agent(agent_id)`.
- Per-request data (validated body, query params) lives in pydantic models or local variables. Do not stash arbitrary request state on `Agent` — only cross-call session bookkeeping belongs there.
- Reloading via `uvicorn --reload` re-runs `Agent()`. In production, the singleton lives for the life of the worker, so a process restart resets `_sessions`.

## CORS Is Wide Open

`server/src/server.py` uses `CORSMiddleware(allow_origins=["*"], allow_credentials=True)`. This is fine for a local demo but is **not** appropriate for production. Tighten this before exposing the FastAPI service publicly.

## Env Loading Is File-Relative

`server.py` derives the `server/` directory from `__file__` and loads `server/.env`. Running from the repo root still finds that file; a missing `AGORA_APP_ID`, `AGORA_APP_CERTIFICATE` or `RIME_API_KEY` leaves `agent = None` and routes return `500`. `load_dotenv(..., override=True)` means `server/.env` wins over the shell env; the tests neutralize it in `conftest.py`.

## `server/scripts/run_fake_server.py` Is for Tests Only

The fake server replaces `Agent` with `FakeAgent` and is started by `verify:local:fastapi`. Do not deploy it — it skips all real Agora calls and accepts any input.

## Server-Side Agent Settings

Agent settings belong in `server/src/agent.py`. The browser only consumes the resulting events; it should not invent server-side agent parameters. The v2 flags (`advanced_features.enable_rtm`, `parameters.data_channel`, `enable_metrics`, `enable_error_message`, `enable_string_uid`, `expires_in`) do not exist in v3, and `/startAgent` ignores `parameters.output_audio_codec`.

## Channel and UID Limits

`/get_config` returns `400` for a channel over 64 bytes or a `uid` above 2147483647, and `Agent.start` raises `ValueError` (→ `400`) for the same limits.

## No `Co-Authored-By` in Commit Messages

The repo's git history is human-authored. Keep it that way — see `AGENTS.md` "Git Conventions."

## Toolkit 2.10.0 Migration

Pass `rtmEngine` directly to `AgoraVoiceAI.init`; the old nested `rtmConfig` is no longer supported. Install from the repository root with Bun and commit the root `bun.lock`. `@types/bun` supplies types for the existing `bun:test` files.

UIKit 1.1.0 declares an optional Toolkit ^1.2.0 peer. Bun resolves a separate Toolkit 1.2.0 for UIKit while the app uses 2.10.0. Passing type checks and a production build does not establish live session compatibility; verify transcript, agent state, metrics, and teardown in a real call before shipping.

## Related Deep Dives

- [Managed Agent Config](L2/managed_agent_config.md) — Backend defaults.
- [Verification Scripts](L2/verification_scripts.md) — Each verify script in detail.
