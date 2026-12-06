import { useAiExplanation } from "../api/queries";
import type { AiExplanation, ExplanationItem } from "../api/types";
import { ErrorState, Loading, Notice } from "./ui";

const PROVENANCE: Record<ExplanationItem["basis"], string> = {
  observed: "Observed",
  partly_assumed: "Partly assumed",
  assumption: "Assumption",
  unknown: "Provenance not recorded",
};

/** Sections whose content is shown per indicator instead, when there are indicators. */
const PER_ITEM = ["implications", "investigate"];

function Item({ item }: { item: ExplanationItem }) {
  const ai = item.written_by === "ai";
  return (
    <article aria-label={item.name} style={{ marginTop: "1rem" }}>
      <div className="row">
        <h4 style={{ margin: 0 }}>{item.name}</h4>
        <span className="badge">{PROVENANCE[item.basis] ?? "Provenance not recorded"}</span>
        <span className={`badge ${ai ? "info" : ""}`}>{ai ? "AI interpretation" : "Application text"}</span>
      </div>
      <p className="small muted">
        {item.dimension} · {item.evidence}
      </p>
      {item.basis_note && <p className="small muted">What is assumed: {item.basis_note}.</p>}
      {item.reading_note && (
        <p className="small">
          <strong>{item.reading_note}</strong>
        </p>
      )}
      <p className="small">
        <strong>Possible implication:</strong> {item.implication}
      </p>
      <p className="small">
        <strong>To investigate:</strong> {item.investigate}
      </p>
    </article>
  );
}

function Indicators({ data }: { data: AiExplanation }) {
  const written = data.items.filter((item) => item.written_by === "ai").length;
  const total = data.items.length;
  return (
    <>
      <h3>High and Critical indicators</h3>
      {total === 0 ? (
        <p className="small">
          No indicator is listed for interpretation. This does not show that the company has no risk.
        </p>
      ) : (
        <p className="small">
          AI commentary passed the checks for {written} of {total} indicators.
          {written < total &&
            ` The other ${total - written} show general application text for their risk area.`}
        </p>
      )}
      {data.items.map((item) => (
        <Item key={item.id} item={item} />
      ))}
      {data.omitted_items > 0 && (
        <p className="small muted">
          {data.omitted_items} more High or Critical indicators are not listed here.
        </p>
      )}
      {data.unavailable.length > 0 && (
        <>
          <h3>Unavailable evidence</h3>
          <p className="small muted">These could not be evaluated. Unknown is not the same as low risk.</p>
          <ul>
            {data.unavailable.map((entry, i) => (
              <li key={i} className="small">
                {entry}
              </li>
            ))}
          </ul>
          {data.unavailable_omitted > 0 && (
            <p className="small muted">{data.unavailable_omitted} more are not listed here.</p>
          )}
        </>
      )}
    </>
  );
}

export function AiExplanationCard({ analysisId }: { analysisId: string }) {
  const explanation = useAiExplanation(analysisId);
  const data = explanation.data;
  return (
    <section className="card" aria-labelledby="plain-title">
      <div className="row between">
        <h2 id="plain-title">Plain-language explanation</h2>
        <button
          type="button"
          className="btn primary"
          disabled={explanation.isPending}
          onClick={() => explanation.mutate()}
        >
          {data ? "Explain again" : "Explain these results"}
        </button>
      </div>
      <p className="small muted">
        Only the figures already calculated for this analysis are sent to the AI service, if one is
        configured. The application writes the figures itself, and uses its own text for any AI commentary that fails the checks.
      </p>
      {explanation.isPending && <Loading label="Writing the explanation" />}
      {explanation.isError && <ErrorState error={explanation.error} compact />}
      {data && (
        <>
          <p>
            <span className="badge info">
              {data.source === "ai" ? "Includes AI interpretation, checked by rules" : "Written by the application, not AI"}
            </span>
          </p>
          {data.fallback_reason && <Notice tone="warn">No AI text: {data.fallback_reason}.</Notice>}
          <h3>Observed facts</h3>
          <ul>
            {data.facts.map((fact, i) => (
              <li key={i} className="small">
                {fact}
              </li>
            ))}
          </ul>
          <h3>Interpretation</h3>
          {data.sections
            .filter((section) => data.items.length === 0 || !PER_ITEM.includes(section.key))
            .map((section) => (
            <div key={section.key}>
              <h4 style={{ marginBottom: "0.2rem" }}>{section.title}</h4>
              <p className="small" style={{ whiteSpace: "pre-line" }}>
                {section.body}
              </p>
            </div>
          ))}
          <Indicators data={data} />
          <p className="small muted">{data.disclaimer}</p>
        </>
      )}
    </section>
  );
}
