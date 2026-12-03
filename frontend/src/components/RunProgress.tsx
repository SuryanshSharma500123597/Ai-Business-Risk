import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { mergeEvents, startProgress, type Connection, type ProgressEvent } from "../api/progress";
import { summarize, type StepState } from "../lib/progress";

const CONNECTION_TEXT: Record<Connection, string> = {
  connecting: "Connecting to live progress…",
  live: "Live",
  reconnecting: "Reconnecting to live progress…",
  polling: "Live streaming is unavailable; checking for progress every 2 seconds",
  closed: "Progress feed closed",
  unavailable: "Live progress is not available for this analysis",
};

const STEP_TEXT: Record<StepState, string> = {
  running: "in progress",
  done: "done",
  error: "failed",
  interrupted: "waiting for you",
};

/**
 * The feed of one analysis: connects while mounted (the page mounts it only while the analysis is
 * pending or running), and aborts the stream and every timer when it unmounts or the analysis
 * changes. A terminal event refreshes the analysis queries so the page moves on to the results.
 */
export function useRunProgress(analysisId: string) {
  const queryClient = useQueryClient();
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [connection, setConnection] = useState<Connection>("connecting");

  useEffect(() => {
    setEvents([]);
    setConnection("connecting");
    return startProgress({
      analysisId,
      onEvents: (batch) => setEvents((current) => mergeEvents(current, batch)),
      onConnection: setConnection,
      onTerminal: () => {
        void queryClient.invalidateQueries({ queryKey: ["analysis", analysisId] });
        void queryClient.invalidateQueries({ queryKey: ["analyses"] });
        void queryClient.invalidateQueries({ queryKey: ["dashboard"] });
      },
    });
  }, [analysisId, queryClient]);

  return { events, connection };
}

export function RunProgress({ analysisId }: { analysisId: string }) {
  const { events, connection } = useRunProgress(analysisId);
  const summary = useMemo(() => summarize(events), [events]);
  const fallback = connection === "polling";

  let activity = "Waiting for the analysis to start…";
  if (summary.terminal) activity = summary.terminal.message;
  else if (summary.paused) activity = "Paused: your scenario is waiting for confirmation.";
  else if (summary.current) activity = `Now: ${summary.current.label}`;
  else if (summary.started) activity = summary.resumed ? "Resumed." : "Starting…";

  return (
    <div className="progress-feed" data-testid="run-progress">
      <p className="small muted" style={{ margin: "0.6rem 0 0" }}>
        <span className={`pill ${fallback ? "warn" : connection === "live" ? "ok" : ""}`}>
          {CONNECTION_TEXT[connection]}
        </span>
      </p>
      <p style={{ margin: "0.5rem 0 0" }} aria-live="polite">
        <strong>{activity}</strong>
        {summary.completedCount > 0 && (
          <span className="muted small">
            {" "}
            · {summary.completedCount} step{summary.completedCount === 1 ? "" : "s"} done
          </span>
        )}
      </p>

      {summary.steps.length > 0 && (
        <ol className="timeline" aria-label="Analysis steps">
          {summary.steps.map((step) => (
            <li key={step.seq} className={`step ${step.state}`}>
              <span className="step-name">{step.label}</span>
              <span className="muted small"> — {STEP_TEXT[step.state]}</span>
            </li>
          ))}
        </ol>
      )}

      {summary.llmCalls > 0 && (
        <p className="small muted" style={{ margin: "0.5rem 0 0" }}>
          AI calls: {summary.llmCalls}
          {summary.llmFailed > 0 ? ` (${summary.llmFailed} failed)` : ""}
          {summary.tokens !== null ? ` · ${summary.tokens.toLocaleString("en-IN")} tokens reported` : ""}
        </p>
      )}

      {summary.guardrails.length > 0 && (
        <div style={{ marginTop: "0.5rem" }}>
          <strong className="small">Safety checks</strong>
          <ul className="timeline" aria-label="Guardrail events">
            {summary.guardrails.map((g) => (
              <li key={g.seq} className={`step ${g.severity === "info" ? "done" : "interrupted"}`}>
                <span className="step-name">{g.rule.replace(/_/g, " ")}</span>
                <span className="muted small"> — {g.action}: {g.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {summary.skipped > 0 && (
        <p className="small muted" role="note" style={{ margin: "0.5rem 0 0" }}>
          {summary.skipped} progress update{summary.skipped === 1 ? " was" : "s were"} skipped. The
          analysis itself is not affected.
        </p>
      )}
    </div>
  );
}
