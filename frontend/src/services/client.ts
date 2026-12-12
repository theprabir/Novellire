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

export const API_BASE = "/api";

const REQUEST_TIMEOUT_MS = 10_000;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: init.method ?? "GET",
      ...init,
      headers: { Accept: "application/json", ...init.headers },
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
