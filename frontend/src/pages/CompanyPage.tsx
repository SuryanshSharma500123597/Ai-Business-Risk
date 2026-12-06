import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { describeError } from "../api/client";
import { useCompany, useCompanyAnalyses, useHealth, usePresets, useStartAnalysis } from "../api/queries";
import type { AnalysisCreateInput, ScenarioSpec } from "../api/types";
import { CompanySettings } from "../components/CompanySettings";
import { EmptyState, ErrorState, Loading, Notice, PageHead, Stat, StatusBadge } from "../components/ui";
import { LimitedData, leftOut, Category, isUndetermined } from "../components/Coverage";
import { STRESS_MONTHS } from "../lib/financials";
import { fmtDate, fmtDateTime, fmtPct, fmtScore, sectorLabel, titleCase } from "../lib/format";

function StartAnalysis({ companyId }: { companyId: string }) {
  const navigate = useNavigate();
  const presets = usePresets();
  const health = useHealth();
  const start = useStartAnalysis(companyId);
  const [includeMl, setIncludeMl] = useState(false);
  const [scenarioMode, setScenarioMode] = useState<"none" | "preset">("none");
  const [presetId, setPresetId] = useState("");
  const [seed, setSeed] = useState("");
  const [error, setError] = useState<string | null>(null);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    let scenario: ScenarioSpec = { mode: "none" };
    if (scenarioMode === "preset") {
      if (!presetId) {
        setError("Choose a preset, or select “No scenario”.");
        return;
      }
      scenario = { mode: "preset", preset_id: presetId };
    }
    const input: AnalysisCreateInput = { include_ml: includeMl, scenario };
    if (seed.trim() !== "") {
      const value = Number(seed);
      if (!Number.isInteger(value) || value < 0) {
        setError("The seed must be a whole number, 0 or higher.");
        return;
      }
      input.seed = value;
    }
    start.mutate(input, {
      onSuccess: (accepted) => navigate(`/analyses/${accepted.analysis_id}`),
      onError: (err) => setError(describeError(err)),
    });
  }

  return (
    <form className="card" onSubmit={onSubmit} aria-label="Start analysis">
      <h2>Start an analysis</h2>
      <p className="muted small">
        The deterministic risk engine produces every score. Progress is shown live while the run executes (and checked every two seconds).
      </p>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="a-scenario">Scenario</label>
          <select id="a-scenario" value={scenarioMode} onChange={(e) => setScenarioMode(e.target.value as "none" | "preset")}>
            <option value="none">No scenario (risk profile only)</option>
            <option value="preset">Run a preset scenario with the analysis</option>
          </select>
          <span className="hint">Custom and AI-translated scenarios are added afterwards in the Scenario Lab.</span>
        </div>
        {scenarioMode === "preset" && (
          <div className="field">
            <label htmlFor="a-preset">Preset</label>
            <select id="a-preset" value={presetId} onChange={(e) => setPresetId(e.target.value)} disabled={presets.isPending}>
              <option value="">Select…</option>
              {presets.data?.map((p) => (
                <option key={p.preset_id} value={p.preset_id}>
                  {titleCase(p.name)}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="field">
          <label htmlFor="a-seed">Seed (optional)</label>
          <input id="a-seed" inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value)} placeholder="default" />
        </div>
      </div>
      <div className="field checkbox-row">
        <input id="a-ml" type="checkbox" checked={includeMl} onChange={(e) => setIncludeMl(e.target.checked)} />
        <label htmlFor="a-ml">
          Include Isolation Forest anomaly detection <span className="badge">off by default</span>
          <div className="hint">
            Experimental, off by default and tested on synthetic data only. An earlier one-company test favoured a
            simple rule on PR-AUC. A later 90-company test found Isolation Forest better on F1 and PR-AUC, but the
            rule had higher recall at both series lengths, and both methods flagged something in every series with no
            injected anomaly. This is not evidence about real companies, and a flag is not proof of financial
            distress. It needs a long monthly series and never changes the composite risk score.
          </div>
        </label>
      </div>
      {health.data?.llm === "not_configured" && (
        <p className="small muted">No LLM configured: AI scenario translation is unavailable; scores are unaffected.</p>
      )}
      {error && (
        <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
          {error}
        </div>
      )}
      <button type="submit" className="btn primary" disabled={start.isPending}>
        {start.isPending ? "Starting…" : "Start analysis"}
      </button>
    </form>
  );
}

export function CompanyPage() {
  const { companyId } = useParams();
  const company = useCompany(companyId);
  const analyses = useCompanyAnalyses(companyId);
  const [showAllPeriods, setShowAllPeriods] = useState(false);

  if (company.isPending) return <Loading label="Loading company" />;
  if (company.isError) return <ErrorState error={company.error} onRetry={() => void company.refetch()} />;

  const c = company.data;
  const periods = showAllPeriods ? c.periods : c.periods.slice(0, 12);
  const coverage = c.coverage_report;
  const manual = c.data_origin === "manual";
  const awaitingData = manual && c.period_count === 0;

  return (
    <>
      <PageHead
        breadcrumbs={<Link to="/companies">Companies</Link>}
        title={c.name}
        subtitle={`${sectorLabel(c.sector)} · ${c.currency} · ${titleCase(c.data_origin)} data`}
        actions={
          manual ? (
            <Link className="btn primary" to={`/companies/${c.id}/financials`}>
              Add financial data
            </Link>
          ) : undefined
        }
      />
      {c.description && <p className="muted">{c.description}</p>}
      <CompanySettings key={c.id} company={c} />
      {awaitingData && (
        <Notice tone="info">No financial data yet. Add monthly figures before starting an analysis.</Notice>
      )}
      {c.period_count > 0 && c.period_count < STRESS_MONTHS && (
        <Notice tone="info">
          Scenario stress tests need at least {STRESS_MONTHS} monthly periods; this company has {c.period_count}. The risk
          profile is still available.
        </Notice>
      )}

      <div className="grid cols-3" style={{ marginBottom: "1rem" }}>
        <div className="card">
          <Stat label="Financial periods">{c.period_count}</Stat>
        </div>
        <div className="card">
          <Stat label="Required data coverage">{coverage ? fmtPct(coverage.required_pct) : "n/a"}</Stat>
        </div>
        <div className="card">
          <Stat label="Optional data coverage">{coverage ? fmtPct(coverage.optional_pct) : "n/a"}</Stat>
        </div>
      </div>
      {coverage && coverage.missing_required.length > 0 && (
        <Notice tone="warn">Missing required concepts: {coverage.missing_required.join(", ")}.</Notice>
      )}
      {coverage?.warnings.map((w) => (
        <Notice key={w} tone="warn">
          {w}
        </Notice>
      ))}

      {!awaitingData && <StartAnalysis companyId={c.id} />}

      <section className="card" aria-labelledby="analysis-history">
        <h2 id="analysis-history">Analyses</h2>
        {analyses.isPending ? (
          <Loading />
        ) : analyses.isError ? (
          <ErrorState error={analyses.error} onRetry={() => void analyses.refetch()} />
        ) : analyses.data.items.length === 0 ? (
          <EmptyState title="No analyses yet">{awaitingData ? "Add financial data first." : "Start one above."}</EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="stack-sm">
              <thead>
                <tr>
                  <th>Started</th>
                  <th>Status</th>
                  <th className="num">Composite</th>
                  <th>Severity</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {analyses.data.items.map((a) => (
                  <tr key={a.id}>
                    <td className="small" data-label="Started">{fmtDateTime(a.started_at)}</td>
                    <td data-label="Status">
                      <StatusBadge status={a.status} />
                    </td>
                    <td className="num" data-label="Composite">
                      {fmtScore(a.composite_score)}
                      <LimitedData count={leftOut(a)} range={a.possible_range} />
                    </td>
                    <td data-label="Severity">{a.severity || isUndetermined(a.possible_range) ? (
                        <Category severity={a.severity} range={a.possible_range} />
                      ) : (
                        "—"
                      )}</td>
                    <td className="num">
                      <Link to={`/analyses/${a.id}`}>Open</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card" aria-labelledby="period-list">
        <h2 id="period-list">Stored financial periods</h2>
        {c.periods.length === 0 ? (
          <EmptyState title="No periods stored" />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Period end</th>
                    <th>Fiscal year</th>
                    <th>Frequency</th>
                    <th>Source</th>
                  </tr>
                </thead>
                <tbody>
                  {periods.map((p) => (
                    <tr key={p.period_end}>
                      <td>{fmtDate(p.period_end)}</td>
                      <td>{p.fiscal_year ?? "—"}</td>
                      <td>{titleCase(p.frequency)}</td>
                      <td>{titleCase(p.source)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {c.periods.length > 12 && (
              <button type="button" className="btn small" style={{ marginTop: "0.6rem" }} onClick={() => setShowAllPeriods((v) => !v)}>
                {showAllPeriods ? "Show fewer" : `Show all ${c.periods.length}`}
              </button>
            )}
          </>
        )}
      </section>
    </>
  );
}
