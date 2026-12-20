/**
 * A guided workflow run of the open novel.
 *
 * Every step is stored by the backend, so this hook only reads and sends
 * author decisions. While a step runs, it asks the backend again until the run
 * pauses or finishes.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  addResearchNote,
  addResearchSource,
  approveConcept,
  approveOutline,
  cancelWorkflowRun,
  chooseDirection,
  continueBible,
  describeError,
  fetchBibleWorkflow,
  fetchChapterWorkflow,
  fetchCreativeWorkflow,
  fetchEditorialWorkflow,
  fetchMemoryOverview,
  fetchPlotWorkflow,
  fetchPublishingWorkflow,
  fetchResearch,
  regenerateWorkflowStep,
  restoreWorkflowRun,
  retryWorkflowRun,
  reviseConcept,
  startBibleWorkflow,
  startChapterWorkflow,
  startCreativeWorkflow,
  startEditorialWorkflow,
  startPlotWorkflow,
  startPublishingWorkflow,
  type BibleOverview,
  type ChapterOverview,
  type CreativeOverview,
  type EditorialOverview,
  type MemoryOverview,
  type PlotOverview,
  type PublishingOverview,
  type ResearchOverview,
  type StartWorkflowInput,
  type WorkflowRun,
} from "../services/client.ts";

/** How often the screen asks the backend while a step is running. */
const POLL_MS = 1500;

interface RunState<T> {
  data: T | null;
  run: WorkflowRun | null;
  loading: boolean;
  busy: boolean;
  problem: string | null;
  refresh: () => Promise<void>;
  act: (action: () => Promise<unknown>) => Promise<boolean>;
  retry: () => Promise<boolean>;
  cancel: () => Promise<boolean>;
  revise: (note: string) => Promise<boolean>;
  regenerate: (stepKey: string) => Promise<boolean>;
  restore: () => Promise<boolean>;
}

/** Load, poll and act on one workflow. `load` fetches the screen's overview. */
function useRun<T>(
  projectId: string | null,
  load: () => Promise<T>,
  runOf: (data: T | null) => WorkflowRun | null,
): RunState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const inFlight = useRef(false);
  const busyRef = useRef(false);

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      setData(await load());
      setProblem(null);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setLoading(false);
    }
  }, [projectId, load]);

  useEffect(() => {
    void Promise.resolve().then(refresh);
  }, [refresh]);

  const run = runOf(data);
  const working = run !== null && (run.status === "running" || run.active);
  const stepSignature = run ? run.steps.map((step) => step.status).join(",") : "";

  useEffect(() => {
    if (!projectId || !working) return;
    const timer = window.setInterval(() => {
      if (inFlight.current) return;
      inFlight.current = true;
      void refresh().finally(() => {
        inFlight.current = false;
      });
    }, POLL_MS);
    return () => {
      window.clearInterval(timer);
      inFlight.current = false;
    };
  }, [projectId, working, refresh, stepSignature]);

  const act = useCallback(async (action: () => Promise<unknown>): Promise<boolean> => {
    if (busyRef.current) return false;
    busyRef.current = true;
    setBusy(true);
    setProblem(null);
    try {
      await action();
      await refresh();
      return true;
    } catch (error) {
      setProblem(describeError(error));
      return false;
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }, [refresh]);

  const runId = run?.run_id ?? "";

  return {
    data,
    run,
    loading,
    busy,
    problem,
    refresh,
    act,
    retry: () => act(() => retryWorkflowRun(runId)),
    cancel: () => act(() => cancelWorkflowRun(runId)),
    revise: (note) => act(() => reviseConcept(runId, note)),
    regenerate: (stepKey) => act(() => regenerateWorkflowStep(runId, stepKey)),
    restore: () => act(() => restoreWorkflowRun(runId)),
  };
}

export interface CreativeWorkflow extends Omit<RunState<CreativeOverview>, "data"> {
  overview: CreativeOverview | null;
  start: (input: StartWorkflowInput) => Promise<boolean>;
  choose: (direction: string, note: string) => Promise<boolean>;
  approve: (title: string, logline: string) => Promise<boolean>;
}

export function useCreativeWorkflow(projectId: string | null): CreativeWorkflow {
  const state = useRun(projectId, fetchCreativeWorkflow, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";
  return {
    ...state,
    overview: state.data,
    start: (input) => state.act(() => startCreativeWorkflow(input)),
    choose: (direction, note) => state.act(() => chooseDirection(runId, direction, note)),
    approve: (title, logline) =>
      state.act(() => approveConcept(runId, { title, logline })),
  };
}

export interface BibleWorkflow extends Omit<RunState<BibleOverview>, "data"> {
  overview: BibleOverview | null;
  research: ResearchOverview | null;
  start: (note?: string) => Promise<boolean>;
  continueBible: (note: string) => Promise<boolean>;
  approve: () => Promise<boolean>;
  addSource: (input: {
    title: string;
    url: string;
    authors: string;
    source_type: string;
    reliability: string;
    notes: string;
  }) => Promise<boolean>;
  addNote: (input: { topic: string; content: string; sourceId: string }) => Promise<boolean>;
}

/** Research and Story Bible run, with the research lists loaded beside it. */
export function useBibleWorkflow(projectId: string | null): BibleWorkflow {
  const [research, setResearch] = useState<ResearchOverview | null>(null);

  const load = useCallback(async () => {
    const bible = await fetchBibleWorkflow();
    fetchResearch()
      .then(setResearch)
      .catch(() => setResearch(null));
    return bible;
  }, []);

  const state = useRun(projectId, load, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";

  return {
    ...state,
    overview: state.data,
    research: research ?? {
      sources: state.run?.research_sources ?? [],
      notes: state.run?.research_notes ?? [],
      concept: state.data?.concept ?? null,
      bible: state.data?.bible ?? null,
    },
    start: (note = "") => state.act(() => startBibleWorkflow(note)),
    continueBible: (note) => state.act(() => continueBible(runId, note)),
    approve: () => state.act(() => approveConcept(runId, {})),
    addSource: (input) =>
      state.act(() =>
        addResearchSource({
          title: input.title,
          url: input.url.trim() || null,
          authors: input.authors.trim() || null,
          source_type: input.source_type,
          reliability: input.reliability.trim() || null,
          notes: input.notes.trim() || null,
        }),
      ),
    addNote: (input) =>
      state.act(() =>
        addResearchNote({
          run_id: runId || null,
          source_id: input.sourceId || null,
          topic: input.topic,
          content: input.content,
        }),
      ),
  };
}

export interface PlotWorkflow extends Omit<RunState<PlotOverview>, "data"> {
  overview: PlotOverview | null;
  start: (note?: string) => Promise<boolean>;
  approve: () => Promise<boolean>;
}

/** Plot architecture run, from the approved Story Bible. */
export function usePlotWorkflow(projectId: string | null): PlotWorkflow {
  const state = useRun(projectId, fetchPlotWorkflow, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";

  return {
    ...state,
    overview: state.data,
    start: (note = "") => state.act(() => startPlotWorkflow(note)),
    approve: () => state.act(() => approveConcept(runId, {})),
  };
}

export interface EditorialWorkflow extends Omit<RunState<EditorialOverview>, "data"> {
  overview: EditorialOverview | null;
  start: (chapterNumber: number) => Promise<boolean>;
  approve: () => Promise<boolean>;
}

/** Editorial review run, from an approved chapter. */
export function useEditorialWorkflow(projectId: string | null): EditorialWorkflow {
  const state = useRun(projectId, fetchEditorialWorkflow, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";

  return {
    ...state,
    overview: state.data,
    start: (chapterNumber) => state.act(() => startEditorialWorkflow(chapterNumber)),
    approve: () => state.act(() => approveConcept(runId, {})),
  };
}

export interface ChapterWorkflow extends Omit<RunState<ChapterOverview>, "data"> {
  overview: ChapterOverview | null;
  start: (chapterNumber: number, wordCountTarget: number | null) => Promise<boolean>;
  approveOutline: () => Promise<boolean>;
  approve: () => Promise<boolean>;
}

export interface PublishingWorkflow extends Omit<RunState<PublishingOverview>, "data"> {
  overview: PublishingOverview | null;
  start: () => Promise<boolean>;
  approve: () => Promise<boolean>;
}

/** Whole-novel review, from every approved chapter. */
export function usePublishingWorkflow(projectId: string | null): PublishingWorkflow {
  const state = useRun(projectId, fetchPublishingWorkflow, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";

  return {
    ...state,
    overview: state.data,
    start: () => state.act(() => startPublishingWorkflow()),
    approve: () => state.act(() => approveConcept(runId, {})),
  };
}

export interface MemoryWorkflow extends Omit<RunState<MemoryOverview>, "data"> {
  overview: MemoryOverview | null;
}

/** Stored story memory. Approval writes it; this screen only reads it. */
export function useMemoryWorkflow(projectId: string | null): MemoryWorkflow {
  const state = useRun(projectId, fetchMemoryOverview, () => null);

  return {
    ...state,
    overview: state.data,
  };
}

/** Chapter production run, from the approved plot plan. */
export function useChapterWorkflow(projectId: string | null): ChapterWorkflow {
  const state = useRun(projectId, fetchChapterWorkflow, (data) => data?.run ?? null);
  const runId = state.run?.run_id ?? "";

  return {
    ...state,
    overview: state.data,
    start: (chapterNumber, wordCountTarget) =>
      state.act(() => startChapterWorkflow(chapterNumber, wordCountTarget)),
    approveOutline: () => state.act(() => approveOutline(runId)),
    approve: () => state.act(() => approveConcept(runId, {})),
  };
}
