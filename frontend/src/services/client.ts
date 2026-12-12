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
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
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

export function createNovel(options: { folder?: string; name?: string }): Promise<ProjectResponse> {
  return request<ProjectResponse>("/project/initialise", {
    method: "POST",
    body: { folder: options.folder?.trim() || null, name: options.name?.trim() || null },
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
