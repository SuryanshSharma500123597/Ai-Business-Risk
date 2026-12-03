/**
 * Live progress of an analysis: an authenticated fetch-based SSE client with a polling fallback.
 *
 * Native `EventSource` cannot send an `Authorization` header, and the token must never travel in a
 * URL, so the stream is read with `fetch()` + `ReadableStream` using the existing token store
 * (`getToken`). The server's journal is the source of truth: every event has a per-analysis `seq`
 * (the SSE `id`), delivery is at-least-once and in order, and a reconnect resumes with
 * `Last-Event-ID`. The client de-duplicates by `seq`, so a replay never shows an event twice.
 *
 * Failure handling: a dropped stream reconnects with backoff from the last processed `seq`; after
 * repeated failures (or when streaming is unsupported) it falls back to polling
 * `GET /analyses/{id}/progress?after=<seq>`, which uses the same journal and the same cursor.
 * A terminal event ends everything; the caller's cleanup aborts any in-flight request.
 */
import { ApiError, getToken, reportUnauthorized, request } from "./client";

export interface ProgressEvent {
  analysis_id: string;
  seq: number;
  type: string;
  ts: string | null;
  [key: string]: unknown;
}

export interface ProgressPage {
  events: ProgressEvent[];
  last_seq: number;
  status: string | null;
  terminal: boolean;
}

export const TERMINAL_TYPES: ReadonlySet<string> = new Set(["completed", "failed", "cancelled"]);

/** How the progress feed is currently delivered. */
export type Connection =
  | "connecting"
  | "live"
  | "reconnecting"
  | "polling"
  | "closed"
  | "unavailable";

// --- SSE parsing -------------------------------------------------------------------------------

export interface SseFrame {
  id: string | null;
  event: string;
  data: string;
}

/** Incremental `text/event-stream` parser (comments and `retry:` are consumed, not dispatched). */
export class SseParser {
  private buffer = "";
  private id: string | null = null;
  private event = "";
  private data: string[] = [];

  push(chunk: string): SseFrame[] {
    this.buffer += chunk;
    const frames: SseFrame[] = [];
    const eol = /\r\n|\n|\r/g;
    let start = 0;
    for (;;) {
      eol.lastIndex = start;
      const match = eol.exec(this.buffer);
      if (!match) break;
      // a lone "\r" at the very end may be the first half of "\r\n": wait for the next chunk
      if (match[0] === "\r" && match.index + 1 === this.buffer.length) break;
      const line = this.buffer.slice(start, match.index);
      start = match.index + match[0].length;
      const frame = this.line(line);
      if (frame) frames.push(frame);
    }
    this.buffer = this.buffer.slice(start);
    return frames;
  }

  private line(line: string): SseFrame | null {
    if (line === "") {
      const frame =
        this.data.length > 0
          ? { id: this.id, event: this.event || "message", data: this.data.join("\n") }
          : null;
      this.event = "";
      this.data = [];
      return frame;
    }
    if (line.startsWith(":")) return null; // a comment (the server's heartbeat)
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") this.event = value;
    else if (field === "data") this.data.push(value);
    else if (field === "id" && !value.includes("\0")) this.id = value;
    return null;
  }
}

/** A frame's `data` as a progress event, or `null` when it is not one. */
export function parseEvent(frame: SseFrame): ProgressEvent | null {
  try {
    const value: unknown = JSON.parse(frame.data);
    if (typeof value !== "object" || value === null) return null;
    const record = value as Record<string, unknown>;
    if (typeof record["seq"] !== "number" || typeof record["type"] !== "string") return null;
    return record as ProgressEvent;
  } catch {
    return null;
  }
}

// --- ordering and de-duplication ----------------------------------------------------------------

/** `incoming` merged into `current`: unique by `seq`, ordered by `seq` (same array if unchanged). */
export function mergeEvents(current: ProgressEvent[], incoming: ProgressEvent[]): ProgressEvent[] {
  if (incoming.length === 0) return current;
  const seen = new Set(current.map((event) => event.seq));
  const fresh = incoming.filter((event) => {
    if (seen.has(event.seq)) return false;
    seen.add(event.seq);
    return true;
  });
  if (fresh.length === 0) return current;
  const next = [...current, ...fresh];
  for (let i = 1; i < next.length; i += 1) {
    if ((next[i - 1] as ProgressEvent).seq > (next[i] as ProgressEvent).seq) {
      next.sort((a, b) => a.seq - b.seq);
      break;
    }
  }
  return next;
}

// --- the feed -----------------------------------------------------------------------------------------

export interface ProgressOptions {
  analysisId: string;
  /** New, not-yet-delivered events in order (never a duplicate of a delivered `seq`). */
  onEvents: (events: ProgressEvent[]) => void;
  onConnection?: (connection: Connection) => void;
  /** The terminal event was delivered (or the poll said the analysis is over). */
  onTerminal?: (event: ProgressEvent | null) => void;
  fetchFn?: typeof fetch;
  /** Waits ``ms`` or until aborted (injectable for tests). */
  sleep?: (ms: number, signal: AbortSignal) => Promise<void>;
  /** Consecutive failed stream connections before falling back to polling. */
  maxStreamFailures?: number;
  pollMs?: number;
  backoffMs?: readonly number[];
}

type StreamOutcome = "terminal" | "closed" | "error" | "expired" | "gone" | "unsupported" | "aborted";

const POLL_PAGE = 200;

function defaultSleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted) return resolve();
    const timer = setTimeout(done, ms);
    function done() {
      clearTimeout(timer);
      signal.removeEventListener("abort", done);
      resolve();
    }
    signal.addEventListener("abort", done);
  });
}

/** Start the feed; the returned function stops it (aborts the stream, cancels timers). */
export function startProgress(options: ProgressOptions): () => void {
  const controller = new AbortController();
  const { signal } = controller;
  const fetchFn = options.fetchFn ?? ((...args: Parameters<typeof fetch>) => fetch(...args));
  const sleep = options.sleep ?? defaultSleep;
  const maxFailures = options.maxStreamFailures ?? 3;
  const pollMs = options.pollMs ?? 2000;
  const backoff = options.backoffMs ?? [1000, 2000, 4000, 8000, 15000];
  let cursor = -1;
  let failures = 0;
  let finished = false;

  const connection = (value: Connection) => {
    if (!signal.aborted) options.onConnection?.(value);
  };

  /** Deliver only events beyond the cursor, so replays and polls never repeat an event. */
  const deliver = (events: ProgressEvent[]): ProgressEvent | null => {
    if (signal.aborted) return null;
    const fresh = events.filter((event) => event.seq > cursor);
    if (fresh.length === 0) return null;
    cursor = Math.max(cursor, ...fresh.map((event) => event.seq));
    options.onEvents(fresh);
    return fresh.find((event) => TERMINAL_TYPES.has(event.type)) ?? null;
  };

  const finish = (event: ProgressEvent | null) => {
    if (finished) return;
    finished = true;
    connection("closed");
    if (!signal.aborted) options.onTerminal?.(event);
  };

  async function streamOnce(): Promise<{ outcome: StreamOutcome; progressed: boolean }> {
    let progressed = false;
    const headers: Record<string, string> = { Accept: "text/event-stream" };
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
    if (cursor >= 0) headers["Last-Event-ID"] = String(cursor);
    let response: Response;
    try {
      response = await fetchFn(`/api/v1/analyses/${options.analysisId}/events`, { headers, signal });
    } catch {
      return { outcome: signal.aborted ? "aborted" : "error", progressed };
    }
    if (response.status === 401) {
      reportUnauthorized();
      return { outcome: "expired", progressed };
    }
    if (response.status === 403 || response.status === 404) return { outcome: "gone", progressed };
    if (!response.ok) return { outcome: "error", progressed };
    if (!response.body) return { outcome: "unsupported", progressed };
    connection("live");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    const parser = new SseParser();
    try {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) return { outcome: "closed", progressed };
        const batch: ProgressEvent[] = [];
        for (const frame of parser.push(decoder.decode(value, { stream: true }))) {
          if (frame.event === "auth_expired") {
            reportUnauthorized(); // the token expired: sign-in is required again
            return { outcome: "expired", progressed };
          }
          const event = parseEvent(frame);
          if (event) batch.push(event);
        }
        if (batch.length > 0) {
          progressed = true;
          const terminal = deliver(batch);
          if (terminal) {
            finish(terminal);
            return { outcome: "terminal", progressed };
          }
        }
      }
    } catch {
      return { outcome: signal.aborted ? "aborted" : "error", progressed };
    } finally {
      void reader.cancel().catch(() => undefined);
    }
  }

  async function poll(): Promise<void> {
    connection("polling");
    let delay = pollMs;
    while (!signal.aborted) {
      try {
        const page = await request<ProgressPage>(`/analyses/${options.analysisId}/progress`, {
          query: { after: cursor, limit: POLL_PAGE },
        });
        if (signal.aborted) return;
        const terminal = deliver(page.events);
        if (terminal || page.terminal) {
          finish(terminal);
          return;
        }
        delay = page.events.length >= POLL_PAGE ? 0 : pollMs; // more waiting: no pause
      } catch (error) {
        if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
          connection("unavailable");
          return;
        }
        delay = Math.min(Math.max(delay, pollMs) * 2, 15000); // back off, keep trying
      }
      await sleep(delay, signal);
    }
  }

  async function run(): Promise<void> {
    connection("connecting");
    while (!signal.aborted && !finished) {
      const { outcome, progressed } = await streamOnce();
      if (signal.aborted || finished) return;
      if (outcome === "expired") return connection("closed");
      if (outcome === "gone") return connection("unavailable");
      if (outcome === "unsupported") return poll();
      failures = progressed ? 0 : failures + 1;
      if (failures >= maxFailures) return poll();
      connection("reconnecting");
      await sleep(progressed ? 500 : (backoff[Math.min(failures - 1, backoff.length - 1)] ?? 1000), signal);
    }
  }

  void run();
  return () => controller.abort();
}
