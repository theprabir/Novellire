import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import * as api from "./services/client";

const HEALTH: api.HealthResponse = {
  status: "ok",
  app_version: "0.1.0",
  api_version: "1",
  environment: "test",
  uptime_seconds: 125,
  server_time: "2026-01-01T12:00:00Z",
  components: [{ name: "data_directory", state: "ok", detail: "not created yet" }],
};

const INFO: api.ApiInfoResponse = {
  name: "Novellire",
  version: "0.1.0",
  api_version: "1",
  implementation_status: {
    health: "available",
    application_info: "available",
    projects: "under_development",
  },
};

describe("App shell", () => {
  beforeEach(() => {
    vi.spyOn(api, "fetchHealth").mockResolvedValue(HEALTH);
    vi.spyOn(api, "fetchInfo").mockResolvedValue(INFO);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a connected service with real values from the backend", async () => {
    render(<App />);

    await waitFor(() => expect(screen.getByText("Connected")).toBeInTheDocument());
    expect(screen.getByText("All checks passed")).toBeInTheDocument();
    expect(screen.getByText("2m 05s")).toBeInTheDocument();
    expect(screen.getByText("Application data folder")).toBeInTheDocument();
    expect(screen.getByText(/Novellire will create this folder/)).toBeInTheDocument();
  });

  it("never presents unfinished features as available", async () => {
    render(<App />);

    const featureList = await screen.findByRole("list", { name: /feature availability/i });
    expect(featureList).toHaveTextContent("Novel projects and workspacesUnder development (Phase 2)");
    expect(screen.getByText(/The writing studio is being built/i)).toBeInTheDocument();
  });

  it("explains an unreachable backend instead of showing fake data", async () => {
    vi.mocked(api.fetchHealth).mockRejectedValue(new api.ApiProblem("Cannot reach Novellire.", "network_error"));
    vi.mocked(api.fetchInfo).mockRejectedValue(new api.ApiProblem("Cannot reach Novellire.", "network_error"));

    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Novellire cannot reach its local service",
    );
    expect(screen.getByText("Status is unavailable until Novellire is reachable.")).toBeInTheDocument();
  });

  it("switches the theme from the toolbar", async () => {
    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: /dark/i }));

    expect(document.documentElement.dataset["theme"]).toBe("dark");
    expect(window.localStorage.getItem("novellire.theme")).toBe("dark");
  });
});
