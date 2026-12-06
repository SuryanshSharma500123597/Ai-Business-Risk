import { useBankruptcyModels } from "../api/queries";
import { EM_DASH, titleCase } from "../lib/format";
import { ErrorState, Loading, Notice } from "./ui";

const score = (value: number | null) => (value === null ? EM_DASH : value.toFixed(4));

/** Supervised bankruptcy-filing models. Shown apart from the risk score; they never change it. */
export function BankruptcyModels({ analysisId }: { analysisId: string }) {
  const result = useBankruptcyModels(analysisId);
  return (
    <section className="card" aria-labelledby="bankruptcy-models">
      <h2 id="bankruptcy-models">
        Bankruptcy filing models <span className="badge">experimental</span>
      </h2>
      {result.isPending ? (
        <Loading label="Running models" />
      ) : result.isError ? (
        <ErrorState error={result.error} compact onRetry={() => void result.refetch()} />
      ) : (
        <>
          <p className="small muted">
            {result.data.task} This is a separate research model output, not the financial risk score and not the
            anomaly detector.
          </p>
          {result.data.warnings.map((warning) => (
            <Notice key={warning} tone="warn">
              {warning}
            </Notice>
          ))}
          {result.data.status === "insufficient_inputs" ? (
            <Notice tone="info">
              <strong>No prediction.</strong>{" "}
              {result.data.missing_inputs.length > 0
                ? `Enter these amounts for the whole year first: ${result.data.missing_inputs.map(titleCase).join(", ")}.`
                : titleCase(result.data.reason) + "."}
            </Notice>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Result</th>
                    <th className="num">Model score</th>
                    <th className="num">Flag line</th>
                  </tr>
                </thead>
                <tbody>
                  {result.data.models.map((m) => (
                    <tr key={m.name}>
                      <td>
                        {m.name}
                        {m.chosen && <span className="small muted"> (pre-selected)</span>}
                      </td>
                      <td>
                        {m.status !== "scored" ? `Unavailable: ${m.error}` : m.flagged ? "Flagged" : "Not flagged"}
                      </td>
                      <td className="num">{score(m.model_score)}</td>
                      <td className="num">{score(m.flag_threshold)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <ul className="small muted">
            {result.data.limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
