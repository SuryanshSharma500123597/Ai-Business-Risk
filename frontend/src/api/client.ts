import type { ApiErrorBody } from "./types";

const BASE = "/api/v1";
const TOKEN_KEY = "abr.token";

/** An error returned by the backend envelope ``{"error": {code, message, details}}``. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

// --- token storage (guarded: storage can be blocked or unavailable) ----------------------

let memoryToken: string | null = null;

export function getToken(): string | null {
  if (memoryToken) return memoryToken;
  try {
    memoryToken = window.sessionStorage.getItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: memory only */
  }
  return memoryToken;
}

export function setToken(token: string | null): void {
  memoryToken = token;
  try {
    if (token) window.sessionStorage.setItem(TOKEN_KEY, token);
    else window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable: memory only */
  }
}

// --- unauthorized hook (set by the auth provider) ----------------------------------------

let onUnauthorized: (() => void) | null = null;
export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

/** Tell the auth provider the session is no longer valid (for requests made outside ``request``). */
export function reportUnauthorized(): void {
  if (onUnauthorized) onUnauthorized();
}

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | undefined>;
  /** Login/register send no token and a 401 there is a wrong-credentials error, not an expiry. */
  anonymous?: boolean;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${BASE}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (options.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  const token = options.anonymous ? null : getToken();
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(buildUrl(path, options.query), {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : isForm ? (options.body as FormData) : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the backend. Is the API running?");
  }

  if (response.status === 204) return undefined as T;

  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok) {
    const envelope = (data as { error?: Partial<ApiErrorBody> } | null)?.error;
    const error = new ApiError(
      response.status,
      envelope?.code ?? `HTTP_${response.status}`,
      envelope?.message ??
        (response.status >= 500 ? "The server returned an error." : `Request failed (${response.status}).`),
      envelope?.details ?? {},
    );
    if (response.status === 401 && !options.anonymous && onUnauthorized) onUnauthorized();
    throw error;
  }
  return data as T;
}

/** A readable one-line message, including the first field problems of a 422. */
export function describeError(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "VALIDATION_ERROR") {
      // Request-shape errors carry loc/msg; the financial data rules carry detail.
      const errors = (error.details as { errors?: { loc?: unknown[]; msg?: string; detail?: string }[] }).errors;
      if (Array.isArray(errors) && errors.length > 0) {
        const parts = errors.slice(0, 3).map((e) => {
          const loc = (e.loc ?? []).filter((p) => p !== "body").join(".");
          const msg = e.msg ?? e.detail ?? "invalid";
          return loc ? `${loc}: ${msg}` : msg;
        });
        return `${error.message} (${parts.join("; ")})`;
      }
    }
    if (error.code === "DATA_COVERAGE_LOW") {
      const missing = error.details["missing"];
      if (Array.isArray(missing) && missing.length > 0) return `${error.message} (missing: ${missing.join(", ")})`;
    }
    if (error.code === "RATE_LIMITED") {
      const wait = error.details["retry_after_seconds"];
      return typeof wait === "number" ? `${error.message} Try again in ${wait}s.` : error.message;
    }
    return error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}
