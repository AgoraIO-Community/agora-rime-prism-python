# Test results

Verification record, 2026-12-17. Docs reviewed against the code on the same date.

- Recipe: `agora-rime-prism-python`
- SDK: Python `agora-agents` with `RimePrism`, installed from a local checkout ahead of the 2.21.0 release (see `server/requirements.txt`; the checkout reports 2.20.0)
- Update, 2026-12-17: the recipe now builds against the published `agora-agents` 2.21.0 from PyPI (`agora-agents>=2.21.0,<3.0.0`); `pip show agora-agents` reports 2.21.0

## Automated checks

| Command | Result |
| --- | --- |
| `bun run test:backend` (pytest in `server/`) | pass (23 passed) |
| `bun run test:web` (`bun test` in `web/`) | pass (11 passed) |
| `bun run typecheck` (`tsc --noEmit` in `web/`) | pass |
| `bun run lint` (Biome in `web/`) | pass |
| `bun run verify:backend` (`py_compile`) | pass |

`server/tests/test_agent.py` drives the real SDK session against an `httpx.MockTransport` and asserts the resolved start request: it goes to the preview base URL with the `agora-feature` gate; `properties` has no `asr`, `llm` or `tts`; `mllm` has `vendor: rime`, the Prism URL, `params: {voice: "aurora"}`, `turn_detection: {mode: "server_vad"}`, the greeting and the system prompt as the first `messages` entry; and `parameters.mllm_direct_audio` is `true`. The stop-by-ID fallback is checked to use the Rime Prism preview route, not `client.stop_agent()`. `tests/test_server.py` checks that the server boots without `RIME_API_KEY` and that every route then returns 500 naming it.

`verify:local:fastapi` and the other `verify:*` builds were not run in this pass.

## Live tests

| Check | Result |
| --- | --- |
| Start a session with a real Rime API key, wait for the agent to reach `RUNNING`, then stop it | pass |
| Talk to Ada with a microphone in the browser (`bun run dev`), 2026-12-17 | pass |

The microphone test ran with the current prompt, which follows Rime's Prism prompting guide.

## Not yet verified

- `agora init --recipe agora-rime-prism-python` against the recipes catalog.

## 2026-12-22: SDK v3

The backend moved to `agora-agents==3.0.0b1` (ephemeral sessions, `agora-feature: avatar-actions` added by the SDK). The v3 API has no `mllm_direct_audio` field yet, so this version uses the standard audio path; the `v2` branch keeps direct audio. `server/tests/test_agent.py` now asserts the exact v3 requests through an httpx mock transport; the backend tests pass on Python 3.10 and 3.13. The entries above record the SDK v2 version.
