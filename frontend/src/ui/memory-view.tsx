/**
 * Story memory: what the approved chapters have established.
 *
 * Nothing is written here. Only an approved chapter (or an approved editorial
 * review of one) writes memory, so this screen only reads what those approvals
 * stored: chapter summaries, established facts, who knows what, what has
 * happened, open questions and clue status. The impact check lists the stored
 * items that mention a fact, a name or a question the author is changing.
 */

import { useState, type FormEvent } from "react";

import { useMemoryWorkflow } from "../hooks/use-workflow.ts";
import {
  checkMemoryImpact,
  type ImpactHit,
  type MemoryOverview,
} from "../services/client.ts";
import { Panel } from "./panel.tsx";

function countsText(counts: Record<string, number>): string {
  const parts = Object.entries(counts)
    .filter(([, value]) => value > 0)
    .map(([key, value]) => `${value} ${key}`);
  return parts.length > 0 ? parts.join(", ") : "nothing new";
}

function MemoryPanels({ overview }: { overview: MemoryOverview }) {
  const openThreads = overview.threads.filter((thread) => thread.status === "open");
  const resolvedThreads = overview.threads.filter(
    (thread) => thread.status !== "open",
  );
  const activeClues = overview.clues.filter(
    (clue) => clue.resolution_status === "active",
  );
  const empty =
    overview.summaries.length === 0 &&
    overview.facts.length === 0 &&
    overview.events.length === 0 &&
    overview.threads.length === 0;

  return (
    <>
      {empty ? (
        <Panel
          title="No story memory yet"
          description="Memory is written only when you approve a chapter. Approve chapter 1 in Chapter production, and its summary, facts and open questions appear here. The next chapter receives them as context."
          className="panel--wide"
        >
          <p className="muted">
            Rejected and cancelled work is kept apart. It never becomes memory.
          </p>
        </Panel>
      ) : null}

      {overview.summaries.length > 0 ? (
        <Panel title="Chapter summaries" className="panel--wide">
          <ul className="facts">{overview.summaries.map((row) => (
              <li key={row.chapter_number}>
                <span className="facts__label">Chapter {row.chapter_number}</span>{" "}
                <span className="facts__value">{row.summary}</span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.facts.length > 0 ? (
        <Panel title="Established facts" className="panel--wide">
          <ul className="facts">{overview.facts.map((row) => (
              <li key={row.fact_id}>
                <span className="facts__value">
                  {row.subject} {row.predicate} {row.object}
                  {row.source_chapter !== null
                    ? ` (chapter ${row.source_chapter})`
                    : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.knowledge.length > 0 ? (
        <Panel title="Who knows what" className="panel--wide">
          <ul className="facts">{overview.knowledge.map((row) => (
              <li key={row.knowledge_id}>
                <span className="facts__value">
                  {row.character} ({row.knowledge_type}): {row.fact}
                  {row.learned_chapter !== null
                    ? ` (chapter ${row.learned_chapter})`
                    : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.events.length > 0 ? (
        <Panel title="What has happened" className="panel--wide">
          <ul className="facts">{overview.events.map((row) => (
              <li key={row.event_id}>
                <span className="facts__value">
                  {row.title}
                  {row.source_chapter !== null
                    ? ` (chapter ${row.source_chapter})`
                    : ""}
                  {row.story_date ? ` · ${row.story_date}` : ""}
                  {row.location ? ` · ${row.location}` : ""}
                  {row.characters.length > 0
                    ? ` · ${row.characters.join(", ")}`
                    : ""}
                  {row.description ? ` — ${row.description}` : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {openThreads.length > 0 ? (
        <Panel title="Open questions" className="panel--wide">
          <ul className="facts">{openThreads.map((row) => (
              <li key={row.thread_id}>
                <span className="facts__value">
                  {row.title}
                  {row.detail ? `: ${row.detail}` : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {resolvedThreads.length > 0 ? (
        <Panel title="Resolved questions" className="panel--wide">
          <ul className="facts">{resolvedThreads.map((row) => (
              <li key={row.thread_id}>
                <span className="facts__value">
                  {row.title}
                  {row.resolved_chapter !== null
                    ? ` (answered in chapter ${row.resolved_chapter})`
                    : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.clues.length > 0 ? (
        <Panel
          title="Clue ledger"
          description={`${activeClues.length} still active.`}
          className="panel--wide"
        >
          <ul className="facts">{overview.clues.map((row) => (
              <li key={row.clue_id}>
                <span className="facts__value">
                  {row.description} ({row.resolution_status})
                  {row.introduced_chapter !== null
                    ? ` (introduced chapter ${row.introduced_chapter})`
                    : ""}
                  {row.resolved_chapter !== null
                    ? ` (resolved chapter ${row.resolved_chapter})`
                    : ""}
                  {row.is_red_herring ? " (red herring)" : ""}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.updates.length > 0 ? (
        <Panel title="Memory updates" className="panel--wide">
          <ul className="facts">{overview.updates.map((row, index) => (
              <li key={`${row.chapter_number}-${index}`}>
                <span className="facts__value">
                  Chapter {row.chapter_number}: stored {countsText(row.counts)}
                </span>
              </li>
            ))}</ul>
        </Panel>
      ) : null}

      {overview.rejected_counts.cancelled_runs ||
      overview.rejected_counts.dismissed_audits ||
      overview.rejected_chapters.length > 0 ? (
        <Panel
          title="Rejected memory"
          description="Work you did not approve. It is counted here, and never feeds a later chapter."
          className="panel--wide"
        >
          <ul className="facts">{
              <>
                {overview.rejected_chapters.map((row) => (
                  <li key={row.chapter_number}>
                    <span className="facts__value">
                      Chapter {row.chapter_number} ({row.status})
                    </span>
                  </li>
                ))}
                <li>
                  <span className="facts__value">
                    Cancelled runs: {overview.rejected_counts.cancelled_runs ?? 0}
                  </span>
                </li>
                <li>
                  <span className="facts__value">
                    Dismissed audits:{" "}
                    {overview.rejected_counts.dismissed_audits ?? 0}
                  </span>
                </li>
              </>
            }</ul>
        </Panel>
      ) : null}
    </>
  );
}

export function MemoryView({
  projectId,
  projectName,
}: {
  projectId: string;
  projectName: string;
}) {
  const workflow = useMemoryWorkflow(projectId);
  const overview = workflow.overview;
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<ImpactHit[] | null>(null);
  const [checking, setChecking] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const clean = query.trim();
    if (!clean || checking) return;
    setChecking(true);
    setProblem(null);
    try {
      const result = await checkMemoryImpact(clean);
      setHits(result.found);
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "The check failed.");
      setHits(null);
    } finally {
      setChecking(false);
    }
  }

  return (
    <section className="workflow" aria-label="Story memory">
      <header className="chat__header">
        <h1 className="chat__title">Story memory</h1>
        <p className="muted chat__subtitle">{projectName}</p>
      </header>

      <div className="workflow__body">
        {workflow.loading ? (
          <p className="muted" role="status">
            Reading story memory…
          </p>
        ) : null}

        {workflow.problem ? (
          <p className="notice notice--error" role="alert">
            {workflow.problem}
          </p>
        ) : null}

        {overview ? <MemoryPanels overview={overview} /> : null}

        <Panel
          title="Check a change"
          description="Type a fact, a name or a question you plan to change. Novellire lists the stored memory that mentions it."
          className="panel--wide"
        >
          <form className="form" onSubmit={submit}>
            <div className="field">
              <label className="field__label" htmlFor="memory-impact-query">
                Fact, name or question
              </label>
              <input
                id="memory-impact-query"
                className="input"
                type="text"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="For example: the diary"
                required
              />
            </div>
            <div className="panel__actions">
              <button
                type="submit"
                className="button button--primary"
                disabled={checking || !query.trim()}
              >
                {checking ? "Checking…" : "Check impact"}
              </button>
            </div>
          </form>

          {problem ? (
            <p className="notice notice--error" role="alert">
              {problem}
            </p>
          ) : null}

          {hits !== null && hits.length === 0 ? (
            <p className="muted">No stored memory mentions that.</p>
          ) : null}

          {hits !== null && hits.length > 0 ? (
            <ul className="facts">
              {hits.map((hit, index) => (
                <li key={`${hit.kind}-${hit.title}-${index}`}>
                  <span className="facts__label">{hit.kind}</span>{" "}
                  <span className="facts__value">
                    {hit.title} — {hit.detail}
                  </span>
                </li>
              ))}
            </ul>
          ) : null}
        </Panel>
      </div>
    </section>
  );
}
