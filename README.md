# agora-rime-prism-python

A voice agent on Rime Prism, a speech-to-speech model from Rime, built with the Agora Python Agent SDK. A Next.js voice client talks to a FastAPI backend that starts the agent with `RimePrism`. Agora's Conversational AI Engine runs Prism as a single `mllm` stage: the agent hears your audio and answers in a Rime voice (`aurora` by default), with no separate speech recognition, LLM or text-to-speech stages. The UI shows live transcripts, agent state and the agent's `TTFB` metric.

The agent is Ada, an agentic developer advocate from Agora. Prism has no tools, internet access or live data, so Ada declines lookups such as the weather or the news and offers to talk about Agora voice agents.

This version uses the Agora Agents Python SDK v3 (`agora-agents==3.0.0b1`, see [SDK version](#sdk-version)). Rime Prism is an early access (EAP) provider: each start is an ephemeral session, and the SDK adds the `agora-feature: avatar-actions` header to every session whose `mllm.vendor` is `rime`, so there is nothing extra to configure. Your Agora project must be entitled to the early access feature.

The v3 API has no field for Prism's direct audio mode yet, so this version sends caller audio through Agora's standard audio path. The [`v2`](https://github.com/AgoraIO-Community/agora-rime-prism-python/tree/v2) branch keeps the SDK v2 version, which turns direct audio on (`parameters.mllm_direct_audio`).

## Pipeline

| Stage | Provider | Key needed | Set in |
| --- | --- | :---: | --- |
| Speech-to-speech (`mllm`) | Rime Prism (`RimePrism`), voice `aurora` | `RIME_API_KEY` | `server/src/agent.py`, `server/.env` |

The system prompt (`ADA_PROMPT`) and greeting (`DEFAULT_GREETING`) live in `server/src/agent.py`. They are set on the agent, not on the Prism vendor: `AgoraAgent(client=..., instructions=ADA_PROMPT, greeting=...).with_mllm(RimePrism(...))` in `Agent.configuration()`.

## Prerequisites

- Python 3.10+, [Bun](https://bun.sh), and Node.js 22+
- The [Agora CLI](https://github.com/AgoraIO/cli)
- An Agora project with an App ID and App Certificate ([Agora Console](https://console.agora.io)), with Conversational AI enabled and entitled to the Rime Prism early access feature
- A Rime API key
- The `agora-agents` SDK `3.0.0b1`, installed from PyPI by `bun run setup` (see [SDK version](#sdk-version))

## Run with the Agora CLI

Install the CLI and sign in (skip if `agora` is already on your PATH):

```bash
curl -fsSL https://raw.githubusercontent.com/AgoraIO/cli/main/install.sh | sh -s -- --add-to-path
agora login
```

Create the project. This clones the repo and writes `server/.env` with your Agora App ID and certificate:

```bash
agora init my-rime-agent --recipe agora-rime-prism-python
cd my-rime-agent
```

Add your Rime API key to `server/.env`:

```bash
RIME_API_KEY=your_rime_api_key
```

Install and run:

```bash
bun run setup
bun run dev            # FastAPI on :8000, Next.js on :3000
```

Open [http://localhost:3000](http://localhost:3000) and click **Start Conversation**. Ada greets you: "Hi there! I'm Ada from Agora. What would you like to know about building voice agents?"

## Run from a manual clone

1. `git clone https://github.com/AgoraIO-Community/agora-rime-prism-python` and `cd agora-rime-prism-python`
2. `cp server/.env.example server/.env`
3. `agora project env write server/.env` (run `agora project use <project>` first, or pass `--project <name-or-id>`), or `agora quickstart env write .`
4. Fill in `RIME_API_KEY` in `server/.env`.

Run `cp` first: `agora project env write` on a clone without an env file writes only the two Agora keys and no Rime lines.

Then run `bun run setup` and `bun run dev`.

## Environment variables

The backend reads `server/.env` (loaded in `server/src/server.py`). All of these are server-side only.

| Variable | Required | Default | Description |
| --- | :---: | :---: | --- |
| `AGORA_APP_ID` | yes | | Agora App ID |
| `AGORA_APP_CERTIFICATE` | yes | | Agora App Certificate. Server only. |
| `RIME_API_KEY` | yes | | Rime API key. Server only. |
| `RIME_VOICE` | no | `aurora` | Rime Prism voice, sent as `pipeline.mllm.params.voice`. |
| `PORT` | no | `8000` | FastAPI port. |
| `AGENT_BACKEND_URL` | deploy only | | URL the Next.js app rewrites `/api/*` to. The dev scripts set it for you. |

If `RIME_API_KEY` is missing or blank, the server still starts, logs `configuration error: RIME_API_KEY is required: add your Rime API key to server/.env`, and `/get_config`, `/startAgent` and `/stopAgent` return `500` with `Service not configured: RIME_API_KEY is required: ...`. A missing Agora value behaves the same way, with its own message.

## How it works

1. The browser calls `/api/get_config`. FastAPI returns the App ID, one RTC+RTM token for a concrete user UID, a channel name and the agent UID.
2. The browser calls `/api/startAgent` while it logs in to RTM and subscribes to the channel. FastAPI builds the agent with `AgoraAgent(client=..., instructions=ADA_PROMPT, greeting=...).with_mllm(RimePrism(api_key=..., voice=...))` and starts it as an ephemeral session (`POST /v1/projects/{appid}/sessions/ephemeral`). The SDK sends `pipeline.mode: realtime` with one `mllm`, fills in the Prism URL (`wss://prism.api.rime.ai/v1/realtime`), sends the Rime key as `credential: {mode: byok, fields: {api_key}}`, sends `pipeline.turn_detection: {"type": "server_vad"}` by default, and adds the `agora-feature: avatar-actions` header. The response's `agent_id` is the session ID.
3. The conversation view joins the RTC channel and publishes the microphone.
4. Transcripts and agent state arrive in the browser over RTM.
5. On hang-up the browser calls `/api/stopAgent` with the agent ID. The backend stops the in-memory session, or, if it is gone (for example after a restart), calls `client.stop_agent(agent_id)`. Both send `POST /v1/projects/{appid}/sessions/{id}:stop`, and a session that has already ended counts as stopped.

The pipeline badge shows `TTFB`, the `ttfb` metric the agent reports for the `mllm` module. It is measured inside the agent and is not the end-to-end delay from when you stop speaking to when you hear the reply; it can read just a few milliseconds. The label and tooltip are in [`web/src/lib/metric-labels.ts`](./web/src/lib/metric-labels.ts).

## Direct audio

The v2 version of this recipe set `parameters.mllm_direct_audio`, which sends the caller's audio straight to Prism instead of through Agora's own audio pipeline (in our tests it cut about 250-300 ms from the time between the end of the caller's speech and the agent's first audio). The v3 API has no field for it yet, so this version uses the standard audio path. Use the `v2` branch if you need direct audio.

## Turn-taking and what to say

Prism ends your turn with server-side VAD at short pauses, so a long pause mid-sentence can make Ada answer early. Short backchannels such as "mm-hm" don't cut her reply; a clear interruption such as "wait, stop" does.

Ada is for talking about Agora voice agents, not lookups. The pre-call card suggests openers under "Try saying":

- "How does an Agora voice agent work?"
- "What's the difference between speech-to-speech and a cascading pipeline?"
- "Which vendors can I use?"

## Prompting Prism

The prompt follows Rime's [Prism prompting guide](https://docs.rime.ai/docs/prism/prompting):

- **Speech rules come first.** Everything Ada says is heard, not read, so the prompt opens with how to speak: plain conversational sentences, no markdown, lists or symbols, and short replies.
- **Describe behaviour instead of quoting phrases.** Prism tends to repeat phrases that appear in quotes in its instructions, so the prompt says what Ada should do rather than giving her lines to say.
- **Keep the conversation moving.** Ada does not re-introduce herself or repeat earlier answers, and answers briefly when the caller only reacts. Whenever the caller asks who she is, how she works or how the demo is built, she explains the setup (Rime's Prism speech-to-speech model, the Agora Agents SDK server, the Agora channel and RTM transcripts), without volunteering it otherwise. She has no tools or live data, and the prompt says so.

The prompt is where you change the persona: edit `ADA_PROMPT` and `DEFAULT_GREETING` in [`server/src/agent.py`](./server/src/agent.py). Keep the speech rules at the top, and describe any new behaviour rather than quoting lines for Ada to say.

## Muting

Muting sends about 1.5 s of silence before it releases the microphone, so Prism's VAD hears the pause and closes your turn. If the track were stopped instantly, a turn you muted in the middle of would stay open. The delay is `MUTE_RELEASE_DELAY_MS` in [`web/src/components/ConversationComponent.tsx`](./web/src/components/ConversationComponent.tsx).

## Verify

```bash
bun run test               # pytest + web unit tests
bun run typecheck:web      # tsc + biome
bun run verify:backend
bun run verify:web
bun run verify:local:fastapi
bun run verify:web:proxy
```

These run without cloud credentials. `server/tests/test_agent.py` drives the real SDK through an httpx mock transport and asserts the exact v3 requests. To print the exact start request the SDK would send (the ephemeral URL, the `agora-feature` header and the `agent`, `lifecycle` and `transport` body) without calling Agora:

```bash
cd server && venv/bin/python -m pytest -q -k dry_run -s
```

For a real session, start the app with valid credentials and confirm Ada greets you and transcripts appear. If the agent does not join, run `agora project doctor --deep`.

## SDK version

The recipe uses SDK v3. `server/requirements.txt` and `pyproject.toml` (for uv) both pin `agora-agents==3.0.0b1` from PyPI; because the pin is exact, `bun run setup` (or `pip install -r server/requirements.txt`) installs this pre-release. `AsyncAgora(app_id=..., app_certificate=...)` uses the default global host, `https://agents.api.agora.io`.

The [`v2`](https://github.com/AgoraIO-Community/agora-rime-prism-python/tree/v2) branch keeps the SDK v2 version (`agora-agents>=2.21.0,<3.0.0`), including direct audio.

## Deploy

Deploy `web/` as a Next.js app and `server/` as a reachable Python service. Set `AGENT_BACKEND_URL` in the web deployment to the public FastAPI URL, and keep `AGORA_APP_CERTIFICATE` and `RIME_API_KEY` on the server.

A `Dockerfile` for the backend is in the repo root. It installs `server/requirements.txt`, including `agora-agents` from PyPI.

See [ARCHITECTURE.md](./ARCHITECTURE.md), [AGENTS.md](./AGENTS.md), and the [recipe guide](./docs/ai/RECIPE.md) for the request flow and extension points.

## Troubleshooting

- **A second session fails to start (HTTP 429 from the agent start, or the agent never joins).** A Rime API key allows one concurrent session. Stop the other session, or wait about 30 s for it to time out, then retry.
- **The agent start fails with HTTP 400 or 403.** The Agora project is probably not entitled to the Rime Prism early access feature (`avatar-actions`). Check that `agora-agents` is `3.0.0b1` (see [SDK version](#sdk-version)) so the SDK adds the feature header.
- **Every `/api/*` call returns `500 Service not configured: RIME_API_KEY is required: ...`.** Add `RIME_API_KEY` to `server/.env` and restart the backend.
- **Ada answers before you finish.** Server VAD ends the turn at short pauses. Pause less, or keep pauses short, while you speak.
- **Ada won't tell you the weather, news, prices or today's date.** Expected: Prism has no tools or live data, and the prompt tells it to decline.
- **The agent does not join for another reason.** Run `agora project doctor --deep`.

## License

Licensed under [MIT](./LICENSE).
