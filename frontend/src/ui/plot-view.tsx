/**
 * Plot architecture: from the approved Story Bible to an approved plot plan.
 *
 * The run writes the master plot, the mystery architecture, the story timeline,
 * the character arcs, the chapter outlines and a validation. Only the author's
 * approval saves the plan as canon.
 */

import { usePlotWorkflow } from "../hooks/use-workflow.ts";
import type { PlotPlan } from "../services/client.ts";
import { formatDateTime } from "./format.ts";
import { MarkdownText } from "./markdown.tsx";
import { Panel } from "./panel.tsx";
import {
  ApprovalPanel,
  isDuplicateStepText,
  RevisionsPanel,
  RunPanel,
  StepPanels,
  valueOf,
} from "./run-panels.tsx";

function ApprovedPlot({
  plan,
  showMasterPlot = true,
}: {
  plan: PlotPlan;
  /** Hide the master plot when the open run already shows the same text. */
  showMasterPlot?: boolean;
}) {
  return (
    <Panel title={`Approved plot plan: ${plan.title}`} className="panel--approved panel--wide">
      <p className="muted">
        Approved {formatDateTime(plan.created_at)}. Only this approval saved the plot plan to
        the novel.
      </p>
      {showMasterPlot ? <MarkdownText text={plan.master_plot} /> : null}
      {plan.mystery ? (
        <>
          <h3>Mystery architecture</h3>
          <MarkdownText text={plan.mystery} />
        </>
      ) : null}
      {plan.timeline.length > 0 ? (
        <>
          <h3>Story timeline</h3>
          <ul className="facts">
            {plan.timeline.map((entry) => (
              <li key={valueOf(entry, "title")}>
                <span className="facts__label">
                  {valueOf(entry, "title")}
                  {valueOf(entry, "date") ? ` — ${valueOf(entry, "date")}` : ""}
                </span>
                <span className="facts__value">
                  {valueOf(entry, "description") || valueOf(entry, "characters")}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {plan.arcs.length > 0 ? (
        <>
          <h3>Character arcs</h3>
          <ul className="facts">
            {plan.arcs.map((arc) => (
              <li key={valueOf(arc, "name")}>
                <span className="facts__label">{valueOf(arc, "name")}</span>
                <span className="facts__value">
                  {[valueOf(arc, "start"), valueOf(arc, "turns"), valueOf(arc, "end")]
                    .filter(Boolean)
                    .join(" → ")}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {plan.clues.length > 0 ? (
        <>
          <h3>Clues</h3>
          <ul className="facts">
            {plan.clues.map((clue) => (
              <li key={valueOf(clue, "label")}>
                <span className="facts__label">
                  {valueOf(clue, "label")}
                  {valueOf(clue, "introduced_chapter")
                    ? ` — chapter ${valueOf(clue, "introduced_chapter")}`
                    : ""}
                  {clue.is_red_herring === true ? " — red herring" : ""}
                </span>
                <span className="facts__value">
                  {valueOf(clue, "actual_significance", "description")}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {plan.chapters.length > 0 ? (
        <>
          <h3>Chapter outlines</h3>
          <ul className="facts">
            {plan.chapters.map((chapter) => (
              <li key={valueOf(chapter, "chapter_number")}>
                <span className="facts__label">
                  Chapter {valueOf(chapter, "chapter_number")}
                  {valueOf(chapter, "title") ? `: ${valueOf(chapter, "title")}` : ""}
                </span>
                <span className="facts__value">
                  {valueOf(chapter, "purpose", "conflict", "opening")}
                </span>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {plan.validation ? (
        <>
          <h3>Plot validation</h3>
          <MarkdownText text={plan.validation} />
        </>
      ) : null}
    </Panel>
  );
}

export function PlotView({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const workflow = usePlotWorkflow(projectId);
  const run = workflow.overview?.run ?? null;
  const bible = workflow.overview?.bible ?? null;
  const plan = workflow.overview?.plot ?? null;
  const waiting = run?.status === "waiting_author" ? run.current_step : null;
  // The open run shows its new master plot as a step panel. Hide the previous
  // plan's master plot only when it is the same text, so no text is repeated.
  // The rest of the previously approved plan stays visible.
  const showPreviousMasterPlot = !(
    plan !== null && isDuplicateStepText(run, "master_plot", plan.master_plot)
  );

  return (
    <section className="workflow" aria-label="Plot architecture">
      <header className="chat__header">
        <h1 className="chat__title">Plot architecture</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading the plot run…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {!run && !plan ? (
          <Panel
            title="The master plot, from the Story Bible"
            description="From the approved Story Bible, Novellire writes the master plot, the mystery architecture, the story timeline, the character arcs and the chapter outlines, then validates the plan. You approve it before anything is saved as canon."
            className="panel--wide"
          >
            {bible ? (
              <>
                <p>
                  Approved Story Bible: <strong>{bible.title}</strong>
                </p>
                <div className="panel__actions">
                  <button
                    type="button"
                    className="button button--primary"
                    onClick={() => void workflow.start()}
                    disabled={workflow.busy}
                  >
                    {workflow.busy ? "Starting…" : "Start plot architecture"}
                  </button>
                </div>
              </>
            ) : (
              <p className="muted">
                Approve a Story Bible in Research and Story Bible first. The plot starts from
                that bible.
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
              {run.status === "completed" ? (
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

            <RevisionsPanel
              run={run}
              busy={workflow.busy}
              onRestore={() => void workflow.restore()}
            />

            {waiting === "approval" ? (
              <ApprovalPanel
                approveLabel="Approve plot plan"
                description="Nothing is saved as canon until you approve. Read the plot sections and the validation below first."
                changeId="plot-change"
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
                activeKey={waiting === "approval" ? "master_plot" : null}
                onRegenerate={(stepKey) => void workflow.regenerate(stepKey)}
                regenerateBusy={workflow.busy}
              />
            ) : null}
          </>
        ) : null}

        {plan ? <ApprovedPlot plan={plan} showMasterPlot={showPreviousMasterPlot} /> : null}

        {!run && plan ? (
          <Panel title="Run a new plot" className="panel--wide">
            <p className="muted">
              The approved plot plan above is saved. Starting again plans a new plot from the
              approved Story Bible.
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
