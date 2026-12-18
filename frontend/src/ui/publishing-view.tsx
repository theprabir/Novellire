/**
 * Publishing: the finished novel as a whole, and a book file from it.
 *
 * Two different things stand here, and both keep the old rule: only approval
 * writes canon.
 *
 * The manuscript build reads every approved chapter in order and writes one
 * Word file (or Markdown / plain text) inside the novel. It changes nothing
 * in the novel itself, and every build stays downloadable from the list.
 *
 * The whole-novel review reads the finished novel, the plan, the open
 * questions and the clue ledger, then writes one report. Only approval saves
 * that report. The review never rewrites a chapter: the author's own chapter
 * and editorial approvals stay the only way the text changes.
 */

import { useState } from "react";

import { usePublishingWorkflow } from "../hooks/use-workflow.ts";
import {
  buildManuscript,
  describeError,
  type ManuscriptExport,
  type ManuscriptFormat,
  type PublishingOverview,
} from "../services/client.ts";
import { Panel } from "./panel.tsx";
import { ApprovalPanel, RevisionsPanel, RunPanel, StepPanels } from "./run-panels.tsx";

const FORMAT_LABEL: Record<ManuscriptFormat, string> = {
  docx: "Word (.docx)",
  markdown: "Markdown (.md)",
  txt: "Plain text (.txt)",
};

function formatCount(count: number, singular: string, plural: string): string {
  return `${count} ${count === 1 ? singular : plural}`;
}

function sizeText(bytes: number): string {
  if (bytes < 1024) return `${bytes} bytes`;
  return `${Math.round(bytes / 1024)} KB`;
}

function ExportRow({ item }: { item: ManuscriptExport }) {
  const download = `/api/manuscript/exports/${item.job_id}/download`;
  return (
    <li>
      <span className="facts__label">{FORMAT_LABEL[item.format as ManuscriptFormat] ?? item.format}</span>{" "}
      <span className="facts__value">
        {item.filename} · {sizeText(item.size_bytes)}
        {item.exists ? (
          <>
            {" "}
            ·{" "}
            <a href={download} download={item.filename}>
              Download
            </a>
          </>
        ) : (
          " · file missing"
        )}
      </span>
    </li>
  );
}

interface ManuscriptPanelProps {
  overview: PublishingOverview;
  busy: boolean;
  onBuilt: () => void;
  onProblem: (message: string) => void;
}

function ManuscriptPanel({ overview, busy, onBuilt, onProblem }: ManuscriptPanelProps) {
  const [format, setFormat] = useState<ManuscriptFormat>("docx");
  const [building, setBuilding] = useState(false);
  const count = overview.chapter_count;

  async function build() {
    if (building || count === 0) return;
    setBuilding(true);
    try {
      await buildManuscript(format);
      onBuilt();
    } catch (error) {
      onProblem(describeError(error));
    } finally {
      setBuilding(false);
    }
  }

  return (
    <Panel
      title="Manuscript file"
      description="A title page, a contents list and every approved chapter in order, one chapter per page with page numbers. Building changes nothing in the novel."
      className="panel--wide"
    >
      <div className="field">
        <label className="field__label" htmlFor="publishing-format">
          File format
        </label>
        <select
          id="publishing-format"
          className="input"
          value={format}
          onChange={(event) => setFormat(event.target.value as ManuscriptFormat)}
          disabled={building}
        >
          {(Object.keys(FORMAT_LABEL) as ManuscriptFormat[]).map((key) => (
            <option key={key} value={key}>
              {FORMAT_LABEL[key]}
            </option>
          ))}
        </select>
      </div>
      <div className="panel__actions">
        <button
          type="button"
          className="button button--primary"
          onClick={() => void build()}
          disabled={building || busy || count === 0}
        >
          {building ? "Building…" : "Build manuscript"}
        </button>
      </div>
      {count === 0 ? (
        <p className="muted">
          Approve a chapter in Chapter production first. The manuscript holds only approved
          chapters.
        </p>
      ) : (
        <p className="muted">
          {formatCount(count, "approved chapter", "approved chapters")} · {overview.word_count}{" "}
          words.
        </p>
      )}

      {overview.exports.length > 0 ? (
        <ul className="facts">
          {overview.exports.map((item) => (
            <ExportRow key={item.job_id} item={item} />
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}

export function PublishingView({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const workflow = usePublishingWorkflow(projectId);
  const [buildProblem, setBuildProblem] = useState<string | null>(null);
  const overview = workflow.overview;
  const run = overview?.run ?? null;
  const waiting = run?.status === "waiting_author" ? run.current_step : null;

  const emptyOverview: PublishingOverview = {
    run: null,
    chapters: [],
    chapter_count: 0,
    word_count: 0,
    exports: [],
  };
  const shown = overview ?? emptyOverview;

  return (
    <section className="workflow" aria-label="Publishing">
      <header className="chat__header">
        <h1 className="chat__title">Publishing</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the publishing review…
          </p>
        ) : null}

        {workflow.problem || buildProblem ? (
          <p className="notice notice--error" role="alert">
            {buildProblem ?? workflow.problem}
          </p>
        ) : null}

        <ManuscriptPanel
          overview={shown}
          busy={workflow.busy}
          onBuilt={() => {
            setBuildProblem(null);
            void workflow.refresh();
          }}
          onProblem={setBuildProblem}
        />

        {shown.chapters.length > 0 ? (
          <Panel title="Approved chapters in the manuscript" className="panel--wide">
            <ul className="facts">
              {shown.chapters.map((chapter) => (
                <li key={chapter.chapter_number}>
                  <span className="facts__label">Chapter {chapter.chapter_number}</span>{" "}
                  <span className="facts__value">
                    {chapter.title ?? "no title"} · {chapter.word_count} words
                  </span>
                </li>
              ))}
            </ul>
          </Panel>
        ) : null}

        {!run ? (
          <Panel
            title="Review the whole novel"
            description="From the approved chapters, Novellire reads the whole novel, the plan, the open questions and the clue ledger, then writes one whole-novel report. Nothing changes until you approve it, and approval never rewrites a chapter."
            className="panel--wide"
          >
            <div className="panel__actions">
              <button
                type="button"
                className="button button--primary"
                onClick={() => void workflow.start()}
                disabled={workflow.busy || shown.chapter_count === 0}
              >
                Review the whole novel
              </button>
            </div>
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
                approveLabel="Approve whole-novel review"
                description="Only approval saves the whole-novel report. Read the review below first. Approval never rewrites a chapter."
                changeId="publishing-change"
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
              activeKey={waiting === "approval" ? "whole_novel_review" : null}
              onRegenerate={(stepKey) => void workflow.regenerate(stepKey)}
              regenerateBusy={workflow.busy}
            />

            {run.publishing_counts ? (
              <Panel title="Approved review" className="panel--wide">
                <p className="muted">
                  Saved report covers {run.publishing_counts.chapters ?? 0} approved chapter(s) with{" "}
                  {run.publishing_counts.findings ?? 0} finding(s). The report file is{" "}
                  <code>Reports/whole_novel_review.md</code> inside the novel.
                </p>
              </Panel>
            ) : null}
          </>
        ) : null}
      </div>
    </section>
  );
}
