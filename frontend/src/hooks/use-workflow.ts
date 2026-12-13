/**
 * The creative development run of the open novel.
 *
 * Every step is stored by the backend, so this hook only reads and sends
 * author decisions. While a step runs, it asks the backend again until the run
 * pauses or finishes.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  approveConcept,
  cancelWorkflowRun,
  chooseDirection,
  describeError,
  fetchCreativeWorkflow,
  retryWorkflowRun,
  reviseConcept,
  startCreativeWorkflow,
  type CreativeOverview,
  type StartWorkflowInput,
  type WorkflowRun,
} from "../services/client.ts";

export interface CreativeWorkflow {
  overview: CreativeOverview | null;
  loading: boolean;
  busy: boolean;
  problem: string | null;
  refresh: () => Promise<void>;
  start: (input: StartWorkflowInput) => Promise<boolean>;
  choose: (direction: string, note: string) => Promise<boolean>;
  approve: (title: string, logline: string) => Promise<boolean>;
  revise: (note: string) => Promise<boolean>;
  retry: () => Promise<boolean>;
  cancel: () => Promise<boolean>;
}

/** How often the screen asks the backend while a step is running. */
const POLL_MS = 1500;

export function useCreativeWorkflow(projectId: string | null): CreativeWorkflow {
  const [overview, setOverview] = useState<CreativeOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const inFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      setOverview(await fetchCreativeWorkflow());
      setProblem(null);
    } catch (error) {
      setProblem(describeError(error));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    fetchCreativeWorkflow()
      .then((result) => {
        if (cancelled) return;
        setOverview(result);
        setProblem(null);
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describeError(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const run = overview?.run ?? null;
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

  async function perform(action: () => Promise<WorkflowRun>): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setProblem(null);
    try {
      const result = await action();
      setOverview((current) => ({ run: result, concept: current?.concept ?? null }));
      await refresh();
      return true;
    } catch (error) {
      setProblem(describeError(error));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const runId = run?.run_id ?? "";

  return {
    overview,
    loading,
    busy,
    problem,
    refresh,
    start: (input) => perform(() => startCreativeWorkflow(input)),
    choose: (direction, note) => perform(() => chooseDirection(runId, direction, note)),
    approve: (title, logline) =>
      perform(() => approveConcept(runId, { title, logline })),
    revise: (note) => perform(() => reviseConcept(runId, note)),
    retry: () => perform(() => retryWorkflowRun(runId)),
    cancel: () => perform(() => cancelWorkflowRun(runId)),
  };
}
