import { useState, type FormEvent } from "react";
import { describeError } from "../api/client";
import { useCounterfactual, useCounterfactualOptions, useMinimumIntervention } from "../api/queries";
import type { Counterfactual, CounterfactualOptions, Intervention } from "../api/types";
import { fmtNumber, titleCase, unitLabel } from "../lib/format";
import { isRetryable, Loading, Notice } from "./ui";

const STATUS: Record<string, string> = {
  breached: "Breached",
  not_breached: "Not breached",
  unevaluable: "Cannot be evaluated",
};

const RULES: Record<string, string> = {
  runway_below_6_months: "Cash runway below 6 months",
  dscr_below_1_2: "Debt service coverage (DSCR) below 1.2",
  interest_coverage_below_1_5: "Interest coverage below 1.5",
  cash_below_buffer: "Cash below the minimum buffer",
  funding_gap_occurred: "Funding gap",
  current_ratio_proxy_below_1: "Current ratio below 1 (proxy)",
};
const ruleLabel = (rule: string) => RULES[rule] ?? titleCase(rule);

const INDICATORS: Record<string, string> = {
  revenue: "Revenue",
  ebitda: "EBITDA",
  net_income: "Net income",
  min_cash: "Cash",
  runway: "Cash runway",
  min_dscr: "DSCR",
};

/** The engine records 999 months of runway when no cash is being burnt. */
const cell = (value: number | null, metric: string) =>
  metric === "runway" && value === 999 ? "No cash burn" : fmtNumber(value);

function Comparison({ result }: { result: Counterfactual }) {
  return (
    <>
      <Notice tone="warn">{result.label}</Notice>
      <p className="small">
        Changes:{" "}
        {result.changes
          .map((c) => `${c.label} ${c.value > 0 ? "+" : ""}${c.value}${c.unit === "%" ? "%" : ` ${c.unit}`}`)
          .join("; ")}
        . Horizon{" "}
        {result.horizon_months} months, phased in over {result.ramp_months}.
      </p>
      <div className="table-wrap">
        <table aria-label="Baseline and simulated indicators">
          <thead>
            <tr>
              <th>Indicator</th>
              <th className="num">Baseline</th>
              <th className="num">Simulated</th>
              <th className="num">Difference</th>
            </tr>
          </thead>
          <tbody>
            {result.indicators.map((row) => (
              <tr key={`${row.metric}-${row.scope}`}>
                <td>
                  {INDICATORS[row.metric] ?? titleCase(row.metric)} ({row.scope === "trough" ? "lowest" : "last month"}
                  {unitLabel(row.unit) ? `, ${unitLabel(row.unit)}` : ""})
                </td>
                <td className="num">{cell(row.baseline, row.metric)}</td>
                <td className="num">{cell(row.simulated, row.metric)}</td>
                <td className="num">{fmtNumber(row.difference)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="table-wrap" style={{ marginTop: "0.75rem" }}>
        <table aria-label="Warning rules">
          <thead>
            <tr>
              <th>Warning rule</th>
              <th>Baseline</th>
              <th>Simulated</th>
            </tr>
          </thead>
          <tbody>
            {result.warnings.map((w) => (
              <tr key={w.rule}>
                <td>{ruleLabel(w.rule)}</td>
                <td>
                  {STATUS[w.baseline_status] ?? w.baseline_status}
                  {w.baseline_months > 0 ? ` (${w.baseline_months} months)` : ""}
                </td>
                <td>
                  {STATUS[w.simulated_status] ?? w.simulated_status}
                  {w.simulated_months > 0 ? ` (${w.simulated_months} months)` : ""}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">{result.score_note}</p>
    </>
  );
}

function InterventionResult({ result }: { result: Intervention }) {
  const title = {
    found: "Smallest change found",
    already_met: "No change needed",
    not_feasible: "No feasible intervention",
  }[result.status];
  return (
    <div aria-live="polite">
      <h3>{title}</h3>
      <p className="small">
        Goal:{" "}
        {Object.entries(RULES).reduce((text, [rule, label]) => text.replace(rule, label), result.goal)}.
      </p>
      <p>{result.explanation}</p>
      {result.unmet_at_maximum.length > 0 && (
        <p className="small">
          Still unmet with every permitted change at its limit: {result.unmet_at_maximum.map(ruleLabel).join(", ")}.
        </p>
      )}
      <p className="small muted">{result.method_note}</p>
      {result.comparison && <Comparison result={result.comparison} />}
    </div>
  );
}

function ErrorText({ error }: { error: unknown }) {
  return (
    <div className="state error" role="alert" style={{ marginTop: "0.75rem" }}>
      {describeError(error)}
    </div>
  );
}

function Forms({ analysisId, options }: { analysisId: string; options: CounterfactualOptions }) {
  const compare = useCounterfactual(analysisId);
  const search = useMinimumIntervention(analysisId);
  const [values, setValues] = useState<Record<string, string>>({});
  const [horizon, setHorizon] = useState(String(options.horizon_months));
  const [ramp, setRamp] = useState(String(options.default_ramp_months));
  const [goal, setGoal] = useState("clear_breaches");
  const [target, setTarget] = useState("");
  const [excluded, setExcluded] = useState<string[]>([]);
  const [problem, setProblem] = useState<string | null>(null);
  const timing = () => ({ horizon_months: Number(horizon), ramp_months: Number(ramp) });

  function onCompare(event: FormEvent) {
    event.preventDefault();
    const changes: Record<string, number> = {};
    for (const lever of options.levers) {
      const text = (values[lever.field] ?? "").trim();
      if (!text) continue;
      const value = Number(text);
      if (!Number.isFinite(value) || value < lever.minimum || value > lever.maximum) {
        setProblem(`${lever.label} must be between ${lever.minimum} and ${lever.maximum}.`);
        return;
      }
      if (value !== 0) changes[lever.field] = value;
    }
    if (Object.keys(changes).length === 0) {
      setProblem("Enter at least one change.");
      return;
    }
    setProblem(null);
    compare.mutate({ changes, ...timing() });
  }

  function onSearch(event: FormEvent) {
    event.preventDefault();
    const levers = options.levers.map((l) => l.field).filter((f) => !excluded.includes(f));
    if (levers.length === 0) {
      setProblem("Allow at least one change.");
      return;
    }
    if (goal !== "clear_breaches" && (!target.trim() || !Number.isFinite(Number(target)))) {
      setProblem("Enter the target value.");
      return;
    }
    setProblem(null);
    search.mutate({
      goal:
        goal === "clear_breaches"
          ? { type: "clear_breaches" }
          : { type: "target", metric: goal, value: Number(target) },
      levers,
      ...timing(),
    });
  }

  const current = options.baseline_summary[goal];
  return (
    <>
      <p className="small">
        Unchanged simulation:{" "}
        {options.baseline_breaches.length === 0
          ? "no warning rule is breached."
          : `breached: ${options.baseline_breaches.map(ruleLabel).join(", ")}.`}
      </p>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="wi-horizon">Months simulated</label>
          <input
            id="wi-horizon"
            type="number"
            min={options.min_horizon_months}
            max={options.max_horizon_months}
            value={horizon}
            onChange={(e) => setHorizon(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="wi-ramp">Months to phase changes in</label>
          <input id="wi-ramp" type="number" min={0} value={ramp} onChange={(e) => setRamp(e.target.value)} />
        </div>
      </div>

      <form aria-label="Compare a what-if" onSubmit={onCompare} noValidate>
        <h3>Compare your own changes</h3>
        <div className="form-grid">
          {options.levers.map((lever) => (
            <div className="field" key={lever.field}>
              <label htmlFor={`wi-${lever.field}`}>
                {lever.label} ({lever.unit})
              </label>
              <input
                id={`wi-${lever.field}`}
                type="number"
                step="any"
                min={lever.minimum}
                max={lever.maximum}
                value={values[lever.field] ?? ""}
                onChange={(e) => setValues({ ...values, [lever.field]: e.target.value })}
              />
              <span className="hint">
                {lever.meaning} {lever.minimum} to {lever.maximum}.
              </span>
            </div>
          ))}
        </div>
        <button type="submit" className="btn primary" disabled={compare.isPending}>
          {compare.isPending ? "Simulating…" : "Compare with baseline"}
        </button>
      </form>

      <form aria-label="Find the smallest change" onSubmit={onSearch} noValidate style={{ marginTop: "1.25rem" }}>
        <h3>Find the smallest change for a goal</h3>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="wi-goal">Goal</label>
            <select id="wi-goal" value={goal} onChange={(e) => setGoal(e.target.value)}>
              <option value="clear_breaches">Clear the breached warning rules</option>
              {options.targets.map((t) => (
                <option key={t.metric} value={t.metric}>
                  {t.label} of at least…
                </option>
              ))}
            </select>
          </div>
          {goal !== "clear_breaches" && (
            <div className="field">
              <label htmlFor="wi-target">Target value</label>
              <input id="wi-target" type="number" step="any" value={target} onChange={(e) => setTarget(e.target.value)} />
              <span className="hint">Unchanged simulation: {fmtNumber(current)}</span>
            </div>
          )}
        </div>
        <fieldset style={{ border: 0, padding: 0 }}>
          <legend className="small">Changes the search may use</legend>
          <div className="row">
            {options.levers.map((lever) => (
              <label key={lever.field} className="checkbox-row small">
                <input
                  type="checkbox"
                  checked={!excluded.includes(lever.field)}
                  onChange={(e) =>
                    setExcluded(
                      e.target.checked ? excluded.filter((f) => f !== lever.field) : [...excluded, lever.field],
                    )
                  }
                />
                {lever.label}
              </label>
            ))}
          </div>
        </fieldset>
        <button type="submit" className="btn primary" disabled={search.isPending}>
          {search.isPending ? "Searching…" : "Find smallest change"}
        </button>
      </form>

      {problem && (
        <div className="state error" role="alert" style={{ marginTop: "0.75rem" }}>
          {problem}
        </div>
      )}
      {compare.isError && <ErrorText error={compare.error} />}
      {search.isError && <ErrorText error={search.error} />}
      {compare.data && (
        <div style={{ marginTop: "1rem" }}>
          <h3>Your what-if (hypothetical)</h3>
          <Comparison result={compare.data} />
        </div>
      )}
      {search.data && <InterventionResult result={search.data} />}
    </>
  );
}

export function WhatIf({ analysisId }: { analysisId: string }) {
  const options = useCounterfactualOptions(analysisId, true);
  return (
    <section className="card" aria-labelledby="wi-title">
      <h2 id="wi-title">What-if simulation (hypothetical)</h2>
      <p className="small muted">
        Compares your company&rsquo;s unchanged simulation with a changed one. Results are simulated by the
        digital twin; nothing is saved and your data is not changed.
      </p>
      {options.isPending ? (
        <Loading label="Preparing the simulation" />
      ) : options.isError ? (
        <Notice tone="warn">
          What-if is not available: {describeError(options.error)}{" "}
          {isRetryable(options.error) && (
            <button type="button" className="btn small" onClick={() => void options.refetch()}>
              Retry
            </button>
          )}
        </Notice>
      ) : (
        <Forms analysisId={analysisId} options={options.data} />
      )}
    </section>
  );
}
