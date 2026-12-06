import { useFindings } from "../api/queries";
import type { SpecialistFinding } from "../api/types";
import { fmtFraction, fmtScore, fmtWithUnit, titleCase } from "../lib/format";
import { EmptyState, ErrorState, Loading, SeverityBadge } from "./ui";

const AGENTS: Record<string, string> = {
  financial: "Financial risk agent",
  market: "Market risk agent",
  operational: "Operational risk agent",
  macro: "Macroeconomic risk agent",
};

const BASIS: Record<SpecialistFinding["evidence"][number]["basis"], string> = {
  observed: "Company data",
  partly_assumed: "Partly assumed",
  assumption: "Assumption",
  unknown: "Provenance not recorded",
};

const DATA_STATUS: Record<SpecialistFinding["data_status"], string> = {
  analysed: "Analysed",
  unavailable: "Data unavailable",
  not_recorded: "Not recorded",
};

function Finding({ finding }: { finding: SpecialistFinding }) {
  const title = AGENTS[finding.agent] ?? titleCase(finding.agent);
  return (
    <article aria-label={title} style={{ marginTop: "1rem" }}>
      <div className="row">
        <h3 style={{ margin: 0 }}>{title}</h3>
        <span className={`badge ${finding.data_status === "analysed" ? "info" : ""}`}>
          {DATA_STATUS[finding.data_status]}
        </span>
        {finding.severity && (
          <span className="small">
            Highest indicator: <SeverityBadge severity={finding.severity} />
          </span>
        )}
        {finding.data_coverage !== null && (
          <span className="small muted">Data coverage {fmtFraction(finding.data_coverage, 0)}</span>
        )}
      </div>
      <p className="small">{finding.summary}</p>
      {finding.ai_commentary && (
        <p className="small">
          <strong>AI commentary (interpretation):</strong> {finding.ai_commentary}
        </p>
      )}
      {finding.ai_commentary_note && (
        <p className="small muted">AI commentary not included: {finding.ai_commentary_note}</p>
      )}
      {finding.evidence.length > 0 && (
        <details>
          <summary>Evidence ({finding.evidence.length})</summary>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Indicator</th>
                  <th className="num">Value</th>
                  <th className="num">Risk score</th>
                  <th>Basis</th>
                  <th>Source metric</th>
                </tr>
              </thead>
              <tbody>
                {finding.evidence.map((e) => (
                  <tr key={e.metric_id}>
                    <td>{e.name}</td>
                    <td className="num">{fmtWithUnit(e.value, e.unit)}</td>
                    <td className="num">{fmtScore(e.score)}</td>
                    <td>
                      {BASIS[e.basis]}
                      {e.basis_note && <div className="small muted">{e.basis_note}</div>}
                    </td>
                    <td>
                      <code>{e.metric_id}</code>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {finding.unavailable.length > 0 && (
        <details>
          <summary>Not available ({finding.unavailable.length})</summary>
          <ul>
            {finding.unavailable.map((u) => (
              <li key={u.metric_id} className="small">
                {u.name}: {u.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}

export function SpecialistFindings({ analysisId }: { analysisId: string }) {
  const findings = useFindings(analysisId, true);
  return (
    <section className="card" aria-labelledby="findings-title">
      <h2 id="findings-title">Specialist findings</h2>
      <p className="small muted">
        Each agent reports the risk engine&rsquo;s values for its own area. Missing data is listed as
        missing, not treated as low risk.
      </p>
      {findings.isPending ? (
        <Loading label="Loading findings" />
      ) : findings.isError ? (
        <ErrorState error={findings.error} onRetry={() => void findings.refetch()} />
      ) : findings.data.items.length === 0 ? (
        <EmptyState title="No specialist findings were recorded for this analysis" />
      ) : (
        findings.data.items.map((finding) => <Finding key={finding.agent} finding={finding} />)
      )}
    </section>
  );
}
