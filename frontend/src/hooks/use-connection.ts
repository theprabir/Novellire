/**
 * React hook that tracks the live connection to the Novellire backend.
 *
 * Polling is deliberately light (every 15 seconds, one request at a time) to
 * respect the modest target hardware. All work is cancelled when the
 * component unmounts, so no state is ever set after teardown.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiProblem, fetchHealth, type HealthResponse } from "../services/client";

export type ConnectionStatus = "connecting" | "online" | "offline" | "degraded";

export interface BackendConnection {
  status: ConnectionStatus;
  health: HealthResponse | null;
  problem: string | null;
  lastCheckedAt: Date | null;
  refresh: () => Promise<void>;
}

export const POLL_INTERVAL_MS = 15_000;

export function useBackendConnection(pollIntervalMs: number = POLL_INTERVAL_MS): BackendConnection {
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [lastCheckedAt, setLastCheckedAt] = useState<Date | null>(null);
  const cancelled = useRef(false);
  const inFlight = useRef(false);

  const refresh = useCallback(async () => {
    if (inFlight.current || cancelled.current) return;
    inFlight.current = true;
    let nextStatus: ConnectionStatus;
    let nextHealth: HealthResponse | null = null;
    let nextProblem: string | null = null;
    try {
      nextHealth = await fetchHealth();
      nextStatus = nextHealth.status === "ok" ? "online" : "degraded";
    } catch (error) {
      nextStatus = "offline";
      nextProblem =
        error instanceof ApiProblem
          ? error.message
          : "Novellire could not verify the connection to its backend.";
    } finally {
      inFlight.current = false;
    }

    if (cancelled.current) return;
    setHealth(nextHealth);
    setProblem(nextProblem);
    setStatus(nextStatus);
    setLastCheckedAt(new Date());
  }, []);

  useEffect(() => {
    cancelled.current = false;
    void refresh();

    const timer = setInterval(() => {
      if (!cancelled.current) void refresh();
    }, pollIntervalMs);

    return () => {
      cancelled.current = true;
      clearInterval(timer);
    };
  }, [pollIntervalMs, refresh]);

  return { status, health, problem, lastCheckedAt, refresh };
}
