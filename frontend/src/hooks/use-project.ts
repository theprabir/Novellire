/**
 * React hook that tracks the novel open in this Novellire window.
 *
 * The backend is the only authority here: the hook asks `GET /api/project`
 * and shows exactly what comes back. When no novel is open the backend
 * answers "no active project", which becomes the welcome state.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import {
  ApiProblem,
  closeNovel,
  createNovel,
  fetchProject,
  openNovel,
  type ProjectResponse,
} from "../services/client";

export type ProjectState = "loading" | "none" | "open" | "unavailable";

export interface ProjectSession {
  state: ProjectState;
  project: ProjectResponse | null;
  problem: string | null;
  busy: boolean;
  reload: () => Promise<void>;
  create: (options: {
    folder?: string;
    name?: string;
    minWordCount?: number | null;
    maxWordCount?: number | null;
    minChapterCount?: number | null;
    maxChapterCount?: number | null;
  }) => Promise<void>;
  open: (folder?: string) => Promise<void>;
  close: () => Promise<void>;
}

function describe(error: unknown): string {
  return error instanceof ApiProblem
    ? error.message
    : "Novellire could not read the state of your novel.";
}

export function useProject(): ProjectSession {
  const [state, setState] = useState<ProjectState>("loading");
  const [project, setProject] = useState<ProjectResponse | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cancelled = useRef(false);

  const load = useCallback(async () => {
    try {
      const result = await fetchProject();
      if (cancelled.current) return;
      setProject(result);
      setState(result ? "open" : "none");
      setProblem(null);
    } catch (error) {
      if (cancelled.current) return;
      setProject(null);
      setState("unavailable");
      setProblem(describe(error));
    }
  }, []);

  useEffect(() => {
    // State is set only after the answer arrives, never during the effect.
    cancelled.current = false;
    const guard = cancelled;
    fetchProject()
      .then((result) => {
        if (guard.current) return;
        setProject(result);
        setState(result ? "open" : "none");
        setProblem(null);
      })
      .catch((error: unknown) => {
        if (guard.current) return;
        setProject(null);
        setState("unavailable");
        setProblem(describe(error));
      });
    return () => {
      cancelled.current = true;
    };
  }, []);

  const run = useCallback(
    async (action: () => Promise<unknown>) => {
      setBusy(true);
      setProblem(null);
      try {
        await action();
        await load();
      } catch (error) {
        if (!cancelled.current) setProblem(describe(error));
      } finally {
        if (!cancelled.current) setBusy(false);
      }
    },
    [load],
  );

  const create = useCallback(
    (options: {
      folder?: string;
      name?: string;
      minWordCount?: number | null;
      maxWordCount?: number | null;
      minChapterCount?: number | null;
      maxChapterCount?: number | null;
    }) => run(() => createNovel(options)),
    [run],
  );

  const open = useCallback((folder?: string) => run(() => openNovel(folder)), [run]);

  const close = useCallback(() => run(() => closeNovel()), [run]);

  return { state, project, problem, busy, reload: load, create, open, close };
}
