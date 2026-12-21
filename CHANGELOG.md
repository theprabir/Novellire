# Changelog

All notable changes to Novellire are documented in this file, one entry per released version, newest
first. Unfinished work is never described as complete: every entry is titled with a short, plain
description of what that version actually delivers.

---

## Versioning scheme

Novellire is built in 13 development phases. The version number reflects them directly:

| Part | Meaning |
| --- | --- |
| `1.x.y` | Production-ready version. The leading number is `1`. |
| `x` | **Development phase.** The middle number advances once per completed phase (`1.1.0` = Phase 1, `1.2.0` = Phase 2, …). |
| `y` | **Minor changes within the current phase.** Small, self-contained improvements and fixes that do not complete a phase (`1.1.1`, `1.1.2`, …). |

Rules:

- A phase is released as `1.<phase>.0` and is published only when that phase's acceptance criteria
  are met and every quality gate passes.
- A patch release (`1.<phase>.<n>`) is published for small changes inside an already released phase.
- Every version, patch or phase, gets a title that says what the version improves — long enough to be
  clear, short enough to scan.

---

## [1.0.0] — First production release with installers

This is the first production release. The backend passes strict MyPy and Ruff, the backend test suite passes, the version files report 1.0.0, and the Windows installer is simplified: a user-level install without admin rights, the `novellire` command added to the user PATH, and update and uninstall scripts. The CLI also has `novellire uninstall` and `novellire update` commands.

### Changed — Quality and release

- Strict MyPy (the backend quality gate) passes with no issues in 61 source files.
- Ruff passes with no findings.
- Backend tests: 266 passed, 1 skipped.
- Version bumped to 1.0.0 in the backend version files, the frontend package files, the installer and the docs.

### Added — Installer and distribution

- The Windows installer installs the app and runtime in a user folder, adds the `novellire` command to the user PATH, creates a Start Menu shortcut, and ships update and uninstall scripts. The CLI also adds the `novellire uninstall` and `novellire update` commands.
- The install command is `https://novellire.pages.dev/install.ps1`; the package is pulled from the GitHub release.

### Not yet available

- macOS and Linux installers.

## [0.12.2] — Reliable workflows, length plans and foldable step panels

This patch fixes the problems found during the first live novel run. A cut-off answer is no longer saved as a complete step: stream errors, missing end markers and length cuts become clear errors with a short bounded retry. The author can write a single step again, restore the version from before a change request, and change notes no longer pile up. Chapter length is set at project setup with per-chapter minimum and maximum word counts and whole-novel minimum and maximum chapter counts; the plot and chapters follow them strictly, and a draft outside the word range is retried once and flagged before approval. Step results now sit in foldable panels: only the working step opens by default. The version is now 0.12.2.

### Fixed — Workflows and models

- Streamed provider errors (including an error object sent inside the stream), an answer cut by the length limit, and a stream that closes without an end marker now fail the step with a plain message instead of saving cut-off text as done. Temporary connection and stream failures are retried up to two times with a short pause; usage records failed attempts too.
- One stored step can be written again on its own (`POST /api/workflows/runs/{run_id}/steps/{step_key}/regenerate`). Rewriting a chapter draft also refreshes its memory update; rewriting an outline asks for outline approval again.
- Before a change request clears stored steps, the engine keeps the previous step texts. `POST /api/workflows/runs/{run_id}/restore` puts them back if the rewrite is worse.
- Change requests are deduplicated and capped at the latest five, so the prompt does not grow without limit.
- The story memory update is skipped when a chapter draft is shorter than the chapter minimum, and the approval screen shows a clear warning instead of storing memory from a fragment.
- Previous approved chapters in the chapter context and whole-novel context are labelled honestly: complete when whole, or the first 6,000 of N characters when shortened.

### Added — Novel length and chapter plan

- Project setup asks for minimum and maximum words per chapter and minimum and maximum chapter counts for the whole novel. If both chapter counts are equal, the novel must have exactly that many chapters. Limits are saved in the novel's settings and can be changed later in Novel settings.
- The limits are passed into the concept, master plot, plot validation, chapter outline, chapter draft and whole-novel review prompts. Plot approval refuses a chapter list that does not match the limits, and chapter production refuses a chapter outside the maximum.
- Chapter outlines and drafts receive a strict per-chapter word range. A draft below the minimum or above the maximum is retried once with a length warning; if it is still outside the range, the closer draft is kept and the approval screen shows a warning.

### Changed — Interface

- Step results in every workflow screen are foldable panels that start collapsed. Only the active working step (or the step under review at an approval gate) opens by default; the author can click any heading to read it.
- A running step shows a panel with a plain status line, and each stored step has a Write this step again button when the run is not active. The change requests panel has a Restore previous version button when an earlier version is saved.
- Novel settings now edit the author name and the four length limits together, with plain validation.
- Version files and documentation now report `0.12.2`.

---

## [0.12.1] — Models & Providers and a calmer writing workspace

This patch makes model management explicit and gives the writing workspace more room. A connection now lists the models the service offers, and only the models the author imports and enables can answer a chat or a writing task. The interface pairs a compact toolbar with a searchable model picker, writing actions, message actions and real approved story context. The version is now 0.12.1.

### Added — Backend (`backend/`)

- Model discovery: a connection can list the models its service offers without saving anything. OpenAI, OpenRouter, Gemini and Ollama-compatible shapes are read for descriptions, capabilities, context window and output limits; missing details stay empty and API keys are never saved or returned by discovery.
- Central model registry: each connection keeps its imported models, and a model key combines connection and model name. Import, enable/disable and remove endpoints prevent duplicates, mark models that disappeared from a later discovery as unavailable, and clear choices that pointed at a removed model. Existing model files and the Phase 4 connection still load.
- Task model routing: a default model key and per-task model choices sit beside the legacy connection choices. Chat sends accept a role and an optional model key; a plain reason explains why an unimported, disabled or unavailable model cannot answer. Free-only mode and the daily request limit still apply before every call.
- Chat context and message actions: `GET /api/chat/context` returns the approved Story Bible and latest chapter summary. Messages can be edited (with an optional cut of later messages), deleted with their attachment copies, and regenerated as a stream. Writing roles receive the approved Story Bible and latest approved chapter as background; ordinary chat does not.

### Added — Interface (`frontend/`)

- Models & Providers screen: preset cards, connection validation, automatic discovery, a searchable and categorized checklist with capabilities, context window and descriptions, select all/none, Import selected, revisiting a connection with Find models, enable/remove imported models, default and per-task model selectors, and usage counts. Only imported, enabled models appear in other selectors.
- Chat workspace: a compact toolbar and header, a modern composer with a searchable model picker grouped by provider, writing actions (Brainstorm, Continue, Rewrite, Improve, Critique, Research), attachment controls with drag-and-drop, and message actions to copy, edit, save and send again, regenerate, try again or delete. Streaming caret, stop state, errors, starter prompts, scroll-to-latest and Enter/Shift+Enter/Escape shortcuts are included.
- Context side panel and chat context chips: approved Story Bible title, overview preview and characters, latest approved chapter, approved chapter count and conversation facts come from the backend; missing context is named honestly.
- Responsive and theme-consistent styles for model cards, discovery lists, model menus, menus, messages and the composer, plus a direct Set up models link when nothing is imported.

### Changed — Project

- Version files and documentation now report `0.12.1`. Model settings responses keep their legacy fields while adding imported models, available models and task model choices.

---

## [0.12.0] — Phase 12: Publishing

Novellire now finishes the novel. A Publishing screen builds one formatted manuscript file from every
approved chapter, in order, with a title page, a contents list, one page per chapter, page numbers
and a running header. The same screen reviews the whole finished novel and writes one whole-novel
report; only the author approval saves that report, and approval never rewrites a chapter. Phase 12
is complete.

### Added — Backend (`backend/`)

- Manuscript: a new module compiles only approved chapters, in chapter order, into a Word file with
  a title page, a contents list, chapter headings, page breaks, page numbers and a running header.
  Markdown and plain-text builds use the same approved chapters. Each build is recorded as an export
  job and stays downloadable from inside the novel.
- Workflow engine: a publishing run with a built-in whole-novel context step, one whole-novel review
  step and the usual approval pause. Only approval saves the report file and its counts. Revise and
  cancel write nothing, and the review never changes a chapter.
- Roles: a new whole-novel review role for Phase 12, available when a model is connected.
- Settings: the novel settings now keep an optional author name for the title page.

### Added — Interface (`frontend/`)

- Publishing screen: the approved chapters, the manuscript build with its download list, and the
  whole-novel review with the usual approval pause.
- Sidebar: a Publishing entry after Story memory. The Settings feature list now shows Manuscript
  export as available.

---

## [0.11.0] — Phase 11: Narrative memory

Novellire now remembers what each approved chapter established. After the chapter text is final, a
memory step reads the approved text and lists a summary, story facts, who knows what, events, open
questions and clue changes. Only the author approval stores that list, in the same transaction as the
chapter. The next chapter context then receives the stored memory, so later chapters build on what
earlier approved chapters actually established. A Story memory screen shows the memory, keeps rejected
and cancelled work apart, and checks what a planned change would touch. Phase 11 is complete.

### Added — Backend (`backend/`)

- Storage: new tables for chapter summaries, story events and open questions, plus a memory-update
  record per approval. New story events and open questions start from memory; facts and character
  knowledge reuse the existing tables.
- Workflow engine: a memory update step in chapter production and editorial review. Approval stores
  the summary, facts, knowledge rows, events, threads and clue status in one transaction, and writes
  `Chapters/Chapter_NNN/summary.md`. Chapter context now includes the stored memory of earlier
  approved chapters.
- Roles: `memory` is now an available model role for the memory update step.
- API: `GET /api/workflows/memory` for the stored memory and rejected counts, and
  `POST /api/workflows/memory/impact` for the change check. Completed chapter and editorial runs
  report `memory_counts`.

## [0.10.0] — Phase 10: Editorial system

Novellire can now review an approved chapter before it is final. One guided editorial run checks one
approved chapter with five independent audits (plot, continuity, mystery, character and style), repairs
only the problems the audits name, rechecks the repair (at most two repair cycles, then it stops for
the author), proofreads, and pauses for the author approval. Only that approval saves the reviewed
text as canon, stores the structured audit findings, and writes `Chapters/Chapter_NNN/audits.md`.
Phase 10 is complete.

### Added — Backend (`backend/`)

- Workflow engine: the `editorial_review` workflow with twelve steps — built-in story context, the five
  audits, repair, recheck, a second repair and recheck, proofreading and the approval pause. Audit,
  repair and proofreading prompts are independent of the writer's reasoning: audits name problems with
  evidence and never rewrite, repair fixes only identified problems and keeps unaffected text, and
  proofreading fixes only spelling, grammar and punctuation.
- Roles: `continuity`, `character`, `style` and `proofreading` are now available model roles.
- API: `GET /api/workflows/editorial` and `POST /api/workflows/editorial/start`; approval stores
  structured `AuditReport` findings and writes the audit file next to the chapter.

## [0.9.0] — Phase 9: Chapter production

Novellire can now generate a complete chapter from an approved plot plan. One guided workflow writes
one chapter at a time: it builds the story context for that chapter, writes a detailed outline and
pauses for the author approval, then writes the chapter draft and pauses again. Only the chapter
approval saves the chapter and a versioned draft as canon, and writes the files under `Chapters/`.
Phase 9 is complete.

### Added — Backend (`backend/`)

- Workflow engine: the `chapter_production` workflow with five steps — story context, detailed
  outline, the outline approval pause, chapter draft and the chapter approval. The context step is
  built by Novellire itself, with no model call: the bible overview, the characters, the chapter's
  plot outline, the clues placed in that chapter, the previous approved chapters and the timeline
  entries for the chapter. The detailed outline and the draft each use the model chosen for their
  writing task.
- Two approval gates: the run pauses after the detailed outline, and the outline approval is what
  starts the draft. Chapter approval is the only action that writes the approved chapter text and a
  `ChapterDraft` version; asking for changes rewrites the outline or the draft with the author note.
- Chapter files: the approved detailed outline, one file per draft version and the approved text
  under `Chapters/Chapter_NNN/`.
- Workflow routes: `GET /api/workflows/chapter`, `POST /api/workflows/chapter/start` and
  `POST /api/workflows/runs/{id}/approve-outline`. Chapter approval, revision, retry and cancel use
  the shared run routes.
- `/api/info` reports `chapter_production` as available.
- The chapter planning and writing task roles are available in the model choices.

### Added — Frontend (`frontend/`)

- “Chapter production” view: the chapter picker from the approved plot plan, an optional word-count
  target, the context and outline steps, the two approval cards and the approved chapters. A new run
  starts for one chosen chapter, and the approved chapters stay visible afterwards.

### Tested

- Backend tests cover starting without an approved plan, building the context, approving the outline
  before any draft, approving the chapter (chapter, draft version and files), revising the outline
  and the draft, and giving chapter two the approved chapter one as context.
- Frontend tests cover starting a chapter from the approved plan, approving the detailed outline and
  showing an approved chapter.

---

## [0.8.0] — Phase 8: Plot architecture

Novellire can now build the plot plan from the approved Story Bible. A third guided workflow writes the
master plot, the mystery architecture, the story timeline, the character arcs, the chapter outlines and
a validation. Only the author approval saves the plan as canon — as a plan record, as plot points,
chapter outlines, clues and timeline entries, and as files under `Plot/`. Every step is a saved
checkpoint, so a closed window never loses the work. Phase 8 is complete.

### Added — Backend (`backend/`)

- Workflow engine: the `plot_architecture` workflow with seven steps — master plot, mystery architecture,
  story timeline, character arcs, chapter outlines, plot validation and the author approval. Each model
  step uses the model chosen for the plot task, and each prompt carries the approved Story Bible and the
  plot sections written before it.
- Approval gate: the run pauses after the validation until the author approves. Approval is the only
  action that writes a `PlotPlanRecord` and the approved plot rows; a new approval replaces the earlier
  plot points, chapter outlines and clues. Asking for changes rewrites every plot step with the author note.
- Stored plan table: `PlotPlanRecord` joins the novel database when a novel is opened. The master plot,
  mystery, timeline, arcs, chapter outlines, clues and validation are kept as structured data, so later
  phases read them without parsing text.
- Approval files: the master plot, the mystery architecture, the validation, the story timeline, the
  character arcs and one file per chapter outline under `Plot/`.
- Workflow routes: `GET /api/workflows/plot` and `POST /api/workflows/plot/start`. Approval, revision,
  retry and cancel use the shared run routes.
- `/api/info` reports `plot_architecture` as available.
- The `plot` task role is available in the model choices.

### Added — Frontend (`frontend/`)

- “Plot architecture” view: the approved Story Bible, the step list with real statuses, every written
  plot section and the approval card. The previously approved plan stays visible while a new run is open,
  and its master plot is not repeated when the open run already shows the same text.
- Author controls: start plot architecture, approve the plan, ask for changes, stop a run and continue
  a stopped run. While a step runs, the screen asks the backend every 1.5 s and shows what is running.

### Tested

- Backend tests cover starting without a bible, writing every plot section, approving the plan (record,
  plot rows and files), and asking for changes.
- Frontend tests cover starting from the approved bible, keeping the previous plan visible during a new
  run, and not repeating the master plot text.

---

## [0.7.0] — Phase 7: Research and Story Bible

Novellire can now build the Story Bible from the approved concept. A second guided workflow plans the
research, pauses while the author adds sources and notes, then writes the dossier, characters, world,
relationships and timeline. Only the author approval saves the bible as canon — as records, as
characters, locations, rules, relationships and timeline entries, and as files under `StoryBible/`.
Every step is a saved checkpoint, so a closed window never loses the work. Phase 7 is complete.

### Added — Backend (`backend/`)

- Workflow engine: the `research_and_story_bible` workflow with eight steps — research plan, dossier,
  characters, world, relationships, timeline, overview and the author approval. Each model step uses
  the model chosen for the research task.
- Approval interrupt: the run pauses after the research plan until the author adds sources and notes,
  and after the overview until the author approves. Approval is the only action that writes a
  `StoryBibleRecord` and the approved canon rows; asking for changes rewrites every step after the plan
  with the author note.
- Stored bible tables: `StoryBibleRecord` joins the novel database when a novel is opened. Research
  sources and notes use the existing research tables.
- Approval files: the dossier, premise, overview and timeline, one file per character and location,
  one rules file and one relationships file under `StoryBible/`.
- Workflow routes: `GET /api/workflows/bible`, `POST /api/workflows/bible/start`,
  `POST /api/workflows/runs/{id}/continue-bible`, `GET /api/workflows/research`,
  `POST /api/workflows/research/sources` and `POST /api/workflows/research/notes`.
- `/api/info` reports `research` and `story_bible` as available.
- The `research` task role is available in the model choices.

### Added — Frontend (`frontend/`)

- “Research and Story Bible” view: the approved concept, the step list with real statuses, the research
  plan, the source and note forms, every written section and the approval card.
- Author controls: add a source, add a note, continue with this research, approve the bible, ask for
  changes, stop a run and continue a stopped run. While a step runs, the screen asks the backend every
  1.5 s and shows what is running.

### Tested

- Backend tests cover starting without a concept, the research pause, adding a source and a note,
  writing every section, approving the bible (records, canon rows and files), and asking for changes.
- Frontend tests cover starting from the approved concept, the research pause and adding a source.

---

## [0.6.0] — Phase 6: Creative development workflows

Novellire now has its first guided workflow. The author writes an idea; Novellire proposes four
directions, develops the chosen one into a story concept, reviews it as a critic, validates it and
stops for the author's approval. Only an approval stores the concept in the novel. Every step is a
checkpoint in the novel database, so a closed window or a restarted application never loses the
work: the author continues from the saved step. Phase 6 is complete.

### Added — Backend (`backend/`)

- Workflow engine (`app/workflows/`): the `creative_development` workflow with five steps —
  brainstorming, concept development, creative critique, idea validation and the author's approval.
  The prompts state plainly that the author is the creative director and that no answer changes the
  story by itself.
- Stored checkpoints: `WorkflowRun`, `WorkflowStep` and `StoryConcept` tables. Each step keeps its
  status, its Markdown result, its attempts and a plain error message. Starting a novel now creates
  any missing table, so existing novels gain the new tables when they are opened.
- Approval interrupt: the run pauses after brainstorming until the author chooses a direction and
  after validation until the author approves. Approval is the only action that writes a
  `StoryConcept` record; asking for changes rewrites the concept, critique and validation with the
  author's note.
- Workflow routes: `GET /api/workflows/creative`, `POST /api/workflows/creative/start`, and
  `POST /api/workflows/runs/{id}/choose|approve|revise|retry|cancel`. Each model call uses the model
  chosen for its task and is counted in the usage totals.
- A failed step keeps the earlier results and answers with a plain reason; `retry` continues from the
  first unfinished step, which is also how a run resumes after a restart.
- `/api/info` reports `workflows` as available.
- Four new task roles (`brainstorming`, `concept`, `critique`, `validation`) are available in the model
  choices, so each step can use its own connection.

### Added — Frontend (`frontend/`)

- “Creative development” view: the idea form, the step list with real statuses, the brainstormed
  directions as choice cards, the concept, critique and validation results, and the approval card
  with editable title and logline.
- Author controls: use a direction, approve the concept, ask for changes, stop a run and try a failed
  step again. While a step runs, the screen asks the backend every 1.5 s and shows what is running.
- The approved concept is shown on the screen after approval; before that the screen says that
  nothing is canon yet.
- Settings now offers a model choice for every available writing task, not only the chat.
- The feature list in Settings reports creative development workflows as available.

### Changed

- `AppSettings` handling is unchanged; workflow data lives in each novel, model settings stay on this
  computer.
- The Phase 5 role list gained the four Phase 6 tasks, and the chat role label is now “Chat”.

### Fixed

- Stopping a development run marks the step that was running as stopped, not running. A stopped run
  can be continued from that step.
- After starting a development run, the idea form no longer stays on screen. The steps and the run
  show at once.

---

## [0.5.0] — Phase 5: Model management

Novellire now keeps a list of model connections, each with its own address, model and optional key.
The author can add, change, test and remove them, choose a free-only mode, set a daily request limit
and see how many requests and tokens Novellire used. The chat uses the chosen connection. Phase 5 is
complete.

### Added — Backend (`backend/`)

- Model registry (`app/models/`): saved connections in the application data folder, one model per
  connection, keys kept out of every response and out of every novel folder. The Phase 4
  `provider.json` file is moved into the new list on first read.
- Model client (`app/models/client.py`): one OpenAI-compatible client for Ollama, LM Studio, OpenAI,
  OpenRouter, Gemini's compatible endpoint and any other compatible service. It keeps token counts
  when the service reports them.
- Model routes: `GET /api/models` returns the whole model screen, `POST/PATCH/DELETE
  /api/models/providers` change connections, `POST /api/models/providers/{id}/test` asks the address
  for its models, and `PUT /api/models/routing` saves the default, the task choices and the limits.
  Every change answers with the whole screen, so the interface never guesses.
- Free-only mode and a daily request limit, enforced before any model call. A blocked call answers
  with a plain sentence and keeps the author's message.
- Usage counting (`app/models/usage.py`): requests and tokens for today and this month, stored on
  this computer. A count the service did not report is marked as estimated.
- `/api/info` reports `providers` as available.
- Replaced the single Phase 4 connection routes (`/api/settings/provider`) with the model routes.

### Added — Frontend (`frontend/`)

- Settings screen for model connections: the saved list with name, service, address, model, key
  state and charge mark; add, edit, remove, test, one-click model choice from the tested list, and
  “Remove saved key”.
- Model choices: the chat model (default connection or a named one), free-only mode and a daily
  request limit, with a plain explanation of each.
- Usage panel: requests and tokens today and this month, an honest note when a count is estimated,
  and a statement that Novellire cannot show a money total.

### Changed

- Version bumped to `0.5.0` in `backend/pyproject.toml`, `backend/app/__init__.py`,
  `frontend/package.json` and `frontend/package-lock.json`.
- The chat now resolves its model through the model registry instead of a single saved file.

### Tested

- 169 backend tests pass, 1 skipped (POSIX permission bits do not apply on Windows); `ruff` clean.
  New tests cover adding, changing and removing a connection, a key that is never returned and can
  be cleared, the charge flag, the connection test, free-only blocking, the daily limit, a task with
  its own connection, removal cleanup, unknown tasks and addresses, the Phase 4 file move, usage with
  reported and estimated tokens, and a settings file that never enters a novel folder.
- 29 frontend tests pass; `tsc --noEmit`, ESLint and the production build are clean.
- Tried in the browser with a temporary novel and a stand-in model server: added a connection,
  tested it (the address offered two models), chose one subject with a click, turned on free-only
  mode, set a daily limit of one, sent a message that the stand-in answered, saw one request and its
  tokens in the usage panel, and saw the plain “request limit” message instead of a second call.
- Not tested against a real AI service: no key and no model server are available here, so the tests
  use a stand-in model function.

### Not yet available

- Money totals and spending limits in currency. AI services do not report spending in a way
  Novellire can trust, so it counts requests and tokens only.
- Automatic checks of what a service charges. The author sets the charge mark on each connection;
  free-only mode trusts that mark.
- Model choices for writing tasks other than the chat, because those tasks start in Phase 6 and
  later. The list of tasks and their stored choices are ready for them.
- PDF and Word attachments, Story Bible, workflows, chapter production, editorial system, narrative
  memory, manuscript export (Phases 6–12) and the Windows installer (Phase 13).

---

## [0.4.1] — Phase 4: Stop a running answer, remove a saved key

An author can stop an answer while it is being written, and the text that arrived is kept in the
conversation. A saved API key can be removed from Settings. The Phase 4 chat code was reviewed and
simplified.

### Added

- Stop a running answer from the chat composer. The backend stops the model call and stores the
text received so far, so the partial answer stays in the conversation. If the request ends before
the backend answers, the text is saved when the request is cancelled.
- New route `POST /api/chat/conversations/{id}/stop`. It reports `stopping: false` when no answer is
  running.
- “Remove saved key” in Settings. It calls the existing provider route with an empty key and
  confirms that no key is saved on this computer.

### Changed

- One shared `describeError()` helper in `services/client.ts` replaces three copies of the same
  function. The unused `readErrorPayload` alias and the unused
  `clear_attachment_folder()` helper are gone.
- `service.reply_stream()` is typed as an async iterator of event dictionaries instead of `Any`.

### Fixed

- A chat error banner is no longer cleared when the conversation it belongs to finishes loading.
  Problems that arrive while sending and problems that arrive while opening a conversation now have
  separate messages.
- Version bumped to `0.4.1` in `backend/pyproject.toml`, `backend/app/__init__.py`,
  `frontend/package.json` and `frontend/package-lock.json`.

### Tested

- 154 backend tests pass, 1 skipped; `ruff` clean. New tests: a stopped answer keeps its text, an
  aborted answer keeps its text, the stop route with no running answer, and clearing the key.
- 26 frontend tests pass; `tsc --noEmit`, ESLint and the production build are clean.
- Tried in the browser with a temporary novel and two stand-in model servers (one streams, one stays
  silent). In both cases Stop kept the partial answer in the window and in the stored history, and
  the answer was still there after a page reload.
- Not tested against a real model: no model server or provider key is available in this environment.

---

## [0.4.0] — Phase 4: Chat interface

An author can now hold conversations with an AI model inside the open novel. Conversations,
messages and attachments are stored in the novel's database and come back when the folder is
reopened. The answer streams into the interface as it arrives. Phase 4 is complete.

### Added — Backend (`backend/`)

- Chat service (`app/chat/service.py`): conversations, messages, attachments owned by a message,
  a title taken from the first message, and a prompt built from the novel title plus the last 20
  messages. Nothing else leaves the project.
- Model link (`app/chat/providers.py`): one OpenAI-compatible connection that works with local
  servers (Ollama, LM Studio) and cloud providers (OpenAI, OpenRouter). Answers stream. Errors are
  plain language: missing key, usage limit, unknown model, unreachable server.
- Chat routes (`app/api/routes/chat.py`): list, create, read, rename, archive and delete
  conversations; send a message and receive the answer as server-sent events; upload and download
  text attachments. A text attachment is capped at 2 MB and 60,000 read characters.
- Model connection settings (`/api/settings/provider` and `/test`): read, save and test the
  connection. The key is never returned and is stored in the application data folder, never in a
  novel folder.
- `/api/info` now reports `conversations` as available. Provider management stays under
  development (Phase 5).

### Added — Frontend (`frontend/`)

- Chat workspace (`src/ui/chat-view.tsx`): streamed answers, Markdown rendering, Enter to send,
  Shift+Enter for a new line, text attachments, an empty state with example prompts, and an error
  banner that links to Settings. A message is kept when no model is connected.
- Project sidebar (`src/ui/conversation-sidebar.tsx`): novel name, new conversation, search by
  title, conversation list with rename and delete, and the project and settings views.
- Contextual panel (`src/ui/context-panel.tsx`): novel facts, the current conversation and the
  novel folders. One button hides it.
- Settings view (`src/ui/settings-view.tsx`): connection address, model name, optional key, and a
  test button that lists the models the address offers.
- The Phase 3 panels now live in the “Project and backups” view.
- `react-markdown` added for safe Markdown rendering (raw HTML is not rendered).

### Changed

- Version bumped to `0.4.0` in `backend/pyproject.toml`, `backend/app/__init__.py`,
  `frontend/package.json` and `frontend/package-lock.json`.

### Fixed

- `frontend/package.json` listed `@testing-library/user-web`, a package that does not exist. It is
  now `@testing-library/user-event`, so `npm install` works again.

### Tested

- 151 backend tests pass, 1 skipped (POSIX permission bits do not apply on Windows); `ruff` clean.
- New backend tests: start and list a conversation, streamed answer with both messages saved, a
  title from the first message, messages restored after a restart, rename, archive and delete, an
  unknown conversation, the message kept when no model is connected, a text attachment sent to the
  model, refusal of a PDF, a key that is never returned, and the connection test.
- 24 frontend tests pass; `tsc --noEmit`, ESLint and the production build are clean.
- Not tested against a real model: no model server or provider key is available in this
  environment, so the tests use a stand-in model function.

### Not yet available

- Native provider screens, per-agent model assignment, free-only mode, spending limits and usage
  tracking (Phase 5).
- PDF and Word attachments: the interface refuses them with a plain reason.
- Story Bible, workflows, chapter production, editorial system, narrative memory and manuscript
  export (Phases 6–12), and the Windows installer (Phase 13).

---

## [0.3.2] — Phase 3 interface: Novel workspace, backups, export and import

An author can now do all Phase 3 work in the interface, without touching the API. The interface
creates or opens a novel, lists it, backs it up, restores a backup, exports an archive and imports
one into a new folder.

### Added — Frontend (`frontend/`)

- Welcome panel (`src/ui/novel-welcome.tsx`): shows the folder Novellire was started in, reports
  what the backend really finds there, and offers only the actions that folder allows — create a
  novel (with an optional title) or open the novel it holds. A folder can be checked first.
- Novel panel (`src/ui/novel-overview.tsx`): the title, the folder name, the novel ID, the creation
  and last-opened dates, the document folders, and a button to close the novel.
- Backups panel (`src/ui/backup-panel.tsx`): creates a backup, lists the backup history with date,
  kind and size, and restores a backup after a confirmation. A backup whose file is missing cannot
  be restored, and the reason is shown.
- Export and import panel (`src/ui/transfer-panel.tsx`): exports the novel to `.novellire/exports`
  or to a folder inside the novel, reports the written file, and imports an archive into an empty
  folder. Import warns that it closes the open novel first.
- Project session hook (`src/hooks/use-project.ts`): reads `GET /api/project`, shows the welcome
  state when the backend reports no open novel, and reloads after every action.
- Typed API client functions for inspect, create, open, close, backup, restore, export and import.
- Feature list now names backups and export/import as available, and conversations as Phase 4.

### Changed — Backend (`backend/`)

- `POST /api/project/backups/{backup_id}/restore` reopens the novel after restoring, so the window
  shows the restored marker and settings instead of the previous state held in memory.
- A restore records the safety backup again, because restoring the database removes the row that
  was written before the restore. The safety copy stays visible in the backup history.
- Version bumped to `0.3.2` in `backend/pyproject.toml`, `backend/app/__init__.py`,
  `frontend/package.json` and `frontend/package-lock.json`.

### Fixed

- A restored novel reported its old name, dates and settings until the folder was opened again.
- The backup taken before a restore disappeared from the backup list.

### Tested

- 141 backend tests pass, 1 skipped (POSIX permission bits do not apply on Windows); `ruff` clean.
- 24 frontend tests pass; `tsc --noEmit`, ESLint and the production build are clean.
- New frontend tests cover: the welcome state for an empty folder, opening the novel found in a
  folder, creating a novel, creating a backup, a restore that needs confirmation, export together
  with import, and the honest feature list.
- Checked by hand against a real backend and a temporary novel folder: the interface showed the
  open novel, created a backup from the button, and listed it. Restore and import were exercised by
  the tests, not clicked in the browser.

### Not yet available

- Conversations, AI providers, workflows, Story Bible, plot architecture, chapter production,
  editorial system, narrative memory and manuscript export (Phases 4–12).
- Windows installer and distribution (Phase 13).

---

## [0.3.1] — Phase 3 complete: Backups, restore and export/import

A novel can now be backed up, restored and moved between folders. Every backup stays inside the
novel, a restore saves the current state first, and an exported archive can be imported as a new
novel folder. Phase 3 is complete.

### Added — Backend (`backend/`)

- Backup service (`app/projects/backup.py`): creates a zip file in `.novellire/backups` holding the
  database, the project marker, the project settings and the document folders. The database is
  checkpointed first, so the copy is complete. Each backup is recorded in the `backup_records`
  table and checked after writing.
- Restore (`POST /api/project/backups/{backup_id}/restore`): takes a fresh backup of the current
  state, closes the database, replaces the files from the archive and recreates the database. The
  response names the safety backup.
- Retention: only the newest backups are kept (default 5, maximum 50, set per request). Older
  files and their records are removed.
- Portable export (`POST /api/project/export`): writes the same archive to `.novellire/exports`, or
  to a folder you choose inside the novel. Every export is recorded in `export_jobs`.
- Import (`POST /api/project/import`): creates a new novel folder from an export archive, checks
  every archive path before extraction, refuses a folder that is not empty, and opens the imported
  novel with its original project ID.
- Backup routes (`app/api/routes/backups.py`): list backups, create a backup, restore, export and
  import. `/api/info` now reports `backup` and `import_export` as `available`.

### Changed — Backend

- Opening a project creates its database when the file is missing, and keeps the `projects` table
  in step with `project.json`, so backups and exports always have a project row to point at.
- `ProjectManager.close()` releases the project lock even when the database cannot be closed, so a
  failed shutdown never leaves a novel locked.
- Version bumped to `0.3.1` in `backend/pyproject.toml`, `backend/app/__init__.py` and
  `frontend/package.json`.

### Tested

- 140 backend tests pass, 1 skipped (POSIX permission bits do not apply on Windows).
- New tests cover: backup file contents, restore of a changed document, the safety backup, an
  unknown backup ID, retention, export, refusal to export outside the novel, import with the same
  project ID, refusal of a filled folder and refusal of a foreign archive.
- `ruff` clean.

### Not yet available

- Conversations, AI providers, workflows, Story Bible, plot architecture, chapter production,
  editorial system, narrative memory and manuscript export (Phases 4–12).
- Windows installer and distribution (Phase 13).

---

## [0.3.0] — Phase 3 in progress: Project database

Every novel folder now gets its own SQLite database at `.novellire/project.db`. The database and its
tables are created automatically when a project is initialised. Opening the same project again uses
the same database. Backups and import/export are not finished yet and are reported as under
development.

### Added — Backend (`backend/`)

- SQLite database layer (`app/database/session.py`): `init_database()`, `get_database_path()`,
  `database_exists()`, a cached engine per project, WAL mode, foreign keys and a busy timeout.
  `close_project_database()` releases the database file when a project closes.
- Project schema (`app/database/models.py`): 22 SQLModel tables for projects, conversations,
  messages, attachments, characters, relationships, locations, world rules, story facts, plot
  points, chapter outlines, chapters, chapter drafts, timeline entries, clues, character knowledge,
  workflow runs, audit reports, research sources, research notes, export jobs and backup records.
- Alembic migrations (`backend/migrations/`): a versioned initial schema. `alembic upgrade head`
  builds the database in an empty folder.
- Automatic database creation: `ProjectManager.initialise()` calls `init_database()`, so
  `.novellire/project.db` exists as soon as the project is created.

### Changed — Backend

- `ProjectManager.close()` closes the project database before it releases the lock, so a project
  folder can be renamed or moved on Windows.
- Alembic `env.py` corrected, and the initial migration now skips indexes that `create_all()`
  already created.
- Version bumped to `0.3.0` in `backend/pyproject.toml`, `backend/app/__init__.py` and
  `frontend/package.json`.

### Tested

- 130 backend tests pass, 1 skipped (POSIX permission bits do not apply on Windows).
- Verified: initialising a project creates `.novellire/project.db` with all 22 tables; a project
  keeps its ID after the folder is renamed; `alembic upgrade head` runs on an empty database.

### Not yet available

- Backups, restore and import/export (remaining Phase 3 work). `/api/info` reports `backup` and
  `import_export` as `under_development`.
- Conversations, AI providers, workflows, Story Bible, plot architecture, chapter production,
  editorial system, narrative memory and manuscript export (Phases 4–12).
- Windows installer and distribution (Phase 13).

---

## [0.2.0] — Phase 2: Folder-based workspaces and the `novellire` command

The `novellire` command is now the primary way to work on a novel. Running it inside a folder
detects, initialises or opens the project there, starts the local backend and opens the
interface — exactly as specified.

### Added — Backend (`backend/`)

- `novellire` CLI entry point (`app/cli/commands.py`) with subcommands:
  - *no command*: start in the current directory (or `--project FOLDER`)
  - `--new [--name TITLE]`: initialise a new novel project here
  - `--open`: open an existing project; fail if the folder is not one
  - `--port N`: request a specific port (fail if busy)
  - `--no-browser`: start without opening the browser
  - `stop`: stop the running Novellire instance
  - `status`: list running instances and show this folder's state
  - `--version`, `--help`: information flags
- Folder-based project discovery and validation (`app/projects/`):
  - `.novellire/project.json` marker with project id, name, dates, format version
  - `resolve_folder()` normalises `--project`, current directory or implicit path
  - `ProjectManager.inspect()` reports folder state without side effects
  - `initialise()` creates the marker, project directory tree and default settings
  - `open()` acquires a cross-process lock and loads the project
- Cross-process project locking (`app/projects/locking.py`):
  - JSON lock file inside `.novellire/instance.lock` recording PID, port, token
  - Staleness determined by OS process + port liveness (no timeouts)
  - Same-process re-entry refreshes the lock instead of colliding
  - Lock released on shutdown via lifespan `finally` block
- Instance registry (`app/runtime/registry.py`): publishes runtime payloads so
  `novellire stop` and a second invocation can find the running instance
- Launcher orchestration (`app/cli/launcher.py`):
  - Chooses free port (or honours `--port`)
  - Reuses a running instance on the same port instead of reporting a conflict
  - Starts uvicorn on a daemon thread and waits for `/api/health` to answer
  - Publishes interface URL with project ID (`/#/project/<id>`)
  - Graceful shutdown: Ctrl+C or `novellire stop` → API shutdown → wait for port close → release lock
- Console helpers (`app/cli/console.py`) for banners, hints, coloured output with
  `NO_COLOR` support and encoding-safe streams

### Added — Project folder structure

- `.novellire/` directory with `project.json`, `instance.lock`, `settings.json`
- Subdirectories: `memory/` (permanent, historical, working, rejected), `workflow/`
  (checkpoints, execution_logs), `cache/`, `backups/`
- Human-readable document folders: `StoryBible/`, `Plot/`, `Chapters/`,
  `Manuscript/`, `Research/`, `Reports/`, `Attachments/`

### Tested

- 130 backend tests pass (including 18 CLI tests)
- All CLI acceptance criteria covered by subprocess-based integration tests:
  - `novellire --new --name "Title" --no-browser` creates project + starts server
  - Reopening same folder restores the exact same project (project ID preserved)
  - `novellire stop` shuts down cleanly and releases the lock
  - `novellire --port N` reuses running instance; `--port N --no-browser` works
  - `novellire status` reports running instances and folder state
  - Invalid folders (file instead of folder, non-project with `--open`) refused
  - Busy port reported as conflict with no half-created artefacts
  - Concurrent access to same novel prevented by cross-process lock
- `ruff` clean, `mypy --strict` clean

### Not yet available

- Project persistence (SQLite database), backups and import/export (Phase 3)
- Conversations, AI providers, workflows, Story Bible, plot architecture,
  chapter production, editorial system, narrative memory, manuscript export
  (Phases 4–12)
- Windows installer and distribution (Phase 13)

---

## [0.1.0] — Phase 1: A running local foundation

The first working version of Novellire. Nothing is simulated: the interface shows only what the
backend actually reports.

### Added — Backend (`backend/`)

- FastAPI application assembled by a single factory (`app/main.py:create_app`) used by the
  development server, packaged builds and the tests.
- Application settings via `pydantic-settings` with the `NOVELLIRE_` environment prefix, immutable
  validated configuration, per-user data directory resolution for Windows/macOS/Linux.
- Structured console logging plus optional rotating file logging; the log level can be changed at
  runtime without recreating handlers.
- Consistent, user-facing error handling: structured `{"error": {...}}` responses, sanitised
  unexpected errors, plain-language validation feedback that never leaks internals.
- Local-first security guard (`LocalOnlyMiddleware`) that refuses requests carrying a non-local
  `Origin`, plus path-traversal-safe path resolution for future project routes.
- Health endpoint (`GET`/`HEAD` `/api/health`) reporting version, API version, environment, uptime,
  server time and real component checks.
- Application information endpoint (`GET /api/info`) with an explicit per-feature implementation
  status, so unavailable features can never be presented as working.
- OpenAPI documentation (`/api/docs`, `/api/openapi.json`) for every published endpoint.
- `python -m app` development entry point with `--host`, `--port`, `--reload`, `--log-level`.

### Added — Frontend (`frontend/`)

- React 19 + TypeScript 5.9 + Vite 8 application skeleton with strict TypeScript settings.
- Typed API client (`src/services/client.ts`) turning network failures, timeouts, backend errors and
  unreadable responses into plain-language problems.
- Live backend connection status with light polling, one in-flight request and full cancellation on
  unmount: "Connected", "Connected with warnings" or "Not connected", each with an explanation.
- Editorial design system with light, dark and system themes (persisted, no flash of the wrong
  theme), accessible contrast, keyboard focus styles, reduced-motion support and a responsive layout.
- Application shell showing real service status, internal checks, version information and feature
  availability; unimplemented workspaces render an explicit "Under development" notice naming the
  phase that will deliver them.

### Added — Repository

- MIT licence, `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/architecture.md`,
  `docs/development.md`.
- `.gitignore` covering environments, builds, caches, secrets, logs and runtime data; `AGENTS.md`
  excluded from version control on purpose.
- Isolated toolchains: backend dependencies live only in `backend/.venv`, frontend dependencies only
  in `frontend/node_modules`.

### Tested

- Backend: 47 tests (configuration, health, error contract, security, logging, real-server HTTP
  integration); `ruff` clean; `mypy --strict` clean.
- Frontend: 18 tests (API client, connection hook, theme switcher, panel, application shell);
  `tsc --noEmit` clean; ESLint clean; production build verified.
- Manual end-to-end check: real backend process and real Vite dev server, health/info responses,
  `HEAD` probe, foreign-origin rejection, `/api` proxy path.

### Not yet available

- The `novellire` command, folder-based project detection and the welcome/initialisation screen
  (Phase 2).
- Project database, persistence, backups and import/export (Phase 3).
- Conversations, AI providers, workflows, Story Bible, plot architecture, chapter production,
  editorial system, narrative memory and manuscript export (Phases 4–12).
- Installer and distribution (Phase 13).

---

## How to read an entry

- `Added` — new capability that works and is tested.
- `Changed` — behaviour or implementation changed.
- `Fixed` — a defect that existed in a previous version.
- `Security` — security or privacy related change.
- `Tested` — what was verified for that version.
- `Not yet available` — planned work that does **not** work yet.

## Links

- Compare versions: the entries above are ordered newest first.
- Roadmap and phase acceptance criteria: `AGENTS.md` (kept locally, not committed to Git).
