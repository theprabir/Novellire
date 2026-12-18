/**
 * Chapter production: from the approved plot plan to one approved chapter.
 *
 * One run writes one chapter. It builds the story context, writes a detailed
 * outline, waits for the author's outline approval, writes the draft, then
 * waits for the author's chapter approval. Only approval saves the chapter.
 */

import { useState, type FormEvent } from "react";

import { useChapterWorkflow } from "../hooks/use-workflow.ts";
import type { ChapterRecord } from "../services/client.ts";
import { MarkdownText } from "./markdown.tsx";
import { Panel } from "./panel.tsx";
import {
  ApprovalPanel,
  RevisionsPanel,
  RunPanel,
  StepPanels,
  valueOf,
} from "./run-panels.tsx";

function ApprovedChapter({ chapter }: { chapter: ChapterRecord }) {
  const draftCount = chapter.drafts.length;
  return (
    <Panel
      title={`Chapter ${chapter.chapter_number}${chapter.title ? `: ${chapter.title}` : ""}`}
      className="panel--approved panel--wide"
    >
      <p className="muted">
        Approved chapter. {chapter.word_count} words
        {draftCount > 0 ? ` · ${draftCount} draft${draftCount === 1 ? "" : "s"} saved.` : "."}
      </p>
      {chapter.approved_content ? <MarkdownText text={chapter.approved_content} /> : null}
    </Panel>
  );
}

interface StartFormProps {
  idPrefix: string;
  showTarget: boolean;
  plannedNumbers: string[];
  busy: boolean;
  number: string;
  target: string;
  onNumberChange: (value: string) => void;
  onTargetChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
}

function StartChapterForm({
  idPrefix,
  showTarget,
  plannedNumbers,
  busy,
  number,
  target,
  onNumberChange,
  onTargetChange,
  onSubmit,
}: StartFormProps) {
  return (
    <form className="form" onSubmit={onSubmit}>
      <div className="field">
        <label className="field__label" htmlFor={`${idPrefix}-number`}>
          Chapter number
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
        {plannedNumbers.length > 0 ? (
          <p className="muted">Planned chapters: {plannedNumbers.join(", ")}</p>
        ) : null}
      </div>
      {showTarget ? (
        <div className="field">
          <label className="field__label" htmlFor={`${idPrefix}-target`}>
            Target words (optional)
          </label>
          <input
            id={`${idPrefix}-target`}
            className="input"
            type="number"
            min={100}
            value={target}
            onChange={(event) => onTargetChange(event.target.value)}
          />
        </div>
      ) : null}
      <div className="panel__actions">
        <button
          type="submit"
          className="button button--primary"
          disabled={busy || !number.trim()}
        >
          {busy ? "Starting…" : "Start this chapter"}
        </button>
      </div>
    </form>
  );
}

export function ChapterView({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const workflow = useChapterWorkflow(projectId);
  const run = workflow.overview?.run ?? null;
  const plot = workflow.overview?.plot ?? null;
  const chapters = workflow.overview?.chapters ?? [];
  const waiting = run?.status === "waiting_author" ? run.current_step : null;
  const plannedNumbers = (plot?.chapters ?? [])
    .map((entry) => valueOf(entry, "chapter_number"))
    .filter(Boolean)
    .map(String);
  const [number, setNumber] = useState("");
  const [target, setTarget] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const parsed = Number.parseInt(number, 10);
    if (!Number.isInteger(parsed) || parsed < 1) return;
    const words = Number.parseInt(target, 10);
    void workflow.start(parsed, Number.isInteger(words) && words > 0 ? words : null);
  }

  const startForm = (idPrefix: string, showTarget: boolean) => (
    <StartChapterForm
      idPrefix={idPrefix}
      showTarget={showTarget}
      plannedNumbers={showTarget ? plannedNumbers : []}
      busy={workflow.busy}
      number={number}
      target={target}
      onNumberChange={setNumber}
      onTargetChange={setTarget}
      onSubmit={submit}
    />
  );

  return (
    <section className="workflow" aria-label="Chapter production">
      <header className="chat__header">
        <h1 className="chat__title">Chapter production</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the chapter run…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {!run ? (
          <Panel
            title="Write one chapter"
            description="From the approved plot plan, Novellire builds the story context for one chapter, writes a detailed outline for your approval, then writes the draft. You approve the outline before any prose is written, and approve the chapter before it is saved."
            className="panel--wide"
          >
            {plot ? (
              startForm("chapter", true)
            ) : (
              <p className="muted">
                Approve a plot plan in Plot architecture first. Chapter writing starts from that
                plan.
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

            {run.warning ? (
              <p className="notice notice--warning" role="alert">
                {run.warning}
              </p>
            ) : null}

            {waiting === "outline_approval" ? (
              <ApprovalPanel
                approveLabel="Approve detailed outline"
                description="Nothing is written as prose until you approve this outline. Read the context and the detailed outline below first."
                changeId="chapter-outline-change"
                busy={workflow.busy}
                onApprove={() => void workflow.approveOutline()}
                onRevise={(note) => void workflow.revise(note)}
              />
            ) : null}

            {waiting === "approval" ? (
              <ApprovalPanel
                approveLabel="Approve chapter"
                description="Nothing is saved as canon until you approve the chapter. Read the draft below first."
                changeId="chapter-change"
                busy={workflow.busy}
                onApprove={() => void workflow.approve()}
                onRevise={(note) => void workflow.revise(note)}
              />
            ) : null}

            {run.status !== "completed" ? (
              <StepPanels
                run={run}
                steps={run.steps.filter(
                  (step) =>
                    step.output || step.status === "running" || step.status === "failed",
                )}
                activeKey={
                  waiting === "outline_approval"
                    ? "chapter_outline"
                    : waiting === "approval"
                      ? "chapter_draft"
                      : null
                }
                onRegenerate={(stepKey) => void workflow.regenerate(stepKey)}
                regenerateBusy={workflow.busy}
              />
            ) : null}
          </>
        ) : null}

        {chapters
          .filter((chapter) => chapter.is_approved)
          .map((chapter) => (
            <ApprovedChapter key={chapter.chapter_id} chapter={chapter} />
          ))}

        {run && run.status === "completed" ? (
          <Panel title="Write another chapter" className="panel--wide">
            <p className="muted">
              The approved chapter above is saved. Choose the next chapter number to write it
              from the same approved plot plan.
            </p>
            {startForm("chapter-number-again", false)}
          </Panel>
        ) : null}
      </div>
    </section>
  );
}
