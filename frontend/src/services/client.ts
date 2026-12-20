/**
 * Typed access to the Novellire backend API.
 *
 * The interface never invents data: every value shown in the UI comes from
 * these responses, and failures surface as user-readable problems.
 */

export type ServiceState = "ok" | "degraded";

export interface ComponentHealth {
  name: string;
  state: ServiceState;
  detail: string | null;
}

export interface HealthResponse {
  status: ServiceState;
  app_version: string;
  api_version: string;
  environment: string;
  uptime_seconds: number;
  server_time: string;
  components: ComponentHealth[];
}

export type FeatureState = "available" | "under_development";

export interface ApiInfoResponse {
  name: string;
  version: string;
  api_version: string;
  implementation_status: Record<string, FeatureState>;
}

/** A problem that can be explained to the user without technical jargon. */
export class ApiProblem extends Error {
  constructor(
    message: string,
    readonly code: string = "api_error",
    readonly status: number | undefined = undefined,
  ) {
    super(message);
    this.name = "ApiProblem";
  }
}

// -- novel project ----------------------------------------------------------

export interface ProjectSummary {
  id: string;
  name: string;
  folder: string;
  created_at: string;
  last_opened_at: string | null;
  last_modified_at: string | null;
  format_version: number;
  opened_at: string | null;
}

export interface ProjectLayoutSummary {
  internal: string;
  database: string;
  settings: string;
  documents: string[];
}

export interface ProjectSettingsSummary {
  settings_version: number;
  editor_notes: string | null;
  author_name: string | null;
  min_word_count: number | null;
  max_word_count: number | null;
  min_chapter_count: number | null;
  max_chapter_count: number | null;
}

export interface ProjectResponse {
  project: ProjectSummary;
  layout: ProjectLayoutSummary;
  settings: ProjectSettingsSummary;
}

export interface ProjectFolderInspection {
  path: string;
  folder: string;
  exists: boolean;
  is_empty: boolean;
  is_project: boolean;
  name: string | null;
  problem: string | null;
  locked: boolean;
  locked_by: string | null;
}

// -- backups, export and import ---------------------------------------------

export interface BackupSummary {
  backup_id: string;
  backup_type: string;
  file: string;
  size_bytes: number;
  status: string;
  created_at: string;
  exists: boolean;
}

export interface BackupCreatedResponse {
  backup_type: string;
  file: string;
  size_bytes: number;
  files: number;
  status: string;
  created_at: string;
}

export interface RestoreResponse {
  backup_id: string;
  restored_files: number;
  database_restored: boolean;
  pre_restore_backup: string;
}

export interface ExportResponse {
  job_id: string;
  output_path: string;
  size_bytes: number;
  files: number;
  format: string;
}

export const API_BASE = "/api";

const REQUEST_TIMEOUT_MS = 10_000;

interface RequestOptions {
  method?: string;
  body?: unknown;
  timeoutMs?: number;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), options.timeoutMs ?? REQUEST_TIMEOUT_MS);
  const hasBody = options.body !== undefined;

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: options.method ?? "GET",
      headers: {
        Accept: "application/json",
        ...(hasBody ? { "Content-Type": "application/json" } : {}),
      },
      ...(hasBody ? { body: JSON.stringify(options.body) } : {}),
      signal: controller.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiProblem("Novellire took too long to answer. Please try again.", "timeout");
    }
    throw new ApiProblem(
      "Cannot reach Novellire. Check that it is still running in the terminal.",
      "network_error",
    );
  } finally {
    clearTimeout(timeout);
  }

  const payload: unknown = response.headers.get("content-type")?.includes("application/json")
    ? await response.json().catch(() => null)
    : null;

  if (!response.ok) {
    const problem = extractErrorMessage(payload);
    throw new ApiProblem(problem.message, problem.code, response.status);
  }

  if (payload === null || typeof payload !== "object") {
    // Never hand back `null` as if it were a valid response.
    throw new ApiProblem(
      "Novellire sent a response that could not be read. Please try again.",
      "invalid_response",
      response.status,
    );
  }

  return payload as T;
}

/** Send a request that answers with no body (for example closing a novel). */
async function requestEmpty(path: string, options: RequestOptions = {}): Promise<void> {
  try {
    await request<unknown>(path, options);
  } catch (error) {
    // A successful empty answer has no JSON body, which is not a problem here.
    if (error instanceof ApiProblem && error.code === "invalid_response" && error.status === 204) {
      return;
    }
    throw error;
  }
}

/** Turn any failure into a sentence the author can read. */
export function describeError(error: unknown): string {
  return error instanceof ApiProblem ? error.message : "Novellire could not complete that request.";
}

function extractErrorMessage(payload: unknown): { message: string; code: string } {
  if (
    payload &&
    typeof payload === "object" &&
    "error" in payload &&
    payload.error &&
    typeof payload.error === "object"
  ) {
    const error = payload.error as { message?: unknown; code?: unknown };
    return {
      message:
        typeof error.message === "string" ? error.message : "The request could not be completed.",
      code: typeof error.code === "string" ? error.code : "api_error",
    };
  }
  return { message: "The request could not be completed.", code: "api_error" };
}

export function fetchHealth(): Promise<HealthResponse> {
  return request<HealthResponse>("/health");
}

export function fetchInfo(): Promise<ApiInfoResponse> {
  return request<ApiInfoResponse>("/info");
}

// -- novel project ----------------------------------------------------------

/** The novel open in this window, or `null` when none is open yet. */
export async function fetchProject(): Promise<ProjectResponse | null> {
  try {
    return await request<ProjectResponse>("/project");
  } catch (error) {
    if (error instanceof ApiProblem && error.code === "no_active_project") return null;
    throw error;
  }
}

export function inspectFolder(folder?: string): Promise<ProjectFolderInspection> {
  const query = folder && folder.trim() ? `?folder=${encodeURIComponent(folder.trim())}` : "";
  return request<ProjectFolderInspection>(`/project/inspect${query}`);
}

export interface NovelLimitsInput {
  minWordCount?: number | null;
  maxWordCount?: number | null;
  minChapterCount?: number | null;
  maxChapterCount?: number | null;
}

export function createNovel(
  options: { folder?: string; name?: string } & NovelLimitsInput,
): Promise<ProjectResponse> {
  return request<ProjectResponse>("/project/initialise", {
    method: "POST",
    body: {
      folder: options.folder?.trim() || null,
      name: options.name?.trim() || null,
      min_word_count: options.minWordCount ?? null,
      max_word_count: options.maxWordCount ?? null,
      min_chapter_count: options.minChapterCount ?? null,
      max_chapter_count: options.maxChapterCount ?? null,
    },
  });
}

export function openNovel(folder?: string): Promise<ProjectResponse> {
  return request<ProjectResponse>("/project/open", {
    method: "POST",
    body: { folder: folder?.trim() || null },
  });
}

export function closeNovel(): Promise<void> {
  return requestEmpty("/project/close", { method: "POST" });
}

/** Save the novel's own settings. Both fields are sent, so send the current values for the ones not edited. */
export function updateProjectSettings(
  input: {
    editor_notes: string | null;
    author_name: string | null;
  } & NovelLimitsInput,
): Promise<ProjectResponse> {
  return request<ProjectResponse>("/project/settings", {
    method: "PUT",
    body: {
      editor_notes: input.editor_notes,
      author_name: input.author_name,
      min_word_count: input.minWordCount ?? null,
      max_word_count: input.maxWordCount ?? null,
      min_chapter_count: input.minChapterCount ?? null,
      max_chapter_count: input.maxChapterCount ?? null,
    },
  });
}

// -- backups, export and import ---------------------------------------------

export async function listBackups(): Promise<BackupSummary[]> {
  const response = await request<{ backups: BackupSummary[] }>("/project/backups");
  return response.backups;
}

export function createBackup(options: { retention?: number } = {}): Promise<BackupCreatedResponse> {
  return request<BackupCreatedResponse>("/project/backups", {
    method: "POST",
    body: options.retention ? { retention: options.retention } : {},
  });
}

export function restoreBackup(backupId: string): Promise<RestoreResponse> {
  return request<RestoreResponse>(`/project/backups/${encodeURIComponent(backupId)}/restore`, {
    method: "POST",
  });
}

export function exportNovel(destination?: string): Promise<ExportResponse> {
  return request<ExportResponse>("/project/export", {
    method: "POST",
    body: destination?.trim() ? { destination: destination.trim() } : {},
  });
}

export function importNovel(options: { archive: string; folder: string }): Promise<ProjectResponse> {
  return request<ProjectResponse>("/project/import", {
    method: "POST",
    body: { archive: options.archive.trim(), folder: options.folder.trim() },
  });
}

// -- chat ---------------------------------------------------------------------

export interface AttachmentSummary {
  attachment_id: string;
  filename: string;
  size_bytes: number;
  mime_type: string | null;
  created_at: string;
}

export interface ChatMessage {
  message_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at: string;
  attachments: AttachmentSummary[];
}

export interface ConversationSummary {
  conversation_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  is_archived: boolean;
}

export interface ConversationDetail {
  conversation: ConversationSummary;
  messages: ChatMessage[];
}

export interface StoryContextSummary {
  title: string;
  overview_preview: string;
  character_names: string[];
}

export interface ChapterContextSummary {
  chapter_number: number;
  title: string | null;
}

export interface ChatContext {
  novel_name: string;
  story_bible: StoryContextSummary | null;
  latest_chapter: ChapterContextSummary | null;
  approved_chapter_count: number;
}

export interface ChatStreamOptions {
  role?: string;
  modelKey?: string | null;
}

export type ChatEvent =
  | { type: "user"; message: ChatMessage }
  | { type: "delta"; text: string }
  | { type: "done"; message: ChatMessage }
  | { type: "stopped"; message: ChatMessage | null }
  | { type: "error"; message: string };

export async function listConversations(includeArchived = false): Promise<ConversationSummary[]> {
  const suffix = includeArchived ? "?include_archived=true" : "";
  const response = await request<{ conversations: ConversationSummary[] }>(
    `/chat/conversations${suffix}`,
  );
  return response.conversations;
}

export function createConversation(title?: string): Promise<ConversationSummary> {
  return request<ConversationSummary>("/chat/conversations", {
    method: "POST",
    body: title ? { title } : {},
  });
}

export function fetchConversation(conversationId: string): Promise<ConversationDetail> {
  return request<ConversationDetail>(`/chat/conversations/${encodeURIComponent(conversationId)}`);
}

export function renameConversation(
  conversationId: string,
  title: string,
): Promise<ConversationSummary> {
  return request<ConversationSummary>(`/chat/conversations/${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    body: { title },
  });
}

export function deleteConversation(conversationId: string): Promise<void> {
  return requestEmpty(`/chat/conversations/${encodeURIComponent(conversationId)}`, {
    method: "DELETE",
  });
}

export async function uploadAttachment(
  file: File,
  conversationId: string | null,
): Promise<AttachmentSummary> {
  const body = new FormData();
  body.append("file", file);
  if (conversationId) body.append("conversation_id", conversationId);

  let response: Response;
  try {
    response = await fetch(`${API_BASE}/chat/attachments`, {
      method: "POST",
      headers: { Accept: "application/json" },
      body,
    });
  } catch {
    throw new ApiProblem(
      "Cannot reach Novellire. Check that it is still running in the terminal.",
      "network_error",
    );
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const problem = extractErrorMessage(payload);
    throw new ApiProblem(problem.message, problem.code, response.status);
  }
  return payload as AttachmentSummary;
}

/** Read the server-sent chat events and keep partial text on an interruption. */
async function* readChatEvents(
  response: Response,
  signal?: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const reader = response.body?.getReader();
  if (!reader) {
    throw new ApiProblem("Novellire sent a response that could not be read.", "invalid_response");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    let chunk: ReadableStreamReadResult<Uint8Array>;
    try {
      chunk = await reader.read();
    } catch {
      if (signal?.aborted) return;
      yield {
        type: "error",
        message:
          "The connection to Novellire was interrupted. The text so far is kept where possible.",
      };
      return;
    }
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true }).replace(/\r\n/g, "\n");

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");

      let name = "message";
      let data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event: ")) name = line.slice(7).trim();
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (!data) continue;

      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(data) as Record<string, unknown>;
      } catch {
        continue;
      }

      if (name === "user" && parsed["message"]) {
        yield { type: "user", message: parsed["message"] as ChatMessage };
      } else if (name === "delta") {
        yield { type: "delta", text: String(parsed["text"] ?? "") };
      } else if (name === "done" && parsed["message"]) {
        yield { type: "done", message: parsed["message"] as ChatMessage };
      } else if (name === "stopped") {
        yield {
          type: "stopped",
          message: (parsed["message"] as ChatMessage | undefined) ?? null,
        };
      } else if (name === "error") {
        yield { type: "error", message: String(parsed["message"] ?? "The answer failed.") };
      }
    }
  }
}

async function postChatStream(
  path: string,
  body: Record<string, unknown>,
  signal?: AbortSignal,
): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: "POST",
      headers: { Accept: "text/event-stream", "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    if (signal?.aborted) {
      return new Response(null, { status: 499 });
    }
    throw new ApiProblem(
      "Cannot reach Novellire. Check that it is still running in the terminal.",
      "network_error",
    );
  }

  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    const problem = extractErrorMessage(payload);
    throw new ApiProblem(problem.message, problem.code, response.status);
  }
  return response;
}

/**
 * Send a message and read the assistant answer as it arrives.
 *
 * The backend answers with server-sent events: one event per saved message,
 * one per piece of text, and one when the answer is complete. The optional
 * fifth argument carries the writing task role and the chosen imported model.
 */
export async function* streamAssistantReply(
  conversationId: string,
  content: string,
  attachmentIds: string[],
  signal?: AbortSignal,
  options?: ChatStreamOptions,
): AsyncGenerator<ChatEvent> {
  const body: Record<string, unknown> = { content, attachment_ids: attachmentIds };
  if (options?.role && options.role !== "chat") body["role"] = options.role;
  if (options?.modelKey) body["model_key"] = options.modelKey;

  const response = await postChatStream(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
    body,
    signal,
  );
  if (response.status === 499) return;
  yield* readChatEvents(response, signal);
}

/** Ask the model to write the latest answer again, or answer the last user message. */
export async function* streamRegenerateReply(
  conversationId: string,
  messageId: string | null,
  signal?: AbortSignal,
  options?: ChatStreamOptions,
): AsyncGenerator<ChatEvent> {
  const body: Record<string, unknown> = { message_id: messageId };
  if (options?.role && options.role !== "chat") body["role"] = options.role;
  if (options?.modelKey) body["model_key"] = options.modelKey;

  const response = await postChatStream(
    `/chat/conversations/${encodeURIComponent(conversationId)}/regenerate`,
    body,
    signal,
  );
  if (response.status === 499) return;
  yield* readChatEvents(response, signal);
}

export function updateMessage(
  conversationId: string,
  messageId: string,
  content: string,
  truncateAfter = false,
): Promise<ChatMessage> {
  return request<ChatMessage>(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}`,
    { method: "PATCH", body: { content, truncate_after: truncateAfter } },
  );
}

export function deleteMessage(conversationId: string, messageId: string): Promise<void> {
  return requestEmpty(
    `/chat/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}`,
    { method: "DELETE" },
  );
}

export function fetchChatContext(): Promise<ChatContext> {
  return request<ChatContext>("/chat/context");
}

/** Ask the backend to stop the answer that is running in this conversation. */
export function stopAnswer(conversationId: string): Promise<{ stopping: boolean }> {
  return request<{ stopping: boolean }>(
    `/chat/conversations/${encodeURIComponent(conversationId)}/stop`,
    { method: "POST" },
  );
}

// -- model connections --------------------------------------------------------

export interface ImportedModelSummary {
  model_id: string;
  display_name: string;
  description: string;
  capabilities: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  category: string;
  enabled: boolean;
  available: boolean;
  imported_at: string | null;
}

export interface ModelProfile {
  provider_id: string;
  kind: string;
  name: string;
  base_url: string;
  model: string;
  charges_money: boolean;
  temperature: number;
  max_output_tokens: number | null;
  has_api_key: boolean;
  configured: boolean;
  models?: ImportedModelSummary[];
  imported_model_count?: number;
  enabled_model_count?: number;
  last_synced_at?: string | null;
}

export interface DiscoveredModel {
  model_id: string;
  display_name: string;
  description: string;
  capabilities: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  category: string;
  imported: boolean;
  enabled: boolean;
  available: boolean;
}

export interface AvailableModel {
  key: string;
  provider_id: string;
  provider_name: string;
  provider_kind: string;
  model_id: string;
  display_name: string;
  description: string;
  capabilities: string[];
  context_window: number | null;
  max_output_tokens: number | null;
  category: string;
  charges_money: boolean;
  local: boolean;
}

export interface ModelImportInput {
  model_id: string;
  display_name?: string | null;
  description?: string | null;
  capabilities?: string[];
  context_window?: number | null;
  max_output_tokens?: number | null;
  category?: string | null;
}

export interface ProviderDiscovery {
  reachable: boolean;
  provider_id?: string | null;
  models: DiscoveredModel[];
}

export interface ModelRole {
  role_id: string;
  label: string;
  phase: number;
  available: boolean;
}

export interface ProviderPreset {
  kind: string;
  label: string;
  base_url: string;
  needs_key: boolean;
  local: boolean;
  charges_money: boolean;
  note: string;
}

export interface UsageSummary {
  today_requests: number;
  today_tokens: number;
  month_requests: number;
  month_tokens: number;
  tokens_are_estimated: boolean;
}

export interface ModelSettings {
  providers: ModelProfile[];
  active_provider_id: string | null;
  active_model_key?: string | null;
  free_only: boolean;
  daily_request_limit: number | null;
  assignments: Record<string, string>;
  model_assignments?: Record<string, string>;
  available_models?: AvailableModel[];
  roles: ModelRole[];
  presets: ProviderPreset[];
  usage: UsageSummary;
}

export interface ProviderInput {
  kind: string;
  name?: string | null;
  base_url?: string | null;
  model?: string;
  api_key?: string | null;
  charges_money?: boolean;
  temperature?: number;
  max_output_tokens?: number | null;
  models?: ModelImportInput[];
}

export interface DiscoverModelsInput {
  kind: string;
  name?: string | null;
  base_url?: string | null;
  api_key?: string | null;
  charges_money?: boolean;
}

export interface ProviderUpdateInput {
  name?: string;
  base_url?: string;
  model?: string;
  api_key?: string | null;
  charges_money?: boolean;
  temperature?: number;
  max_output_tokens?: number | null;
}

export interface RoutingInput {
  active_provider_id: string | null;
  active_model_key?: string | null;
  free_only: boolean;
  daily_request_limit: number | null;
  assignments: Record<string, string | null>;
  model_assignments?: Record<string, string | null>;
}

export function fetchModels(): Promise<ModelSettings> {
  return request<ModelSettings>("/models");
}

export function addProvider(input: ProviderInput): Promise<ModelSettings> {
  return request<ModelSettings>("/models/providers", { method: "POST", body: input });
}

export function changeProvider(
  providerId: string,
  input: ProviderUpdateInput,
): Promise<ModelSettings> {
  return request<ModelSettings>(`/models/providers/${encodeURIComponent(providerId)}`, {
    method: "PATCH",
    body: input,
  });
}

export function removeProvider(providerId: string): Promise<ModelSettings> {
  return request<ModelSettings>(`/models/providers/${encodeURIComponent(providerId)}`, {
    method: "DELETE",
  });
}

export function testProvider(providerId: string): Promise<{ reachable: boolean; models: string[] }> {
  return request<{ reachable: boolean; models: string[] }>(
    `/models/providers/${encodeURIComponent(providerId)}/test`,
    { method: "POST" },
  );
}

export function discoverModels(input: DiscoverModelsInput): Promise<ProviderDiscovery> {
  return request<ProviderDiscovery>("/models/discover", {
    method: "POST",
    body: input,
    timeoutMs: 30_000,
  });
}

export function discoverProviderModels(providerId: string): Promise<ProviderDiscovery> {
  return request<ProviderDiscovery>(
    `/models/providers/${encodeURIComponent(providerId)}/discover`,
    { method: "POST", timeoutMs: 30_000 },
  );
}

export function importProviderModels(
  providerId: string,
  models: ModelImportInput[],
): Promise<ModelSettings> {
  return request<ModelSettings>(
    `/models/providers/${encodeURIComponent(providerId)}/import`,
    { method: "POST", body: { models } },
  );
}

export function toggleProviderModel(
  providerId: string,
  modelId: string,
  enabled: boolean,
): Promise<ModelSettings> {
  return request<ModelSettings>(
    `/models/providers/${encodeURIComponent(providerId)}/models`,
    { method: "PATCH", body: { model_id: modelId, enabled } },
  );
}

export function removeProviderModel(
  providerId: string,
  modelId: string,
): Promise<ModelSettings> {
  return request<ModelSettings>(
    `/models/providers/${encodeURIComponent(providerId)}/models/remove`,
    { method: "POST", body: { model_id: modelId } },
  );
}

export function saveRouting(input: RoutingInput): Promise<ModelSettings> {
  return request<ModelSettings>("/models/routing", { method: "PUT", body: input });
}

// -- creative development workflow --------------------------------------------

export interface WorkflowStep {
  step_key: string;
  title: string;
  status: string;
  output: string | null;
  error: string | null;
  attempts: number;
}

export interface ResearchSource {
  source_id: string;
  title: string;
  url: string | null;
  authors: string | null;
  publication_date: string | null;
  source_type: string;
  reliability: string | null;
  notes: string | null;
  created_at: string | null;
}

export interface ResearchNote {
  note_id: string;
  source_id: string | null;
  topic: string;
  content: string;
  created_at: string | null;
}

export interface WorkflowRun {
  run_id: string;
  workflow_type: string;
  status: string;
  current_step: string | null;
  active: boolean;
  steps: WorkflowStep[];
  idea: string;
  genre: string | null;
  tone: string | null;
  notes: string | null;
  direction: string | null;
  revisions: string[];
  concept_id: string | null;
  bible_id: string | null;
  plot_id: string | null;
  chapter_id: string | null;
  chapter_number: number | null;
  memory_counts: Record<string, number> | null;
  publishing_counts: Record<string, number> | null;
  waiting_for: string | null;
  research_sources: ResearchSource[];
  research_notes: ResearchNote[];
  problem: string | null;
  warning: string | null;
  has_previous: boolean;
  started_at: string;
  completed_at: string | null;
}

export interface StoryConcept {
  concept_id: string;
  title: string;
  logline: string;
  summary: string;
  genre: string | null;
  status: string;
  version: number;
  created_at: string;
}

export interface CreativeOverview {
  run: WorkflowRun | null;
  concept: StoryConcept | null;
}

export interface StartWorkflowInput {
  idea: string;
  genre: string;
  tone: string;
  notes: string;
}

export function fetchCreativeWorkflow(): Promise<CreativeOverview> {
  return request<CreativeOverview>("/workflows/creative");
}

export function startCreativeWorkflow(input: StartWorkflowInput): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/creative/start", { method: "POST", body: input });
}

export function chooseDirection(
  runId: string,
  direction: string,
  note: string,
): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/choose`, {
    method: "POST",
    body: { direction, note },
  });
}

export function approveConcept(
  runId: string,
  input: { title?: string | null; logline?: string | null },
): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/approve`, {
    method: "POST",
    body: input,
  });
}

export function reviseConcept(runId: string, note: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/revise`, {
    method: "POST",
    body: { note },
  });
}

export function retryWorkflowRun(runId: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/retry`, {
    method: "POST",
  });
}

export function regenerateWorkflowStep(runId: string, stepKey: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(
    `/workflows/runs/${encodeURIComponent(runId)}/steps/${encodeURIComponent(stepKey)}/regenerate`,
    { method: "POST" },
  );
}

export function restoreWorkflowRun(runId: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/restore`, {
    method: "POST",
  });
}

export function cancelWorkflowRun(runId: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/cancel`, {
    method: "POST",
  });
}

// -- research and Story Bible workflow --------------------------------------

export interface StoryBible {
  bible_id: string;
  title: string;
  overview: string;
  research_dossier: string;
  characters: Record<string, string | null>[];
  world: {
    locations?: Record<string, string | null>[];
    rules?: Record<string, string | null>[];
  };
  relationships: Record<string, string | null>[];
  timeline: Record<string, string | null>[];
  concept_id: string | null;
  status: string;
  version: number;
  created_at: string;
}

export interface BibleOverview {
  run: WorkflowRun | null;
  concept: StoryConcept | null;
  bible: StoryBible | null;
  concept_changed?: boolean;
}

export interface ResearchOverview {
  sources: ResearchSource[];
  notes: ResearchNote[];
  concept: StoryConcept | null;
  bible: StoryBible | null;
}

export function fetchBibleWorkflow(): Promise<BibleOverview> {
  return request<BibleOverview>("/workflows/bible");
}

export function fetchResearch(): Promise<ResearchOverview> {
  return request<ResearchOverview>("/workflows/research");
}

export function startBibleWorkflow(note = ""): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/bible/start", { method: "POST", body: { note } });
}

export function continueBible(runId: string, note: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/continue-bible`, {
    method: "POST",
    body: { note },
  });
}

export function addResearchSource(input: {
  title: string;
  url: string | null;
  authors: string | null;
  source_type: string;
  reliability: string | null;
  notes: string | null;
}): Promise<ResearchSource> {
  return request<ResearchSource>("/workflows/research/sources", { method: "POST", body: input });
}

export function addResearchNote(input: {
  run_id: string | null;
  source_id: string | null;
  topic: string;
  content: string;
}): Promise<ResearchNote> {
  return request<ResearchNote>("/workflows/research/notes", { method: "POST", body: input });
}

// -- plot architecture workflow ----------------------------------------------

export interface PlotPlan {
  plan_id: string;
  title: string;
  master_plot: string;
  mystery: string;
  timeline: Record<string, string | number | null>[];
  arcs: Record<string, string | null>[];
  chapters: Record<string, string | number | null>[];
  clues: Record<string, string | boolean | null>[];
  validation: string;
  bible_id: string | null;
  status: string;
  version: number;
  created_at: string;
}

export interface PlotOverview {
  run: WorkflowRun | null;
  bible: StoryBible | null;
  plot: PlotPlan | null;
  bible_changed?: boolean;
}

export function fetchPlotWorkflow(): Promise<PlotOverview> {
  return request<PlotOverview>("/workflows/plot");
}

export function startPlotWorkflow(note = ""): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/plot/start", { method: "POST", body: { note } });
}

// -- chapter production workflow ---------------------------------------------

export interface ChapterDraftVersion {
  version: number;
  word_count: number;
  created_at: string | null;
  is_approved: boolean;
}

export interface ChapterRecord {
  chapter_id: string;
  chapter_number: number;
  title: string | null;
  status: string;
  word_count: number;
  draft_content: string | null;
  approved_content: string | null;
  current_draft_version: number;
  is_approved: boolean;
  approved_at: string | null;
  created_at: string | null;
  drafts: ChapterDraftVersion[];
}

export interface ChapterOverview {
  run: WorkflowRun | null;
  plot: PlotPlan | null;
  bible: StoryBible | null;
  chapters: ChapterRecord[];
}

export function fetchChapterWorkflow(): Promise<ChapterOverview> {
  return request<ChapterOverview>("/workflows/chapter");
}

export function startChapterWorkflow(
  chapterNumber: number,
  wordCountTarget: number | null,
): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/chapter/start", {
    method: "POST",
    body: {
      chapter_number: chapterNumber,
      word_count_target: wordCountTarget,
    },
  });
}

export interface AuditReportRecord {
  report_id: string;
  audit_type: string;
  severity: string;
  issue_id: string;
  category: string;
  description: string;
  evidence: string | null;
  conflicting_fact: string | null;
  suggested_correction: string | null;
  confidence: number;
  status: string;
  created_at: string | null;
}

export interface EditorialOverview {
  run: WorkflowRun | null;
  plot: PlotPlan | null;
  bible: StoryBible | null;
  chapters: ChapterRecord[];
  audits: AuditReportRecord[];
}

export function fetchEditorialWorkflow(): Promise<EditorialOverview> {
  return request<EditorialOverview>("/workflows/editorial");
}

export function startEditorialWorkflow(chapterNumber: number): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/editorial/start", {
    method: "POST",
    body: { chapter_number: chapterNumber },
  });
}

// -- publishing ----------------------------------------------------------------

export interface PublishingChapter {
  chapter_number: number;
  title: string | null;
  word_count: number;
}

export interface ManuscriptExport {
  job_id: string;
  format: string;
  file: string;
  filename: string;
  size_bytes: number;
  chapters: number;
  word_count: number;
  chapter_range: string;
  status: string;
  created_at: string | null;
  exists: boolean;
}

export interface PublishingOverview {
  run: WorkflowRun | null;
  chapters: PublishingChapter[];
  chapter_count: number;
  word_count: number;
  exports: ManuscriptExport[];
}

export function fetchPublishingWorkflow(): Promise<PublishingOverview> {
  return request<PublishingOverview>("/workflows/publishing");
}

export function startPublishingWorkflow(): Promise<WorkflowRun> {
  return request<WorkflowRun>("/workflows/publishing/start", { method: "POST" });
}

export type ManuscriptFormat = "docx" | "markdown" | "txt";

export function buildManuscript(format: ManuscriptFormat): Promise<ManuscriptExport> {
  return request<ManuscriptExport>("/manuscript", {
    method: "POST",
    body: { format },
  });
}

// -- story memory -------------------------------------------------------------

export interface ChapterMemorySummary {
  chapter_number: number;
  summary: string;
  updated_at: string | null;
}

export interface FactRecord {
  fact_id: string;
  category: string;
  subject: string;
  predicate: string;
  object: string;
  source_chapter: number | null;
}

export interface KnowledgeRecord {
  knowledge_id: string;
  character: string;
  fact: string;
  knowledge_type: string;
  learned_chapter: number | null;
}

export interface EventRecord {
  event_id: string;
  title: string;
  story_date: string | null;
  location: string | null;
  characters: string[];
  description: string | null;
  source_chapter: number | null;
}

export interface ThreadRecord {
  thread_id: string;
  title: string;
  detail: string | null;
  status: string;
  opened_chapter: number | null;
  resolved_chapter: number | null;
}

export interface ClueStatusRecord {
  clue_id: string;
  description: string;
  introduced_chapter: number | null;
  resolved_chapter: number | null;
  resolution_status: string;
  is_red_herring: boolean;
}

export interface MemoryUpdateRecord {
  chapter_number: number;
  counts: Record<string, number>;
  created_at: string | null;
}

export interface MemoryOverview {
  chapters: ChapterRecord[];
  summaries: ChapterMemorySummary[];
  facts: FactRecord[];
  knowledge: KnowledgeRecord[];
  events: EventRecord[];
  threads: ThreadRecord[];
  clues: ClueStatusRecord[];
  updates: MemoryUpdateRecord[];
  rejected_chapters: RejectedChapterRecord[];
  rejected_counts: Record<string, number>;
}

export interface RejectedChapterRecord {
  chapter_number: number;
  title: string | null;
  status: string;
}

export interface ImpactHit {
  kind: string;
  title: string;
  detail: string;
}

export interface ImpactResult {
  query: string;
  found: ImpactHit[];
  count: number;
}

export function fetchMemoryOverview(): Promise<MemoryOverview> {
  return request<MemoryOverview>("/workflows/memory");
}

export function checkMemoryImpact(query: string): Promise<ImpactResult> {
  return request<ImpactResult>("/workflows/memory/impact", {
    method: "POST",
    body: { query },
  });
}

export function approveOutline(runId: string): Promise<WorkflowRun> {
  return request<WorkflowRun>(`/workflows/runs/${encodeURIComponent(runId)}/approve-outline`, {
    method: "POST",
    body: {},
  });
}
