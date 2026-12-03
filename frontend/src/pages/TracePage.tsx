import { ApiError } from "../api/client";
import { useTrace } from "../api/queries";
import { EmptyState, ErrorState, Loading, Notice, StatusBadge } from "../components/ui";
import { EM_DASH, fmtDateTime, fmtNumber, titleCase } from "../lib/format";
import { useAnalysisContext } from "./AnalysisLayout";

/** The backend returns free-form values (string or JSON) for summaries and details. */
export function detailText(detail: unknown): string {
  if (detail === null || detail === undefined || detail === "") return EM_DASH;
  return typeof detail === "string" ? detail : JSON.stringify(detail);
}

export function TracePage() {
  const { analysisId } = useAnalysisContext();
  const trace = useTrace(analysisId, true);

  if (trace.isPending) return <Loading label="Loading trace" />;
  if (trace.isError) {
    if (trace.error instanceof ApiError && trace.error.status === 409) {
      return <EmptyState title="No trace yet">The run has not started, or has not recorded any steps.</EmptyState>;
    }
    return <ErrorState error={trace.error} onRetry={() => void trace.refetch()} />;
  }

  const t = trace.data;
  const u = t.usage;
  return (
    <>
      <section className="card" aria-labelledby="tr-run">
        <h2 id="tr-run">Run</h2>
        <div className="row">
          <StatusBadge status={t.run.status} />
          <span className="small muted">
            Graph <code>{t.run.graph_version ?? EM_DASH}</code> · started {fmtDateTime(t.run.started_at)} · ended{" "}
            {fmtDateTime(t.run.ended_at)}
          </span>
        </div>
        <p className="small muted" style={{ marginBottom: 0 }}>
          {String(u["steps"] ?? 0)} step(s), {String(u["steps_failed"] ?? 0)} failed · {String(u["llm_calls"] ?? 0)} LLM call(s) ·{" "}
          {fmtNumber(Number(u["tokens_in"] ?? 0), 0)} tokens in / {fmtNumber(Number(u["tokens_out"] ?? 0), 0)} out
          {Number(u["calls_without_usage"] ?? 0) > 0 && ` (${String(u["calls_without_usage"])} call(s) reported no usage)`}
        </p>
      </section>

      <section className="card" aria-labelledby="tr-steps">
        <h2 id="tr-steps">Agent and node steps</h2>
        {t.steps.length === 0 ? (
          <EmptyState title="No steps recorded" />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th className="num">#</th>
                  <th>Node</th>
                  <th>Status</th>
                  <th className="num">Latency</th>
                  <th>Output</th>
                </tr>
              </thead>
              <tbody>
                {t.steps.map((s) => (
                  <tr key={s.seq}>
                    <td className="num">{s.seq}</td>
                    <td>
                      {titleCase(s.node)}
                      {s.agent && <div className="small muted">{s.agent}</div>}
                    </td>
                    <td>
                      <StatusBadge status={s.status} />
                    </td>
                    <td className="num">{s.latency_ms === null ? EM_DASH : `${fmtNumber(s.latency_ms, 0)} ms`}</td>
                    <td className="small">
                      {detailText(s.output_summary)}
                      {s.error ? <div style={{ color: "var(--risk-critical)" }}>{detailText(s.error)}</div> : null}
                      {s.tool_calls.length > 0 && <div className="muted">{s.tool_calls.length} tool call(s)</div>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="tr-guard">
        <h2 id="tr-guard">Guardrail events</h2>
        {t.guardrail_events.length === 0 ? (
          <EmptyState title="No guardrail events" />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th className="num">#</th>
                  <th>Rule</th>
                  <th>Severity</th>
                  <th>Action</th>
                  <th>Detail</th>
                </tr>
              </thead>
              <tbody>
                {t.guardrail_events.map((e) => (
                  <tr key={e.seq}>
                    <td className="num">{e.seq}</td>
                    <td>{titleCase(e.rule)}</td>
                    <td>{titleCase(e.severity)}</td>
                    <td>{titleCase(e.action)}</td>
                    <td className="small">{detailText(e.detail)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="tr-llm">
        <h2 id="tr-llm">LLM calls</h2>
        {t.llm_calls.length === 0 ? (
          <EmptyState title="No LLM calls">
            This run used no LLM (none configured, or none needed). Every score comes from the deterministic
            engine.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th className="num">#</th>
                  <th>Provider / model</th>
                  <th>Purpose</th>
                  <th>Status</th>
                  <th className="num">Tokens in / out</th>
                  <th className="num">Latency</th>
                </tr>
              </thead>
              <tbody>
                {t.llm_calls.map((c) => (
                  <tr key={c.seq}>
                    <td className="num">{c.seq}</td>
                    <td>
                      {c.provider ?? EM_DASH} / {c.model ?? EM_DASH}
                    </td>
                    <td>{c.purpose ? titleCase(c.purpose) : EM_DASH}</td>
                    <td>
                      <StatusBadge status={c.status} />
                    </td>
                    <td className="num">
                      {c.tokens_in ?? EM_DASH} / {c.tokens_out ?? EM_DASH}
                    </td>
                    <td className="num">{c.latency_ms === null ? EM_DASH : `${fmtNumber(c.latency_ms, 0)} ms`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {!u["instrumented"] && <Notice tone="info">This run predates step instrumentation, so steps are reconstructed from guardrail events.</Notice>}
    </>
  );
}
