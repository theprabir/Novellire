# Contributing to Novellire

Thank you for considering a contribution. **Anyone is welcome to contribute to Novellire** — whether
you write code, design interfaces, test the application, improve the documentation, report a bug or
suggest a feature. Novellire is built in public and every careful contribution makes it better for
the authors who will use it.

This guide explains how the project works, what good contributions look like, and the rules the
project will never break.

---

## Contents

1. [Ways to contribute](#1-ways-to-contribute)
2. [Before you start](#2-before-you-start)
3. [Development setup](#3-development-setup)
4. [Development workflow](#4-development-workflow)
5. [Quality gates](#5-quality-gates-a-change-must-pass)
6. [Coding standards](#6-coding-standards)
7. [Commit and branch conventions](#7-commit-and-branch-conventions)
8. [Pull request guidelines](#8-pull-request-guidelines)
9. [Reporting bugs](#9-reporting-bugs)
10. [Suggesting features](#10-suggesting-features)
11. [Reporting security issues](#11-reporting-security-issues)
12. [Documentation contributions](#12-documentation-contributions)
13. [Tests](#13-tests)
14. [Project principles you must respect](#14-project-principles-you-must-respect)
15. [What maintainers will not accept](#15-what-maintainers-will-not-accept)
16. [Versioning and releases](#16-versioning-and-releases)
17. [Licence and attribution](#17-licence-and-attribution)

---

## 1. Ways to contribute

You do not need to be a programmer to help.

| Contribution | How |
| --- | --- |
| Report a bug | Open an issue with reproduction steps (see [§9](#9-reporting-bugs)). |
| Suggest a feature | Open an issue describing the author's problem, not just the solution. |
| Improve documentation | Fix unclear wording, add examples, correct inaccurate instructions. |
| Improve the interface | Typography, contrasts, layouts, empty states, error messages. |
| Write code | Backend, frontend, tests, tooling, packaging. |
| Test on real hardware | Especially low-end Windows machines (the project targets modest computers). |
| Translate user-facing text | Later phases will make this easier; open an issue first. |

All contributions must be made under the project's licence ([MIT](#17-licence-and-attribution)).

## 2. Before you start

- Read [`README.md`](README.md) for what Novellire is and its current status.
- Read [`docs/architecture.md`](docs/architecture.md) to understand how the pieces fit together.
- Skim `CHANGELOG.md` to see what is finished and what is not.
- Look at the development phase list in `docs/architecture.md` §6 before adding a feature. Novellire
  is built **phase by phase on purpose**; work that belongs to a later phase is usually not merged
  early.
- For anything beyond a small fix, open an issue (or a short proposal) first, so we can agree on the
  approach before you invest time.

**This repository never runs Git operations for you.** Agents and automation in this project never
commit, push or publish. Those actions belong to the people responsible for them.

## 3. Development setup

**Requirements:** Windows 11 (primary platform), Python 3.11+, Node.js 22.12+ (Node 24 recommended).

```powershell
# Backend — always isolated, never the global Python environment
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# Frontend — packages stay local to this repository
cd ..\frontend
npm install
```

Run both parts:

```powershell
# Terminal 1
cd backend
.\.venv\Scripts\python.exe -m app            # http://127.0.0.1:8000

# Terminal 2
cd frontend
npm run dev                                  # http://127.0.0.1:5173
```

Detailed guidance (configuration, ports, troubleshooting) is in
[`docs/development.md`](docs/development.md).

**Never** install backend packages into the system-wide Python, and never commit
`backend/.venv`, `frontend/node_modules`, build output, logs or any file containing credentials.

## 4. Development workflow

1. Create a branch from `master` with a descriptive name:
   `feature/short-description`, `fix/short-description`, `docs/short-description`.
2. Make focused commits — one logical change per commit.
3. Keep the change as small and as complete as it can be. A small, correct, tested change is worth
   more than a large unfinished one.
4. Update documentation and `CHANGELOG.md` when your change affects behaviour (see
   [§12](#12-documentation-contributions)).
5. Make sure every quality gate passes ([§5](#5-quality-gates-a-change-must-pass)).
6. Open a pull request describing what changed, why, and how you verified it.

## 5. Quality gates (a change must pass)

Nothing is "done" because the code exists. Before opening a pull request, these must pass:

```powershell
# Backend
cd backend
.\.venv\Scripts\python.exe -m pytest -q                # 47+ tests
.\.venv\Scripts\python.exe -m ruff check app tests     # lint
.\.venv\Scripts\python.exe -m mypy app                 # strict type check

# Frontend
cd ..\frontend
npm run typecheck                                      # TypeScript
npm run lint                                           # ESLint
npm test                                               # Vitest
npm run build                                           # production build
```

Additionally:

- The application must be started manually at least once and the affected screens used by hand.
- No new failing test, no skipped test and no silent `try/except` that hides an error.
- Do not reduce test coverage of behaviour you touched.

## 6. Coding standards

**Backend (Python 3.11+)**

- Full type hints, `from __future__ import annotations`, `mypy --strict` clean.
- Line length 100, `ruff` rules `E, F, I, B, UP, SIM, RUF`, formatted with `ruff format`.
- Small modules with one responsibility; routes stay thin and delegate to services.
- Every expected failure is a `NovellireError` subclass with a stable `code` and a message a
  non-technical author understands.
- Read configuration through `get_settings()` / the injected `SettingsDep`, never from `os.environ`
  inside feature code.
- Logs must never contain API keys, novel content or credentials.

**Frontend (React 19 + TypeScript 5.9)**

- `strict`, `noUncheckedIndexedAccess`, `verbatimModuleSyntax` must stay enabled.
- All HTTP access goes through `src/services/client.ts`.
- Components live in `src/ui/`, hooks in `src/hooks/`, API access in `src/services/`.
- Use kebab-case file names; use the CSS design tokens, never hardcoded colours.
- Render only what the backend returns. When data is missing, say so — do not invent state.
- Keep unused imports, dead code and `any` types out; ESLint enforces this.

**Naming and structure**

- Follow the existing module layout (see `docs/development.md` §"Repository layout").
- Do not create a new dependency for something the standard library or an existing dependency
  already does well. Every dependency must earn its place on modest hardware.

## 7. Commit and branch conventions

Commit messages follow a simple, readable convention:

```text
<type>(<scope>): <short summary>

<optional body explaining why, not just what>
```

Common types: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `chore`.

Examples:

```text
feat(projects): detect the active novel folder from the working directory
fix(health): report a non-writable data folder as degraded
docs(readme): explain how to run backend and frontend together
```

Rules:

- The summary is written in the imperative mood (`add`, not `added`) and stays under ~72 characters.
- One logical change per commit; do not mix unrelated fixes.
- Never commit secrets, `.env` files, databases, logs or generated artefacts.
- Do not rewrite or force-push history that others may have based work on.

## 8. Pull request guidelines

A good pull request:

- Has a title that states what changes, and a description that explains **why**.
- Links the related issue, if any.
- States how it was verified (commands run, screens, tests added).
- Contains only the changes needed for its purpose.
- Keeps the diff reviewable; split unrelated work into separate pull requests.
- Updates documentation and the changelog when user-visible behaviour changes.

The maintainer may ask for changes or may decline a change that conflicts with the project's phase
plan or product principles, even if it is well written. That is not a judgement of your work — it
keeps the product coherent.

## 9. Reporting bugs

Please include:

1. What you did, step by step.
2. What you expected, and what happened instead.
3. The exact error message shown in the interface (copy the text, not a screenshot of a stack trace).
4. Relevant log lines from the terminal running Novellire.
5. Your Windows version, Python and Node.js version, and the Novellire version (shown in the
   application).
6. Whether the problem happens every time or occasionally.

**Never include API keys, personal paths containing your name, or unpublished novel content** in a
bug report. Replace them with placeholders such as `<API_KEY>` or `D:\MyNovels\Example`.

## 10. Suggesting features

Describe the author's problem first, then the idea. Novellire's product rules decide whether an idea
fits:

- The author is the creative director; nothing becomes story canon without explicit approval.
- Local-first: a feature must work offline and without paid services.
- Reliability, data safety and maintainability beat feature count.
- Modest hardware: no GPU, no heavyweight background services, no unnecessary vector databases.

An idea that requires a paid service, silent background actions, or AI autonomy over the manuscript
will not be accepted.

## 11. Reporting security issues

Novellire runs locally and holds unpublished creative work, so security matters.

- **Do not open a public issue for a security problem.** Contact the maintainer privately (for
  example through the private security advisory feature of this repository hosting platform) and
  describe the impact and reproduction steps.
- Do not publish working exploits or test against other people's installations.
- Please allow reasonable time for a fix before disclosing publicly.

Useful areas to check: local-only binding, origin checks, path traversal, credential storage,
error-message leakage, and anything that could send novel content to a third party.

## 12. Documentation contributions

Documentation is part of the product, not an afterthought.

- Write for a non-technical author first, then for developers. Plain language, short sentences, no
  unexplained jargon.
- Keep instructions accurate: never document a feature that does not work yet.
- When behaviour changes, update in the same pull request:
  - `README.md` (features, installation, usage, configuration),
  - `CHANGELOG.md` (under the current version's entry),
  - `docs/architecture.md` (if the design changed),
  - `docs/development.md` (if the developer workflow changed).
- Prefer short tables and code blocks over long prose for instructions.

## 13. Tests

- Write tests for the behaviour you add, not only for the happy path.
- Prefer real behaviour over heavy mocking; the backend suite starts a real HTTP server on a free
  port for integration tests.
- Tests must be deterministic, independent, and must not touch the user's home directory, global
  environment or network.
- Do not require paid API access in the standard suite. Real provider tests will be opt-in and run
  with the contributor's own credentials.
- Never delete or weaken a test to make a change pass.

## 14. Project principles you must respect

These rules are non-negotiable and a change that breaks them will be rejected:

1. **Never fake functionality.** No placeholder agents presented as real, no buttons that do
   nothing, no simulated progress, no dummy results. Unfinished features are labelled “under
   development” and name the phase that delivers them.
2. **The author decides.** No automatic change to story canon, no silent rewrites of approved text.
3. **Local-first and private.** Bind to localhost by default, send only the context a task needs to
   a provider, never upload whole project folders.
4. **Data safety over convenience.** Validate paths, prevent path traversal, back up before
   destructive operations, never silently discard data.
5. **Provider independence.** No provider-specific logic inside agent or feature code.
6. **No paid services required.** Free or local models must be able to drive the whole application.
7. **Modest hardware.** The target machine is an Intel Core i3-3240 with 8 GB RAM: avoid heavy
   background processes, parallel agent storms and always-running services.
8. **Phase discipline.** Do not implement work that belongs to a later phase, and do not skip a
   phase.
9. **No Git automation.** Never add scripts, hooks or agents that commit, push or publish.

## 15. What maintainers will not accept

- Code that fabricates state, progress or results.
- Changes that commit story data, secrets, logs or user content.
- Bulk reformatting of unrelated files or drive-by refactors mixed into a feature.
- New heavyweight dependencies without a documented justification.
- Changes that break the phase order or bypass an approval gate.
- Contributions that copy code from incompatible licences, or that took generated content from
  sources without a compatible licence.
- Aggressive, rude or dismissive behaviour in discussions. Be kind; this is a shared project.

## 16. Versioning and releases

- Versions use `0.<phase>.<patch>`: the middle number is the development phase, the last number is
  a minor change within that phase. Once the product is production-ready, the leading `0` becomes
  `1`.
- Every version carries a short, descriptive title in `CHANGELOG.md` (for example
  `0.1.0 — Phase 1: A running local foundation`).
- Contributors do not publish releases. Maintainers tag and publish; the changelog entry describes
  what the version contains.

## 17. Licence and attribution

By contributing you agree that your contribution is licensed under the project's MIT licence and
that it can be distributed under that licence. Do not add code you do not have the right to
license this way.

MIT License © 2026 Prabir Kumar Das — see [`LICENSE`](LICENSE).

---

Thank you for helping build Novellire. Every thoughtful contribution — a bug report, a clearer
sentence, a test, a fix — makes the studio more reliable for the people writing their novels in it.
