import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setToken, setUnauthorizedHandler } from "./client";
import {
  mergeEvents,
  parseEvent,
  SseParser,
  startProgress,
  type Connection,
  type ProgressEvent,
  type ProgressOptions,
} from "./progress";

const AID = "a1";
const enc = new TextEncoder();

function ev(seq: number, type = "node_started", extra: Record<string, unknown> = {}): ProgressEvent {
  return { analysis_id: AID, seq, type, ts: "2026-12-02T10:00:00Z", node: "n", ...extra };
}

function frame(event: ProgressEvent): string {
  return `id: ${event.seq}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`;
}

/** A streaming Response that sends ``chunks`` and then closes (or stays open until aborted). */
function sse(chunks: string[], opts: { hold?: boolean; signal?: AbortSignal | null } = {}): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(enc.encode(chunk));
      if (!opts.hold) controller.close();
      else opts.signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")));
    },
  });
  return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

interface Harness {
  events: ProgressEvent[];
  connections: Connection[];
  terminals: (ProgressEvent | null)[];
  sleeps: number[];
  done: Promise<void>;
  stop: () => void;
}

/** Start the feed with a scripted fetch; ``done`` resolves when it reaches a resting state. */
function start(
  fetchFn: (url: string, init: RequestInit | undefined) => Promise<Response> | Response,
  options: Partial<ProgressOptions> = {},
): Harness {
  const h: Harness = { events: [], connections: [], terminals: [], sleeps: [], done: Promise.resolve(), stop: () => {} };
  let rest: () => void = () => {};
  h.done = new Promise<void>((resolve) => {
    rest = resolve;
  });
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) =>
    fetchFn(String(input), init),
  );
  vi.stubGlobal("fetch", fetchMock);
  h.stop = startProgress({
    analysisId: AID,
    onEvents: (batch) => h.events.push(...batch),
    onConnection: (c) => {
      h.connections.push(c);
      if (c === "closed" || c === "unavailable") rest();
    },
    onTerminal: (e) => h.terminals.push(e),
    sleep: async (ms) => {
      h.sleeps.push(ms);
    },
    ...options,
  });
  return h;
}

beforeEach(() => {
  setToken("tok-123");
});
afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
  setUnauthorizedHandler(null);
});

describe("SseParser", () => {
  it("parses id, event and data frames", () => {
    const frames = new SseParser().push("id: 4\nevent: node_started\ndata: {\"a\":1}\n\n");
    expect(frames).toEqual([{ id: "4", event: "node_started", data: '{"a":1}' }]);
  });

  it("ignores comments (the heartbeat) and retry fields", () => {
    const parser = new SseParser();
    expect(parser.push(": ping\n\n")).toEqual([]);
    expect(parser.push("retry: 3000\n\n")).toEqual([]);
    expect(parser.push("event: x\ndata: 1\n\n")).toEqual([{ id: null, event: "x", data: "1" }]);
  });

  it("joins multi-line data and accepts CRLF line endings", () => {
    const frames = new SseParser().push("event: x\r\ndata: a\r\ndata: b\r\n\r\n");
    expect(frames).toEqual([{ id: null, event: "x", data: "a\nb" }]);
  });

  it("handles frames split across chunks, even between CR and LF", () => {
    const parser = new SseParser();
    const text = "id: 1\r\nevent: x\r\ndata: hello\r\n\r\n";
    const out = [];
    for (const ch of text) out.push(...parser.push(ch)); // one character at a time
    expect(out).toEqual([{ id: "1", event: "x", data: "hello" }]);
  });

  it("does not dispatch a frame without data and resets the event type between frames", () => {
    const parser = new SseParser();
    expect(parser.push("event: lonely\n\n")).toEqual([]);
    expect(parser.push("data: 2\n\n")).toEqual([{ id: null, event: "message", data: "2" }]);
  });
});

describe("parseEvent", () => {
  it("returns a progress event only for well-formed data", () => {
    expect(parseEvent({ id: "1", event: "x", data: JSON.stringify(ev(1)) })?.seq).toBe(1);
    expect(parseEvent({ id: null, event: "x", data: "not json" })).toBeNull();
    expect(parseEvent({ id: null, event: "x", data: '{"type":"a"}' })).toBeNull(); // no seq
    expect(parseEvent({ id: null, event: "x", data: "[1]" })).toBeNull();
    expect(parseEvent({ id: null, event: "x", data: "7" })).toBeNull();
  });
});

describe("mergeEvents", () => {
  it("appends in order and ignores events already held", () => {
    const first = mergeEvents([], [ev(0), ev(1)]);
    const second = mergeEvents(first, [ev(1), ev(2)]);
    expect(second.map((e) => e.seq)).toEqual([0, 1, 2]);
    expect(mergeEvents(second, [ev(0), ev(2)])).toBe(second); // nothing new: the same array
    expect(mergeEvents(second, [])).toBe(second);
  });

  it("sorts an out-of-order event into place and drops duplicates inside one batch", () => {
    const merged = mergeEvents([ev(0), ev(3)], [ev(2), ev(1), ev(2)]);
    expect(merged.map((e) => e.seq)).toEqual([0, 1, 2, 3]);
  });
});

describe("startProgress: the stream", () => {
  it("delivers events in order with the bearer header and stops at the terminal event", async () => {
    const calls: { url: string; init: RequestInit | undefined }[] = [];
    const h = start((url, init) => {
      calls.push({ url, init });
      return sse(["retry: 3000\n\n", frame(ev(0, "run_started")), ": ping\n\n", frame(ev(1)) + frame(ev(2, "completed", { status: "completed" }))]);
    });
    await h.done;
    expect(h.events.map((e) => e.seq)).toEqual([0, 1, 2]);
    expect(h.terminals).toHaveLength(1);
    expect(h.terminals[0]?.type).toBe("completed");
    expect(h.connections).toEqual(["connecting", "live", "closed"]);
    expect(calls).toHaveLength(1); // no reconnect after the terminal event
    expect(calls[0]?.url).toBe(`/api/v1/analyses/${AID}/events`);
    expect(calls[0]?.url).not.toContain("tok-123"); // never a token in the URL
    const headers = calls[0]?.init?.headers as Record<string, string>;
    expect(headers["Authorization"]).toBe("Bearer tok-123");
    expect(headers["Accept"]).toBe("text/event-stream");
    expect(headers["Last-Event-ID"]).toBeUndefined(); // the first connection replays from the start
  });

  it("reconnects from the last processed seq with Last-Event-ID and shows no duplicates", async () => {
    let call = 0;
    const seenHeaders: (string | undefined)[] = [];
    const h = start((_url, init) => {
      call += 1;
      seenHeaders.push((init?.headers as Record<string, string>)["Last-Event-ID"]);
      if (call === 1) return sse([frame(ev(0, "run_started")), frame(ev(1))]); // then the stream drops
      // the server replays after seq 1, but a proxy retry also repeats seq 1
      return sse([frame(ev(1)), frame(ev(2)), frame(ev(3, "completed", { status: "completed" }))]);
    });
    await h.done;
    expect(seenHeaders).toEqual([undefined, "1"]);
    expect(h.events.map((e) => e.seq)).toEqual([0, 1, 2, 3]); // each seq delivered exactly once
    expect(h.connections).toContain("reconnecting");
    expect(h.sleeps).toEqual([500]); // a short pause, not an error backoff: the stream had progressed
  });

  it("stops reconnecting once the terminal event has been delivered", async () => {
    let call = 0;
    const h = start(() => {
      call += 1;
      return sse([frame(ev(0, "failed", { error: { code: "X", message: "m" } }))]);
    });
    await h.done;
    expect(call).toBe(1);
    expect(h.sleeps).toEqual([]);
    expect(h.terminals[0]?.type).toBe("failed");
  });

  it("backs off on server errors and falls back to polling after three failed connections", async () => {
    const urls: string[] = [];
    const h = start((url) => {
      urls.push(url);
      if (url.endsWith("/events")) return json({ error: { code: "INTERNAL_ERROR", message: "x", details: {} } }, 500);
      return json({ events: [ev(0), ev(1, "completed", { status: "completed" })], last_seq: 1, status: "completed", terminal: true });
    });
    await h.done;
    expect(urls.filter((u) => u.endsWith("/events"))).toHaveLength(3);
    expect(h.sleeps).toEqual([1000, 2000]); // backoff between the failed connections
    expect(h.connections).toContain("polling");
    expect(h.events.map((e) => e.seq)).toEqual([0, 1]);
    expect(h.terminals).toHaveLength(1);
  });

  it("falls back to polling at once when streaming is unsupported (no response body)", async () => {
    const urls: string[] = [];
    const h = start((url) => {
      urls.push(url);
      if (url.endsWith("/events")) return new Response(null, { status: 200 });
      return json({ events: [ev(0, "completed", { status: "completed" })], last_seq: 0, status: "completed", terminal: true });
    });
    await h.done;
    expect(urls.filter((u) => u.endsWith("/events"))).toHaveLength(1);
    expect(h.connections).toEqual(["connecting", "polling", "closed"]);
  });

  it("treats a network failure like any failed connection", async () => {
    let streams = 0;
    const h = start((url) => {
      if (url.endsWith("/events")) {
        streams += 1;
        throw new TypeError("network down");
      }
      return json({ events: [], last_seq: -1, status: "cancelled", terminal: true });
    });
    await h.done;
    expect(streams).toBe(3);
    expect(h.terminals).toEqual([null]); // the poll reported the end with no event to show
  });

  it("does nothing more after a 404 (the analysis is not available to this user)", async () => {
    let calls = 0;
    const h = start(() => {
      calls += 1;
      return json({ error: { code: "NOT_FOUND", message: "x", details: {} } }, 404);
    });
    await h.done;
    expect(calls).toBe(1);
    expect(h.connections).toEqual(["connecting", "unavailable"]);
  });
});

describe("startProgress: authentication", () => {
  it("reports an expired session on a 401 and does not retry", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    let calls = 0;
    const h = start(() => {
      calls += 1;
      return json({ error: { code: "UNAUTHORIZED", message: "x", details: {} } }, 401);
    });
    await h.done;
    expect(handler).toHaveBeenCalledTimes(1);
    expect(calls).toBe(1);
    expect(h.connections.at(-1)).toBe("closed");
  });

  it("handles the stream's auth_expired notice: signs out, stops, never reconnects", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    let calls = 0;
    const h = start(() => {
      calls += 1;
      return sse([frame(ev(0, "run_started")), 'event: auth_expired\ndata: {"reason":"token_expired"}\n\n']);
    });
    await h.done;
    expect(handler).toHaveBeenCalledTimes(1);
    expect(calls).toBe(1);
    expect(h.events.map((e) => e.seq)).toEqual([0]); // what arrived before the expiry is kept
    expect(h.terminals).toEqual([]); // an expiry is not a terminal event of the analysis
  });
});

describe("startProgress: polling", () => {
  it("uses the last cursor, never refetches history, and stops on the terminal page", async () => {
    const afters: string[] = [];
    let page = 0;
    const h = start(
      (url) => {
        if (url.endsWith("/events")) return new Response(null, { status: 200 });
        const query = new URL(url, "http://localhost").searchParams;
        afters.push(`${query.get("after")}:${query.get("limit")}`);
        page += 1;
        if (page === 1) return json({ events: [ev(0), ev(1)], last_seq: 1, status: "running", terminal: false });
        if (page === 2) return json({ events: [], last_seq: 1, status: "running", terminal: false });
        return json({ events: [ev(2, "completed", { status: "completed" })], last_seq: 2, status: "completed", terminal: true });
      },
      { pollMs: 2000 },
    );
    await h.done;
    expect(afters).toEqual(["-1:200", "1:200", "1:200"]); // the cursor advances; no full refetch
    expect(h.events.map((e) => e.seq)).toEqual([0, 1, 2]);
    expect(h.sleeps).toEqual([2000, 2000]); // paced, and not after the terminal page
    expect(h.terminals).toHaveLength(1);
  });

  it("drops events it already has when a poll overlaps the stream", async () => {
    let calls = 0;
    const h = start((url) => {
      if (url.endsWith("/events")) {
        calls += 1;
        return calls === 1 ? sse([frame(ev(0, "run_started")), frame(ev(1))]) : json({}, 500);
      }
      return json({ events: [ev(0), ev(1), ev(2, "completed", { status: "completed" })], last_seq: 2, status: "completed", terminal: true });
    }, { maxStreamFailures: 1 });
    await h.done;
    expect(h.events.map((e) => e.seq)).toEqual([0, 1, 2]);
  });

  it("backs off and keeps polling through transient errors", async () => {
    let page = 0;
    const h = start(
      (url) => {
        if (url.endsWith("/events")) return new Response(null, { status: 200 });
        page += 1;
        if (page < 3) return json({ error: { code: "INTERNAL_ERROR", message: "x", details: {} } }, 500);
        return json({ events: [], last_seq: -1, status: "completed", terminal: true });
      },
      { pollMs: 2000 },
    );
    await h.done;
    expect(h.sleeps).toEqual([4000, 8000]); // backs off, never gives up
  });

  it("gives up quietly when the progress endpoint says 404", async () => {
    const h = start((url) =>
      url.endsWith("/events") ? new Response(null, { status: 200 }) : json({ error: { code: "NOT_FOUND", message: "x", details: {} } }, 404),
    );
    await h.done;
    expect(h.connections.at(-1)).toBe("unavailable");
  });
});

describe("startProgress: cleanup", () => {
  it("aborts the in-flight stream on stop and delivers nothing afterwards", async () => {
    let signal: AbortSignal | null | undefined;
    let controllerRef: ReadableStreamDefaultController<Uint8Array> | null = null;
    const h = start((_url, init) => {
      signal = init?.signal;
      const body = new ReadableStream<Uint8Array>({
        start(controller) {
          controllerRef = controller;
          controller.enqueue(enc.encode(frame(ev(0, "run_started"))));
          init?.signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")));
        },
      });
      return new Response(body, { status: 200 });
    });
    await vi.waitFor(() => expect(h.events).toHaveLength(1));
    expect(signal?.aborted).toBe(false);
    h.stop();
    expect(signal?.aborted).toBe(true); // the request was aborted
    const before = h.connections.length;
    try {
      (controllerRef as ReadableStreamDefaultController<Uint8Array> | null)?.enqueue(enc.encode(frame(ev(1))));
    } catch {
      /* the stream is already errored */
    }
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(h.events.map((e) => e.seq)).toEqual([0]); // nothing after stop()
    expect(h.connections).toHaveLength(before); // and no reconnect or state change after stop
    expect(h.terminals).toEqual([]);
  });

  it("does not reconnect after stop() even if the connection was failing", async () => {
    let calls = 0;
    const h = start(() => {
      calls += 1;
      return json({}, 500);
    }, {
      sleep: async (ms, signal) => {
        h.sleeps.push(ms);
        if (!signal.aborted) h.stop(); // the user leaves the page during the backoff
      },
    });
    await vi.waitFor(() => expect(h.sleeps.length).toBeGreaterThan(0));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(calls).toBe(1);
  });
});
