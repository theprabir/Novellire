# Novellire

**Novellire is a local-first, AI-assisted novel-writing studio** that turns a folder on your computer into a complete publishing house: a conversational writing team of AI agents that helps you plan, develop, outline, write, review and export a full novel — while *you* remain the creative director and approve every important decision.

> **Status: Phase 12 of 13 complete — Publishing. Current version `0.12.1`.**
> The `novellire` command runs from a novel folder, detects/creates/opens the project, starts the backend and opens the interface. The folder is the workspace — everything lives there, and each novel keeps its own SQLite database.
> In the interface you can create or open a novel, chat with an AI model, keep conversation history, attach text files, back the novel up, restore a backup, export it as one archive, and import that archive into a new folder — no API calls needed.
> **Creative development** takes a story idea through four brainstormed directions, one concept, an independent critique and a validation. You choose the direction and approve the concept; only approval stores it in the novel. Every step is saved, so a run continues where it stopped.
> **Research and Story Bible** builds the bible from the approved concept: a research plan, a pause for your sources and notes, then the dossier, characters, world, relationships and timeline. Only your approval saves the bible as canon.
> **Plot architecture** builds the plot plan from the approved bible: master plot, mystery architecture, story timeline, character arcs, chapter outlines and a validation. Only your approval saves the plan as canon.
> **Chapter production** writes one chapter from the approved plot plan: it builds the story context, writes a detailed outline for your approval, then writes the draft. Only your approval of the chapter saves it as canon.
> **Models & Providers** keeps a list of connections (local models and cloud services), with a key only where the service needs one. It checks a connection, fetches every model the service offers and lets you import only the models you choose, with a searchable list, capabilities and context window where the service reports them. Only imported, enabled models appear in the chat model picker and per-task choices. A free-only mode, a daily request limit and usage counts sit beside the choices. Without a usable model Novellire keeps your work and says why it cannot answer. The chat composer also offers writing actions (Brainstorm, Continue, Rewrite, Improve, Critique, Research) and the side panel shows the approved Story Bible and latest chapter. Publishing builds a formatted manuscript file from the approved chapters and reviews the whole novel.

---

## Why Novellire?

Large language models can write prose. Writing a *novel* needs something else: persistent story memory, continuity, plot architecture, mystery logic, character knowledge and a human who decides.

Novellire is designed around three ideas:

1. **The author is the creative director.** AI suggestions never become story canon by themselves. Chapter outlines and chapters require explicit approval.
2. **The story lives in your folder.** A novel project is a normal folder you own, with human-readable files and a structured database. No account, no cloud dependency, no service that can disappear.
3. **Provider independence.** Cloud or local AI providers are configured and can be switched at any time. Local-only operation is possible; paying for an API is never required by the application.

## Features

| Area | Availability |
| --- | --- |
| Local backend (FastAPI) with health endpoint | ✅ Phase 1 |
| Web interface with live backend connection status | ✅ Phase 1 |
| Light / dark / system appearance, reduced motion, keyboard-accessible controls | ✅ Phase 1 |
| Configuration, structured logging, user-facing error messages | ✅ Phase 1 |
| Automated backend + frontend tests | ✅ Phase 1 |
| Folder-based `novellire` command and project workspaces | ✅ Phase 2 |
| Project database (SQLite) created and restored per project | ✅ Phase 3 |
| Backups, restore and import/export (interface and API) | ✅ Phase 3 |
| Interface controls: create or open a novel, close it, check a folder | ✅ Phase 3 |
| ChatGPT-style conversations with saved history and streamed answers | ✅ Phase 4 |
| Stop a running answer; the text so far is kept | ✅ Phase 4 |
| Text attachments in a conversation | ✅ Phase 4 |
| Several saved model connections (Ollama, LM Studio, OpenAI, Gemini, OpenRouter, custom) | ✅ Phase 5 |
| Keys kept on this computer, never in a novel folder, and removable | ✅ Phase 5 |
| Connection test that lists the models the address offers | ✅ Phase 5 |
| Free-only mode and a daily request limit, enforced before each call | ✅ Phase 5 |
| Request and token usage for today and this month (no money totals) | ✅ Phase 5 |
| A model choice for every available writing task, starting with the chat | ✅ Phase 5 |
| Live model discovery with a searchable, categorized import list; only imported, enabled models appear in pickers | ✅ v0.12.1 |
| Compact chat workspace: searchable model picker, writing actions, message edit/regenerate/delete, approved story context | ✅ v0.12.1 |
| Guided creative development: brainstorm, concept, critique, validation, approval | ✅ Phase 6 |
| Four brainstormed directions; you choose the one that becomes the concept | ✅ Phase 6 |
| Independent critique and idea validation before you decide | ✅ Phase 6 |
| Approval interrupt: only your approval stores a story concept | ✅ Phase 6 |
| Saved workflow checkpoints, so a run resumes after a restart | ✅ Phase 6 |
| Research and Story Bible | ✅ Phase 7 |
| Plot architecture | ✅ Phase 8 |
| Chapter planning and production | ✅ Phase 9 |
| Chapter production | ✅ Phase 9 |
| Editorial system (audits, repair, proofreading) | ✅ Phase 10 |
| Narrative memory (summaries, facts, knowledge, open questions) | ✅ Phase 11 |
| Manuscript export (DOCX) and whole-novel review | ✅ Phase 12 |
| Windows installer and distribution | ⏳ Phase 13 |

The full roadmap, architecture and mandatory requirements are defined in the project specification (`AGENTS.md`, kept locally and intentionally not committed to Git).

## Installation

The one-command Windows installer is delivered in **Phase 13**. Until then, Novellire runs from the repository, using its own isolated Python virtual environment and local Node.js packages.

**Requirements (development only):** Windows 11, Python 3.11+, Node.js 22.12+ (Node 24 recommended).

```powershell
# 1. Backend dependencies (inside backend/.venv — your global Python is not modified)
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# 2. Frontend dependencies (inside frontend/node_modules)
cd ..\frontend
npm install
```

## Running Novellire

### From a novel folder (recommended)

```powershell
# In your novel's folder
cd D:\MyNovels\TheSilentWitness
novellire
```

This detects the project, starts the local backend, and opens the interface in your browser.
`novellire --new --name "The Silent Witness"` creates the project first.

### Development mode (two terminals, from the repository)

```powershell
# Terminal 1 — backend (http://127.0.0.1:8000)
cd backend
.venv\Scripts\python.exe -m app

# Terminal 2 — web interface (http://127.0.0.1:5173)
cd frontend
npm run dev
```

Open <http://127.0.0.1:5173>. The page shows the live status of the backend — if the backend is not running, the interface explains exactly that instead of pretending everything is fine.

The API is documented at <http://127.0.0.1:8000/api/docs> while running in development mode.

### Configuration

The backend reads optional environment variables (or a `.env` file inside `backend/`):

| Variable | Default | Meaning |
| --- | --- | --- |
| `NOVELLIRE_HOST` | `127.0.0.1` | Bind address. Keep it on localhost unless you know what you are doing. |
| `NOVELLIRE_PORT` | `8000` | Backend port. |
| `NOVELLIRE_ENVIRONMENT` | `development` | `development`, `production` or `test`. |
| `NOVELLIRE_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. |
| `NOVELLIRE_DATA_DIR` | `%LOCALAPPDATA%\Novellire` | Per-user application data (logs, later settings and credentials). |
| `NOVELLIRE_FRONTEND_DIR` | unset | Serve a built frontend from the backend. |
| `NOVELLIRE_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Development frontend origins. |

`NOVELLIRE_API_TARGET` (default `http://127.0.0.1:8000`) tells the Vite development server where to proxy `/api` requests.

## Project folders

A Novellire novel is an ordinary folder. The `novellire` command treats the folder you run it from as the active novel and stores everything inside it:

```text
TheSilentWitness/
├── .novellire/        # project marker, database, memory, workflow checkpoints, backups
├── StoryBible/        # premise, characters, world, relationships, timeline, style guide
├── Plot/              # master plot, acts, mystery architecture, chapter outlines
├── Chapters/          # per-chapter outlines, drafts, approved versions, audit reports
├── Manuscript/        # compiled manuscript and exports (DOCX)
├── Research/          # research dossiers with sources and access dates
├── Reports/           # editorial and validation reports
└── Attachments/       # files you attach to conversations
```

Novel folders are **never** created inside this repository, and the application installation is kept separate from novel data, so updating or uninstalling Novellire never touches your novels.

## Development

| Command (from the repository root) | Purpose |
| --- | --- |
| `cd backend; .venv\Scripts\python.exe -m pytest -q` | Backend test suite (includes real HTTP integration tests). |
| `cd backend; .venv\Scripts\python.exe -m ruff check app tests` | Lint the backend. |
| `cd backend; .venv\Scripts\python.exe -m mypy app` | Static type check the backend. |
| `cd frontend; npm run typecheck` | Type check the frontend. |
| `cd frontend; npm test` | Frontend tests (Vitest + Testing Library). |
| `cd frontend; npm run lint` | Lint the frontend. |
| `cd frontend; npm run build` | Production build of the web interface. |

Documentation lives in [`docs/`](docs/):

- [Architecture](docs/architecture.md) — how the pieces fit together and why.
- [Development](docs/development.md) — environment, tests, code conventions, roadmap status.

## Contributing

**Anyone is welcome to contribute** — code, tests, design, documentation, bug reports or ideas. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md): it covers the development setup, the quality gates every change must pass, coding and commit standards, security reporting and the project principles no change may break.

## Repository rules

- **No automated Git operations.** This repository is never committed or pushed by tooling; all version-control actions belong to the author.
- `AGENTS.md` (the internal build specification) is intentionally excluded from Git via `.gitignore`.
- Nothing generated (virtual environments, `node_modules`, builds, logs, secrets, novel projects) is ever committed.

## Licence

MIT License © 2026 Prabir Kumar Das — see [LICENSE](LICENSE).

## Changelog and versioning

See [CHANGELOG.md](CHANGELOG.md) — one titled entry per version, newest first. Versions are `0.<phase>.<patch>`: the middle number is the completed development phase, the last number is a minor change within it, and the leading `0` becomes `1` once Novellire is production-ready.
