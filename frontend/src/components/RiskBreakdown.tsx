import { useRisks } from "../api/queries";
import { fmtScore, severityTone, titleCase } from "../lib/format";
import { ErrorState, Loading } from "./ui";

/**
 * Dimension scores of one stored run on a shared 0-100 axis with the severity zones behind them.
 * The dashed line is the composite; "adds" is each dimension's stored contribution to it.
 */
export function RiskBreakdown({ analysisId }: { analysisId: string }) {
  const risks = useRisks(analysisId, true);
  if (risks.isPending) return <Loading label="Loading breakdown" />;
  if (risks.isError) return <ErrorState error={risks.error} compact />;
  const dimensions = Object.entries(risks.data.dimensions ?? {}).sort((a, b) => b[1].score - a[1].score);
  if (dimensions.length === 0) return <p className="muted">No dimension scores are stored for this run.</p>;
  const composite = risks.data.composite?.score;
  const contributions = risks.data.composite?.contributions ?? {};

  const unscored = Object.keys(risks.data.composite?.weights_used ?? {}).filter((k) => !(k in risks.data.dimensions));

  return (
    <>
    <table className="profile">
      <caption>
        Risk by dimension
        {typeof composite === "number" && (
          <span className="key">
            <i aria-hidden="true" /> composite {fmtScore(composite)}
          </span>
        )}
      </caption>
      <thead>
        <tr>
          <th scope="col">Dimension</th>
          <th scope="col" className="axis">
            <span className="sr-only">Position on the 0 to 100 scale</span>
            <span aria-hidden="true" className="axis-labels">
              <b>Low</b>
              <b>Moderate</b>
              <b>High</b>
              <b>Critical</b>
            </span>
          </th>
          <th scope="col" className="num">
            Score
          </th>
          <th scope="col" className="num adds" title="Points this dimension contributes to the composite score">
            Adds
          </th>
        </tr>
      </thead>
      <tbody>
        {dimensions.map(([name, d]) => {
          const at = `${Math.max(0, Math.min(100, d.score))}%`;
          return (
            <tr key={name} className={severityTone(d.severity)}>
              <th scope="row">{titleCase(name)}</th>
              <td className="axis">
                <span className="zones" role="img" aria-label={`${d.severity || "Category not determined"}, ${fmtScore(d.score)} of 100`}>
                  <span className="reach" style={{ width: at }} />
                  <span className="marker" style={{ left: at }} />
                  {typeof composite === "number" && (
                    <span className="composite-line" style={{ left: `${Math.max(0, Math.min(100, composite))}%` }} />
                  )}
                </span>
              </td>
              <td className="num">
                <strong>{fmtScore(d.score)}</strong>
                <span className="word">{d.severity || "Not determined"}</span>
              </td>
              <td className="num adds">{fmtScore(contributions[name])}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
    <p className="profile-note">
      The composite is a weighted sum of the dimension scores, not their plain average. “Adds” is the points each
      dimension contributes; shown to one decimal, they may total a few tenths above or below the composite.
      {unscored.length > 0 &&
        ` Not scored for lack of data: ${unscored.map(titleCase).join(", ")}; the other weights are re-scaled.`}
    </p>
    </>
  );
}
