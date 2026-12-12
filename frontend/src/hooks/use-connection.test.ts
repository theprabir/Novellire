import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useBackendConnection } from "./use-connection";
import * as api from "../services/client";

const HEALTH: api.HealthResponse = {
  status: "ok",
  app_version: "0.1.0",
  api_version: "1",
  environment: "test",
  uptime_seconds: 3,
  server_time: "2026-01-01T00:00:00Z",
  components: [],
};

describe("useBackendConnection", () => {
  beforeEach(() => {
    vi.spyOn(api, "fetchHealth").mockResolvedValue(HEALTH);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("starts in the connecting state", () => {
    const { result } = renderHook(() => useBackendConnection());
    expect(result.current.status).toBe("connecting");
  });

  it("becomes online once the backend answers", async () => {
    const { result } = renderHook(() => useBackendConnection());

    await waitFor(() => expect(result.current.status).toBe("online"));
    expect(result.current.health?.status).toBe("ok");
    expect(result.current.problem).toBeNull();
    expect(result.current.lastCheckedAt).toBeInstanceOf(Date);
  });

  it("reports degraded when the backend reports a warning", async () => {
    vi.mocked(api.fetchHealth).mockResolvedValue({
      ...HEALTH,
      status: "degraded",
      components: [{ name: "data_directory", state: "degraded", detail: "Not writable" }],
    });

    const { result } = renderHook(() => useBackendConnection());

    await waitFor(() => expect(result.current.status).toBe("degraded"));
    expect(result.current.health?.components[0]?.detail).toBe("Not writable");
    expect(result.current.problem).toBeNull();
  });

  it("goes offline with an explanation when the backend is unreachable", async () => {
    vi.mocked(api.fetchHealth).mockRejectedValue(
      new api.ApiProblem(
        "Cannot reach Novellire. Check that it is still running in the terminal.",
        "network_error",
      ),
    );

    const { result } = renderHook(() => useBackendConnection());

    await waitFor(() => expect(result.current.status).toBe("offline"));
    expect(result.current.problem).toBe(
      "Cannot reach Novellire. Check that it is still running in the terminal.",
    );
    expect(result.current.health).toBeNull();
  });

  it("refreshes on demand without duplicating the initial request", async () => {
    const { result } = renderHook(() => useBackendConnection());
    await waitFor(() => expect(result.current.status).toBe("online"));
    expect(api.fetchHealth).toHaveBeenCalledTimes(1);

    await act(async () => {
      await result.current.refresh();
    });

    expect(api.fetchHealth).toHaveBeenCalledTimes(2);
  });
});
