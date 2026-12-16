/** Approved Story Bible and chapter context for the chat and side panel. */

import { useCallback, useEffect, useState } from "react";

import { describeError, fetchChatContext, type ChatContext } from "../services/client.ts";

export interface NovelContextState {
  context: ChatContext | null;
  problem: string | null;
  loading: boolean;
  refresh: () => Promise<void>;
}

interface ContextSnapshot {
  projectId: string | null;
  context: ChatContext | null;
  problem: string | null;
  loading: boolean;
}

export function useNovelContext(
  projectId: string | null,
  refreshKey: string,
): NovelContextState {
  const [snapshot, setSnapshot] = useState<ContextSnapshot>({
    projectId: null,
    context: null,
    problem: null,
    loading: false,
  });

  useEffect(() => {
    if (!projectId) return;
    let cancelled = false;
    fetchChatContext()
      .then((result) => {
        if (!cancelled) {
          setSnapshot({ projectId, context: result, problem: null, loading: false });
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setSnapshot({
            projectId,
            context: null,
            problem: describeError(error),
            loading: false,
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, refreshKey]);

  const refresh = useCallback(async () => {
    if (!projectId) return;
    try {
      const result = await fetchChatContext();
      setSnapshot({ projectId, context: result, problem: null, loading: false });
    } catch (error) {
      setSnapshot({
        projectId,
        context: null,
        problem: describeError(error),
        loading: false,
      });
    }
  }, [projectId]);

  const current = snapshot.projectId === projectId;
  return {
    context: current ? snapshot.context : null,
    problem: current ? snapshot.problem : null,
    loading: projectId !== null && !current,
    refresh,
  };
}
