/**
 * Research and Story Bible: from the approved concept to an approved bible.
 *
 * The run plans the research, pauses while the author adds sources and notes,
 * then writes the dossier, characters, world, relationships and timeline. Only
 * the author's approval saves the bible as canon.
 */

import { useState, type FormEvent } from "react";

import { useBibleWorkflow } from "../hooks/use-workflow.ts";
import type { ResearchNote, ResearchSource, StoryBible, WorkflowRun } from "../services/client.ts";
import { formatDateTime } from "./format.ts";
import { MarkdownText } from "./markdown.tsx";
import { Panel } from "./panel.tsx";
import { RevisionsPanel, RunPanel } from "./run-panels.tsx";

function shortDate(value: string | null): string {
  if (!value) return "";
  return formatDateTime(value);
}

function valueOf(record: Record<string, string | null>, ...keys: string[]): string {
  for (const key of keys) {
    const value = record[key];
    if (value) return value;
  }
  return "";
}

function SourceList({ sources }: { sources: ResearchSource[] }) {
  return (
    <ul className="facts">
      {sources.map((source) => (
        <li key={source.source_id}>
          <span className="facts__label">{source.title}</span>
          <span className="facts__value">
            {[source.source_type, source.url, source.notes].filter(Boolean).join(" — ")}
            {source.created_at ? ` · ${shortDate(source.created_at)}` : ""}
          </span>
        </li>
      ))}
    </ul>
  );
}

function NoteList({ notes }: { notes: ResearchNote[] }) {
  return (
    <ul className="facts">
      {notes.map((note) => (
        <li key={note.note_id}>
          <span className="facts__label">{note.topic}</span>
          <span className="facts__value">{note.content}</span>
        </li>
      ))}
    </ul>
  );
}

function SourceForm({
  busy,
  onAdd,
}: {
  busy: boolean;
  onAdd: (input: {
    title: string;
    url: string;
    authors: string;
    source_type: string;
    reliability: string;
    notes: string;
  }) => void;
}) {
  const [title, setTitle] = useState("");
  const [url, setUrl] = useState("");
  const [notes, setNotes] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!title.trim()) return;
    onAdd({
      title: title.trim(),
      url,
      authors: "",
      source_type: "web",
      reliability: "",
      notes: notes.trim(),
    });
    setTitle("");
    setUrl("");
    setNotes("");
  }

  return (
    <form className="form" onSubmit={submit}>
      <div className="field">
        <label className="field__label" htmlFor="research-source-title">
          Source title
        </label>
        <input
          id="research-source-title"
          className="input"
          type="text"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          maxLength={200}
          required
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor="research-source-url">
          Link (optional)
        </label>
        <input
          id="research-source-url"
          className="input"
          type="text"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          maxLength={500}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor="research-source-notes">
          Your note (optional)
        </label>
        <textarea
          id="research-source-notes"
          className="input"
          rows={2}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          maxLength={4000}
        />
      </div>
      <div className="panel__actions">
        <button type="submit" className="button" disabled={busy || !title.trim()}>
          Add source
        </button>
      </div>
    </form>
  );
}

function NoteForm({
  busy,
  sources,
  onAdd,
}: {
  busy: boolean;
  sources: ResearchSource[];
  onAdd: (input: { topic: string; content: string; sourceId: string }) => void;
}) {
  const [topic, setTopic] = useState("");
  const [content, setContent] = useState("");
  const [sourceId, setSourceId] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!topic.trim() || !content.trim()) return;
    onAdd({ topic: topic.trim(), content: content.trim(), sourceId });
    setTopic("");
    setContent("");
    setSourceId("");
  }

  return (
    <form className="form" onSubmit={submit}>
      <div className="field">
        <label className="field__label" htmlFor="research-note-topic">
          Topic
        </label>
        <input
          id="research-note-topic"
          className="input"
          type="text"
          value={topic}
          onChange={(event) => setTopic(event.target.value)}
          maxLength={200}
          required
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor="research-note-content">
          What you found
        </label>
        <textarea
          id="research-note-content"
          className="input"
          rows={3}
          value={content}
          onChange={(event) => setContent(event.target.value)}
          maxLength={8000}
          required
        />
      </div>
      {sources.length > 0 ? (
        <div className="field">
          <label className="field__label" htmlFor="research-note-source">
            From a source (optional)
          </label>
          <select
            id="research-note-source"
            className="input"
            value={sourceId}
            onChange={(event) => setSourceId(event.target.value)}
          >
            <option value="">No source</option>
            {sources.map((source) => (
              <option key={source.source_id} value={source.source_id}>
                {source.title}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      <div className="panel__actions">
        <button
          type="submit"
          className="button"
          disabled={busy || !topic.trim() || !content.trim()}
        >
          Add note
        </button>
      </div>
    </form>
  );
}

function ResearchPause({
  run,
  busy,
  sources,
  notes,
  onAddSource,
  onAddNote,
  onContinue,
}: {
  run: WorkflowRun;
  busy: boolean;
  sources: ResearchSource[];
  notes: ResearchNote[];
  onAddSource: (input: {
    title: string;
    url: string;
    authors: string;
    source_type: string;
    reliability: string;
    notes: string;
  }) => void;
  onAddNote: (input: { topic: string; content: string; sourceId: string }) => void;
  onContinue: (note: string) => void;
}) {
  const [note, setNote] = useState("");
  const plan = run.steps.find((step) => step.step_key === "scenario")?.output ?? "";

  return (
    <>
      <Panel
        title="Add your research"
        description="The run has planned the research this novel needs. Add the sources and notes you want it to use, then continue."
        className="panel--attention panel--wide"
      >
        {plan ? <MarkdownText text={plan} /> : null}
        <div className="grid">
          <div>
            <h3>Sources</h3>
            {sources.length > 0 ? (
              <SourceList sources={sources} />
            ) : (
              <p className="muted">No sources yet.</p>
            )}
            <SourceForm busy={busy} onAdd={onAddSource} />
          </div>
          <div>
            <h3>Notes</h3>
            {notes.length > 0 ? (
              <NoteList notes={notes} />
            ) : (
              <p className="muted">No notes yet.</p>
            )}
            <NoteForm busy={busy} sources={sources} onAdd={onAddNote} />
          </div>
        </div>
        <div className="field">
          <label className="field__label" htmlFor="bible-note">
            Anything else (optional)
          </label>
          <textarea
            id="bible-note"
            className="input"
            rows={2}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            maxLength={2000}
          />
        </div>
        <div className="panel__actions">
          <button
            type="button"
            className="button button--primary"
            onClick={() => onContinue(note)}
            disabled={busy}
          >
            {busy ? "Starting…" : "Continue with this research"}
          </button>
        </div>
      </Panel>
    </>
  );
}

function BibleApproval({
  busy,
  onApprove,
  onRevise,
}: {
  busy: boolean;
  onApprove: () => void;
  onRevise: (note: string) => void;
}) {
  const [note, setNote] = useState("");

  return (
    <Panel
      title="Your decision"
      description="Nothing is saved as canon until you approve. Read the overview, dossier and sections below first."
      className="panel--attention panel--wide"
    >
      <div className="panel__actions">
        <button type="button" className="button button--primary" onClick={onApprove} disabled={busy}>
          {busy ? "Saving…" : "Approve Story Bible"}
        </button>
      </div>
      <div className="field">
        <label className="field__label" htmlFor="bible-change">
          Ask for changes instead
        </label>
        <textarea
          id="bible-change"
          className="input"
          rows={2}
          value={note}
          onChange={(event) => setNote(event.target.value)}
          maxLength={2000}
        />
      </div>
      <div className="panel__actions">
        <button
          type="button"
          className="button"
          onClick={() => onRevise(note)}
          disabled={busy || !note.trim()}
        >
          Write it again
        </button>
      </div>
    </Panel>
  );
}

function ApprovedBible({
  bible,
  showOverview = true,
}: {
  bible: StoryBible;
  /** Hide the overview when the open run already shows its own overview text. */
  showOverview?: boolean;
}) {
  const locations = bible.world.locations ?? [];
  const rules = bible.world.rules ?? [];

  return (
    <Panel title={`Approved Story Bible: ${bible.title}`} className="panel--approved panel--wide">
      <p className="muted">
        Approved {formatDateTime(bible.created_at)}. Only this approval saved the bible to the
        novel.
      </p>
      {showOverview ? <MarkdownText text={bible.overview} /> : null}
      {bible.characters.length > 0 ? (
        <>
          <h3>Characters</h3>
          <ul className="facts">
            {bible.characters.map((character) => (
              <li key={valueOf(character, "name")}>
                <span className="facts__label">
                  {valueOf(character, "name")}
                  {valueOf(character, "role") ? ` — ${valueOf(character, "role")}` : ""}
                </span>
                <span className="facts__value">
                  {valueOf(
                    character,
                    "background",
                    "personality",
                    "motivations",
                    "arc",
                    "character_arc",
                  )}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {locations.length > 0 ? (
        <>
          <h3>Locations</h3>
          <ul className="facts">
            {locations.map((location) => (
              <li key={valueOf(location, "name")}>
                <span className="facts__label">{valueOf(location, "name")}</span>
                <span className="facts__value">{valueOf(location, "description")}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {rules.length > 0 ? (
        <>
          <h3>World rules</h3>
          <ul className="facts">
            {rules.map((rule) => (
              <li key={valueOf(rule, "name")}>
                <span className="facts__label">{valueOf(rule, "name")}</span>
                <span className="facts__value">{valueOf(rule, "description")}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {bible.relationships.length > 0 ? (
        <>
          <h3>Relationships</h3>
          <ul className="facts">
            {bible.relationships.map((relationship) => (
              <li key={valueOf(relationship, "name")}>
                <span className="facts__label">
                  {valueOf(relationship, "name")}
                  {valueOf(relationship, "type") ? ` — ${valueOf(relationship, "type")}` : ""}
                </span>
                <span className="facts__value">{valueOf(relationship, "description")}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {bible.timeline.length > 0 ? (
        <>
          <h3>Timeline</h3>
          <ul className="facts">
            {bible.timeline.map((entry) => (
              <li key={valueOf(entry, "title")}>
                <span className="facts__label">
                  {valueOf(entry, "title")}
                  {valueOf(entry, "date") ? ` — ${valueOf(entry, "date")}` : ""}
                </span>
                <span className="facts__value">{valueOf(entry, "description")}</span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </Panel>
  );
}

export function BibleView({ projectId, projectName }: { projectId: string; projectName: string }) {
  const workflow = useBibleWorkflow(projectId);
  const run = workflow.overview?.run ?? null;
  const concept = workflow.overview?.concept ?? null;
  const bible = workflow.overview?.bible ?? null;
  const waiting = run?.status === "waiting_author" ? run.current_step : null;
  // The open run shows its new overview as a step panel. Hide the previous
  // bible's overview only when it is the same text, so no text is repeated.
  // The rest of the previously approved bible stays visible.
  const newOverview = run?.steps.find((step) => step.step_key === "overview")?.output;
  const duplicateOverview =
    newOverview !== undefined &&
    newOverview !== null &&
    newOverview.trim() !== "" &&
    bible !== null &&
    newOverview.trim() === bible.overview.trim();
  const showPreviousOverview = !(run !== null && run.status !== "completed" && duplicateOverview);
  const sources = workflow.research?.sources ?? run?.research_sources ?? [];
  const notes = workflow.research?.notes ?? run?.research_notes ?? [];

  return (
    <section className="workflow" aria-label="Research and Story Bible">
      <header className="chat__header">
        <h1 className="chat__title">Research and Story Bible</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the bible run…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {!run && !bible ? (
          <Panel
            title="Research, then the Story Bible"
            description="From the approved concept, Novellire plans the research, pauses for your sources and notes, then builds the Story Bible. You approve it before anything is saved as canon."
            className="panel--wide"
          >
            {concept ? (
              <>
                <p>
                  Approved concept: <strong>{concept.title}</strong>
                  {concept.logline ? ` — ${concept.logline}` : ""}
                </p>
                <div className="panel__actions">
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void workflow.start()}
                    disabled={workflow.busy}
                  >
                    {workflow.busy ? "Starting…" : "Start research and Story Bible"}
                  </button>
                </div>
              </>
            ) : (
              <p className="muted">
                Approve a concept in Creative development first. The bible starts from that
                concept.
              </p>
            )}
          </Panel>
        ) : null}

        {run ? (
          <>
            <RunPanel
              run={run}
              busy={workflow.busy}
              onRetry={() => void workflow.retry()}
              onCancel={() => void workflow.cancel()}
            >
              {run.status === "completed" && !bible ? (
                <div className="panel__actions">
                  <button
                    type="button"
                    className="button"
                    onClick={() => void workflow.start()}
                    disabled={workflow.busy}
                  >
                    Start again
                  </button>
                </div>
              ) : null}
            </RunPanel>

            <RevisionsPanel run={run} />

            {waiting === "scenario" ? (
              <ResearchPause
                run={run}
                busy={workflow.busy}
                sources={sources}
                notes={notes}
                onAddSource={(input) => void workflow.addSource(input)}
                onAddNote={(input) => void workflow.addNote(input)}
                onContinue={(note) => void workflow.continueBible(note)}
              />
            ) : null}

            {waiting === "approval" ? (
              <BibleApproval
                busy={workflow.busy}
                onApprove={() => void workflow.approve()}
                onRevise={(note) => void workflow.revise(note)}
              />
            ) : null}

            {run.status !== "completed" &&
              run.steps
                .filter((step) => step.output && step.step_key !== "scenario")
                .map((step) => (
                  <Panel key={step.step_key} title={step.title} className="panel--wide">
                    <MarkdownText text={step.output ?? ""} />
                  </Panel>
                ))}
          </>
        ) : null}

        {bible ? (
          <ApprovedBible bible={bible} showOverview={showPreviousOverview} />
        ) : null}

        {!run && bible ? (
          <Panel title="Run a new bible" className="panel--wide">
            <p className="muted">
              The approved bible above is saved. Starting again plans new research from the
              approved concept.
            </p>
            <div className="panel__actions">
              <button
                type="button"
                className="button"
                onClick={() => void workflow.start()}
                disabled={workflow.busy}
              >
                Start again
              </button>
            </div>
          </Panel>
        ) : null}
      </div>
    </section>
  );
}
