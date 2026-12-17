# Test results

Verification record, 2026-12-17. Docs reviewed against the code on the same date.

- Recipe: `agora-rime-prism-python`
- SDK: Python `agora-agents` with `RimePrism`, installed from a local checkout ahead of the 2.21.0 release (see `server/requirements.txt`; the checkout reports 2.20.0)

## Automated checks

| Command | Result |
| --- | --- |
| `bun run test:backend` (pytest in `server/`) | pass (23 passed) |
| `bun run test:web` (`bun test` in `web/`) | pass (11 passed) |

`server/tests/test_agent.py` drives the real SDK session against an `httpx.MockTransport` and asserts the resolved start request: it goes to the preview base URL with the `agora-feature` gate; `properties` has no `asr`, `llm` or `tts`; `mllm` has `vendor: rime`, the Prism URL, `params: {voice: "aurora"}`, `turn_detection: {mode: "server_vad"}`, the greeting and the system prompt as the first `messages` entry; and `parameters.mllm_direct_audio` is `true`. The stop-by-ID fallback is checked to use the Rime Prism preview route, not `client.stop_agent()`. `tests/test_server.py` checks that the server boots without `RIME_API_KEY` and that every route then returns 500 naming it.

The other commands (`typecheck:web`, `verify:*`) were not run in this pass.

## Not yet verified

- A live session with a real Rime API key.
- `agora init --recipe agora-rime-prism-python` against the recipes catalog.
