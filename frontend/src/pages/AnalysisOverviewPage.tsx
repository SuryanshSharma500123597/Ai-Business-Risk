import { useMemo } from "react";
import { useAnomalies, useExplanations, useMitigations, useReport, useRisks, hasResults } from "../api/queries";
import { ApiError } from "../api/client";
import type { Risks } from "../api/types";
import { Chart, chartTheme } from "../components/Chart";
import { EmptyState, ErrorState, Loading, Notice, ScoreBar, SeverityBadge, StatusBadge } from "../components/ui";
import { buildMetricMeta } from "../lib/metricMeta";
import { fmtNumber, fmtScore, fmtFraction, fmtWithUnit, scoreTone, titleCase, EM_DASH } from "../lib/format";
import { useAnalysisContext } from "./AnalysisLayout";

export function riskRadarOption(risks: Risks) {
  const t = chartTheme();
  const names = Object.keys(risks.dimensions);
  return {
    tooltip: {},
    radar: {
      indicator: names.map((n) => ({ name: titleCase(n), max: 100 })),
      axisName: { color: t.muted },
      splitLine: { lineStyle: { color: t.border } },
      axisLine: { lineStyle: { color: t.border } },
      splitArea: { show: false },
    },
    series: [
      {
        type: "radar",
        data: [
          {
            name: "Risk score (0 low to 100 critical)",
            value: names.map((n) => risks.dimensions[n]?.score ?? 0),
          },
        ],
        areaStyle: { opacity: 0.18 },
        lineStyle: { color: t.accent },
        itemStyle: { color: t.accent },
      },
    ],
  };
}

function RiskResults() {
  const { analysisId } = useAnalysisContext();
  const risks = useRisks(analysisId, true);
  // Units and names come from the same source as the Explanations tab (the /risks endpoint has none).
  const explanations = useExplanations(analysisId, true);
  const meta = useMemo(() => buildMetricMeta(explanations.data), [explanations.data]);
  const option = useMemo(() => (risks.data ? riskRadarOption(risks.data) : null), [risks.data]);

  if (risks.isPending) return <Loading label="Loading risk results" />;
  if (risks.isError) return <ErrorState error={risks.error} onRetry={() => void risks.refetch()} />;

  const r = risks.data;
  const dims = Object.entries(r.dimensions).sort((a, b) => b[1].score - a[1].score);
  const sens = r.composite.sensitivity;
  const rank = sens.rank_stability;

  return (
    <>
      {!r.detail_available && (
        <Notice tone="warn">
          Per-metric detail was not stored for this run, so metric values and risk factors are unknown (not
          absent). Scores and contributions are the run’s own.
        </Notice>
      )}

      <div className="grid cols-2">
        <section className="card" aria-labelledby="composite">
          <h2 id="composite">Composite risk score</h2>
          <div className="row" style={{ alignItems: "flex-end", gap: "1.25rem" }}>
            <div className={`score-hero ${scoreTone(r.composite.score)}`}>{fmtScore(r.composite.score)}</div>
            <div>
              <SeverityBadge severity={r.composite.severity} />
              <div className="small muted">0 = low risk, 100 = critical</div>
            </div>
          </div>
          <p className="small muted" style={{ marginTop: "0.75rem" }}>
            Weights version <code>{r.composite.weights_version}</code>. Bands are engineering thresholds, not
            statistically calibrated. This is decision support, not financial advice.
          </p>
        </section>

        <section className="card" aria-labelledby="radar">
          <h2 id="radar">Dimension profile</h2>
          {option && <Chart option={option} label="Radar chart of the risk score for each dimension" />}
        </section>
      </div>

      <section className="card" aria-labelledby="dims">
        <h2 id="dims">Dimensions</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Dimension</th>
                <th className="num">Score</th>
                <th>Severity</th>
                <th>Level</th>
                <th className="num">Weight</th>
                <th className="num">Contribution</th>
              </tr>
            </thead>
            <tbody>
              {dims.map(([name, d]) => (
                <tr key={name}>
                  <td>{titleCase(name)}</td>
                  <td className="num">{fmtScore(d.score)}</td>
                  <td>
                    <SeverityBadge severity={d.severity} />
                  </td>
                  <td>
                    <ScoreBar score={d.score} />
                  </td>
                  <td className="num">{fmtFraction(r.composite.weights_used[name])}</td>
                  <td className="num">{fmtNumber(r.composite.contributions[name], 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <details style={{ marginTop: "0.75rem" }}>
          <summary>Metric scores by dimension</summary>
          {dims.map(([name, d]) => (
            <div key={name} style={{ marginTop: "0.75rem" }}>
              <h3>{titleCase(name)}</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th className="num">Value</th>
                      <th className="num">Score</th>
                      <th>Band source</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.metrics.map((m) => (
                      <tr key={m.formula_id}>
                        <td>
                          {meta.get(m.formula_id)?.name ?? <code>{m.formula_id}</code>}
                        </td>
                        <td className="num">{fmtWithUnit(m.value, meta.get(m.formula_id)?.unit)}</td>
                        <td className="num">{fmtScore(m.score)}</td>
                        <td>{m.band_source ? titleCase(m.band_source) : EM_DASH}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
        </details>
      </section>

      {r.factors.length > 0 && (
        <section className="card" aria-labelledby="factors">
          <h2 id="factors">Top risk factors</h2>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Dimension</th>
                  <th>Factor</th>
                  <th className="num">Value</th>
                  <th className="num">Score</th>
                  <th>Severity</th>
                </tr>
              </thead>
              <tbody>
                {r.factors.slice(0, 10).map((f) => (
                  <tr key={`${f.dimension}:${f.factor}`}>
                    <td>{titleCase(f.dimension)}</td>
                    <td>{f.factor}</td>
                    <td className="num">
                      {fmtWithUnit(f.value, f.formula_id ? meta.get(f.formula_id)?.unit : null)}
                    </td>
                    <td className="num">{fmtScore(f.score)}</td>
                    <td>{f.severity ? <SeverityBadge severity={f.severity} /> : EM_DASH}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <section className="card" aria-labelledby="sensitivity">
        <h2 id="sensitivity">Weight sensitivity</h2>
        <p className="small muted">
          How the composite changes when one dimension’s weight is lowered or raised by 20%.
          {sens.score_range !== null && <> Composite range across all perturbations: {fmtNumber(sens.score_range, 2)} points.</>}
        </p>
        {sens.per_weight.length === 0 ? (
          <EmptyState title="No sensitivity detail stored for this run" />
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Dimension</th>
                  <th className="num">Weight −20%</th>
                  <th className="num">Weight +20%</th>
                </tr>
              </thead>
              <tbody>
                {sens.per_weight.map((w) => (
                  <tr key={w.dimension}>
                    <td>{titleCase(w.dimension)}</td>
                    <td className="num">{fmtScore(w.minus20)}</td>
                    <td className="num">{fmtScore(w.plus20)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {rank && (
          <details style={{ marginTop: "0.75rem" }}>
            <summary>Rank stability (four separate measures)</summary>
            <ul>
              <li>Spearman mean: {fmtNumber(rank.spearman_mean, 3)} (min {fmtNumber(rank.spearman_min, 3)})</li>
              <li>Top-driver consistency: {fmtNumber(rank.top_driver_consistency, 3)}</li>
              <li>Severity-band consistency: {fmtNumber(rank.severity_band_consistency, 3)}</li>
              <li>
                Perturbations evaluated: {rank.scenarios_evaluated} (excluded {rank.scenarios_excluded})
              </li>
            </ul>
            {rank.caveats.map((c) => (
              <p key={c} className="small muted">
                {c}
              </p>
            ))}
          </details>
        )}
      </section>
    </>
  );
}

function MitigationsAndReport() {
  const { analysisId } = useAnalysisContext();
  const mitigations = useMitigations(analysisId, true);
  const report = useReport(analysisId, true);
  const anomalies = useAnomalies(analysisId, true);

  return (
    <>
      <section className="card" aria-labelledby="mitigations">
        <h2 id="mitigations">Mitigation candidates</h2>
        {mitigations.isPending ? (
          <Loading />
        ) : mitigations.isError ? (
          <ErrorState error={mitigations.error} onRetry={() => void mitigations.refetch()} />
        ) : mitigations.data.items.length === 0 ? (
          <EmptyState title="No mitigations for this run">
            Mitigations are matched to stress-test breaches, so a run without a scenario has none.
          </EmptyState>
        ) : (
          <div className="stack">
            {mitigations.data.items.map((m) => (
              <article key={m.id} className="card" style={{ marginBottom: 0 }}>
                <div className="row between">
                  <strong>{m.action}</strong>
                  <span className="row">
                    <code>{m.library_id}</code>
                    <span className={`badge ${m.verified_numbers ? "low" : "moderate"}`}>
                      {m.verified_numbers ? "Numbers verified" : "Numbers unverified"}
                    </span>
                  </span>
                </div>
                <p className="small muted">Addresses: {m.risk_addressed}</p>
                <p>{m.expected_effect}</p>
                {m.assumptions.length > 0 && (
                  <>
                    <h3>Assumptions</h3>
                    <ul>
                      {m.assumptions.map((x) => (
                        <li key={x}>{x}</li>
                      ))}
                    </ul>
                  </>
                )}
                {m.trade_offs.length > 0 && (
                  <>
                    <h3>Trade-offs</h3>
                    <ul>
                      {m.trade_offs.map((x) => (
                        <li key={x}>{x}</li>
                      ))}
                    </ul>
                  </>
                )}
                <p className="small muted" style={{ marginBottom: 0 }}>
                  Confidence {fmtFraction(m.confidence, 0)}. Library-grounded suggestion, not financial advice.
                </p>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="report">
        <h2 id="report">Report</h2>
        {report.isPending ? (
          <Loading />
        ) : report.isError ? (
          report.error instanceof ApiError && report.error.status === 404 ? (
            <EmptyState title="No report for this run">
              Reports are produced for scenario runs. Add a scenario in the Scenario Lab, or start an analysis
              with a preset scenario.
            </EmptyState>
          ) : (
            <ErrorState error={report.error} onRetry={() => void report.refetch()} />
          )
        ) : (
          <>
            <div className="row" style={{ marginBottom: "0.5rem" }}>
              <StatusBadge status={report.data.status} />
              {report.data.verification && (
                <span className="small muted">
                  Numeric verification {report.data.verification.passed ? "passed" : "failed"} after{" "}
                  {report.data.verification.attempts} attempt(s)
                </span>
              )}
            </div>
            <p>{report.data.summary}</p>
            {report.data.sections.map((s) => (
              <details key={s.title} open>
                <summary>{s.title}</summary>
                <p style={{ whiteSpace: "pre-wrap" }}>{s.body_md}</p>
              </details>
            ))}
            {report.data.verification && report.data.verification.mismatches.length > 0 && (
              <Notice tone="warn">Mismatches: {report.data.verification.mismatches.join("; ")}</Notice>
            )}
            {report.data.disclaimers.map((d) => (
              <p key={d} className="small muted">
                {d}
              </p>
            ))}
          </>
        )}
      </section>

      {anomalies.data && (anomalies.data.enabled || (anomalies.data.status ?? "not_requested") !== "not_requested") && (
        <section className="card" aria-labelledby="anomalies">
          <h2 id="anomalies">Anomalies (Isolation Forest, experimental)</h2>
          {!anomalies.data.enabled ? (
            <Notice tone="warn">
              Anomaly detection {anomalies.data.status === "failed" ? "failed" : "was skipped"} for this run.{" "}
              {anomalies.data.reason}
            </Notice>
          ) : anomalies.data.items.length === 0 ? (
            <EmptyState title="No periods were flagged" />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Period</th>
                    <th className="num">Anomaly score</th>
                    <th>Top drivers</th>
                  </tr>
                </thead>
                <tbody>
                  {anomalies.data.items.map((a) => (
                    <tr key={a.period}>
                      <td>{a.period}</td>
                      <td className="num">{fmtNumber(a.score, 3)}</td>
                      <td className="small">
                        {a.top_drivers.map((d) => String(d["feature"] ?? "")).filter(Boolean).join(", ") ||
                          "Explanation unavailable"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(anomalies.data.run?.unscored_periods?.length ?? 0) > 0 && (
            <p className="small muted">
              Periods not scored by the model: {anomalies.data.run?.unscored_periods?.length} (missing history or
              a ratio).
            </p>
          )}
          <p className="small muted">Anomaly is not distress, and attribution is not causation. Scores are not changed by this model.</p>
        </section>
      )}
    </>
  );
}

export function AnalysisOverviewPage() {
  const { analysis } = useAnalysisContext();
  if (!hasResults(analysis.status)) {
    return (
      <EmptyState title="No results yet">
        {analysis.status === "completed" ? "" : "Risk results appear here when the analysis finishes."}
      </EmptyState>
    );
  }
  return (
    <>
      <RiskResults />
      <MitigationsAndReport />
    </>
  );
}
