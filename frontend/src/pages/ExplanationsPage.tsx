import { useExplanations, hasResults } from "../api/queries";
import type { ExplanationLayer } from "../api/types";
import { AiExplanationCard } from "../components/AiExplanation";
import { PeriodLengthNotice } from "../components/PeriodLengthNotice";
import { SpecialistFindings } from "../components/SpecialistFindings";
import { EmptyState, ErrorState, Loading, Notice } from "../components/ui";
import { EM_DASH, fmtFraction, fmtNumber, fmtScore, fmtWithUnit, titleCase } from "../lib/format";
import { useAnalysisContext } from "./AnalysisLayout";

const LAYER_TITLES: Record<string, { title: string; nature: string }> = {
  deterministic: { title: "L1 · Deterministic contribution", nature: "Exact arithmetic on the stored scores (a fact, given the model)." },
  shap: { title: "L2 · Anomaly-model attribution", nature: "A local explanation of the anomaly model's decision (not causal)." },
  counterfactual: { title: "L3 · Scenario counterfactual", nature: "Assumption-based intervention on the twin (not observed causality)." },
  narrative: { title: "L4 · Agent narrative", nature: "LLM-written text; its numbers are checked by the numeric verifier." },
};

/** Plain wording for the layers that are not built, so the page does not contradict itself. */
const NOT_BUILT: Record<string, string> = {
  counterfactual:
    "This stored explanation layer is not implemented. Hypothetical what-if comparisons are on the Stress testing tab.",
  narrative:
    "This stored explanation layer is not implemented. The explanation you can request at the top of this page is separate and is not saved.",
};

const METHODS: Record<string, string> = {
  shap_permutation: "SHAP (permutation estimate, approximate)",
  permutation_importance: "Permutation importance (fallback, size of effect only)",
};

type Row = Record<string, unknown>;
const asRows = (value: unknown): Row[] => (Array.isArray(value) ? (value as Row[]) : []);
const num = (value: unknown): number | null => (typeof value === "number" ? value : null);

function Deterministic({ payload }: { payload: Row }) {
  const dims = asRows(payload["dimensions"]);
  const additivity = payload["additivity"] as Row | undefined;
  const rescaled = dims.some((d) => {
    const configured = num(d["weight"]);
    const used = num(d["effective_weight"]);
    return configured !== null && used !== null && Math.abs(used - configured) > 1e-9;
  });
  return (
    <>
      <p className="small muted">{String(payload["method"] ?? "")}</p>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Dimension</th>
              <th className="num">Score</th>
              <th className="num">Weight</th>
              <th className="num">Contribution</th>
              <th className="num">Share of composite</th>
            </tr>
          </thead>
          <tbody>
            {dims.map((d) => (
              <tr key={String(d["dimension"])}>
                <td>{titleCase(String(d["dimension"]))}</td>
                <td className="num">{fmtScore(num(d["score"]))}</td>
                <td className="num">{fmtFraction(num(d["weight"]))}</td>
                <td className="num">{fmtNumber(num(d["contribution"]), 2)}</td>
                <td className="num">{fmtFraction(num(d["share_of_composite"]))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rescaled && (
        <p className="small muted" style={{ marginTop: "0.5rem" }}>
          At least one dimension had no data. The other weights are re-scaled, so each contribution is larger
          than its score times the listed (configured) weight.
        </p>
      )}
      {additivity && (
        <p className="small muted" style={{ marginTop: "0.5rem" }}>
          Check: dimension contributions sum to {fmtNumber(num(additivity["sum_of_dimension_contributions"]), 3)}; composite{" "}
          {fmtNumber(num(additivity["composite"]), 3)}; residual {fmtNumber(num(additivity["residual"]), 6)}.
        </p>
      )}
      <details style={{ marginTop: "0.5rem" }}>
        <summary>Contribution of every metric</summary>
        {dims.map((d) => (
          <div key={String(d["dimension"])} style={{ marginTop: "0.6rem" }}>
            <h3>{titleCase(String(d["dimension"]))}</h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Metric</th>
                    <th className="num">Value</th>
                    <th className="num">Score</th>
                    <th className="num">To composite</th>
                  </tr>
                </thead>
                <tbody>
                  {asRows(d["metrics"]).map((m) => (
                    <tr key={String(m["formula_id"])}>
                      <td>
                        {typeof m["name"] === "string" ? m["name"] : <code>{String(m["formula_id"])}</code>}
                      </td>
                      <td className="num">
                        {fmtWithUnit(num(m["value"]), typeof m["unit"] === "string" ? m["unit"] : null)}
                      </td>
                      <td className="num">{fmtScore(num(m["score"]))}</td>
                      <td className="num">{fmtNumber(num(m["contribution_to_composite"]), 3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </details>
    </>
  );
}

function Shap({ payload }: { payload: Row }) {
  const anomalies = asRows(payload["anomalies"]);
  if (anomalies.length === 0) return <EmptyState title="The model flagged no periods" />;
  return (
    <>
      <p className="small muted">{String(payload["attribution"] ?? "")}</p>
      {anomalies.map((a) => (
        <div key={String(a["period"])} style={{ marginBottom: "0.75rem" }}>
          <h3>
            {String(a["period"])} · score {fmtNumber(num(a["score"]), 3)}
          </h3>
          <p className="small muted">Method: {METHODS[String(a["method"])] ?? "Not recorded"}</p>
          {asRows(a["drivers"]).length === 0 && <p className="small">Explanation unavailable for this period.</p>}
          <div className="table-wrap" hidden={asRows(a["drivers"]).length === 0}>
            <table>
              <thead>
                <tr>
                  <th className="num">Rank</th>
                  <th>Feature</th>
                  <th className="num">Attribution</th>
                  <th>Direction</th>
                </tr>
              </thead>
              <tbody>
                {asRows(a["drivers"]).map((d) => (
                  <tr key={String(d["rank"])}>
                    <td className="num">{String(d["rank"])}</td>
                    <td>{String(d["feature"])}</td>
                    <td className="num">{fmtNumber(num(d["attribution"]), 4)}</td>
                    <td>
                      {d["direction"] === "pushes_anomalous" || d["direction"] === "pushes_normal"
                        ? titleCase(d["direction"])
                        : "Not available"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
    </>
  );
}

function Layer({ layer }: { layer: ExplanationLayer }) {
  const meta = LAYER_TITLES[layer.layer] ?? { title: layer.layer, nature: "" };
  const available = layer.payload.status === "available";
  return (
    <section className="card" aria-labelledby={`layer-${layer.layer}`}>
      <div className="row between">
        <h2 id={`layer-${layer.layer}`}>{meta.title}</h2>
        <span className={`badge ${available ? "low" : ""}`}>{available ? "Available" : "Unavailable"}</span>
      </div>
      <p className="small muted">{meta.nature}</p>
      {!available ? (
        <Notice tone="info">
          {NOT_BUILT[layer.layer] ?? String(layer.payload.reason ?? "This layer is not available for this analysis.")}
        </Notice>
      ) : layer.layer === "deterministic" ? (
        <Deterministic payload={layer.payload} />
      ) : layer.layer === "shap" ? (
        <Shap payload={layer.payload} />
      ) : (
        <pre>{JSON.stringify(layer.payload, null, 2)}</pre>
      )}
      {layer.caveats.length > 0 && (
        <details>
          <summary>Caveats ({layer.caveats.length})</summary>
          <ul>
            {layer.caveats.map((c, i) => (
              <li key={i} className="small">
                {c || EM_DASH}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

export function ExplanationsPage() {
  const { analysis, analysisId } = useAnalysisContext();
  const ready = hasResults(analysis.status);
  const explanations = useExplanations(analysisId, ready);

  if (!ready) return <EmptyState title="No explanations yet">Explanations are available once the analysis has finished.</EmptyState>;
  if (explanations.isPending) return <Loading label="Loading explanations" />;
  if (explanations.isError) return <ErrorState error={explanations.error} onRetry={() => void explanations.refetch()} />;

  return (
    <>
      <PeriodLengthNotice />
      <AiExplanationCard analysisId={analysisId} />
      <SpecialistFindings analysisId={analysisId} />
      <Notice tone="info">
        Each layer states what kind of claim it makes. Correlation is never presented as causation, and
        the counterfactual layer is an assumption-based intervention on the model, not discovered causal truth.
      </Notice>
      {explanations.data.layers.map((layer) => (
        <Layer key={layer.layer} layer={layer} />
      ))}
    </>
  );
}
