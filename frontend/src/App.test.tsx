import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import * as api from "./services/client";

const HEALTH: api.HealthResponse = {
  status: "ok",
  app_version: "0.3.2",
  api_version: "1",
  environment: "test",
  uptime_seconds: 125,
  server_time: "2026-01-01T12:00:00Z",
  components: [{ name: "data_directory", state: "ok", detail: "not created yet" }],
};

const INFO: api.ApiInfoResponse = {
  name: "Novellire",
  version: "0.3.2",
  api_version: "1",
  implementation_status: {
    health: "available",
    backup: "available",
    import_export: "available",
    conversations: "under_development",
  },
};

const PROJECT: api.ProjectResponse = {
  project: {
    id: "9f2c1d4e-aaaa-bbbb-cccc-1234567890ab",
    name: "The Silent Witness",
    folder: "TheSilentWitness",
    created_at: "2026-01-01T10:00:00Z",
    last_opened_at: "2026-01-02T09:00:00Z",
    last_modified_at: null,
    format_version: 1,
    opened_at: "2026-01-02T09:00:00Z",
  },
  layout: {
    internal: ".novellire",
    database: ".novellire/project.db",
    settings: ".novellire/settings.json",
    documents: ["StoryBible", "Chapters"],
  },
  settings: { settings_version: 1, editor_notes: null },
};

const EMPTY_FOLDER: api.ProjectFolderInspection = {
  path: "D:\\MyNovels\\NewNovel",
  folder: "NewNovel",
  exists: true,
  is_empty: true,
  is_project: false,
  name: null,
  problem: null,
  locked: false,
  locked_by: null,
};

const EXISTING_FOLDER: api.ProjectFolderInspection = {
  ...EMPTY_FOLDER,
  path: "D:\\MyNovels\\TheSilentWitness",
  folder: "TheSilentWitness",
  is_empty: false,
  is_project: true,
  name: "The Silent Witness",
};

const BACKUP: api.BackupSummary = {
  backup_id: "backup-1",
  backup_type: "manual",
  file: ".novellire/backups/backup_20260101T120000Z_manual.zip",
  size_bytes: 2048,
  status: "verified",
  created_at: "2026-01-01T12:00:00Z",
  exists: true,
};

describe("App shell", () => {
  beforeEach(() => {
    vi.spyOn(api, "fetchHealth").mockResolvedValue(HEALTH);
    vi.spyOn(api, "fetchInfo").mockResolvedValue(INFO);
    vi.spyOn(api, "fetchProject").mockResolvedValue(null);
    vi.spyOn(api, "inspectFolder").mockResolvedValue(EMPTY_FOLDER);
    vi.spyOn(api, "listBackups").mockResolvedValue([]);
    vi.spyOn(api, "createNovel").mockResolvedValue(PROJECT);
    vi.spyOn(api, "openNovel").mockResolvedValue(PROJECT);
    vi.spyOn(api, "closeNovel").mockResolvedValue(undefined);
    vi.spyOn(api, "createBackup").mockResolvedValue({
      backup_type: "manual",
      file: BACKUP.file,
      size_bytes: 2048,
      files: 12,
      status: "verified",
      created_at: BACKUP.created_at,
    });
    vi.spyOn(api, "restoreBackup").mockResolvedValue({
      backup_id: BACKUP.backup_id,
      restored_files: 12,
      database_restored: true,
      pre_restore_backup: ".novellire/backups/backup_pre.zip",
    });
    vi.spyOn(api, "exportNovel").mockResolvedValue({
      job_id: "job-1",
      output_path: ".novellire/exports/novel-9f2c1d4e.zip",
      size_bytes: 4096,
      files: 12,
      format: "archive",
    });
    vi.spyOn(api, "importNovel").mockResolvedValue(PROJECT);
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

  it("offers to create a novel when none is open", async () => {
    render(<App />);

    expect(await screen.findByText("Start or open a novel")).toBeInTheDocument();
    expect(await screen.findByText(/This folder is empty/)).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Create novel here" })).toBeEnabled(),
    );
    expect(screen.getByRole("button", { name: "Open this novel" })).toBeDisabled();
  });

  it("creates a novel from the welcome panel and then shows it", async () => {
    vi.mocked(api.fetchProject).mockResolvedValueOnce(null).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Create novel here" }));

    await waitFor(() => expect(api.createNovel).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("heading", { name: "The Silent Witness" })).toBeInTheDocument();
    expect(screen.getByText("StoryBible")).toBeInTheDocument();
  });

  it("opens the novel found in the folder", async () => {
    vi.mocked(api.inspectFolder).mockResolvedValue(EXISTING_FOLDER);
    vi.mocked(api.fetchProject).mockResolvedValueOnce(null).mockResolvedValue(PROJECT);

    render(<App />);

    const open = await screen.findByRole("button", { name: "Open this novel" });
    expect(await screen.findByText(/This folder holds the novel/)).toBeInTheDocument();
    await waitFor(() => expect(open).toBeEnabled());
    await userEvent.click(open);

    await waitFor(() => expect(api.openNovel).toHaveBeenCalledTimes(1));
    expect(await screen.findByRole("heading", { name: "The Silent Witness" })).toBeInTheDocument();
  });

  it("never presents unfinished features as available", async () => {
    render(<App />);

    const featureList = await screen.findByRole("list", { name: /feature availability/i });
    expect(featureList).toHaveTextContent("Backups and restoreAvailable");
    expect(featureList).toHaveTextContent("Conversations and chat historyUnder development (Phase 4)");
    expect(screen.getByText(/Conversations are being built/i)).toBeInTheDocument();
  });

  it("creates a backup of the open novel", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Back up now" }));

    await waitFor(() => expect(api.createBackup).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Backup created/)).toBeInTheDocument();
  });

  it("restores a backup only after the author confirms", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.listBackups).mockResolvedValue([BACKUP]);
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Restore" }));
    expect(confirm).toHaveBeenCalled();
    expect(api.restoreBackup).not.toHaveBeenCalled();

    confirm.mockReturnValue(true);
    await userEvent.click(screen.getByRole("button", { name: "Restore" }));

    await waitFor(() => expect(api.restoreBackup).toHaveBeenCalledWith("backup-1"));
    expect(await screen.findByText(/Backup restored/)).toBeInTheDocument();
  });

  it("exports the open novel and imports an archive", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Export novel" }));
    await waitFor(() => expect(api.exportNovel).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/Export written to/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Archive file"), "D:\\copy.zip");
    await userEvent.type(
      screen.getByLabelText("Empty folder for the imported novel"),
      "D:\\MyNovels\\Copy",
    );
    await userEvent.click(screen.getByRole("button", { name: "Import novel" }));

    await waitFor(() =>
      expect(api.importNovel).toHaveBeenCalledWith({
        archive: "D:\\copy.zip",
        folder: "D:\\MyNovels\\Copy",
      }),
    );
    expect(await screen.findByText(/Imported “The Silent Witness”/)).toBeInTheDocument();
  });

  it("explains an unreachable backend instead of showing fake data", async () => {
    vi.mocked(api.fetchHealth).mockRejectedValue(
      new api.ApiProblem("Cannot reach Novellire.", "network_error"),
    );
    vi.mocked(api.fetchInfo).mockRejectedValue(
      new api.ApiProblem("Cannot reach Novellire.", "network_error"),
    );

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
