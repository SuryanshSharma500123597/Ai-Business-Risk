import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useExplanations, useRisks } from "../api/queries";
import { fmtScore, fmtWithUnit, severityTone, titleCase } from "../lib/format";
import { buildMetricMeta } from "../lib/metricMeta";
import { Severity } from "./CompanyRiskTable";
import { EmptyState, ErrorState, Loading } from "./ui";

/** The riskiest stored indicators of one finished run, in the order the API returns them. */
export function TopIndicators({
  analysisId,
  companyName,
  registryVersion,
}: {
  analysisId: string;
  companyName: string;
  registryVersion?: string | null;
}) {
  const risks = useRisks(analysisId, true);
  const explanations = useExplanations(analysisId, true);
  const meta = useMemo(() => buildMetricMeta(explanations.data), [explanations.data]);
  const [open, setOpen] = useState<string | null>(null);
  const factors = risks.data?.factors?.slice(0, 5) ?? [];

  return (
    <section aria-labelledby="top-indicators">
      <div className="section-head">
        <div>
          <h2 id="top-indicators">Indicators to watch</h2>
          <p>{companyName}, the highest latest composite score from complete data</p>
        </div>
        <Link to={`/analyses/${analysisId}`}>Open assessment</Link>
      </div>
      <div className="panel">
        {risks.isPending ? (
          <Loading />
        ) : risks.isError ? (
          <ErrorState error={risks.error} compact />
        ) : factors.length === 0 ? (
          <EmptyState title="No indicator detail is stored for this run" />
        ) : (
          <ul className="indicators">
            {factors.map((f) => {
              const key = `${f.dimension}:${f.factor}`;
              const expanded = open === key;
              const value = f.value === null || f.value === undefined;
              return (
                <li key={key} className={severityTone(f.severity)}>
                  <button type="button" aria-expanded={expanded} onClick={() => setOpen(expanded ? null : key)}>
                    <span className="name">
                      {f.factor}
                      <small>{titleCase(f.dimension)}</small>
                    </span>
                    <span className={value ? "value missing" : "value"}>
                      {value ? "Not available" : fmtWithUnit(f.value, f.formula_id ? meta.get(f.formula_id)?.unit : null)}
                    </span>
                    <span className="score">
                      <strong>{fmtScore(f.score)}</strong>
                      <i aria-hidden="true">
                        <b style={{ width: `${Math.max(0, Math.min(100, f.score ?? 0))}%` }} />
                      </i>
                    </span>
                    <Severity value={f.severity} />
                  </button>
                  {expanded && <p>{f.explanation ?? "No explanation is stored for this indicator."}</p>}
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {(!registryVersion || registryVersion.startsWith("1.")) && (
        <p className="footnote">
          This run used an earlier engine version: on monthly data some indicators are not annualised. See the note
          on the assessment page before comparing them with annual figures.
        </p>
      )}
    </section>
  );
}
