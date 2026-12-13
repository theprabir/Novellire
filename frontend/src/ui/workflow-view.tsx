/**
 * Creative development: from the author's idea to one approved concept.
 *
 * The screen shows only real stored steps. It pauses for the author's choices
 * and never writes an approved concept without an explicit click.
 */

import { useState, type FormEvent } from "react";

import { useCreativeWorkflow } from "../hooks/use-workflow";
import type { StoryConcept, WorkflowRun } from "../services/client.ts";
import { formatDateTime } from "./format.ts";
import { MarkdownText } from "./markdown.tsx";
import { Panel } from "./panel.tsx";

interface WorkflowViewProps {
  projectId: string;
  projectName: string;
}

const STATUS_LABEL: Record<string, string> = {
  running: "Working",
  waiting_author: "Waiting for you",
  completed: "Complete",
  failed: "Stopped",
  cancelled: "Cancelled",
};

const STEP_MARK: Record<string, string> = {
  done: "✓",
  running: "●",
  failed: "!",
  stopped: "■",
  pending: "○",
};

const STEP_STATE: Record<string, string> = {
  done: "Done",
  running: "Running",
  failed: "Failed",
  stopped: "Stopped",
};

function stepOutput(run: WorkflowRun, key: string): string {
  return run.steps.find((step) => step.step_key === key)?.output ?? "";
}

/** Every step result, except the brainstorm while its options are on screen. */
function resultSteps(run: WorkflowRun, waiting: string | null): WorkflowRun["steps"] {
  return run.steps.filter(
    (step) => step.output && !(step.step_key === "brainstorm" && waiting === "brainstorm"),
  );
}

interface Direction {
  heading: string;
  body: string;
}

/** Split the brainstorm text into its "## Option N: title" sections. */
function optionsFrom(markdown: string): Direction[] {
  const options: Direction[] = [];
  let heading: string | null = null;
  let body: string[] = [];
  const push = () => {
    if (heading) options.push({ heading, body: body.join("\n").trim() });
  };
  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    if (/^#{1,3}\s*option\b/i.test(line)) {
      push();
      heading = line.replace(/^#+\s*/, "").trim();
      body = [];
    } else if (heading !== null) {
      body.push(raw);
    }
  }
  push();
  return options;
}

/** Read the title and logline from the concept text, so the author can edit them. */
function conceptFields(markdown: string): { title: string; logline: string } {
  let title = "";
  let logline = "";
  for (const raw of markdown.split("\n")) {
    const line = raw.replace(/\*\*/g, "").trim();
    if (!line) continue;
    if (!title && line.startsWith("#")) {
      title = line.replace(/^#+\s*/, "").trim();
      continue;
    }
    if (!logline && /^logline\s*:/i.test(line)) {
      logline = line.slice(line.indexOf(":") + 1).trim();
    }
  }
  return { title: title || "Approved concept", logline };
}

function StartForm({
  busy,
  onStart,
}: {
  busy: boolean;
  onStart: (input: { idea: string; genre: string; tone: string; notes: string }) => void;
}) {
  const [idea, setIdea] = useState("");
  const [genre, setGenre] = useState("");
  const [tone, setTone] = useState("");
  const [notes, setNotes] = useState("");

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!idea.trim()) return;
    onStart({ idea: idea.trim(), genre: genre.trim(), tone: tone.trim(), notes: notes.trim() });
  }

  return (
    <form className="form" onSubmit={handleSubmit}>
      <div className="field">
        <label className="field__label" htmlFor="workflow-idea">
          Your story idea
        </label>
        <textarea
          id="workflow-idea"
          className="input"
          rows={4}
          value={idea}
          onChange={(event) => setIdea(event.target.value)}
          placeholder="A lighthouse keeper finds a diary that describes a murder which has not happened yet…"
          required
        />
        <p className="field__hint">
          A few sentences are enough. Novellire proposes directions; you decide.
        </p>
      </div>
      <div className="grid">
        <div className="field">
          <label className="field__label" htmlFor="workflow-genre">
            Genre (optional)
          </label>
          <input
            id="workflow-genre"
            className="input"
            type="text"
            value={genre}
            onChange={(event) => setGenre(event.target.value)}
            placeholder="Mystery"
            maxLength={100}
          />
        </div>
        <div className="field">
          <label className="field__label" htmlFor="workflow-tone">
            Tone (optional)
          </label>
          <input
            id="workflow-tone"
            className="input"
            type="text"
            value={tone}
            onChange={(event) => setTone(event.target.value)}
            placeholder="Quiet and tense"
            maxLength={100}
          />
        </div>
      </div>
      <div className="field">
        <label className="field__label" htmlFor="workflow-notes">
          Anything else (optional)
        </label>
        <textarea
          id="workflow-notes"
          className="input"
          rows={2}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="A single point of view. No supernatural explanations."
          maxLength={2000}
        />
      </div>
      <div className="panel__actions">
        <button type="submit" className="button button--primary" disabled={busy || !idea.trim()}>
          {busy ? "Starting…" : "Start development"}
        </button>
      </div>
      <p className="muted">
        Each step is saved in this novel. If you close the window, you can continue where the run
        stopped.
      </p>
    </form>
  );
}

function DirectionChoice({
  run,
  busy,
  onChoose,
}: {
  run: WorkflowRun;
  busy: boolean;
  onChoose: (direction: string, note: string) => void;
}) {
  const options = optionsFrom(stepOutput(run, "brainstorm"));
  const [selected, setSelected] = useState(options[0]?.heading ?? "");
  const [note, setNote] = useState("");

  return (
    <Panel
      title="Choose the direction to develop"
      description="The concept is written from this choice. You can ask for changes before you approve it."
      className="panel--attention"
    >
      {options.length > 0 ? (
        <ul className="choices">
          {options.map((option) => (
            <li key={option.heading}>
              <label className={`choice${selected === option.heading ? " choice--chosen" : ""}`}>
                <input
                  type="radio"
                  name="direction"
                  value={option.heading}
                  checked={selected === option.heading}
                  onChange={() => setSelected(option.heading)}
                />
                <span>
                  <strong>{option.heading}</strong>
                  {option.body ? <span className="choice__body">{option.body}</span> : null}
                </span>
              </label>
            </li>
          ))}
        </ul>
      ) : (
        <div className="field">
          <label className="field__label" htmlFor="direction-text">
            Which direction?
          </label>
          <input
            id="direction-text"
            className="input"
            type="text"
            value={selected}
            onChange={(event) => setSelected(event.target.value)}
            placeholder="Option 2, with the keeper as a suspect"
            required
          />
        </div>
      )}
      <div className="field">
        <label className="field__label" htmlFor="direction-note">
          Add a note (optional)
        </label>
        <textarea
          id="direction-note"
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
          onClick={() => onChoose(selected, note)}
          disabled={busy || !selected.trim()}
        >
          {busy ? "Saving…" : "Use this direction"}
        </button>
      </div>
    </Panel>
  );
}

function ApprovalChoice({
  run,
  busy,
  onApprove,
  onRevise,
}: {
  run: WorkflowRun;
  busy: boolean;
  onApprove: (title: string, logline: string) => void;
  onRevise: (note: string) => void;
}) {
  const parsed = conceptFields(stepOutput(run, "concept"));
  const [title, setTitle] = useState(parsed.title);
  const [logline, setLogline] = useState(parsed.logline);
  const [note, setNote] = useState("");

  return (
    <Panel
      title="Your decision"
      description="Nothing is saved as canon until you approve. Read the critique and the validation first."
      className="panel--attention"
    >
      <div className="field">
        <label className="field__label" htmlFor="concept-title">
          Title
        </label>
        <input
          id="concept-title"
          className="input"
          type="text"
          value={title}
          onChange={(event) => setTitle(event.target.value)}
          maxLength={200}
        />
      </div>
      <div className="field">
        <label className="field__label" htmlFor="concept-logline">
          Logline
        </label>
        <textarea
          id="concept-logline"
          className="input"
          rows={2}
          value={logline}
          onChange={(event) => setLogline(event.target.value)}
          maxLength={500}
        />
      </div>
      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => onApprove(title.trim(), logline.trim())}
          disabled={busy}
        >
          {busy ? "Saving…" : "Approve concept"}
        </button>
      </div>

      <div className="field">
        <label className="field__label" htmlFor="concept-change">
          Ask for changes instead
        </label>
        <textarea
          id="concept-change"
          className="input"
          rows={2}
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="Make the keeper a suspect and raise the stakes in act two."
          maxLength={2000}
        />
        <p className="field__hint">
          The concept, the critique and the validation are written again with your note.
        </p>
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

function ConceptCard({ concept }: { concept: StoryConcept }) {
  return (
    <Panel title={`Approved concept: ${concept.title}`} className="panel--approved">
      {concept.logline ? <p className="workflow__logline">{concept.logline}</p> : null}
      <p className="muted">
        Approved {formatDateTime(concept.created_at)}. Only this approval saved the concept to the
        novel.
      </p>
      <MarkdownText text={concept.summary} />
    </Panel>
  );
}

export function WorkflowView({ projectId, projectName }: WorkflowViewProps) {
  const workflow = useCreativeWorkflow(projectId);
  const [starting, setStarting] = useState(false);
  const run = workflow.overview?.run ?? null;
  const concept = workflow.overview?.concept ?? null;
  // Show the start form only until a first run exists; once a run is open,
  // "Start a new run" sets starting again, and "Back to the open run" clears it.
  const showStart = !run || starting;
  const waiting = run?.status === "waiting_author" ? run.current_step : null;
  const working = run !== null && (run.status === "running" || run.active);
  const currentTitle =
    run?.steps.find((step) => step.step_key === run.current_step)?.title ?? "the next step";

  return (
    <section className="workflow" aria-label="Creative development">
      <header className="chat__header">
        <h1 className="chat__title">Creative development</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the development run…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {showStart ? (
          <Panel
            title="From an idea to a story concept"
            description="Four directions, one concept, an independent critique and a validation. You choose the direction; you approve the concept."
            className="panel--wide"
          >
            <StartForm
              busy={workflow.busy}
              onStart={(input) => {
                void workflow.start(input).then(() => setStarting(false));
              }}
            />
            {run && starting ? (
              <div className="panel__actions">
                <button type="button" className="button" onClick={() => setStarting(false)}>
                  Back to the open run
                </button>
              </div>
            ) : null}
          </Panel>
        ) : null}

        {run && !showStart ? (
          <>
            <div className="workflow__status">
              <span className={`badge workflow__badge workflow__badge--${run.status}`}>
                {STATUS_LABEL[run.status] ?? run.status}
              </span>
              <button
                type="button"
                className="button button--small"
                onClick={() => setStarting(true)}
                disabled={working || workflow.busy}
              >
                Start a new run
              </button>
            </div>

            <Panel title="Steps">
              <ol className="steps">
                {run.steps.map((step) => (
                  <li key={step.step_key} className={`step step--${step.status}`}>
                    <span className="step__mark" aria-hidden="true">
                      {STEP_MARK[step.status] ?? "○"}
                    </span>
                    <span className="step__title">{step.title}</span>
                    <span className="step__state muted">
                      {STEP_STATE[step.status] ??
                        (waiting === step.step_key ? "Waiting for you" : "Not started")}
                    </span>
                  </li>
                ))}
              </ol>
              {working ? (
                <div className="panel__actions">
                  <p className="muted" role="status">
                    Working on “{currentTitle}”…
                  </p>
                  <button
                    type="button"
                    className="button button--danger button--small"
                    onClick={() => void workflow.cancel()}
                    disabled={workflow.busy}
                  >
                    Stop the run
                  </button>
                </div>
              ) : null}
              {run.status === "failed" ? (
                <div className="panel__actions">
                  <p className="muted">{run.problem}</p>
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void workflow.retry()}
                    disabled={workflow.busy}
                  >
                    {workflow.busy ? "Starting…" : "Try again"}
                  </button>
                </div>
              ) : null}
              {run.status === "cancelled" ? (
                <div className="panel__actions">
                  <p className="muted">
                    This run is stopped. The work done so far is still saved in the novel.
                  </p>
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void workflow.retry()}
                    disabled={workflow.busy}
                  >
                    {workflow.busy ? "Starting…" : "Continue the run"}
                  </button>
                </div>
              ) : null}
            </Panel>

            {run.revisions.length > 0 ? (
              <Panel title="Your change requests">
                <ul className="facts">
                  {run.revisions.map((item) => (
                    <li key={item}>
                      <span className="facts__value">{item}</span>
                    </li>
                  ))}
                </ul>
              </Panel>
            ) : null}

            {waiting === "brainstorm" ? (
              <DirectionChoice
                run={run}
                busy={workflow.busy}
                onChoose={(direction, note) => void workflow.choose(direction, note)}
              />
            ) : null}

            {waiting === "approval" ? (
              <ApprovalChoice
                run={run}
                busy={workflow.busy}
                onApprove={(title, logline) => void workflow.approve(title, logline)}
                onRevise={(note) => void workflow.revise(note)}
              />
            ) : null}

            {resultSteps(run, waiting).map((step) => (
              <Panel key={step.step_key} title={step.title} className="panel--wide">
                <MarkdownText text={step.output ?? ""} />
              </Panel>
            ))}

            {run.status === "completed" && concept ? <ConceptCard concept={concept} /> : null}
          </>
        ) : null}
      </div>
    </section>
  );
}
