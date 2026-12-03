import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import * as progressApi from "../api/progress";
import type { Connection, ProgressEvent, ProgressOptions } from "../api/progress";
import { summarize } from "../lib/progress";
import { RunProgress } from "./RunProgress";

const AID = "a1";
const ev = (seq: number, type: string, extra: Record<string, unknown> = {}): ProgressEvent => ({
  analysis_id: AID,
  seq,
  type,
  ts: "2026-12-02T10:00:00Z",
  ...extra,
});
const started = (seq: number, node: string) => ev(seq, "node_started", { node, agent: null });
const done = (seq: number, node: string, status = "ok") =>
  ev(seq, "node_completed", { node, agent: null, status, latency_ms: 12, summary: { llm_calls: 0, keys: [] } });

let options: ProgressOptions | null = null;
const stop = vi.fn();

function mountFeed(analysisId = AID, client = new QueryClient()) {
  vi.spyOn(progressApi, "startProgress").mockImplementation((opts: ProgressOptions) => {
    options = opts;
    return stop;
  });
  const view = render(
    <QueryClientProvider client={client}>
      <RunProgress key={analysisId} analysisId={analysisId} />
    </QueryClientProvider>,
  );
  return { ...view, client };
}

function feed(events: ProgressEvent[], connection?: Connection) {
  act(() => {
    options?.onEvents(events);
    if (connection) options?.onConnection?.(connection);
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  stop.mockReset();
  options = null;
});

describe("summarize", () => {
  it("tracks steps, the current step and the completed count without inventing a percentage", () => {
    const s = summarize([ev(0, "run_started"), started(1, "validate_data"), done(2, "validate_data"), started(3, "supervisor")]);
    expect(s.steps.map((x) => [x.label, x.state])).toEqual([
      ["Checking the company data", "done"],
      ["Planning the analysis", "running"],
    ]);
    expect(s.current?.node).toBe("supervisor");
    expect(s.completedCount).toBe(1);
    expect(Object.keys(s)).not.toContain("percent");
  });

  it("marks a failed node, an interrupted node, and pairs the re-run of the interrupted node", () => {
    const s = summarize([
      started(0, "financial"),
      done(1, "financial", "error"),
      started(2, "scenario_translator"),
      ev(3, "node_interrupted", { node: "scenario_translator" }),
      ev(4, "paused"),
      ev(5, "resumed"),
      started(6, "scenario_translator"),
      done(7, "scenario_translator"),
    ]);
    expect(s.steps.map((x) => x.state)).toEqual(["error", "interrupted", "done"]);
    expect(s.paused).toBe(false);
    expect(s.resumed).toBe(true);
  });

  it("counts LLM calls and only sums tokens the provider reported", () => {
    const none = summarize([ev(0, "llm_call", { status: "ok", tokens_in: null, tokens_out: null })]);
    expect(none.llmCalls).toBe(1);
    expect(none.tokens).toBeNull(); // unknown is not zero
    const some = summarize([
      ev(0, "llm_call", { status: "ok", tokens_in: 10, tokens_out: 5 }),
      ev(1, "llm_call", { status: "error", tokens_in: null, tokens_out: null }),
    ]);
    expect(some).toMatchObject({ llmCalls: 2, llmFailed: 1, tokens: 15 });
  });

  it("reads terminal outcomes, gaps and guardrail events", () => {
    expect(summarize([ev(0, "completed", { status: "needs_review" })]).terminal?.kind).toBe("needs_review");
    expect(summarize([ev(0, "completed", { status: "completed" })]).terminal?.kind).toBe("completed");
    expect(summarize([ev(0, "failed", { error: { code: "X", message: "coverage too low" } })]).terminal).toEqual({
      kind: "failed",
      message: "coverage too low",
    });
    expect(summarize([ev(0, "cancelled")]).terminal?.kind).toBe("cancelled");
    const s = summarize([
      ev(0, "progress_gap", { dropped: 4 }),
      ev(1, "guardrail_event", { rule: "human_review", severity: "degrade", action: "human_review", detail: "d" }),
    ]);
    expect(s.skipped).toBe(4);
    expect(s.guardrails[0]).toMatchObject({ rule: "human_review", action: "human_review" });
  });
});

describe("RunProgress", () => {
  it("connects once for the analysis and shows the connection state", () => {
    mountFeed();
    expect(progressApi.startProgress).toHaveBeenCalledTimes(1);
    expect(options?.analysisId).toBe(AID);
    expect(screen.getByText("Connecting to live progress…")).toBeInTheDocument();
    feed([], "live");
    expect(screen.getByText("Live")).toBeInTheDocument();
  });

  it("shows the current step, completed steps and guardrail events in plain language", () => {
    mountFeed();
    feed(
      [
        ev(0, "run_started"),
        started(1, "validate_data"),
        done(2, "validate_data"),
        started(3, "financial"),
        ev(4, "guardrail_event", { rule: "numeric_verifier", severity: "info", action: "executed", detail: "verification passed" }),
      ],
      "live",
    );
    expect(screen.getByText("Now: Financial specialist")).toBeInTheDocument();
    expect(screen.getByText(/1 step done/)).toBeInTheDocument();
    const steps = within(screen.getByRole("list", { name: "Analysis steps" })).getAllByRole("listitem");
    expect(steps).toHaveLength(2);
    expect(steps[0]).toHaveTextContent("Checking the company data — done");
    expect(steps[1]).toHaveTextContent("Financial specialist — in progress");
    expect(screen.getByRole("list", { name: "Guardrail events" })).toHaveTextContent("verification passed");
    expect(document.body.textContent).not.toMatch(/\d+\s?%/); // no invented progress percentage
  });

  it("does not repeat an event that arrives twice", () => {
    mountFeed();
    feed([started(0, "validate_data")]);
    feed([started(0, "validate_data"), done(1, "validate_data")]); // a replay overlaps
    expect(within(screen.getByRole("list", { name: "Analysis steps" })).getAllByRole("listitem")).toHaveLength(1);
  });

  it("shows the paused and resumed states", () => {
    mountFeed();
    feed([started(0, "scenario_translator"), ev(1, "node_interrupted", { node: "scenario_translator" }), ev(2, "paused")]);
    expect(screen.getByText(/Paused: your scenario is waiting for confirmation/)).toBeInTheDocument();
    feed([ev(3, "resumed"), started(4, "scenario_translator")]);
    expect(screen.getByText("Now: Translating the scenario")).toBeInTheDocument();
  });

  it("shows LLM activity without prompts and reports tokens only when known", () => {
    mountFeed();
    feed([ev(0, "llm_call", { purpose: "supervisor", status: "ok", tokens_in: null, tokens_out: null, provider: "p" })]);
    expect(screen.getByText(/AI calls: 1/)).toBeInTheDocument();
    expect(screen.queryByText(/tokens reported/)).not.toBeInTheDocument();
    feed([ev(1, "llm_call", { purpose: "financial", status: "ok", tokens_in: 100, tokens_out: 20 })]);
    expect(screen.getByText(/AI calls: 2 · 120 tokens reported/)).toBeInTheDocument();
  });

  it("tells the user when progress updates were skipped", () => {
    mountFeed();
    feed([ev(0, "progress_gap", { dropped: 3, reasons: { cap: 3 } })]);
    expect(screen.getByRole("note")).toHaveTextContent("3 progress updates were skipped");
  });

  it("shows the terminal outcome from the committed event", () => {
    mountFeed();
    feed([ev(0, "failed", { error: { code: "DATA_COVERAGE_LOW", message: "coverage below 70%" } })]);
    expect(screen.getByText("coverage below 70%")).toBeInTheDocument();
    feed([ev(1, "completed", { status: "needs_review" })]);
    expect(screen.getByText("Finished, and flagged for human review.")).toBeInTheDocument();
  });

  it("shows a subtle fallback indicator and stays usable while polling", () => {
    mountFeed();
    feed([started(0, "validate_data")], "polling");
    expect(screen.getByText(/Live streaming is unavailable; checking for progress every 2 seconds/)).toBeInTheDocument();
    expect(screen.getByText("Now: Checking the company data")).toBeInTheDocument();
    feed([done(1, "validate_data")]);
    expect(screen.getByText(/1 step done/)).toBeInTheDocument();
  });

  it("refreshes the analysis queries when the terminal event arrives", () => {
    const { client } = mountFeed();
    const invalidate = vi.spyOn(client, "invalidateQueries");
    act(() => options?.onTerminal?.(ev(5, "completed", { status: "completed" })));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["analysis", AID] });
  });

  it("stops the stream when the page unmounts and restarts for another analysis", () => {
    const { unmount, rerender, client } = mountFeed();
    expect(stop).not.toHaveBeenCalled();
    rerender(
      <QueryClientProvider client={client}>
        <RunProgress key="a2" analysisId="a2" />
      </QueryClientProvider>,
    );
    expect(stop).toHaveBeenCalledTimes(1); // the old feed was cleaned up
    expect(options?.analysisId).toBe("a2");
    expect(progressApi.startProgress).toHaveBeenCalledTimes(2);
    feed([started(0, "validate_data")]);
    expect(screen.getByText("Now: Checking the company data")).toBeInTheDocument();
    unmount();
    expect(stop).toHaveBeenCalledTimes(2);
  });

  it("clears the old timeline when the analysis changes", () => {
    const { rerender, client } = mountFeed();
    feed([started(0, "validate_data")]);
    rerender(
      <QueryClientProvider client={client}>
        <RunProgress key="a2" analysisId="a2" />
      </QueryClientProvider>,
    );
    expect(screen.queryByRole("list", { name: "Analysis steps" })).not.toBeInTheDocument();
  });
});
