import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiProblem, fetchHealth, fetchInfo } from "./client";

const HEALTH_PAYLOAD = {
  status: "ok",
  app_version: "0.1.0",
  api_version: "1",
  environment: "test",
  uptime_seconds: 12.5,
  server_time: "2026-01-01T00:00:00Z",
  components: [{ name: "data_directory", state: "ok", detail: "Ready" }],
};

const INFO_PAYLOAD = {
  name: "Novellire",
  version: "0.1.0",
  api_version: "1",
  implementation_status: { health: "available", projects: "under_development" },
};

function jsonResponse(payload: unknown, status = 200): Response {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  const fetchMock = vi.fn();

  beforeEach(() => {
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    fetchMock.mockReset();
  });

  it("requests the health endpoint and returns the parsed payload", async () => {
    fetchMock.mockResolvedValue(jsonResponse(HEALTH_PAYLOAD));

    const health = await fetchHealth();

    const [url, init] = fetchMock.mock.calls[0] ?? [];
    expect(String(url)).toBe("/api/health");
    expect(init?.method).toBe("GET");
    expect(init?.headers).toMatchObject({ Accept: "application/json" });
    expect(health.status).toBe("ok");
    expect(health.app_version).toBe("0.1.0");
    expect(health.components[0]).toEqual({
      name: "data_directory",
      state: "ok",
      detail: "Ready",
    });
  });

  it("requests application information", async () => {
    fetchMock.mockResolvedValue(jsonResponse(INFO_PAYLOAD));

    const info = await fetchInfo();

    expect(String(fetchMock.mock.calls[0]?.[0])).toBe("/api/info");
    expect(info.implementation_status.projects).toBe("under_development");
  });

  it("explains a network failure in plain language", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));

    await expect(fetchHealth()).rejects.toBeInstanceOf(ApiProblem);
    await expect(fetchHealth()).rejects.toMatchObject({ code: "network_error" });
  });

  it("uses the backend's own message for a structured error", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ error: { code: "internal_error", message: "Something went wrong." } }, 500),
    );

    await expect(fetchInfo()).rejects.toMatchObject({
      code: "internal_error",
      message: "Something went wrong.",
      status: 500,
    });
  });

  it("reports a timeout when the request is aborted", async () => {
    fetchMock.mockRejectedValue(new DOMException("Aborted", "AbortError"));

    await expect(fetchHealth()).rejects.toMatchObject({ code: "timeout" });
  });

  it("reports an unreadable success response instead of returning junk", async () => {
    fetchMock.mockResolvedValue(
      new Response("<html>not json</html>", {
        status: 200,
        headers: { "Content-Type": "text/html" },
      }),
    );

    await expect(fetchHealth()).rejects.toBeInstanceOf(ApiProblem);
  });

  it("reports an empty response body instead of returning null", async () => {
    fetchMock.mockResolvedValue(
      new Response("", { status: 200, headers: { "Content-Type": "application/json" } }),
    );

    await expect(fetchHealth()).rejects.toBeInstanceOf(ApiProblem);
  });
});
