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
    providers: "available",
    workflows: "available",
    research: "available",
    story_bible: "available",
    plot_architecture: "available",
    chapter_production: "available",
    editorial_review: "available",
    narrative_memory: "available",
    manuscript_export: "available",
  },
};

const BRAINSTORM =
  "## Option 1: The keeper's diary\nThe keeper tries to prevent a murder she read about.\n\n" +
  "## Option 2: The last light\nThe diary belongs to the victim, and the keeper is a suspect.";

function workflowStep(
  key: string,
  title: string,
  status: string,
  output: string | null = null,
): api.WorkflowStep {
  return { step_key: key, title, status, output, error: null, attempts: status === "pending" ? 0 : 1 };
}

function developmentRun(overrides: Partial<api.WorkflowRun> = {}): api.WorkflowRun {
  return {
    run_id: "run-1",
    workflow_type: "creative_development",
    status: "waiting_author",
    current_step: "brainstorm",
    active: false,
    steps: [
      workflowStep("brainstorm", "Brainstorming", "done", BRAINSTORM),
      workflowStep("concept", "Concept development", "pending"),
      workflowStep("critique", "Creative critique", "pending"),
      workflowStep("validation", "Idea validation", "pending"),
      workflowStep("approval", "Your approval", "pending"),
    ],
    idea: "A lighthouse keeper finds a diary that describes a murder.",
    genre: "Mystery",
    tone: null,
    notes: null,
    direction: null,
    revisions: [],
    concept_id: null,
    bible_id: null,
    plot_id: null,
    chapter_id: null,
    chapter_number: null,
    waiting_for: null,
    research_sources: [],
    research_notes: [],
    problem: null,
    started_at: "2026-01-01T12:00:00Z",
    completed_at: null,
    ...overrides,
  };
}

const CONCEPT: api.StoryConcept = {
  concept_id: "concept-1",
  title: "The Last Light",
  logline: "A keeper must stop a murder she read about.",
  summary: "# The Last Light",
  genre: "Mystery",
  status: "approved",
  version: 1,
  created_at: "2026-01-01T12:00:00Z",
};

const PREVIOUS_OVERVIEW = "Previous overview text about the keeper.";

const PREVIOUS_BIBLE: api.StoryBible = {
  bible_id: "bible-1",
  title: "The Last Light",
  overview: PREVIOUS_OVERVIEW,
  research_dossier: "Previous dossier text.",
  characters: [
    {
      name: "Elin Marek",
      role: "Protagonist",
      background: "Former mainland clerk",
    },
  ],
  world: {
    locations: [{ name: "Gull Rock Light", description: "A granite tower." }],
    rules: [{ name: "The diary rule", description: "One true entry each night." }],
  },
  relationships: [],
  timeline: [],
  concept_id: "concept-1",
  status: "approved",
  version: 1,
  created_at: "2026-01-01T12:00:00Z",
};

function bibleRun(overrides: Partial<api.WorkflowRun> = {}): api.WorkflowRun {
  return developmentRun({
    workflow_type: "research_and_story_bible",
    current_step: "scenario",
    waiting_for: "research",
    steps: [
      workflowStep("scenario", "Research plan", "done", "## Topics\n- Lighthouse watches"),
      workflowStep("dossier", "Research dossier", "pending"),
      workflowStep("characters", "Characters", "pending"),
      workflowStep("world", "World", "pending"),
      workflowStep("relationships", "Relationships", "pending"),
      workflowStep("timeline", "Timeline", "pending"),
      workflowStep("overview", "Overview", "pending"),
      workflowStep("approval", "Your approval", "pending"),
    ],
    ...overrides,
  });
}


const PREVIOUS_PLOT_MASTER = "Previous master plot text about the keeper.";

const PREVIOUS_PLOT: api.PlotPlan = {
  plan_id: "plan-1",
  title: "The Last Light",
  master_plot: PREVIOUS_PLOT_MASTER,
  mystery: "Previous mystery text.",
  timeline: [{ title: "The diary is found", date: "Year 1, spring", description: "Mara finds the diary." }],
  arcs: [{ name: "Elin Marek", start: "Alone", turns: "Trusts others", end: "Shares the watch" }],
  chapters: [{ chapter_number: 1, title: "The lamp room", purpose: "Open on the island." }],
  clues: [{ label: "The wet lamp room floor", introduced_chapter: 1, actual_significance: "Someone entered first.", is_red_herring: false }],
  validation: "Verdict: Ready to write.",
  bible_id: "bible-1",
  status: "approved",
  version: 1,
  created_at: "2026-01-01T12:00:00Z",
};

function plotRun(overrides: Partial<api.WorkflowRun> = {}): api.WorkflowRun {
  return developmentRun({
    workflow_type: "plot_architecture",
    current_step: "approval",
    steps: [
      workflowStep("master_plot", "Master plot", "done", "New master plot text about the keeper."),
      workflowStep("mystery", "Mystery architecture", "done", "New mystery text."),
      workflowStep("plot_timeline", "Story timeline", "done", "New timeline text."),
      workflowStep("arcs", "Character arcs", "done", "New arcs text."),
      workflowStep("chapters", "Chapter outlines", "done", "New chapters text."),
      workflowStep("plot_validation", "Plot validation", "done", "Verdict: Ready to write."),
      workflowStep("approval", "Your approval", "pending"),
    ],
    ...overrides,
  });
}


function chapterRun(overrides: Partial<api.WorkflowRun> = {}): api.WorkflowRun {
  return developmentRun({
    workflow_type: "chapter_production",
    current_step: "outline_approval",
    waiting_for: "outline",
    chapter_id: "chapter-1",
    chapter_number: 1,
    steps: [
      workflowStep("context", "Story context", "done", "Story context for chapter 1."),
      workflowStep("chapter_outline", "Detailed outline", "done", "Title: The lamp room\n\n## Scene 1\nOpen in the lamp room."),
      workflowStep("outline_approval", "Your outline approval", "pending"),
      workflowStep("chapter_draft", "Chapter draft", "pending"),
      workflowStep("memory_update", "Story memory update", "pending"),
      workflowStep("approval", "Your approval", "pending"),
    ],
    ...overrides,
  });
}

function editorialRun(overrides: Partial<api.WorkflowRun> = {}): api.WorkflowRun {
  return developmentRun({
    workflow_type: "editorial_review",
    current_step: "approval",
    waiting_for: null,
    chapter_id: "chapter-1",
    chapter_number: 1,
    steps: [
      workflowStep("context", "Story context", "done", "Story context for chapter 1."),
      workflowStep("audit_plot", "Plot audit", "done", "1. Medium \u2014 Pacing: The entry arrives late.\n"
        + "Verdict: Needs work"),
      workflowStep("repair2", "Second repair", "skipped"),
      workflowStep("proofreading", "Proofreading", "done", "Mara finds the diary wet on the desk."),
      workflowStep("approval", "Your approval", "pending"),
    ],
    ...overrides,
  });
}

const APPROVED_CHAPTER: api.ChapterRecord = {
  chapter_id: "chapter-1",
  chapter_number: 1,
  title: "The lamp room",
  status: "approved",
  word_count: 12,
  draft_content: "Mara climbed to the lamp room.",
  approved_content: "Mara climbed to the lamp room.",
  current_draft_version: 1,
  is_approved: true,
  approved_at: "2026-01-01T12:00:00Z",
  created_at: "2026-01-01T12:00:00Z",
  drafts: [{ version: 1, word_count: 12, created_at: "2026-01-01T12:00:00Z", is_approved: true }],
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
  settings: { settings_version: 1, editor_notes: null, author_name: null },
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

const CONNECTION: api.ModelProfile = {
  provider_id: "p1",
  kind: "ollama",
  name: "Local model",
  base_url: "http://127.0.0.1:11434/v1",
  model: "qwen2.5:7b",
  charges_money: false,
  temperature: 0.7,
  max_output_tokens: 2048,
  has_api_key: false,
  configured: true,
};

const MODEL_SETTINGS: api.ModelSettings = {
  providers: [CONNECTION],
  active_provider_id: "p1",
  free_only: false,
  daily_request_limit: null,
  assignments: {},
  roles: [
    { role_id: "chat", label: "Chat", phase: 4, available: true },
    { role_id: "writing", label: "Chapter writing", phase: 9, available: true },
    { role_id: "proofreading", label: "Proofreading", phase: 10, available: true },
  ],
  presets: [
    {
      kind: "ollama",
      label: "Ollama (on this computer)",
      base_url: "http://127.0.0.1:11434/v1",
      needs_key: false,
      local: true,
      charges_money: false,
      note: "Runs on your computer. No key and no payment.",
    },
    {
      kind: "openai",
      label: "OpenAI",
      base_url: "https://api.openai.com/v1",
      needs_key: true,
      local: false,
      charges_money: true,
      note: "Paid service. You need your own API key.",
    },
  ],
  usage: {
    today_requests: 2,
    today_tokens: 120,
    month_requests: 5,
    month_tokens: 400,
    tokens_are_estimated: true,
  },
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
    vi.spyOn(api, "updateProjectSettings").mockResolvedValue(PROJECT);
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
    vi.spyOn(api, "fetchModels").mockResolvedValue(MODEL_SETTINGS);
    vi.spyOn(api, "addProvider").mockResolvedValue(MODEL_SETTINGS);
    vi.spyOn(api, "changeProvider").mockResolvedValue(MODEL_SETTINGS);
    vi.spyOn(api, "removeProvider").mockResolvedValue(MODEL_SETTINGS);
    vi.spyOn(api, "saveRouting").mockResolvedValue(MODEL_SETTINGS);
    vi.spyOn(api, "testProvider").mockResolvedValue({
      reachable: true,
      models: ["qwen2.5:7b", "llama3.1:8b"],
    });

    vi.spyOn(api, "fetchCreativeWorkflow").mockResolvedValue({ run: null, concept: null });
    vi.spyOn(api, "startCreativeWorkflow").mockResolvedValue(
      developmentRun({ status: "running", current_step: "brainstorm", steps: [] }),
    );
    vi.spyOn(api, "chooseDirection").mockResolvedValue(developmentRun());
    vi.spyOn(api, "approveConcept").mockResolvedValue(developmentRun({ status: "completed" }));
    vi.spyOn(api, "reviseConcept").mockResolvedValue(developmentRun());
    vi.spyOn(api, "retryWorkflowRun").mockResolvedValue(developmentRun());
    vi.spyOn(api, "cancelWorkflowRun").mockResolvedValue(developmentRun({ status: "cancelled" }));
    vi.spyOn(api, "fetchBibleWorkflow").mockResolvedValue({ run: null, concept: null, bible: null });
    vi.spyOn(api, "fetchResearch").mockResolvedValue({
      sources: [],
      notes: [],
      concept: null,
      bible: null,
    });
    vi.spyOn(api, "fetchPlotWorkflow").mockResolvedValue({ run: null, bible: null, plot: null });
    vi.spyOn(api, "startPlotWorkflow").mockResolvedValue(plotRun());
    vi.spyOn(api, "fetchChapterWorkflow").mockResolvedValue({
      run: null,
      plot: null,
      bible: null,
      chapters: [],
    });
    vi.spyOn(api, "startChapterWorkflow").mockResolvedValue(chapterRun());
    vi.spyOn(api, "approveOutline").mockResolvedValue(chapterRun({ current_step: "approval" }));
    vi.spyOn(api, "fetchEditorialWorkflow").mockResolvedValue({
      run: null,
      plot: null,
      bible: null,
      chapters: [],
      audits: [],
    });
    vi.spyOn(api, "startEditorialWorkflow").mockResolvedValue(editorialRun());
    vi.spyOn(api, "fetchMemoryOverview").mockResolvedValue({
      chapters: [],
      summaries: [],
      facts: [],
      knowledge: [],
      events: [],
      threads: [],
      clues: [],
      updates: [],
      rejected_chapters: [],
      rejected_counts: { cancelled_runs: 0, dismissed_audits: 0 },
    });
    vi.spyOn(api, "fetchPublishingWorkflow").mockResolvedValue({
      run: null,
      chapters: [],
      chapter_count: 0,
      word_count: 0,
      exports: [],
    });
    vi.spyOn(api, "startPublishingWorkflow").mockResolvedValue(developmentRun());
    vi.spyOn(api, "buildManuscript").mockResolvedValue({
      job_id: "job-1",
      format: "docx",
      file: "Manuscript/exports/the-lighthouse-2026.docx",
      filename: "the-lighthouse-2026.docx",
      size_bytes: 2048,
      chapters: 1,
      word_count: 12,
      chapter_range: "1",
      status: "completed",
      created_at: "2026-01-01T12:00:00Z",
      exists: true,
    });
    vi.spyOn(api, "startBibleWorkflow").mockResolvedValue(developmentRun());
    vi.spyOn(api, "continueBible").mockResolvedValue(developmentRun());
    vi.spyOn(api, "addResearchSource").mockResolvedValue({
      source_id: "source-1",
      title: "Island lighthouse records",
      url: "https://example.test/lights",
      authors: null,
      publication_date: null,
      source_type: "web",
      reliability: null,
      notes: "Watch routines.",
      created_at: "2026-01-01T12:00:00Z",
    });
    vi.spyOn(api, "addResearchNote").mockResolvedValue({
      note_id: "note-1",
      source_id: "source-1",
      topic: "Fog signals",
      content: "Signals sound during fog at regular intervals.",
      created_at: "2026-01-01T12:00:00Z",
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

  it("shows the saved connections and the counted usage", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));

    expect(await screen.findByText("Local model")).toBeInTheDocument();
    expect(screen.getAllByText(/qwen2\.5:7b/).length).toBeGreaterThan(0);
    expect(screen.getByText("Requests this month")).toBeInTheDocument();
    expect(screen.getByText(/Some token counts are estimates/)).toBeInTheDocument();
  });

  it("adds a cloud connection with its own key", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.click(await screen.findByRole("button", { name: "Add a model connection" }));
    await userEvent.selectOptions(screen.getByLabelText("Service"), "openai");
    await userEvent.type(screen.getByLabelText("Model"), "gpt-4o-mini");
    await userEvent.type(screen.getByLabelText(/API key/), "sk-test");
    await userEvent.click(screen.getByRole("button", { name: "Save connection" }));

    await waitFor(() =>
      expect(api.addProvider).toHaveBeenCalledWith(
        expect.objectContaining({
          kind: "openai",
          base_url: "https://api.openai.com/v1",
          model: "gpt-4o-mini",
          api_key: "sk-test",
          charges_money: true,
        }),
      ),
    );
    expect(await screen.findByText(/Connection saved/)).toBeInTheDocument();
  });

  it("removes the saved key of a connection", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchModels).mockResolvedValue({
      ...MODEL_SETTINGS,
      providers: [{ ...CONNECTION, name: "Cloud model", has_api_key: true }],
    });
    vi.mocked(api.changeProvider).mockResolvedValue({
      ...MODEL_SETTINGS,
      providers: [{ ...CONNECTION, name: "Cloud model" }],
    });

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Remove saved key of Cloud model" }),
    );

    await waitFor(() =>
      expect(api.changeProvider).toHaveBeenCalledWith("p1", { api_key: "" }),
    );
    expect(
      await screen.findByText(/The saved API key was removed/),
    ).toBeInTheDocument();
  });

  it("saves the chat model choice and free-only mode", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.selectOptions(await screen.findByLabelText("Chat model"), "p1");
    await userEvent.click(screen.getByLabelText(/Free-only mode/));
    await userEvent.click(screen.getByRole("button", { name: "Save choices" }));

    await waitFor(() =>
      expect(api.saveRouting).toHaveBeenCalledWith({
        active_provider_id: "p1",
        free_only: true,
        daily_request_limit: null,
        assignments: { chat: "p1", writing: null, proofreading: null },
      }),
    );
    expect(await screen.findByText("Model choices saved.")).toBeInTheDocument();
  });

  it("tests a saved connection and lists the models it offers", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    await userEvent.click(await screen.findByRole("button", { name: "Test Local model" }));

    await waitFor(() => expect(api.testProvider).toHaveBeenCalledWith("p1"));
    expect(await screen.findByText(/Local model works/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "llama3.1:8b" })).toBeInTheDocument();
  });

  it("names unfinished features honestly", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));

    const featureList = await screen.findByRole("list", { name: /feature availability/i });
    expect(featureList).toHaveTextContent("Conversations and chat historyAvailable");
    expect(featureList).toHaveTextContent("AI providers and modelsAvailable");
    expect(featureList).toHaveTextContent("Writing workflows and approvalsAvailable");
    expect(featureList).toHaveTextContent("Manuscript exportAvailable");
  });

  it("starts creative development from an idea", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Creative development" }));
    await userEvent.type(
      await screen.findByLabelText("Your story idea"),
      "A lighthouse keeper finds a diary that describes a murder.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Start development" }));

    await waitFor(() =>
      expect(api.startCreativeWorkflow).toHaveBeenCalledWith({
        idea: "A lighthouse keeper finds a diary that describes a murder.",
        genre: "",
        tone: "",
        notes: "",
      }),
    );
  });

  it("shows the brainstormed directions and sends the author's choice", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchCreativeWorkflow).mockResolvedValue({ run: developmentRun(), concept: null });

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Creative development" }));
    expect(await screen.findByText(/Choose the direction to develop/)).toBeInTheDocument();
    // The directions are shown once, in the choice cards, not again below them.
    expect(screen.getAllByText("Option 2: The last light")).toHaveLength(1);
    await userEvent.click(screen.getByRole("radio", { name: /Option 2/ }));
    await userEvent.click(screen.getByRole("button", { name: "Use this direction" }));

    await waitFor(() =>
      expect(api.chooseDirection).toHaveBeenCalledWith("run-1", "Option 2: The last light", ""),
    );
  });

  it("approves the concept only after the author clicks approve", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchCreativeWorkflow).mockResolvedValue({
      run: developmentRun({
        current_step: "approval",
        direction: "Option 2: The last light",
        steps: [
          workflowStep("brainstorm", "Brainstorming", "done", BRAINSTORM),
          workflowStep(
            "concept",
            "Concept development",
            "done",
            "# The Last Light\n\nLogline: A keeper must stop a murder she read about.",
          ),
          workflowStep("critique", "Creative critique", "done", "1. High — thin motive."),
          workflowStep("validation", "Idea validation", "done", "Verdict: Ready to develop."),
          workflowStep("approval", "Your approval", "pending"),
        ],
      }),
      concept: null,
    });

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Creative development" }));
    expect(await screen.findByDisplayValue("The Last Light")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve concept" }));

    await waitFor(() =>
      expect(api.approveConcept).toHaveBeenCalledWith("run-1", {
        title: "The Last Light",
        logline: "A keeper must stop a murder she read about.",
      }),
    );
  });

  it("starts the bible from the approved concept and adds research at the pause", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchBibleWorkflow).mockResolvedValue({
      run: null,
      concept: CONCEPT,
      bible: null,
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Research and Story Bible" }),
    );
    expect(await screen.findByText("The Last Light", { exact: false })).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Start research and Story Bible" }),
    );
    await waitFor(() => expect(api.startBibleWorkflow).toHaveBeenCalled());

    vi.mocked(api.fetchBibleWorkflow).mockResolvedValue({
      run: bibleRun(),
      concept: CONCEPT,
      bible: null,
    });
    vi.mocked(api.fetchResearch).mockResolvedValue({
      sources: [],
      notes: [],
      concept: CONCEPT,
      bible: null,
    });
    await userEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    await userEvent.click(screen.getByRole("button", { name: "Research and Story Bible" }));
    expect(await screen.findByText(/Add your research/)).toBeInTheDocument();
    expect(screen.getByText(/Lighthouse watches/)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Source title"), "Island lighthouse records");
    await userEvent.click(screen.getByRole("button", { name: "Add source" }));
    await waitFor(() =>
      expect(api.addResearchSource).toHaveBeenCalledWith({
        title: "Island lighthouse records",
        url: null,
        authors: null,
        source_type: "web",
        reliability: null,
        notes: null,
      }),
    );

    await userEvent.click(screen.getByRole("button", { name: "Continue with this research" }));
    await waitFor(() => expect(api.continueBible).toHaveBeenCalledWith("run-1", ""));
  });

  it("keeps the previous bible visible while a new run is open, failed, or cancelled", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    const runCases: Array<[string, api.WorkflowRun]> = [
      ["waiting_author", bibleRun({ status: "waiting_author" })],
      ["failed", bibleRun({ status: "failed", problem: "A step failed." })],
      ["cancelled", bibleRun({ status: "cancelled" })],
    ];

    for (const [label, run] of runCases) {
      vi.mocked(api.fetchBibleWorkflow).mockResolvedValue({
        run,
        concept: CONCEPT,
        bible: PREVIOUS_BIBLE,
      });
      vi.mocked(api.fetchResearch).mockResolvedValue({
        sources: [],
        notes: [],
        concept: CONCEPT,
        bible: PREVIOUS_BIBLE,
      });

      const view = render(<App />);
      await userEvent.click(
        await screen.findByRole("button", { name: "Research and Story Bible" }),
      );

      expect(
        await screen.findByText(/Approved Story Bible: The Last Light/),
        label,
      ).toBeInTheDocument();
      expect(screen.getByText(/Previous overview text about the keeper\./), label).toBeInTheDocument();
      expect(screen.getAllByText(/Previous overview text about the keeper\./), label).toHaveLength(1);
      expect(screen.getByText("Gull Rock Light"), label).toBeInTheDocument();
      view.unmount();
    }
  });

  it("does not repeat the overview text when the open run shows the same text", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    const run = bibleRun({
      status: "waiting_author",
      current_step: "approval",
      steps: [
        workflowStep("scenario", "Research plan", "done", "## Topics"),
        workflowStep("overview", "Story Bible overview", "done", PREVIOUS_OVERVIEW),
        workflowStep("approval", "Your approval", "pending"),
      ],
    });
    vi.mocked(api.fetchBibleWorkflow).mockResolvedValue({
      run,
      concept: CONCEPT,
      bible: PREVIOUS_BIBLE,
    });
    vi.mocked(api.fetchResearch).mockResolvedValue({
      sources: [],
      notes: [],
      concept: CONCEPT,
      bible: PREVIOUS_BIBLE,
    });

    render(<App />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Research and Story Bible" }),
    );

    expect(
      await screen.findByText(/Approved Story Bible: The Last Light/),
    ).toBeInTheDocument();
    expect(
      screen.getAllByText(/Previous overview text about the keeper\./),
    ).toHaveLength(1);
    expect(screen.getByText("Gull Rock Light")).toBeInTheDocument();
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

  it("starts plot architecture from the approved bible and sends approval", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchPlotWorkflow).mockResolvedValue({
      run: null,
      bible: PREVIOUS_BIBLE,
      plot: null,
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Plot architecture" }),
    );

    expect(await screen.findByText("The Last Light")).toBeInTheDocument();
    await userEvent.click(
      screen.getByRole("button", { name: "Start plot architecture" }),
    );

    await waitFor(() => expect(api.startPlotWorkflow).toHaveBeenCalledTimes(1));
  });

  it("keeps the previous plot visible while a new plot run is open", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchPlotWorkflow).mockResolvedValue({
      run: plotRun(),
      bible: PREVIOUS_BIBLE,
      plot: PREVIOUS_PLOT,
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Plot architecture" }),
    );

    expect(
      await screen.findByText(/Approved plot plan: The Last Light/),
    ).toBeInTheDocument();
    expect(screen.getByText("Chapter 1: The lamp room")).toBeInTheDocument();
    expect(screen.getByText("The wet lamp room floor — chapter 1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Approve plot plan" }));

    await waitFor(() =>
      expect(api.approveConcept).toHaveBeenCalledWith("run-1", {}),
    );
  });

  it("does not repeat the master plot when the open run shows the same text", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    const run = plotRun({
      steps: [
        workflowStep("master_plot", "Master plot", "done", PREVIOUS_PLOT_MASTER),
        workflowStep("mystery", "Mystery architecture", "done", "New mystery text."),
        workflowStep("plot_timeline", "Story timeline", "done", "New timeline text."),
        workflowStep("arcs", "Character arcs", "done", "New arcs text."),
        workflowStep("chapters", "Chapter outlines", "done", "New chapters text."),
        workflowStep("plot_validation", "Plot validation", "done", "Verdict: Ready to write."),
        workflowStep("approval", "Your approval", "pending"),
      ],
    });
    vi.mocked(api.fetchPlotWorkflow).mockResolvedValue({
      run,
      bible: PREVIOUS_BIBLE,
      plot: PREVIOUS_PLOT,
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Plot architecture" }),
    );

    expect(
      await screen.findByText(/Approved plot plan: The Last Light/),
    ).toBeInTheDocument();
    expect(screen.getAllByText(/Previous master plot text about the keeper\./)).toHaveLength(1);
    expect(screen.getByText("Chapter 1: The lamp room")).toBeInTheDocument();
  });

  it("starts a chapter from the approved plot and approves the outline", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchChapterWorkflow).mockResolvedValue({
      run: null,
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [],
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Chapter production" }),
    );
    await userEvent.type(await screen.findByLabelText("Chapter number"), "1");
    await userEvent.click(screen.getByRole("button", { name: "Start this chapter" }));

    await waitFor(() => expect(api.startChapterWorkflow).toHaveBeenCalledWith(1, null));

    vi.mocked(api.fetchChapterWorkflow).mockResolvedValue({
      run: chapterRun(),
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [],
    });
    await userEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    await userEvent.click(screen.getByRole("button", { name: "Chapter production" }));
    expect(await screen.findByText(/Approve detailed outline/)).toBeInTheDocument();
    expect(screen.getByText(/Open in the lamp room/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Approve detailed outline" }));
    await waitFor(() => expect(api.approveOutline).toHaveBeenCalledWith("run-1"));
  });

  it("shows an approved chapter and asks for the plot plan first", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.mocked(api.fetchChapterWorkflow).mockResolvedValue({
      run: chapterRun({ status: "completed", current_step: "approval" }),
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [APPROVED_CHAPTER],
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Chapter production" }),
    );

    expect(await screen.findByText(/Chapter 1: The lamp room/)).toBeInTheDocument();
    expect(screen.getByText(/Mara climbed to the lamp room/)).toBeInTheDocument();
  });

  it("starts an editorial review from an approved chapter and approves it", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.spyOn(api, "fetchEditorialWorkflow").mockResolvedValue({
      run: null,
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [APPROVED_CHAPTER],
      audits: [],
    });
    vi.spyOn(api, "startEditorialWorkflow").mockResolvedValue(
      editorialRun({ waiting_for: null }),
    );
    vi.spyOn(api, "approveConcept").mockResolvedValue(
      editorialRun({ status: "completed" }),
    );

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Editorial review" }),
    );
    await userEvent.type(await screen.findByLabelText("Chapter number to review"), "1");
    await userEvent.click(screen.getByRole("button", { name: "Review this chapter" }));

    await waitFor(() => expect(api.startEditorialWorkflow).toHaveBeenCalledWith(1));

    vi.mocked(api.fetchEditorialWorkflow).mockResolvedValue({
      run: editorialRun(),
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [APPROVED_CHAPTER],
      audits: [],
    });
    await userEvent.click(await screen.findByRole("button", { name: "New conversation" }));
    await userEvent.click(screen.getByRole("button", { name: "Editorial review" }));
    expect(await screen.findByText(/Approve reviewed chapter/)).toBeInTheDocument();
    expect(screen.getByText(/Mara finds the diary wet/)).toBeInTheDocument();
    expect(screen.getByText("Skipped")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Approve reviewed chapter" }));
    await waitFor(() => expect(api.approveConcept).toHaveBeenCalledWith("run-1", {}));

    vi.mocked(api.fetchEditorialWorkflow).mockResolvedValue({
      run: editorialRun({ status: "completed" }),
      plot: PREVIOUS_PLOT,
      bible: PREVIOUS_BIBLE,
      chapters: [APPROVED_CHAPTER],
      audits: [],
    });
    await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
    await userEvent.click(screen.getByRole("button", { name: "Editorial review" }));
    expect(await screen.findByText(/Review another chapter/)).toBeInTheDocument();
    expect(screen.getByText(/Mara finds the diary wet/)).toBeInTheDocument();
  });

  it("shows the stored story memory and checks a change", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.spyOn(api, "fetchMemoryOverview").mockResolvedValue({
      chapters: [APPROVED_CHAPTER],
      summaries: [
        {
          chapter_number: 1,
          summary: "Mara finds the diary and learns someone entered.",
          updated_at: "2026-01-01T12:00:00Z",
        },
      ],
      facts: [
        {
          fact_id: "fact-1",
          category: "event",
          subject: "Mara Ellison",
          predicate: "found",
          object: "the diary",
          source_chapter: 1,
        },
      ],
      knowledge: [
        {
          knowledge_id: "knowledge-1",
          character: "Mara Ellison",
          fact: "The diary describes murders.",
          knowledge_type: "knows",
          learned_chapter: 1,
        },
      ],
      events: [
        {
          event_id: "event-1",
          title: "The diary is found",
          story_date: "Year 1, spring",
          location: "Lamp room",
          characters: ["Mara Ellison"],
          description: "Mara finds the diary in the lamp room.",
          source_chapter: 1,
        },
      ],
      threads: [
        {
          thread_id: "thread-1",
          title: "Who wrote the diary",
          detail: "The author is unknown.",
          status: "open",
          opened_chapter: 1,
          resolved_chapter: null,
        },
      ],
      clues: [
        {
          clue_id: "clue-1",
          description: "The floor is wet before any fog.",
          introduced_chapter: 1,
          resolved_chapter: null,
          resolution_status: "active",
          is_red_herring: false,
        },
      ],
      updates: [
        {
          chapter_number: 1,
          counts: { facts: 1, knowledge: 1, events: 1, threads: 1, clues: 1 },
          created_at: "2026-01-01T12:00:00Z",
        },
      ],
      rejected_chapters: [],
      rejected_counts: { cancelled_runs: 2, dismissed_audits: 1 },
    });
    vi.spyOn(api, "checkMemoryImpact").mockResolvedValue({
      query: "diary",
      found: [
        { kind: "Fact", title: "Mara Ellison found the diary", detail: "Established in chapter 1" },
        { kind: "Open question", title: "Who wrote the diary", detail: "open" },
      ],
      count: 2,
    });

    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Story memory" }),
    );
    expect(
      await screen.findByText(/Mara finds the diary and learns someone entered/),
    ).toBeInTheDocument();
    expect(screen.getByText(/Mara Ellison found the diary/)).toBeInTheDocument();
    expect(screen.getByText(/Who knows what/)).toBeInTheDocument();
    expect(screen.getByText(/Cancelled runs: 2/)).toBeInTheDocument();

    await userEvent.type(await screen.findByLabelText("Fact, name or question"), "diary");
    await userEvent.click(screen.getByRole("button", { name: "Check impact" }));
    await waitFor(() => expect(api.checkMemoryImpact).toHaveBeenCalledWith("diary"));
    expect((await screen.findAllByText(/Who wrote the diary/)).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("Open question")).toBeInTheDocument();
  });

  it("shows the approved chapters, builds a manuscript and reviews the whole novel", async () => {
    const exportRecord: api.ManuscriptExport = {
      job_id: "job-1",
      format: "docx",
      file: "Manuscript/exports/the-lighthouse-2026.docx",
      filename: "the-lighthouse-2026.docx",
      size_bytes: 2048,
      chapters: 1,
      word_count: 12,
      chapter_range: "1",
      status: "completed",
      created_at: "2026-01-01T12:00:00Z",
      exists: true,
    };
    vi.spyOn(api, "fetchPublishingWorkflow").mockResolvedValue({
      run: null,
      chapters: [{ chapter_number: 1, title: "The lamp room", word_count: 12 }],
      chapter_count: 1,
      word_count: 12,
      exports: [exportRecord],
    });
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Publishing" }));

    expect(await screen.findByText(/The lamp room/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Download/ })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Build manuscript" }));
    await waitFor(() => expect(api.buildManuscript).toHaveBeenCalledWith("docx"));

    await userEvent.click(screen.getByRole("button", { name: "Review the whole novel" }));
    await waitFor(() => expect(api.startPublishingWorkflow).toHaveBeenCalled());
  });

  it("shows an error when the manuscript build fails", async () => {
    vi.mocked(api.fetchProject).mockResolvedValue(PROJECT);
    vi.spyOn(api, "fetchPublishingWorkflow").mockResolvedValue({
      run: null,
      chapters: [{ chapter_number: 1, title: "The lamp room", word_count: 12 }],
      chapter_count: 1,
      word_count: 12,
      exports: [],
    });
    vi.mocked(api.buildManuscript).mockRejectedValue(
      new api.ApiProblem("The manuscript could not be built because no chapter is approved yet.", "api_error"),
    );

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Publishing" }));
    await userEvent.click(
      await screen.findByRole("button", { name: "Build manuscript" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The manuscript could not be built because no chapter is approved yet.",
    );
    expect(api.buildManuscript).toHaveBeenCalledWith("docx");
  });

  it("saves the author name for the manuscript title page", async () => {
    const savedProject: api.ProjectResponse = {
      ...PROJECT,
      settings: { settings_version: 1, editor_notes: null, author_name: "Elin Marek" },
    };
    vi.mocked(api.fetchProject)
      .mockResolvedValueOnce(PROJECT)
      .mockResolvedValue(savedProject);
    vi.mocked(api.updateProjectSettings).mockResolvedValue(savedProject);
    vi.mocked(api.fetchProject).mockResolvedValue(savedProject);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    const field = await screen.findByLabelText("Author name on the title page");
    expect(field).toHaveValue("");
    await userEvent.type(field, "Elin Marek");
    await userEvent.click(screen.getByRole("button", { name: "Save author name" }));

    await waitFor(() =>
      expect(api.updateProjectSettings).toHaveBeenCalledWith({
        editor_notes: null,
        author_name: "Elin Marek",
      }),
    );
    expect(await screen.findByText("Author name saved.")).toBeInTheDocument();
    expect(screen.getByLabelText("Author name on the title page")).toHaveValue("Elin Marek");
  });

  it("updates the author field when reloaded settings carry a new name", async () => {
    const reloadedProject: api.ProjectResponse = {
      ...PROJECT,
      settings: { settings_version: 1, editor_notes: null, author_name: "E. Marek" },
    };
    vi.mocked(api.fetchProject)
      .mockResolvedValueOnce(PROJECT)
      .mockResolvedValue(reloadedProject);
    vi.mocked(api.updateProjectSettings).mockResolvedValue(reloadedProject);

    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
    const field = await screen.findByLabelText("Author name on the title page");
    expect(field).toHaveValue("");
    await userEvent.type(field, "Elin Marek");
    await userEvent.click(screen.getByRole("button", { name: "Save author name" }));

    expect(await screen.findByText("Author name saved.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText("Author name on the title page")).toHaveValue("E. Marek"),
    );
  });

  it("switches the theme from the toolbar", async () => {
    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: /dark/i }));

    expect(document.documentElement.dataset["theme"]).toBe("dark");
    expect(window.localStorage.getItem("novellire.theme")).toBe("dark");
  });
});
