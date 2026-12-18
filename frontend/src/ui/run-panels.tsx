/** Panels all guided-workflow screens share. */

import { useRef, useState } from "react";

import type { WorkflowRun, WorkflowStep } from "../services/client.ts";
import { MarkdownText } from "./markdown.tsx";
import { CollapsiblePanel, Panel } from "./panel.tsx";

export const STATUS_LABEL: Record<string, string> = {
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
  skipped: "○",
  pending: "○",
};

const STEP_STATE: Record<string, string> = {
  done: "Done",
  running: "Running",
  failed: "Failed",
  stopped: "Stopped",
  skipped: "Skipped",
};

interface RunPanelProps {
  run: WorkflowRun;
  busy: boolean;
  onRetry: () => void;
  onCancel: () => void;
  /** Extra action in the status panel, needed by the creative screen. */
  children?: React.ReactNode;
}

/** The run badge, the step list, and stop / try-again / continue controls. */
export function RunPanel({ run, busy, onRetry, onCancel, children }: RunPanelProps) {
  const working = run.status === "running" || run.active;
  const currentTitle =
    run.steps.find((step) => step.step_key === run.current_step)?.title ?? "the next step";

  return (
    <Panel title={`Run: ${STATUS_LABEL[run.status] ?? run.status}`} className="panel--wide">
      <ol className="steps">
        {run.steps.map((step) => (
          <li key={step.step_key} className={`step step--${step.status}`}>
            <span className="step__mark" aria-hidden="true">
              {STEP_MARK[step.status] ?? "○"}
            </span>
            <span className="step__title">{step.title}</span>
            <span className="step__state muted">
              {STEP_STATE[step.status] ??
                (run.status === "waiting_author" && run.current_step === step.step_key
                  ? "Waiting for you"
                  : "Not started")}
            </span>
          </li>
        ))}
      </ol>
      {working ? (
        <div className="panel__actions">
          <p className="muted" role="status">
            Working on “{currentTitle}”… The saved steps stay available if you close this screen.
          </p>
          <button
            type="button"
            className="button button--danger button--small"
            onClick={onCancel}
            disabled={busy}
          >
            Stop the run
          </button>
        </div>
      ) : null}
      {run.status === "failed" ? (
        <div className="panel__actions">
          <p className="muted">{run.problem}</p>
          <button type="button" className="button button--primary" onClick={onRetry} disabled={busy}>
            {busy ? "Starting…" : "Try again"}
          </button>
        </div>
      ) : null}
      {run.status === "cancelled" ? (
        <div className="panel__actions">
          <p className="muted">
            This run is stopped. The work done so far is still saved in the novel.
          </p>
          <button type="button" className="button button--primary" onClick={onRetry} disabled={busy}>
            {busy ? "Starting…" : "Continue the run"}
          </button>
        </div>
      ) : null}
      {children}
    </Panel>
  );
}

interface RevisionsPanelProps {
  run: WorkflowRun;
  busy?: boolean;
  onRestore?: () => void;
}

/** The author's change requests, shown while they apply to the stored steps. */
export function RevisionsPanel({ run, busy, onRestore }: RevisionsPanelProps) {
  if (run.revisions.length === 0 && !run.has_previous) return null;
  return (
    <Panel title="Your change requests">
      {run.revisions.length > 0 ? (
        <ul className="facts">
          {run.revisions.map((item) => (
            <li key={item}>
              <span className="facts__value">{item}</span>
            </li>
          ))}
        </ul>
      ) : null}
      {run.has_previous && onRestore ? (
        <div className="panel__actions">
          <p className="muted">
            The previous version of this work is saved. Restore it if the rewrite is worse.
          </p>
          <button
            type="button"
            className="button button--small"
            onClick={onRestore}
            disabled={busy}
          >
            {busy ? "Restoring…" : "Restore previous version"}
          </button>
        </div>
      ) : null}
    </Panel>
  );
}

const APPROVAL_STEPS = new Set(["approval", "outline_approval"]);

interface StepPanelsProps {
  run: WorkflowRun;
  steps: WorkflowStep[];
  /** The step to keep open while the run waits for the author. */
  activeKey?: string | null;
  onRegenerate?: (stepKey: string) => void;
  regenerateBusy?: boolean;
}

/**
 * Stored step results as collapsible panels. Only the active working step is
 * open by default; the author can open any heading to read it.
 */
export function StepPanels({
  run,
  steps,
  activeKey,
  onRegenerate,
  regenerateBusy,
}: StepPanelsProps) {
  const running = steps.find((step) => step.status === "running")?.step_key ?? null;
  const failed = steps.find((step) => step.status === "failed")?.step_key ?? null;
  const autoKey = activeKey ?? running ?? failed;
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const seenAuto = useRef<string | null>(autoKey);
  if (seenAuto.current !== autoKey) {
    seenAuto.current = autoKey;
    if (Object.keys(toggled).length > 0) setToggled({});
  }
  const canRegenerate =
    !!onRegenerate &&
    (run.status === "waiting_author" || run.status === "failed" || run.status === "cancelled");

  return (
    <>
      {steps.map((step) => {
        const open = toggled[step.step_key] ?? step.step_key === autoKey;
        return (
          <CollapsiblePanel
            key={step.step_key}
            title={step.title}
            className="panel--wide"
            open={open}
            onToggle={() =>
              setToggled((previous) => ({ ...previous, [step.step_key]: !open }))
            }
          >
            {step.output ? <MarkdownText text={step.output} /> : null}
            {step.status === "running" ? (
              <p className="muted" role="status">
                Novellire is writing this step. The text appears here when the step is done.
              </p>
            ) : null}
            {step.status === "failed" && step.error ? (
              <p className="notice notice--error" role="alert">
                {step.error}
              </p>
            ) : null}
            {canRegenerate && !APPROVAL_STEPS.has(step.step_key) ? (
              <div className="panel__actions">
                <button
                  type="button"
                  className="button button--small"
                  onClick={() => onRegenerate?.(step.step_key)}
                  disabled={regenerateBusy}
                >
                  {regenerateBusy ? "Starting…" : "Write this step again"}
                </button>
              </div>
            ) : null}
          </CollapsiblePanel>
        );
      })}
    </>
  );
}

interface ApprovalPanelProps {
  approveLabel: string;
  description: string;
  changeId: string;
  busy: boolean;
  onApprove: () => void;
  onRevise: (note: string) => void;
}

/** The approve / ask-for-changes decision, shared by the approval screens. */
export function ApprovalPanel({
  approveLabel,
  description,
  changeId,
  busy,
  onApprove,
  onRevise,
}: ApprovalPanelProps) {
  const [note, setNote] = useState("");

  return (
    <Panel
      title="Your decision"
      description={description}
      className="panel--attention panel--wide"
    >
      <div className="panel__actions">
        <button type="button" className="button button--primary" onClick={onApprove} disabled={busy}>
          {busy ? "Saving…" : approveLabel}
        </button>
      </div>
      <div className="field">
        <label className="field__label" htmlFor={changeId}>
          Ask for changes instead
        </label>
        <textarea
          id={changeId}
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

/** First non-empty field of a stored record, as text. */
export function valueOf(
  record: Record<string, string | number | boolean | null>,
  ...keys: string[]
): string {
  for (const key of keys) {
    const value = record[key];
    if (value !== null && value !== undefined && value !== "") return String(value);
  }
  return "";
}

/**
 * True when an open (not completed) run already shows a step whose text is
 * exactly the approved text, so the approved panel must hide its copy.
 */
export function isDuplicateStepText(
  run: WorkflowRun | null,
  stepKey: string,
  approvedText: string,
): boolean {
  if (run === null || run.status === "completed") return false;
  const text = run.steps.find((step) => step.step_key === stepKey)?.output;
  return !!text && text.trim() !== "" && text.trim() === approvedText.trim();
}
