/**
 * Editorial review: from one approved chapter to one reviewed chapter.
 *
 * One run reviews one approved chapter. It builds the story context, runs
 * five independent audits (plot, continuity, mystery, character, style),
 * repairs only the problems the audits name, rechecks the repair (at most two
 * repair cycles, then it stops for the author), proofreads, then waits for
 * the author's approval. Only approval saves the reviewed text as canon.
 */

import { useState, type FormEvent } from "react";

import { useEditorialWorkflow } from "../hooks/use-workflow.ts";
import type { AuditReportRecord } from "../services/client.ts";
import { Panel } from "./panel.tsx";
import { ApprovalPanel, RevisionsPanel, RunPanel, StepPanels } from "./run-panels.tsx";

const AUDIT_LABELS: Record<string, string> = {
  plot: "Plot audit",
  continuity: "Continuity audit",
  mystery: "Mystery audit",
  character: "Character audit",
  style: "Style audit",
};

function AuditList({ audits }: { audits: AuditReportRecord[] }) {
  if (audits.length === 0) return null;
  return (
    <Panel title="Structured audit findings" className="panel--wide">
      <ul className="facts">
        {audits.map((audit) => (
          <li key={audit.report_id}>
            <span className="facts__value">
              {AUDIT_LABELS[audit.audit_type] ?? audit.audit_type} ·{" "}
              {audit.severity} · {audit.category} — {audit.description}
              {audit.evidence ? ` Evidence: ${audit.evidence}` : ""}
              {audit.conflicting_fact
                ? ` Conflicts with: ${audit.conflicting_fact}`
                : ""}
              {audit.suggested_correction
                ? ` Suggested fix: ${audit.suggested_correction}`
                : ""}{" "}
              ({audit.status})
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

interface StartFormProps {
  idPrefix: string;
  approvedNumbers: string[];
  busy: boolean;
  number: string;
  onNumberChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
}

function StartEditorialForm({
  idPrefix,
  approvedNumbers,
  busy,
  number,
  onNumberChange,
  onSubmit,
}: StartFormProps) {
  return (
    <form className="form" onSubmit={onSubmit}>
      <div className="field">
        <label className="field__label" htmlFor={`${idPrefix}-number`}>
          Chapter number to review
        </label>
        <input
          id={`${idPrefix}-number`}
          className="input"
          type="number"
          min={1}
          value={number}
          onChange={(event) => onNumberChange(event.target.value)}
          required
        />
        {approvedNumbers.length > 0 ? (
          <p className="muted">Approved chapters: {approvedNumbers.join(", ")}</p>
        ) : null}
      </div>
      <div className="panel__actions">
        <button
          type="submit"
          className="button button--primary"
          disabled={busy || !number.trim()}
        >
          {busy ? "Starting…" : "Review this chapter"}
        </button>
      </div>
    </form>
  );
}

export function EditorialView({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const workflow = useEditorialWorkflow(projectId);
  const run = workflow.overview?.run ?? null;
  const chapters = workflow.overview?.chapters ?? [];
  const audits = workflow.overview?.audits ?? [];
  const waiting = run?.status === "waiting_author" ? run.current_step : null;
  const approvedNumbers = chapters
    .filter((chapter) => chapter.is_approved)
    .map((chapter) => String(chapter.chapter_number));
  const [number, setNumber] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const parsed = Number.parseInt(number, 10);
    if (!Number.isInteger(parsed) || parsed < 1) return;
    void workflow.start(parsed);
  }

  const startForm = (idPrefix: string) => (
    <StartEditorialForm
      idPrefix={idPrefix}
      approvedNumbers={approvedNumbers}
      busy={workflow.busy}
      number={number}
      onNumberChange={setNumber}
      onSubmit={submit}
    />
  );

  return (
    <section className="workflow" aria-label="Editorial review">
      <header className="chat__header">
        <h1 className="chat__title">Editorial review</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the editorial run…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {!run ? (
          <Panel
            title="Review one approved chapter"
            description="From an approved chapter, Novellire runs five independent audits (plot, continuity, mystery, character and style), repairs only the problems they name, rechecks the repair, and proofreads. Nothing changes as canon until you approve the reviewed chapter."
            className="panel--wide"
          >
            {approvedNumbers.length > 0 ? (
              startForm("editorial")
            ) : (
              <p className="muted">
                Approve a chapter in Chapter production first. Editorial review starts from that
                approved chapter.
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
            />

            <RevisionsPanel
              run={run}
              busy={workflow.busy}
              onRestore={() => void workflow.restore()}
            />

            {waiting === "approval" ? (
              <ApprovalPanel
                approveLabel="Approve reviewed chapter"
                description="Nothing is saved as canon until you approve the reviewed chapter. Read the audits, the repair and the proofread text below first."
                changeId="editorial-change"
                busy={workflow.busy}
                onApprove={() => void workflow.approve()}
                onRevise={(note) => void workflow.revise(note)}
              />
            ) : null}

            <StepPanels
              run={run}
              steps={run.steps.filter(
                (step) => step.output || step.status === "running" || step.status === "failed",
              )}
              activeKey={waiting === "approval" ? "proofreading" : null}
              onRegenerate={(stepKey) => void workflow.regenerate(stepKey)}
              regenerateBusy={workflow.busy}
            />
          </>
        ) : null}

        <AuditList audits={audits} />

        {run && run.status === "completed" ? (
          <Panel title="Review another chapter" className="panel--wide">
            <p className="muted">
              The reviewed chapter above is saved as canon. Choose the next approved chapter number
              to review it.
            </p>
            {startForm("editorial-number-again")}
          </Panel>
        ) : null}
      </div>
    </section>
  );
}
