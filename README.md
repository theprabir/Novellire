<p align="center">
  <img src="docs/assets/logo.png" alt="Novellire banner placeholder" width="150" />
</p>


<div align="center">

# 𝐍𝐨𝐯𝐞𝐥𝐥𝐢𝐫𝐞

Local-first, AI-assisted novel-writing studio.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Node.js 22.12+](https://img.shields.io/badge/node.js-22.12%2B-brightgreen.svg)](https://nodejs.org/)
</br>
Novellire turns a folder on your computer into a local-first, AI-assisted novel-writing studio.

</div>
</br>

## What is Novellire?

Novellire is a local web application for novel writers. It combines a FastAPI backend, a React interface, saved story memory, and AI-assisted workflows.

The problem it solves is that writing a novel needs more than a chat window. A novel needs persistent story memory, continuity, plot structure, character knowledge, and an author who decides. Large language models can help with drafts and analysis, but they do not replace the author's control.

Novellire keeps the story in your folder. A novel is an ordinary folder with a project marker, a SQLite database, and document folders. Nothing is sent to a paid service unless you configure a cloud provider. The interface is local-first, and every important step, such as an outline or a chapter, requires your approval.

Novellire is for novel writers who want a private, local-first tool. It is also useful for developers who want a clean, well-tested codebase.

## Key Features

### Workspace and projects

- Create, open, inspect, and close novel folders.
- Each novel is a folder with its own project marker and SQLite database.
- Create, list, restore, and export backups.
- Export a novel to an archive and import it into a new folder.

### Chat and messages

- Save conversations with messages.
- Send messages and receive streamed answers.
- Stop a running answer; the text received so far is kept.
- Edit, delete, or regenerate messages.
- Attach text files to a conversation and download them.
- Choose a model with a searchable picker.
- Use writing actions: Brainstorm, Continue, Rewrite, Improve, Critique, and Research.
- Show the approved Story Bible and latest chapter in the side panel.

### Models and providers

- Add connections for Ollama, LM Studio, OpenAI, Google Gemini, OpenRouter, or any other OpenAI-compatible service.
- Test a connection and list the models it offers.
- Discover models without saving them.
- Import selected models.
- Enable or disable imported models.
- Choose a default model and model choices per writing task.
- Use free-only mode and a daily request limit.
- See request and token usage.

### Creative workflows

- Creative development: brainstorm, choose a direction, approve a concept, critique, and validate ideas.
- Research and Story Bible: record sources and notes, then build the Story Bible.
- Plot architecture: build the master plot, mystery architecture, timeline, character arcs, and chapter outlines.
- Chapter production: build a detailed outline, approve it, then write the draft.
- Editorial review: run plot, continuity, mystery, character, style, and proofreading audits.
- Story memory: store summaries, facts, knowledge, events, and open questions.
- Publishing: review the whole novel and build a manuscript from approved chapters.

### Files and publishing

- Build a manuscript from approved chapters as DOCX and download it.

## Screenshots / Preview

##### Chat Interface:
![Chat interface placeholder](docs/assets/chat-interface.png)

##### Creative Development:
![Chat interface placeholder](docs/assets/creative-development.png)

##### Models & Providers:
![Models and Providers placeholder](docs/assets/models-and-providers.png)

## How Novellire Works

1. A novel is an ordinary folder. The `novellire` command detects the folder or creates a new novel there.
2. Novellire starts a local backend on `127.0.0.1` and opens the web interface in your browser.
3. You use the chat, model settings, and workflow screens. Workflow runs are stored in the novel database and can be polled.
4. Approval gates protect story canon. Only explicit approvals store an outline or chapter as canon.
5. Backups, exports, imports, and the manuscript build create files inside the novel folder.

## Requirements

- Windows 10/11 (x64) is the primary target. macOS and Linux are also supported by the code.
- Python 3.11 or later.
- Node.js 22.12 or later (Node 24 is recommended).
- A local terminal and a default browser.

## Installation

### For writers

The packaged Windows installer installs the application, the runtime, and the `novellire` command.
You do not need Python or Node.js. See the [installation guide](docs/installation.md).

```powershell
irm https://novellire.pages.dev/install.ps1 | iex
```

The installer is served at that address. The package is pulled from the GitHub release.

## Running Novellire

After installing Novellire, open a terminal in a novel folder and run:

```powershell
novellire
```

This starts a local backend and opens the web interface. Use `--no-browser` to see the URL instead of opening a browser.

Useful commands:

```powershell
novellire --new --name "My Novel"
novellire --project D:\Path\To\Novel
novellire --port 8765
novellire --no-browser
novellire stop
novellire status
novellire update
novellire uninstall
```

Run `novellire uninstall` to remove Novellire. Run `novellire update` to update to the latest release.

For development without the launcher, run the backend with `python -m app` from `backend`, and run the frontend with `npm run dev` from `frontend`.

## AI Providers & Model Setup

Novellire supports these provider types:

- Ollama (local)
- LM Studio (local)
- OpenAI
- Google Gemini
- OpenRouter
- Any other OpenAI-compatible service

How it works:

- Add a connection and test it.
- Discover the models the connection offers.
- Import only the models you choose.
- Enable or disable imported models.
- Set a default model and per-task model choices.
- Turn on free-only mode and set a daily request limit.
- See request and token usage.

API keys are stored in the application data directory. They are not written into a novel folder.

## Project Structure

```text
.
├── backend/
├── frontend/
├── docs/
├── README.md
├── CONTRIBUTING.md
├── LICENSE
└── CHANGELOG.md
```

A novel folder contains:

```text
YourNovel/
├── .novellire/        # project marker and database
├── StoryBible/
├── Plot/
├── Chapters/
├── Manuscript/
├── Research/
├── Reports/
└── Attachments/
```

## Configuration

The backend reads settings from environment variables or from a `.env` file in the `backend` folder.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NOVELLIRE_HOST` | `127.0.0.1` | Bind address for the backend. |
| `NOVELLIRE_PORT` | `8000` | Backend port. |
| `NOVELLIRE_ENVIRONMENT` | `development` | `development`, `production`, or `test`. |
| `NOVELLIRE_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`. |
| `NOVELLIRE_DATA_DIR` | Per-user application data directory | Where application settings, logs, and model credentials are stored. |
| `NOVELLIRE_FRONTEND_DIR` | unset | Path to the built frontend; when set, the backend serves the interface. |
| `NOVELLIRE_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Origins allowed to call the API in development. |
| `NOVELLIRE_API_TARGET` | `http://127.0.0.1:8000` | Backend URL used by the Vite dev server to proxy `/api`. |

## Development Guide

### Cloning Repo
```powershell
git clone https://github.com/theprabir/Novellire.git
cd Novellire
```

### Backend setup

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pip install httpx sqlmodel
```

### Frontend setup

```powershell
cd frontend
npm install
```

### Backend checks

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m ruff check app tests
.venv\Scripts\python.exe -m ruff format app tests
.venv\Scripts\python.exe -m mypy app
```

### Frontend checks

```powershell
cd frontend
npm run typecheck
npm test
npm run lint
npm run build
```

## Documentation

- [Architecture](docs/architecture.md)
- [Development guide](docs/development.md)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT License. See [LICENSE](LICENSE).

## Acknowledgements

- Python 3.11 or later
- FastAPI and Uvicorn
- React, TypeScript, and Vite
- SQLite through SQLAlchemy and SQLModel
- Pydantic and pydantic-settings
- httpx
- python-docx
- pytest, Vitest, Testing Library, ESLint, MyPy, and Ruff

## Project Links

- [Repository](https://github.com/theprabir/Novellire)
- [Issue tracker](https://github.com/theprabir/Novellire/issues)
- [Discussions](https://github.com/theprabir/Novellire/discussions)
