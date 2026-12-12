/**
 * The conversation list of the open novel.
 *
 * The list comes from the backend and is refreshed after every change, so the
 * sidebar always shows what is really stored in the novel.
 */

import { useCallback, useEffect, useState } from "react";

import {
  ApiProblem,
  createConversation,
  deleteConversation,
  listConversations,
  renameConversation,
  type ConversationSummary,
} from "../services/client.ts";

export interface ConversationList {
  items: ConversationSummary[];
  loading: boolean;
  problem: string | null;
  refresh: () => Promise<void>;
  create: () => Promise<ConversationSummary | null>;
  rename: (conversationId: string, title: string) => Promise<void>;
  remove: (conversationId: string) => Promise<void>;
}

function describe(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "Novellire could not load your conversations.";
}

export function useConversations(projectId: string | null): ConversationList {
  const [items, setItems] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(projectId !== null);
  const [problem, setProblem] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!projectId) {
      setItems([]);
      return;
    }
    try {
      setItems(await listConversations());
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    if (!projectId) return;
    // State changes only after the answer arrives.
    let cancelled = false;
    listConversations()
      .then((result) => {
        if (!cancelled) {
          setItems(result);
          setProblem(null);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setProblem(describe(error));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId]);

  const create = useCallback(async () => {
    try {
      const created = await createConversation();
      setItems((current) => [created, ...current]);
      setProblem(null);
      return created;
    } catch (error) {
      setProblem(describe(error));
      return null;
    }
  }, []);

  const rename = useCallback(async (conversationId: string, title: string) => {
    try {
      const updated = await renameConversation(conversationId, title);
      setItems((current) =>
        current.map((item) => (item.conversation_id === conversationId ? updated : item)),
      );
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    }
  }, []);

  const remove = useCallback(async (conversationId: string) => {
    try {
      await deleteConversation(conversationId);
      setItems((current) => current.filter((item) => item.conversation_id !== conversationId));
      setProblem(null);
    } catch (error) {
      setProblem(describe(error));
    }
  }, []);

  return { items, loading, problem, refresh, create, rename, remove };
}
