/** Turns the raw progress events into what a person watching an analysis wants to read. */
import type { ProgressEvent } from "../api/progress";

const NODE_LABELS: Record<string, string> = {
  validate_data: "Checking the company data",
  supervisor: "Planning the analysis",
  supervisor_gate: "Checking the plan",
  financial: "Financial specialist",
  market: "Market specialist",
  operational: "Operations specialist",
  macro: "Macroeconomic specialist",
  ml_anomaly: "Looking for anomalies",
  aggregator: "Combining the findings",
  scenario_translator: "Translating the scenario",
  guardrail_scenario_bounds: "Checking the scenario limits",
  stress_engine: "Running the stress test",
  mitigation: "Finding mitigations",
  report: "Writing the report",
  numeric_verifier: "Verifying every number",
  finalize: "Finishing up",
};

export function nodeLabel(node: string): string {
  const known = NODE_LABELS[node];
  if (known) return known;
  const words = node.replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "A step";
}

export type StepState = "running" | "done" | "error" | "interrupted";

export interface StepView {
  seq: number;
  node: string;
  label: string;
  state: StepState;
  latencyMs: number | null;
}

export interface GuardrailView {
  seq: number;
  rule: string;
  severity: string;
  action: string;
  detail: string;
}

export type TerminalKind = "completed" | "needs_review" | "failed" | "cancelled";

export interface TerminalView {
  kind: TerminalKind;
  message: string;
}

export interface ProgressSummary {
  started: boolean;
  steps: StepView[];
  current: StepView | null;
  completedCount: number;
  paused: boolean;
  resumed: boolean;
  llmCalls: number;
  llmFailed: number;
  /** Tokens the provider reported; ``null`` when no call reported any (never guessed). */
  tokens: number | null;
  guardrails: GuardrailView[];
  /** How many progress updates were discarded (the run itself is unaffected). */
  skipped: number;
  terminal: TerminalView | null;
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

export function summarize(events: readonly ProgressEvent[]): ProgressSummary {
  const steps: StepView[] = [];
  const guardrails: GuardrailView[] = [];
  const out: ProgressSummary = {
    started: false,
    steps,
    current: null,
    completedCount: 0,
    paused: false,
    resumed: false,
    llmCalls: 0,
    llmFailed: 0,
    tokens: null,
    guardrails,
    skipped: 0,
    terminal: null,
  };
  for (const event of events) {
    const node = text(event["node"]);
    switch (event.type) {
      case "run_started":
        out.started = true;
        break;
      case "node_started":
        out.started = true;
        steps.push({
          seq: event.seq,
          node,
          label: nodeLabel(node),
          state: "running",
          latencyMs: null,
        });
        break;
      case "node_completed":
      case "node_interrupted": {
        // the most recent still-running step of this node
        for (let i = steps.length - 1; i >= 0; i -= 1) {
          const step = steps[i] as StepView;
          if (step.node === node && step.state === "running") {
            step.state =
              event.type === "node_interrupted"
                ? "interrupted"
                : event["status"] === "error"
                  ? "error"
                  : "done";
            step.latencyMs = typeof event["latency_ms"] === "number" ? event["latency_ms"] : null;
            break;
          }
        }
        break;
      }
      case "paused":
        out.paused = true;
        break;
      case "resumed":
        out.paused = false;
        out.resumed = true;
        break;
      case "llm_call": {
        out.llmCalls += 1;
        if (event["status"] === "error") out.llmFailed += 1;
        const known = [event["tokens_in"], event["tokens_out"]].filter(
          (v): v is number => typeof v === "number",
        );
        if (known.length > 0) out.tokens = (out.tokens ?? 0) + known.reduce((a, b) => a + b, 0);
        break;
      }
      case "guardrail_event":
        guardrails.push({
          seq: event.seq,
          rule: text(event["rule"]),
          severity: text(event["severity"]),
          action: text(event["action"]),
          detail: text(event["detail"]),
        });
        break;
      case "progress_gap":
        out.skipped += count(event["dropped"]);
        break;
      case "completed": {
        const status = text(event["status"]);
        out.terminal =
          status === "needs_review"
            ? { kind: "needs_review", message: "Finished, and flagged for human review." }
            : { kind: "completed", message: "The analysis finished." };
        break;
      }
      case "failed": {
        const error = event["error"];
        const message =
          typeof error === "object" && error !== null
            ? text((error as Record<string, unknown>)["message"])
            : "";
        out.terminal = { kind: "failed", message: message || "The analysis failed." };
        break;
      }
      case "cancelled":
        out.terminal = { kind: "cancelled", message: "The analysis was cancelled." };
        break;
      default:
        break;
    }
  }
  out.completedCount = steps.filter((s) => s.state === "done").length;
  out.current = [...steps].reverse().find((s) => s.state === "running") ?? null;
  return out;
}
