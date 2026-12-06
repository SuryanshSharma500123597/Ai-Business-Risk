import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { describeError } from "../api/client";
import { hasResults, useRunStressTest, useScenarioHistory, useStressHistory, useStressTest } from "../api/queries";
import type { StressTest } from "../api/types";
import { Chart, chartTheme } from "../components/Chart";
import { EmptyState, ErrorState, Loading, Notice, StatusBadge } from "../components/ui";
import { WhatIf } from "../components/WhatIf";
import { EM_DASH, fmtDateTime, fmtFraction, fmtNumber, titleCase, unitLabel } from "../lib/format";
import { canStressTest, scenarioTitle } from "../lib/scenarios";
import { useAnalysisContext } from "./AnalysisLayout";

export function trajectoryOption(test: StressTest) {
  const t = chartTheme();
  const labels = test.baseline.trajectory.map((p) => p.period_end);
  const series = (name: string, points: StressTest["baseline"]["trajectory"], key: "cash" | "ebitda", color: string, dashed: boolean) => ({
    name,
    type: "line",
    showSymbol: false,
    data: points.map((p) => p[key]),
    lineStyle: { color, type: dashed ? "dashed" : "solid" },
    itemStyle: { color },
  });
  return {
    tooltip: { trigger: "axis" },
    legend: { top: 0, textStyle: { color: t.muted } },
    grid: { left: 80, right: 20, top: 50, bottom: 40, containLabel: false },
    xAxis: { type: "category", data: labels, axisLabel: { color: t.muted, hideOverlap: true } },
    yAxis: { type: "value", axisLabel: { color: t.muted }, splitLine: { lineStyle: { color: t.border } } },
    series: [
      series("Cash, baseline", test.baseline.trajectory, "cash", t.accent, false),
      series("Cash, stressed", test.stressed.trajectory, "cash", t.critical, false),
      series("EBITDA, baseline", test.baseline.trajectory, "ebitda", t.accent, true),
      series("EBITDA, stressed", test.stressed.trajectory, "ebitda", t.critical, true),
    ],
  };
}

export function waterfallOption(test: StressTest) {
  const t = chartTheme();
  const items = test.waterfall;
  return {
    tooltip: { trigger: "axis" },
    grid: { left: 70, right: 20, top: 20, bottom: 70 },
    xAxis: { type: "category", data: items.map((w) => titleCase(w.component)), axisLabel: { color: t.muted, interval: 0, rotate: 25 } },
    yAxis: { type: "value", axisLabel: { color: t.muted }, splitLine: { lineStyle: { color: t.border } } },
    series: [
      {
        name: "Change in EBITDA",
        type: "bar",
        data: items.map((w) => ({
          value: w.delta_ebitda,
          itemStyle: { color: w.delta_ebitda < 0 ? t.critical : t.low },
        })),
      },
    ],
  };
}

function StressResult({ test }: { test: StressTest }) {
  const trajectory = useMemo(() => trajectoryOption(test), [test]);
  const waterfall = useMemo(() => waterfallOption(test), [test]);
  const breached = test.breaches.filter((b) => b.status === "breached");

  return (
    <>
      <section className="card" aria-labelledby="st-summary">
        <div className="row between">
          <h2 id="st-summary">
            {test.scenario_name} · {test.horizon_months} months
          </h2>
          <span className={`badge ${breached.length > 0 ? "critical" : "low"}`}>
            {breached.length > 0 ? `${breached.length} threshold breach${breached.length > 1 ? "es" : ""}` : "No breaches"}
          </span>
        </div>
        <p className="small muted">
          Run {fmtDateTime(test.created_at)} · result hash <code>{test.result_hash.slice(0, 12)}</code> · same
          inputs always give the same result.
        </p>
      </section>

      <div className="grid cols-2">
        <section className="card" aria-labelledby="st-traj">
          <h2 id="st-traj">Cash and EBITDA: baseline vs stressed</h2>
          <Chart option={trajectory} label="Line chart of monthly cash and EBITDA, baseline against stressed" />
        </section>
        <section className="card" aria-labelledby="st-water">
          <h2 id="st-water">EBITDA bridge</h2>
          {test.waterfall.length === 0 ? (
            <EmptyState title="No bridge components" />
          ) : (
            <Chart option={waterfall} label="Bar chart of each driver's change in EBITDA" />
          )}
          <p className="small muted">
            Interaction residual: {fmtNumber(test.interaction_residual, 2)}. Components are shown in the engine’s
            frozen order.
          </p>
        </section>
      </div>

      <Notice tone="info">
        Revenue shocks compound every month, so a −15% revenue shock reduces revenue by about 85% after 12
        months. The{" "}
        <Link to="../scenarios" relative="path">
          Scenario Lab
        </Link>{" "}
        shows a worked example.
      </Notice>

      <section className="card" aria-labelledby="st-kpi">
        <h2 id="st-kpi">KPI comparison</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Metric</th>
                <th>Scope</th>
                <th className="num">Baseline</th>
                <th className="num">Stressed</th>
                <th className="num">Change</th>
                <th className="num">Change %</th>
              </tr>
            </thead>
            <tbody>
              {test.kpi_comparison.map((k) => {
                // 999 months is the engine's marker for "no cash burn", so no change is computed from it.
                const noBurn = k.metric === "runway" && (k.baseline === 999 || k.stressed === 999);
                const level = (v: number | null) => (k.metric === "runway" && v === 999 ? "No cash burn" : fmtNumber(v, 2));
                return (
                <tr key={`${k.metric}:${k.scope}`}>
                  <td>
                    {titleCase(k.metric)} {unitLabel(k.unit) && <span className="muted small">({unitLabel(k.unit)})</span>}
                  </td>
                  <td>{titleCase(k.scope)}</td>
                  <td className="num">{level(k.baseline)}</td>
                  <td className="num">{level(k.stressed)}</td>
                  <td className="num">{noBurn ? EM_DASH : fmtNumber(k.delta_absolute, 2)}</td>
                  <td className="num" title={k.delta_pct_reason || undefined}>
                    {noBurn ? EM_DASH : fmtFraction(k.delta_pct)}
                  </td>
                </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="card" aria-labelledby="st-breach">
        <h2 id="st-breach">Threshold breaches</h2>
        <p className="small muted">
          Policy thresholds:{" "}
          {Object.entries(test.policy.thresholds)
            .map(([k, v]) => `${titleCase(k)} ${fmtNumber(v, 2)}`)
            .join(" · ") || EM_DASH}
          {test.policy.breach_policy_id ? " (custom policy)" : " (frozen defaults)"}
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Rule</th>
                <th>Status</th>
                <th className="num">Threshold</th>
                <th className="num">Observed</th>
                <th>Months</th>
              </tr>
            </thead>
            <tbody>
              {test.breaches.map((b) => (
                <tr key={b.rule}>
                  <td>
                    {titleCase(b.rule)}
                    {b.reason && <div className="small muted">{b.reason}</div>}
                  </td>
                  <td>
                    <StatusBadge status={b.status} />
                  </td>
                  <td className="num">{fmtNumber(b.threshold, 2)}</td>
                  <td className="num">
                    {b.metric.startsWith("runway") && b.observed === 999 ? "No cash burn" : fmtNumber(b.observed, 2)}
                  </td>
                  <td className="small">{b.periods.length > 0 ? b.periods.join(", ") : EM_DASH}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {test.dimension_deltas === null && (
        <Notice tone="info">
          Risk-dimension score changes under stress are not produced by the backend yet (deferred), so none are
          shown.
        </Notice>
      )}
      <details className="card">
        <summary>Versions and provenance</summary>
        <ul className="small">
          {Object.entries(test.versions).map(([k, v]) => (
            <li key={k}>
              {titleCase(k)}: <code>{v}</code>
            </li>
          ))}
          <li>
            Dataset SHA-256: <code>{test.dataset_sha256}</code>
          </li>
        </ul>
        {Object.values(test.notes).map((n) => (
          <p key={n} className="small muted">
            {n}
          </p>
        ))}
      </details>
    </>
  );
}

function Selected({ stressTestId }: { stressTestId: string }) {
  const test = useStressTest(stressTestId);
  if (test.isPending) return <Loading label="Loading stress test" />;
  if (test.isError) return <ErrorState error={test.error} onRetry={() => void test.refetch()} />;
  return <StressResult test={test.data} />;
}

export function StressPage() {
  const { analysis, analysisId } = useAnalysisContext();
  const [params] = useSearchParams();
  const run = useRunStressTest(analysisId);
  const scenarios = useScenarioHistory(analysisId);
  const stressHistory = useStressHistory(analysisId);
  const [choice, setChoice] = useState(() => params.get("scenario") ?? "");
  const [picked, setPicked] = useState<string | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);

  if (!hasResults(analysis.status)) {
    return <EmptyState title="Stress tests need a finished analysis" />;
  }

  // Only validated scenarios can be stress-tested (confirmed AI scenarios included).
  const runnable = (scenarios.data?.items ?? []).filter(canStressTest);
  const scenarioId = runnable.some((s) => s.id === choice) ? choice : (runnable[0]?.id ?? "");
  const tests = stressHistory.data?.items ?? [];
  // The newest stored test is shown until the user picks another or runs a new one.
  const selectedId = picked && tests.some((t) => t.id === picked) ? picked : tests[0]?.id;

  function onRun() {
    setError(null);
    if (!scenarioId) {
      setError("Choose a scenario first.");
      return;
    }
    run.mutate(scenarioId, {
      onSuccess: (result) => setPicked(result.id),
      onError: (err) => setError(describeError(err)),
    });
  }

  return (
    <>
      <section className="card" aria-labelledby="st-run">
        <h2 id="st-run">Run a stress test</h2>
        <p className="small muted">
          Runs the deterministic twin twice (baseline and stressed) with the same inputs, so the difference is
          purely the scenario.
        </p>
        {scenarios.isPending ? (
          <Loading label="Loading scenarios" />
        ) : scenarios.isError ? (
          <ErrorState error={scenarios.error} onRetry={() => void scenarios.refetch()} />
        ) : runnable.length === 0 ? (
          <EmptyState title="No usable scenarios yet">
            Create and (for AI scenarios) confirm one in the{" "}
            <Link to="../scenarios" relative="path">
              Scenario Lab
            </Link>
            .
          </EmptyState>
        ) : (
          <div className="row">
            <label htmlFor="st-scenario" className="sr-only">
              Scenario
            </label>
            <select
              id="st-scenario"
              value={scenarioId}
              onChange={(e) => setChoice(e.target.value)}
              style={{ maxWidth: 360 }}
            >
              {runnable.map((s) => (
                <option key={s.id} value={s.id}>
                  {scenarioTitle(s)}
                </option>
              ))}
            </select>
            <button type="button" className="btn primary" disabled={run.isPending} onClick={onRun}>
              {run.isPending ? "Running…" : "Run stress test"}
            </button>
          </div>
        )}
        {error && (
          <div className="state error" role="alert" style={{ marginTop: "0.75rem" }}>
            {error}
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="st-history">
        <h2 id="st-history">Stress tests for this analysis</h2>
        {stressHistory.isPending ? (
          <Loading label="Loading stress tests" />
        ) : stressHistory.isError ? (
          <ErrorState error={stressHistory.error} onRetry={() => void stressHistory.refetch()} />
        ) : tests.length === 0 ? (
          <EmptyState title="No stress tests yet">Run one above to see the results here.</EmptyState>
        ) : (
          <div className="row">
            {tests.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`btn small ${t.id === selectedId ? "primary" : ""}`}
                aria-pressed={t.id === selectedId}
                onClick={() => setPicked(t.id)}
                title={`${t.horizon_months} months · ${t.breached_rules.length} of ${t.rules_evaluated} rules breached`}
              >
                {t.scenario_name} · {fmtDateTime(t.created_at)} ·{" "}
                {t.breached_rules.length === 0 ? "no breaches" : `${t.breached_rules.length} breach${t.breached_rules.length > 1 ? "es" : ""}`}
              </button>
            ))}
          </div>
        )}
      </section>

      {selectedId && <Selected stressTestId={selectedId} />}

      <WhatIf analysisId={analysisId} />
    </>
  );
}
