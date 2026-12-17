# 01 Setup

> Local environment for the two-process Python + Next.js recipe: prerequisites, env vars, and verification commands wired through the root `package.json` and `web/scripts/`.

## Prerequisites

- **Python** ≥ 3.10 (README + `server/README.md`).
- **bun** as the JS toolchain (root `package.json` scripts and root `bun.lock`).
- **pip** + `venv` for Python dependencies. `pyproject.toml` mirrors `server/requirements.txt` for uv users.
- Agora project with App ID + App Certificate.
- A Rime API key.

## Install

```bash
bun install                # JS deps for the workspace, including web/
cd server
python3 -m venv venv       # canonical name; matches package.json scripts
source venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

Or use the orchestrated flow:

```bash
bun run setup
# runs: setup:env → setup:backend → setup:frontend → setup:done
```

`setup:env` preserves a configured `server/.env`, copies a legacy `server/.env.local` to `server/.env` when needed, or seeds `server/.env` from `server/.env.example`. If the seeded file has both example values and a CLI version writes valid credentials to the legacy path, `setup:env` and `doctor:local` copy those credentials into `server/.env`. The completion message omits the credential-writing command when the resulting file has non-placeholder Agora credentials. `setup:backend` recreates `server/venv`, upgrades pip, and installs `requirements.txt` and `requirements-dev.txt`. `setup:frontend` runs `bun install`. `setup:deps` exists for `bun run dev:check`, not for `bun run setup`.

> The package.json scripts use `server/venv/` (no leading dot). `bun run dev:backend` activates `server/venv` and runs `python src/server.py` from inside `server/`. If you create the venv under a different name you'll need to adjust the scripts or symlink.

### Manual setup (without `agora init`)

1. `git clone https://github.com/AgoraIO-Community/agora-rime-prism-python` and `cd agora-rime-prism-python`
2. `cp server/.env.example server/.env`
3. `agora project env write server/.env` (run `agora project use <project>` first, or pass `--project <name-or-id>`), or `agora quickstart env write .`
4. Fill in `RIME_API_KEY` in `server/.env`.

Run `cp` first: `agora project env write` on a clone without an env file writes only the two Agora keys and no Rime lines.

## Environment Variables

`server/.env.example`:

```
AGORA_APP_ID=your_agora_app_id
AGORA_APP_CERTIFICATE=your_agora_app_certificate
RIME_API_KEY=your_rime_api_key
PORT=8000

# Optional. Rime Prism voice, sent as mllm.params.voice. Default shown.
# RIME_VOICE=aurora
```

| Variable                 | Process              | Required | Notes                                                                 |
| ------------------------ | -------------------- | -------- | --------------------------------------------------------------------- |
| `AGORA_APP_ID`           | Python (server)      | Yes      | Loaded by `Agent.__init__` via `os.environ`.                          |
| `AGORA_APP_CERTIFICATE`  | Python (server)      | Yes      | Server-only.                                                          |
| `RIME_API_KEY`           | Python (server)      | Yes      | Rime API key. Server-only. Missing or blank → server boots, logs `configuration error: RIME_API_KEY is required: ...`, routes return 500. |
| `RIME_VOICE`             | Python (server)      | No       | Rime Prism voice, default `aurora` (`mllm.params.voice`).             |
| `PORT`                   | Python (server)      | No       | Default `8000` (`server.py`).                                          |
| `AGENT_BACKEND_URL`      | Next build (web)     | Yes for rewrites | Empty/missing → no `/api/*` rewrites registered. Required by `web/scripts/doctor.ts`. |
| `NEXT_PUBLIC_AGENT_UID`  | Browser (web)        | No       | Optional UID override read in `ConversationComponent.tsx`.            |

## Python Dependencies

`server/requirements.txt`:

```
fastapi>=0.100.0
uvicorn>=0.20.0
requests>=2.31.0
python-dotenv>=1.0.0
-e ../../../../SDK_workspace/previews/rime-prism/agora-agents-python
# agora-agents>=2.21.0,<3.0.0
socksio>=1.0.0
```

The SDK requires version 2.21.0 or later (`RimePrism` and the `PreviewFeatures.RIME_PRISM` route). Until 2.21.0 is published, `requirements.txt` installs a local SDK checkout in editable mode (path relative to `server/`, where pip runs); after the release, delete the `-e` line and uncomment the pinned line. `pyproject.toml` has a matching `[tool.uv.sources]` table to delete; its `agora-agents>=2.20.0,<3.0.0` dependency (the local checkout reports 2.20.0) becomes `agora-agents>=2.21.0,<3.0.0`.

`server/requirements-dev.txt` adds `pytest` and `httpx` for the test suite.

## Quick Commands

```bash
bun run dev                    # setup:env → setup:deps → concurrently {backend, frontend}
bun run dev:backend            # (re)create server/venv if needed, pip install -r requirements.txt, python src/server.py
bun run dev:frontend           # cd web && AGENT_BACKEND_URL=http://localhost:8000 bun run dev
bun run doctor                 # bun + node_modules sanity
bun run doctor:local           # adds python3 + server/.env + AGORA_* presence
bun run build                  # cd web && bun run build
bun run test                   # test:backend (pytest) + test:web (bun test)
bun run typecheck:web          # tsc --noEmit + biome check in web/
bun run verify                 # verify:web: doctor + test:web + verify:web:api + verify:web:build
bun run verify:local           # doctor:local + verify:backend + verify:local:fastapi + verify:web:proxy + verify:web:build
bun run verify:backend         # py_compile of server/src/*.py
bun run verify:web:api         # web/scripts/verify-api-contracts.ts
bun run verify:web:proxy       # web/scripts/verify-local-proxy.ts
bun run verify:local:fastapi   # spawns server/scripts/run_fake_server.py
bun run clean                  # remove backend venv, node_modules, .next, web/dist
```

`cd web && bun run doctor` separately enforces `AGENT_BACKEND_URL` validity.

## Verification Safety

| Command                       | Live Agora? | Notes                                                |
| ----------------------------- | ----------- | ---------------------------------------------------- |
| `bun run test`                | No          | pytest (mocked SDK transport) + web unit tests       |
| `bun run doctor`              | No          | bun + node_modules sanity                            |
| `bun run doctor:local`        | No          | Adds python3 + env presence                          |
| `bun run verify:web:api`      | No          | Contract harness with mocked SDK                     |
| `bun run verify:web:proxy`    | No          | Static fake-server smoke                             |
| `bun run verify:local:fastapi`| No          | Boots `server/scripts/run_fake_server.py`            |
| `bun run verify:backend`      | No          | `py_compile` over server sources                     |
| `bun run verify:web:build`    | No          | `cd web && bun run build`                            |
| `bun run dev`                 | Yes (for use) | Port binding blocked in many sandboxes              |

## Common Setup Failures

- `bun run doctor:local` fails on **"python3 not found"** → install Python ≥ 3.10.
- `pip install -r requirements.txt` fails on the `-e` line → the local SDK checkout is not at that path. Point the line at your checkout, or switch to the published `agora-agents>=2.21.0,<3.0.0` once it is released.
- Doctor reports `RIME_API_KEY` missing or still the example value → add your Rime API key to `server/.env`.
- Doctor fails on missing or placeholder credentials in `server/.env` → run `cp server/.env.example server/.env` (if missing), then `agora project env write server/.env` or `agora quickstart env write .`.
- `cd web && bun run doctor` rejects empty/invalid `AGENT_BACKEND_URL` → ensure the URL is `http://` or `https://`.
- `verify:web:api` fails on a new route → extend `web/scripts/verify-api-contracts.ts` to cover it.

## Related Deep Dives

- [Verification Scripts](L2/verification_scripts.md) — Each `web/scripts/*.ts` harness explained.
