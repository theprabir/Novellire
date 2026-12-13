import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "./App";
import * as api from "./services/client";

const HEALTH: api.HealthResponse = {
  status: "ok",
  app_version: "0.4.0",
  api_version: "1",
  environment: "test",
  uptime_seconds: 125,
  server_time: "2026-01-01T12:00:00Z",
  components: [{ name: "data_directory", state: "ok", detail: "not created yet" }],
};

const INFO: api.ApiInfoResponse = {
  name: "Novellire",
  version: "0.4.0",
  api_version: "1",
  implementation_status: {
    health: "available",
    conversations: "available",
    providers: "under_development",
    manuscript_export: "under_development",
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

const CONVERSATION: api.ConversationSummary = {
  conversation_id: "conv-1",
  title: "Chapter one ideas",
  created_at: "2026-01-01T12:00:00Z",
  updated_at: "2026-01-01T12:05:00Z",
  is_archived: false,
};

function message(
  id: string,
  role: "user" | "assistant",
  content: string,
): api.ChatMessage {
  return {
    message_id: id,
    role,
    content,
    created_at: "2026-01-01T12:00:00Z",
    attachments: [],
  };
}

const PROVIDER: api.ProviderSettings = {
  base_url: "http://127.0.0.1:11434/v1",
  model: "test-model",
  temperature: 0.7,
  max_output_tokens: 2048,
  timeout_seconds: 120,
  has_api_key: false,
  configured: true,
};

function mockAnswer(text: string) {
  const userMessage = message("m1", "user", "Hello");
  const answerMessage = message("m2", "assistant", text);
  vi.spyOn(api, "streamAssistantReply").mockImplementation(async function* () {
    yield { type: "user", message: userMessage };
    for (const piece of text.split(" ")) {
      yield { type: "delta", text: `${piece} ` };
    }
    yield { type: "done", message: answerMessage };
  });
  vi.mocked(api.fetchConversation).mockResolvedValue({
    conversation: CONVERSATION,
    messages: [userMessage, answerMessage],
  });
}

describe("App shell", () => {
  beforeEach(() => {
    vi.spyOn(api, "fetchHealth").mockResolvedValue(HEALTH);
    vi.spyOn(api, "fetchInfo").mockResolvedValue(INFO);
    vi.spyOn(api, "fetchProject").mockResolvedValue(null);
    vi.spyOn(api, "inspectFolder").mockResolvedValue(EMPTY_FOLDER);
    vi.spyOn(api, "createNovel").mockResolvedValue(PROJECT);
    vi.spyOn(api, "openNovel").mockResolvedValue(PROJECT);
    vi.spyOn(api, "closeNovel").mockResolvedValue(undefined);
    vi.spyOn(api, "listBackups").mockResolvedValue([]);
    vi.spyOn(api, "createBackup").mockResolvedValue({
      backup_type: "manual",
      file: ".novellire/backups/backup_1.zip",
      size_bytes: 2048,
      files: 12,
      status: "verified",
      created_at: "2026-01-01T12:00:00Z",
    });
    vi.spyOn(api, "restoreBackup").mockResolvedValue({
      backup_id: "backup-1",
      restored_files: 12,
      database_restored: true,
      pre_restore_backup: ".novellire/backups/backup_pre.zip",
    });
    vi.spyOn(api, "exportNovel").mockResolvedValue({
      job_id: "job-1",
      output_path: ".novellire/exports/novel.zip",
      size_bytes: 4096,
      files: 12,
      format: "archive",
    });
    vi.spyOn(api, "importNovel").mockResolvedValue(PROJECT);

    vi.spyOn(api, "listConversations").mockResolvedValue([]);
    vi.spyOn(api, "createConversation").mockResolvedValue(CONVERSATION);
    vi.spyOn(api, "fetchConversation").mockResolvedValue({
      conversation: CONVERSATION,
      messages: [],
    });
    vi.spyOn(api, "renameConversation").mockResolvedValue({
      ...CONVERSATION,
      title: "New title",
    });
    vi.spyOn(api, "deleteConversation").mockResolvedValue(undefined);
    vi.spyOn(api, "uploadAttachment").mockResolvedValue({
      attachment_id: "att-1",
      filename: "notes.md",
      size_bytes: 20,
      mime_type: "text/markdown",
      created_at: "2026-01-01T12:00:00Z",
    });
    mockAnswer("A quiet answer.");

    vi.spyOn(api, "stopAnswer").mockResolvedValue({ stopping: false });
    vi.spyOn(api, "fetchProviderSettings").mockResolvedValue(PROVIDER);
    vi.spyOn(api, "saveProviderSettings").mockResolvedValue(PROVIDER);
    vi.spyOn(api, "testProvider").mockResolvedValue({
      reachable: true,
      models: ["test-model"],
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows a connected service with real values from the backend", async () => {
    render(<App />);

    await waitFor(() => expect(screen.getByText("Connected")).toBeInTheDocument());
    expect(screen.getByText("All checks passed")).toBeInTheDocument();
    expect(screen.getByText("2m 05s")).toBeInTheDocument();
  });

  it("offers to create a novel when none is open", async () => {
    render(<App />);

    expect(await screen.findByText("Start or open a novel")).toBeInTheDocument();
    expect(await screen.findByText(/This folder is empty/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Open this novel" })).toBeDisabled();
  });

  it("creates a novel from the welcome panel and opens the workspace", async () => {
    vi.mocked(api.fetchProject).mockResolvedValueOnce(null).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Create novel here" }));

    await waitFor(() => expect(api.createNovel).toHaveBeenCalledTimes(1));
    expect((await screen.findAllByText("The Silent Witness")).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "New conversation" })).toBeInTheDocument();
  });

  it("starts a conversation, streams the answer and saves it", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.listConversations)
      .mockResolvedValueOnce([])
      .mockResolvedValue([CONVERSATION]);

    render(<App />);

    await userEvent.type(await screen.findByLabelText("Your message"), "Hello");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    await waitFor(() => expect(api.createConversation).toHaveBeenCalledTimes(1));
    await waitFor(() =>
      expect(api.streamAssistantReply).toHaveBeenCalledWith(
        "conv-1",
        "Hello",
        [],
        expect.any(AbortSignal),
      ),
    );
    expect(await screen.findByText("A quiet answer.")).toBeInTheDocument();
    expect((await screen.findAllByText("Chapter one ideas")).length).toBeGreaterThan(0);
  });

  it("keeps the message and shows the reason when no model is connected", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.listConversations)
      .mockResolvedValueOnce([])
      .mockResolvedValue([CONVERSATION]);
    vi.spyOn(api, "streamAssistantReply").mockImplementation(async function* () {
      yield { type: "user", message: message("m1", "user", "Is anyone there?") };
      yield {
        type: "error",
        message: "No AI model is connected yet. Add a model connection in Settings.",
      };
    });
    vi.mocked(api.fetchConversation).mockResolvedValue({
      conversation: CONVERSATION,
      messages: [message("m1", "user", "Is anyone there?")],
    });

    render(<App />);

    await userEvent.type(await screen.findByLabelText("Your message"), "Is anyone there?");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("No AI model is connected yet");
    expect(await screen.findByText("Is anyone there?")).toBeInTheDocument();
  });

  it("lists stored conversations, opens one and renames it", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.listConversations).mockResolvedValue([CONVERSATION]);
    vi.mocked(api.fetchConversation).mockResolvedValue({
      conversation: CONVERSATION,
      messages: [message("m1", "user", "Earlier thought")],
    });
    vi.spyOn(window, "prompt").mockReturnValue("New title");

    render(<App />);

    expect(await screen.findByText("Earlier thought")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Rename Chapter one ideas" }));

    await waitFor(() =>
      expect(api.renameConversation).toHaveBeenCalledWith("conv-1", "New title"),
    );
  });

  it("stops a running answer and keeps the text that arrived", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.listConversations).mockResolvedValue([CONVERSATION]);
    vi.mocked(api.fetchConversation).mockResolvedValue({
      conversation: CONVERSATION,
      messages: [],
    });
    let release: (() => void) | null = null;
    vi.spyOn(api, "streamAssistantReply").mockImplementation(async function* () {
      yield { type: "user", message: message("m1", "user", "Hello") };
      yield { type: "delta", text: "Half an answer" };
      await new Promise<void>((resolve) => {
        release = resolve;
      });
      yield { type: "stopped", message: message("m2", "assistant", "Half an answer") };
    });
    vi.mocked(api.stopAnswer).mockImplementation(async () => {
      release?.();
      return { stopping: true };
    });

    render(<App />);

    await userEvent.type(await screen.findByLabelText("Your message"), "Hello");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Half an answer")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Stop" }));

    await waitFor(() => expect(api.stopAnswer).toHaveBeenCalledWith("conv-1"));
    expect(
      await screen.findByText(/Answer stopped\. The text so far is saved/),
    ).toBeInTheDocument();
  });

  it("removes the saved API key from the settings view", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchProviderSettings).mockResolvedValue({ ...PROVIDER, has_api_key: true });
    vi.mocked(api.saveProviderSettings).mockResolvedValue({ ...PROVIDER, has_api_key: false });

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.click(await screen.findByRole("button", { name: "Remove saved key" }));

    await waitFor(() =>
      expect(api.saveProviderSettings).toHaveBeenCalledWith({
        base_url: "http://127.0.0.1:11434/v1",
        model: "test-model",
        api_key: "",
      }),
    );
    expect(
      await screen.findByText(/The saved API key was removed/),
    ).toBeInTheDocument();
  });

  it("saves the model connection from the settings view", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.clear(await screen.findByLabelText("Model name"));
    await userEvent.type(screen.getByLabelText("Model name"), "qwen2.5:7b");
    await userEvent.click(screen.getByRole("button", { name: "Save connection" }));

    await waitFor(() =>
      expect(api.saveProviderSettings).toHaveBeenCalledWith({
        base_url: "http://127.0.0.1:11434/v1",
        model: "qwen2.5:7b",
        api_key: undefined,
      }),
    );
    expect(await screen.findByText(/Saved\. The chat now uses this connection/)).toBeInTheDocument();
  });

  it("names unfinished features honestly", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));

    const featureList = await screen.findByRole("list", { name: /feature availability/i });
    expect(featureList).toHaveTextContent("Conversations and chat historyAvailable");
    expect(featureList).toHaveTextContent("AI providers and modelsUnder development (Phase 5)");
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
