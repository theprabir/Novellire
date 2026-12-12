# Novellire — Development guide

Everything a developer needs to run, test and extend Novellire. Requirements and the phased roadmap
are defined in `AGENTS.md` (kept locally, intentionally not committed).

## Prerequisites

| Tool | Version | Notes |
| --- | --- | --- |
| Windows | 11 | Primary target platform. |
| Python | 3.11+ | Backend; always use the project virtual environment. |
| Node.js | 22.12+ (24 recommended) | Frontend build and tests. |

Never install Python packages into the global interpreter. Create the virtual environment with:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

Frontend packages are local to `frontend/node_modules`:

```powershell
cd frontend
npm install
```

## Running during development

```powershell
# Terminal 1
cd backend
.venv\Scripts\python.exe -m app            # http://127.0.0.1:8000
.venv\Scripts\python.exe -m app --reload   # auto-reload on code changes

# Terminal 2
cd frontend
npm run dev                                # http://127.0.0.1:5173 (proxies /api to the backend)
```

Useful addresses: `http://127.0.0.1:8000/api/health`, `http://127.0.0.1:8000/api/info`,
`http://127.0.0.1:8000/api/docs`.

## Tests and quality gates

| Command | Scope |
| --- | --- |
| `backend: .venv\Scripts\python.exe -m pytest -q` | All backend tests. |
| `backend: .venv\Scripts\python.exe -m pytest -q -m "not integration"` | Fast unit tests only. |
| `backend: .venv\Scripts\python.exe -m ruff check app tests` | Lint. |
| `backend: .venv\Scripts\python.exe -m ruff format app tests` | Format. |
| `backend: .venv\Scripts\python.exe -m mypy app` | Strict static types. |
| `frontend: npm run typecheck` | TypeScript check. |
| `frontend: npm test` | Vitest suite. |
| `frontend: npm run lint` | ESLint. |
| `frontend: npm run build` | Production build (verifies bundling). |

A phase is only complete when all of these pass and the application has been started manually.

## Code conventions

### Backend

- `from __future__ import annotations` everywhere; full type hints; `mypy --strict` must pass.
- Absolute imports (`from app.core.config import ...`). Public behaviour lives in small modules with
  one responsibility; routes stay thin.
- Every user-visible failure is a `NovellireError` subclass with a stable `code` and a message a
  non-technical author understands.
- Logs never contain API keys, novel content or absolute user paths where avoidable.
- Settings are read through `get_settings()` (or the injected `SettingsDep`), never from
  `os.environ` directly inside feature code.

### Frontend

- Strict TypeScript (`strict`, `noUncheckedIndexedAccess`, `verbatimModuleSyntax`).
- All HTTP access goes through `src/services/client.ts`.
- Components render what the backend returns; when data is missing, show an honest message.
- File names are kebab-case (`connection-badge.tsx`); components stay in `src/ui/`, hooks in
  `src/hooks/`, HTTP access in `src/services/`.
- Relative imports omit the extension (`../services/client`); TypeScript and Vite resolve them.
- Use design tokens from `styles.css`; never hardcode colours in components.

### Anything else

- No placeholder or simulated functionality is ever committed. If something is not built yet, it is
  labelled "Under development" and the phase that delivers it is named.
- Never commit the specification file `AGENTS.md`; it is in `.gitignore`.
- Never run `git commit`, `git push` or any publishing automation. Verson-control actions belong to
  the author.

## Repository layout

```text
.
├── backend/          # FastAPI application, tests, requirements, pyproject.toml
├── frontend/         # React + TypeScript application, tests, configuration
├── docs/             # architecture and development documentation
├── installer/        # Windows installer (Phase 13)
├── README.md
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE
└── .gitignore        # excludes AGENTS.md, environments, builds, secrets, runtime data
```

## Versioning

Novellire uses `0.<phase>.<patch>`:

- `<phase>` — the number of the completed development phase (1 = Foundation, …). It advances only
  when that phase's acceptance criteria are met.
- `<patch>` — small changes inside that phase.
- The leading `0` becomes `1` once Novellire is production-ready.

A version bump touches all of these together: `backend/app/__init__.py`, `backend/pyproject.toml`,
`frontend/package.json` (and therefore `package-lock.json`), plus a new titled entry at the top of
`CHANGELOG.md`. Version tests assert against the current version only where the exact value matters;
prefer importing `app.__version__` in new tests.

## Adding things (guidance for later phases)

- **A new API endpoint** belongs in `app/api/routes/<area>.py`, is registered in
  `app/api/routes/__init__.py`, uses the `SettingsDep`/`RuntimeDep` dependencies and declares
  request/response models in `app/api/schemas.py`.
- **A new setting** is a field on `AppSettings` with an environment variable and a safe default;
  document it in `README.md`.
- **A new provider** will implement the provider interface from Phase 5; agent code must never
  import a concrete provider.
- **A new agent** will be a workflow node with declared inputs/outputs, a model role, a validation
  schema, retry policy and error handling; it must not modify story canon directly.

## Troubleshooting

- **“Cannot reach Novellire”:** the backend is not running or uses another port. Start
  `python -m app` (from `backend`, with the venv interpreter) or set `NOVELLIRE_API_TARGET`.
- **Port already in use:** choose another port, e.g. `--port 8765` and
  `NOVELLIRE_API_TARGET=http://127.0.0.1:8765 npm run dev`.
- **Logs:** printed to the terminal; rotating files are written to
  `<data dir>\logs\novellire.log` when the backend starts via `python -m app`.
