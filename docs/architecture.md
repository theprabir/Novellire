# Novellire — Architecture

This document describes how Novellire is put together and why. It grows with the project; every
section states which development phase it belongs to and what is implemented today.

Requirements and the full roadmap live in the project specification (`AGENTS.md`), which is kept
locally on purpose and excluded from Git.

---

## 1. Product shape in one paragraph

Novellire is a local-first web application. The author opens a terminal in a novel folder, types
`novellire`, and the launcher starts a local FastAPI backend that serves a React interface in the
browser. All novel data lives inside that folder. AI agents (implemented as workflow nodes) read a
targeted context package built from the narrative memory and produce drafts, outlines, audits and
reports. The author approves every outline and chapter; nothing becomes story canon implicitly.

## 2. Layers

```text
   Browser (localhost only)
        │  React + TypeScript SPA, /api REST + SSE (later)
        ▼
   FastAPI backend  ── routes ──► services ──► persistence / providers / workflows
        │
        ├── Application settings & logs  (%LOCALAPPDATA%\Novellire)
        └── Novel project folder         (.novellire/, StoryBible/, Plot/, Chapters/, …)
```

| Layer | Technology | Status |
| --- | --- | --- |
| Web interface | React 19, TypeScript 5.9, Vite 8 | Phase 1 ✅ |
| Backend | Python 3.11, FastAPI (Starlette, Uvicorn) | Phase 1 ✅ |
| Configuration | pydantic-settings | Phase 1 ✅ |
| Logging | `logging` + rotating files | Phase 1 ✅ |
| Persistence | SQLite (SQLAlchemy/SQLModel) | Phase 3 ✅ |
| Chat | Conversations, messages and attachments in SQLite; streamed, stoppable answers, message edit/regenerate/delete and writing-action context | Phase 4 ✅ (extended in v0.12.1) |
| Model link | One OpenAI-compatible client for every service | Phase 4 ✅ |
| Model management | Saved connections, keys, live discovery and explicit import per connection, centralized model registry, per-task choices, free-only mode, daily limit, usage counts | Phase 5 ✅ (extended in v0.12.1) |
| Research and Story Bible | Stored steps, research pause, approval writes canon and files | Phase 7 ✅ |
| Plot architecture | Master plot, mystery, timeline, arcs, chapter outlines, validation; approval writes canon and files under `Plot/` | Phase 8 ✅ |

| Documents | python-docx | Phase 12 ✅ |

## 3. Installation data versus project data

Two locations are strictly separated from the first phase:

- **Installation directory** — the application itself (code, built frontend, runtime, default
  templates). Updating or uninstalling Novellire never writes into novel folders.
- **Application data directory** — per-user, machine-level settings, logs and (later) encrypted
  provider credentials: `%LOCALAPPDATA%\Novellire` on Windows,
  `~/Library/Application Support/Novellire` on macOS, `$XDG_DATA_HOME/novellire` elsewhere.
- **Novel project folder** — everything that belongs to one novel. Created and owned by the author.
  The database is the authoritative structured store; Markdown artefacts are maintained as readable,
  exportable views of it.

Configuration inside a novel folder (Phase 2) is read by the project subsystem, never by the global
settings object, so a project can never change how the application itself runs.

## 4. Backend structure

```text
backend/
├── app/
│   ├── __init__.py           # package version
│   ├── __main__.py           # `python -m app` development server
│   ├── asgi.py               # ASGI entry point (`app.asgi:app`)
│   ├── main.py               # create_app(): the only place the app is assembled
│   ├── models/               # provider registry, model client, task choices, usage
│   ├── workflows/            # creative development prompts and the stored step engine
│   ├── middleware.py         # LocalOnlyMiddleware (local-first trust policy)
│   ├── api/
│   │   ├── dependencies.py   # SettingsDep, RuntimeDep, API version
│   │   ├── schemas.py        # public HTTP contracts
│   │   ├── routing.py        # shared route class (GET + HEAD)
│   │   └── routes/system.py  # /api/health, /api/info
│   └── core/
│       ├── config.py         # AppSettings (NOVELLIRE_* env vars)
│       ├── logging.py        # configure_logging(), get_logger()
│       ├── exceptions.py     # NovellireError hierarchy + handlers
│       └── security.py       # origin trust, loopback checks, safe path resolution
└── tests/                    # pytest suite, incl. real-server integration tests
```

Design choices worth knowing:

- **One factory.** `create_app(settings=None)` builds every application instance. Tests inject
  settings; the app pins them so behaviour is deterministic regardless of environment variables.
- **Errors are a contract.** Expected failures raise `NovellireError` subclasses that carry a stable
  `code`, a user-facing `message` and an HTTP status. Unexpected errors are logged in full but
  answered with a sanitised message, never a traceback.
- **Middleware order.** Starlette runs the middleware added last first, so CORS (development only) is
  added before `LocalOnlyMiddleware`; a foreign origin is refused before a preflight can succeed.
- **Trust policy.** The interface is a local service holding unpublished creative work. Requests whose
  `Origin` header is not loopback are rejected. The server binds to `127.0.0.1` by default.
- **Head probes.** `GET` routes that read state accept `HEAD`, which the CLI and installer use to
  verify a running backend without a payload.
- **Honesty in the API.** `/api/info` publishes a per-feature implementation status; the UI uses it
  to label unavailable features instead of pretending they exist.

## 5. Frontend structure

```text
frontend/src/
├── main.tsx                     # React entry point
├── App.tsx                      # application shell: chat, project, settings
├── styles.css                   # editorial design system (light/dark tokens)
├── ui/                          # chat, workflow, sidebar, context panel, settings, project panels
├── hooks/                       # connection, theme, project, conversations, workflow, novel context
├── services/client.ts           # typed API client
└── test/setup.ts                # Vitest + Testing Library environment
```

- **No fabricated state.** Everything displayed is fetched from the backend; when it cannot be
  fetched the interface says so.
- **Typed boundary.** `services/client.ts` is the only place that talks HTTP. It converts every failure
  (network, timeout, structured backend error, unreadable body) into an `ApiProblem` with a readable
  message, so no component has to interpret HTTP details.
- **Tokens, not colours.** Components use semantic CSS variables (`--ink`, `--paper`, `--accent`, …);
  themes swap token values, so components need no theme-specific code.
- **Light polling.** The connection hook polls every 15 s, never runs two requests concurrently and
  cancels on unmount — appropriate for the modest target hardware.
- **Honest gap.** The sidebar lists only the views that exist (chat, creative development, project
  and backups, settings). A feature that is not built is named as under development in the feature
  list; nothing is faked.
- **Workflow view.** The creative development screen sends an author action and then reads the
  stored run again; it never invents a step result. While a step runs it polls every 1.5 s, and every
  step it shows comes from the novel database, so closing the window loses nothing.
- **Models & Providers.** Discovery is separate from import. Checking a connection lists the models
  the service offers; nothing is saved until the author imports the checked models. The registry
  stores imported models per connection under a stable `connection::model` key, keeps metadata only
  when the service reports it, marks models unavailable after a later discovery, and clears choices
  that point at a removed model. Existing model files keep loading.
- **Chat workspace.** The composer has a searchable model picker grouped by provider, attachments
  with drag-and-drop, and writing actions that send a task role without changing the chat default.
  Message actions use the existing conversation store: edit (with optional cut of later messages),
  delete, regenerate the latest answer and try again. The context panel and chat header show the
  approved Story Bible and latest chapter from the novel database; no draft or unapproved text is
  treated as canon.

## 6. Roadmap mapping

| Phase | Scope | State |
| --- | --- | --- |
| 1 | Foundation: structure, skeletons, config, logging, tests | ✅ Completed |
| 2 | CLI (`novellire`), folder detection, projects, locking, launcher | ✅ Completed |
| 3 | Persistence: SQLite, migrations, metadata, backups, import/export | ✅ Completed |
| 4 | Chat interface: conversations, streaming, attachments, contextual panel | ✅ Completed |
| 5 | Model management: provider registry, keys, per-task choices, free-only, usage | ✅ Completed |
| 6 | Creative development workflows: stored steps, approval interrupts, resumable runs | ✅ Completed |
| 7 | Research and Story Bible | ✅ Completed |
| 8 | Plot architecture | ✅ Completed |
| 9 | Chapter production | ✅ Completed |
| 10 | Editorial system | ✅ Completed |
| 11 | Narrative memory | ✅ Completed |
| 12 | Publishing: manuscript compilation, DOCX formatting, export, whole-novel review | ✅ Completed |
| 13 | Installer and distribution | Planned |

## 7. Architectural decisions and their rationale

1. **React + Vite + TypeScript rather than a desktop UI framework.** The requirements call for a
   ChatGPT-style interface, which is web-native; a browser shell keeps the backend lightweight on
   8 GB RAM hardware and lets the installer ship static assets.
2. **No CSS framework in Phase 1.** A hand-written token system gives full control over the editorial
   design, adds no build complexity, and can be replaced by Tailwind later without changing
   component logic. Documented here as the deliberate exception to the suggested styling stack.
3. **pydantic-settings instead of ad-hoc `os.environ` reads.** Validation, types and documentation for
   every setting; the same pattern extends to project settings in Phase 2.
4. **Real integration tests.** The suite starts an actual Uvicorn server on a free port and talks
   HTTP, so startup problems and middleware ordering cannot hide behind a test client.
5. **Flat module naming (`src/ui/*`, `kebab-case`).** Components live in `src/ui/` with kebab-case
   file names, matching the AGENTS.md layout (`src/components`, `src/hooks`, `src/services`) while
   keeping module identity unambiguous on a case-insensitive Windows file system.
6. **`HEAD /api/health` support.** The route accepts `HEAD` so launchers, installers and waiting
   loops can probe readiness without a payload; only `GET` is published in the OpenAPI schema to
   avoid ambiguous operation IDs.
