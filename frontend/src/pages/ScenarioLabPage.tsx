import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { describeError } from "../api/client";
import {
  hasResults,
  useCancelScenario,
  useConfirmScenario,
  useCreateScenario,
  useHealth,
  usePresets,
  useScenarioHistory,
} from "../api/queries";
import type { Preset, ScenarioHistoryItem, ScenarioParamsInput } from "../api/types";
import { ShockExplainer } from "../components/ShockExplainer";
import { EmptyState, ErrorState, Loading, Notice, StatusBadge } from "../components/ui";
import { fmtDateTime, fmtNumber, titleCase } from "../lib/format";
import { canStressTest, originLabel, scenarioDisplayStatus, scenarioTitle, typeLabel } from "../lib/scenarios";
import { useAnalysisContext } from "./AnalysisLayout";

/** Frozen scenario bounds (backend/simulation/scenarios.py FIELD_BOUNDS); the server stays authoritative. */
export const SHOCK_FIELDS: { key: keyof ScenarioParamsInput; label: string; unit: string; min: number; max: number | null }[] = [
  { key: "revenue_change_pct", label: "Revenue change", unit: "%", min: -50, max: 50 },
  { key: "cogs_change_pct", label: "Cost of goods sold change", unit: "%", min: -50, max: 50 },
  { key: "opex_change_pct", label: "Operating expense change", unit: "%", min: -50, max: 50 },
  { key: "interest_rate_change_pp", label: "Interest rate change", unit: "pp", min: -5, max: 5 },
  { key: "fx_change_pct", label: "FX change", unit: "%", min: -50, max: 50 },
  { key: "commodity_price_change_pct", label: "Commodity price change", unit: "%", min: -50, max: 100 },
  { key: "supplier_disruption_pct", label: "Supplier disruption", unit: "%", min: 0, max: 100 },
  { key: "capex_change_pct", label: "Capex change", unit: "%", min: -100, max: 100 },
  { key: "ar_days_change", label: "Receivable days change", unit: "days", min: -30, max: 60 },
  { key: "one_off_cost", label: "One-off cost", unit: "currency", min: 0, max: null },
];

/** Shocks the twin applies to the previous month's revenue, so they compound (see ShockExplainer). */
const COMPOUNDING_FIELDS = new Set<keyof ScenarioParamsInput>(["revenue_change_pct", "fx_change_pct"]);

type FormValues = Record<string, string>;

const blankForm = (): FormValues => ({
  name: "",
  horizon_months: "12",
  ramp_months: "0",
  ...Object.fromEntries(SHOCK_FIELDS.map((f) => [f.key, "0"])),
});

/** Turn the form into scenario params; returns an error message instead when it is not valid. */
export function buildParams(values: FormValues): { params: Record<string, unknown> } | { error: string } {
  const name = (values["name"] ?? "").trim();
  if (!name) return { error: "Give the scenario a name." };
  if (name.length > 80) return { error: "The name can be at most 80 characters." };
  const horizon = Number(values["horizon_months"]);
  const ramp = Number(values["ramp_months"]);
  if (!Number.isInteger(horizon) || horizon < 1 || horizon > 36) return { error: "Horizon must be 1 to 36 months." };
  if (!Number.isInteger(ramp) || ramp < 0 || ramp > 12) return { error: "Ramp must be 0 to 12 months." };
  if (ramp > horizon) return { error: "The ramp cannot be longer than the horizon." };
  const params: Record<string, unknown> = { name, horizon_months: horizon, ramp_months: ramp };
  for (const field of SHOCK_FIELDS) {
    const value = Number(values[field.key]);
    if (values[field.key] === "" || !Number.isFinite(value)) return { error: `${field.label} must be a number.` };
    params[field.key] = value;
  }
  return { params };
}

function presetToForm(preset: Preset): FormValues {
  const form = blankForm();
  form["name"] = titleCase(preset.name);
  for (const [key, value] of Object.entries(preset.params)) form[key] = String(value);
  return form;
}

function ParamsTable({ params }: { params: Record<string, unknown> }) {
  const rows = SHOCK_FIELDS.filter((f) => Number(params[f.key] ?? 0) !== 0);
  return (
    <div className="table-wrap">
      <table>
        <tbody>
          <tr>
            <th>Horizon</th>
            <td>{String(params["horizon_months"] ?? "—")} months</td>
          </tr>
          <tr>
            <th>Ramp</th>
            <td>{String(params["ramp_months"] ?? 0)} months</td>
          </tr>
          {rows.length === 0 ? (
            <tr>
              <th>Shocks</th>
              <td>None (all zero)</td>
            </tr>
          ) : (
            rows.map((f) => (
              <tr key={f.key}>
                <th>{f.label}</th>
                <td>
                  {fmtNumber(Number(params[f.key]), 2)} {f.unit}
                </td>
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}

/** Notes, clamping and parameters of one stored scenario (also used before confirmation). */
function ScenarioDetails({ item }: { item: ScenarioHistoryItem }) {
  return (
    <>
      {item.source_text && (
        <p className="small">
          <span className="muted">Your description: </span>“{item.source_text}”
        </p>
      )}
      <ParamsTable params={item.params} />
      {item.mapping_notes.length > 0 && (
        <ul className="small">
          {item.mapping_notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      )}
      {item.clamped.length > 0 && (
        <Notice tone="warn">Clamped to the allowed range: {item.clamped.join(", ")}.</Notice>
      )}
    </>
  );
}

export function ScenarioLabPage() {
  const { analysis, analysisId } = useAnalysisContext();
  const presets = usePresets();
  const health = useHealth();
  const history = useScenarioHistory(analysisId);
  const create = useCreateScenario(analysisId);
  const confirm = useConfirmScenario();
  const cancel = useCancelScenario();

  const [form, setForm] = useState<FormValues>(blankForm);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const ready = hasResults(analysis.status);
  const pendingRunScenario = analysis.pending_scenario_id;
  const pendingItem = pendingRunScenario
    ? history.data?.items.find((s) => s.id === pendingRunScenario)
    : undefined;
  const llmAvailable = health.data?.llm === "configured";

  function submitParams(event: FormEvent) {
    event.preventDefault();
    setError(null);
    const built = buildParams(form);
    if ("error" in built) {
      setError(built.error);
      return;
    }
    create.mutate(
      { mode: "params", params: built.params },
      { onError: (err) => setError(describeError(err)) },
    );
  }

  function submitText(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!text.trim()) {
      setError("Describe the scenario in a sentence or two.");
      return;
    }
    create.mutate(
      { mode: "text", text: text.trim() },
      {
        onSuccess: () => setText(""),
        onError: (err) => setError(describeError(err)),
      },
    );
  }

  function onConfirm(id: string) {
    setActionError(null);
    confirm.mutate(id, { onError: (err) => setActionError(describeError(err)) });
  }

  function onCancel(id: string) {
    setActionError(null);
    cancel.mutate(id, { onError: (err) => setActionError(describeError(err)) });
  }

  return (
    <>
      {pendingRunScenario && (
        <section className="card" aria-labelledby="pending-run">
          <h2 id="pending-run">Scenario awaiting your confirmation</h2>
          <p className="small muted">
            This run is paused until you confirm or cancel the AI-translated scenario below. Nothing is
            calculated with it before you confirm.
          </p>
          {history.isPending ? (
            <Loading label="Loading the translated parameters" />
          ) : pendingItem ? (
            <ScenarioDetails item={pendingItem} />
          ) : (
            <Notice tone="warn">The translated parameters could not be loaded. Cancel the scenario to run without it.</Notice>
          )}
          <div className="row">
            <button
              type="button"
              className="btn primary"
              disabled={confirm.isPending || cancel.isPending}
              onClick={() => onConfirm(pendingRunScenario)}
            >
              Confirm and continue the run
            </button>
            <button
              type="button"
              className="btn"
              disabled={confirm.isPending || cancel.isPending}
              onClick={() => onCancel(pendingRunScenario)}
            >
              Cancel scenario (run without it)
            </button>
          </div>
          {actionError && <ErrorState error={new Error(actionError)} compact />}
        </section>
      )}

      {!ready ? (
        <EmptyState title="Scenarios can be added once the analysis has finished">
          The scenario lab needs a completed analysis (or one flagged for review).
        </EmptyState>
      ) : (
        <>
          <ShockExplainer
            revenueShockPct={Number(form["revenue_change_pct"])}
            horizon={Number(form["horizon_months"])}
            ramp={Number(form["ramp_months"])}
          />
          <div className="grid cols-2">
            <form className="card" onSubmit={submitParams} aria-label="Build a scenario" noValidate>
              <h2>Build a scenario</h2>
              <p className="small muted">
                Shocks are applied to the deterministic twin. Values outside the allowed range are clamped or
                rejected by the server and reported back.
              </p>
              <div className="field">
                <span className="label">Start from a preset</span>
                {presets.isPending ? (
                  <Loading />
                ) : presets.isError ? (
                  <ErrorState error={presets.error} onRetry={() => void presets.refetch()} />
                ) : (
                  <div className="row">
                    {presets.data.map((p) => (
                      <button
                        key={p.preset_id}
                        type="button"
                        className="btn small"
                        title={p.description}
                        onClick={() => {
                          setForm(presetToForm(p));
                          setError(null);
                        }}
                      >
                        {titleCase(p.name)}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div className="form-grid">
                <div className="field">
                  <label htmlFor="s-name">Name</label>
                  <input id="s-name" value={form["name"]} maxLength={80} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="s-horizon">Horizon (months)</label>
                  <input id="s-horizon" type="number" min={1} max={36} value={form["horizon_months"]} onChange={(e) => setForm({ ...form, horizon_months: e.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor="s-ramp">Ramp (months)</label>
                  <input id="s-ramp" type="number" min={0} max={12} value={form["ramp_months"]} onChange={(e) => setForm({ ...form, ramp_months: e.target.value })} />
                </div>
                {SHOCK_FIELDS.map((f) => (
                  <div className="field" key={f.key}>
                    <label htmlFor={`s-${f.key}`}>
                      {f.label} ({f.unit})
                    </label>
                    <input
                      id={`s-${f.key}`}
                      type="number"
                      step="any"
                      value={form[f.key]}
                      onChange={(e) => setForm({ ...form, [f.key]: e.target.value })}
                    />
                    <span className="hint">
                      {f.min} to {f.max ?? "no upper limit"}
                      {COMPOUNDING_FIELDS.has(f.key) && " · applied every month (compounds)"}
                    </span>
                  </div>
                ))}
              </div>
              {error && (
                <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
                  {error}
                </div>
              )}
              <button type="submit" className="btn primary" disabled={create.isPending}>
                {create.isPending ? "Validating…" : "Create scenario"}
              </button>
            </form>

            <form className="card" onSubmit={submitText} aria-label="Describe a scenario in words">
              <h2>Describe in words</h2>
              <p className="small muted">
                An LLM translates your description into bounded parameters. Nothing runs until you review and
                confirm the mapped parameters. The LLM never calculates anything.
              </p>
              {!llmAvailable && (
                <Notice tone="warn">
                  No LLM is configured on the server, so AI translation is unavailable. Use the form instead.
                </Notice>
              )}
              <div className="field">
                <label htmlFor="s-text">Scenario description</label>
                <textarea
                  id="s-text"
                  rows={4}
                  maxLength={2000}
                  value={text}
                  placeholder="For example: revenue falls 15% and interest rates rise 2 points"
                  onChange={(e) => setText(e.target.value)}
                />
              </div>
              <button type="submit" className="btn primary" disabled={create.isPending || !llmAvailable}>
                {create.isPending ? "Translating…" : "Translate"}
              </button>
            </form>
          </div>

          <section className="card" aria-labelledby="scenario-list">
            <h2 id="scenario-list">Scenarios for this analysis</h2>
            <p className="small muted">
              Every scenario stored for this analysis, newest first: the ones sent with the analysis and the ones
              added afterwards.
            </p>
            {actionError && !pendingRunScenario && <ErrorState error={new Error(actionError)} compact />}
            {history.isPending ? (
              <Loading label="Loading scenarios" />
            ) : history.isError ? (
              <ErrorState error={history.error} onRetry={() => void history.refetch()} />
            ) : history.data.items.length === 0 ? (
              <EmptyState title="No scenarios yet">Create one above.</EmptyState>
            ) : (
              <div className="stack">
                {history.data.items.map((item) => (
                  <article key={item.id} className="card" style={{ marginBottom: 0 }}>
                    <div className="row between">
                      <strong>{scenarioTitle(item)}</strong>
                      <StatusBadge status={scenarioDisplayStatus(item)} />
                    </div>
                    <p className="small muted">
                      {typeLabel(item.type)} · {originLabel(item.origin)} · {fmtDateTime(item.created_at)}
                    </p>
                    <ScenarioDetails item={item} />
                    <div className="row" style={{ marginTop: "0.6rem" }}>
                      {item.status === "awaiting_confirmation" && (
                        <>
                          <button
                            type="button"
                            className="btn primary small"
                            disabled={confirm.isPending || cancel.isPending}
                            onClick={() => onConfirm(item.id)}
                          >
                            Confirm parameters
                          </button>
                          <button
                            type="button"
                            className="btn small"
                            disabled={confirm.isPending || cancel.isPending}
                            onClick={() => onCancel(item.id)}
                          >
                            Cancel
                          </button>
                        </>
                      )}
                      {canStressTest(item) && (
                        <Link className="btn primary small" to={`../stress?scenario=${item.id}`} relative="path">
                          Run stress test
                        </Link>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </>
  );
}
