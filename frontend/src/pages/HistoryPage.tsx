import { useState } from "react";
import { Link } from "react-router-dom";
import { hasResults, useAllAnalyses, useCompanies, useRisks } from "../api/queries";
import type { PossibleRange, AnalysisStatus } from "../api/types";
import { EmptyState, ErrorState, Loading, Notice, PageHead, StatusBadge } from "../components/ui";
import { LimitedData, leftOut, leftOutOf, Category, isComparable, isUndetermined, rangeText } from "../components/Coverage";
import { EM_DASH, fmtDateTime, fmtScore, titleCase } from "../lib/format";

function change(before: number | undefined, after: number | undefined): string {
  if (before === undefined || after === undefined) return EM_DASH;
  const d = after - before;
  return `${d > 0 ? "+" : ""}${d.toFixed(1)}`;
}

/** Two stored runs of one company side by side. Only subtracts the scores the API returned. */
function Comparison({ earlier, later }: { earlier: AnalysisStatus; later: AnalysisStatus }) {
  const a = useRisks(earlier.id, true);
  const b = useRisks(later.id, true);
  if (a.isError) return <ErrorState error={a.error} onRetry={() => void a.refetch()} />;
  if (b.isError) return <ErrorState error={b.error} onRetry={() => void b.refetch()} />;
  if (a.isPending || b.isPending) return <Loading label="Loading comparison" />;

  const names = [...new Set([...Object.keys(a.data.dimensions), ...Object.keys(b.data.dimensions)])].sort();
  const differs =
    earlier.engine_version !== later.engine_version ||
    earlier.registry_version !== later.registry_version ||
    a.data.composite.weights_version !== b.data.composite.weights_version;
  const left = [a.data, b.data].map((run) => run.composite.possible_range);
  const earlierGaps = leftOutOf(a.data.coverage);
  const laterGaps = leftOutOf(b.data.coverage);
  /** A change is shown only between two scores known to have left nothing out. */
  const comparable = (x?: PossibleRange | null, y?: PossibleRange | null) => isComparable(x) && isComparable(y);
  const rows = [
    {
      key: "composite",
      label: "Composite score",
      before: a.data.composite.score,
      after: b.data.composite.score,
      beforeRange: left[0],
      afterRange: left[1],
    },
    ...names.map((n) => ({
      key: n,
      label: titleCase(n),
      before: a.data.dimensions[n]?.score,
      after: b.data.dimensions[n]?.score,
      beforeRange: a.data.dimensions[n]?.possible_range,
      afterRange: b.data.dimensions[n]?.possible_range,
    })),
  ];
  const anyIncomplete = earlierGaps > 0 || laterGaps > 0;
  const unrecorded = left.some((range) => !range);
  const cell = (score: number | undefined, range?: PossibleRange | null) => (
    <td className="num">
      {fmtScore(score)}
      {range && range.indicators_left_out > 0 && <small className="limited-data">{rangeText(range)}</small>}
    </td>
  );

  return (
    <>
      {differs && (
        <Notice tone="warn">
          These runs used different engine, formula registry or weight versions, so a difference may not come from the
          company’s figures.
        </Notice>
      )}
      {anyIncomplete && (
        <Notice tone="warn">
          Indicators were left out for lack of data ({earlierGaps} in the earlier run, {laterGaps} in the later one).
          Those scores are not comparable, so no change is shown for them. A lower score may come from missing data and
          is not evidence of lower risk.
        </Notice>
      )}
      {unrecorded && (
        <Notice tone="warn">
          An earlier engine version did not record whether indicators were left out, so no change is calculated.
        </Notice>
      )}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col" className="num">
                {fmtDateTime(earlier.started_at)}
              </th>
              <th scope="col" className="num">
                {fmtDateTime(later.started_at)}
              </th>
              <th scope="col" className="num">
                Change
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.key}>
                <th scope="row">{r.label}</th>
                {cell(r.before, r.beforeRange)}
                {cell(r.after, r.afterRange)}
                <td className="num">
                  {comparable(r.beforeRange, r.afterRange) ? change(r.before, r.after) : "Not comparable"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="small muted">A positive change means a higher risk score.</p>
    </>
  );
}

export function HistoryPage() {
  const companies = useCompanies();
  const analyses = useAllAnalyses(companies.data?.items);
  const [companyId, setCompanyId] = useState("");
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState<string[]>([]);

  if (companies.isError) return <ErrorState error={companies.error} onRetry={() => void companies.refetch()} />;
  if (analyses.isError) return <ErrorState error={analyses.error} onRetry={() => void analyses.refetch()} />;
  if (companies.isPending || analyses.isPending) return <Loading label="Loading history" />;

  const nameById = new Map(companies.data.items.map((c) => [c.id, c.name]));
  const all = [...analyses.data].sort((x, y) => (y.started_at ?? "").localeCompare(x.started_at ?? ""));
  const statuses = [...new Set(all.map((a) => a.status))].sort();
  const shown = all.filter((a) => (!companyId || a.company_id === companyId) && (!status || a.status === status));
  const picked = selected.flatMap((id) => all.filter((a) => a.id === id));
  const [earlier, later] = [...picked].sort((x, y) => (x.started_at ?? "").localeCompare(y.started_at ?? ""));

  function toggle(id: string) {
    setSelected((current) => (current.includes(id) ? current.filter((x) => x !== id) : [...current, id].slice(-2)));
  }

  /** Only finished runs of the same company can be compared. */
  function selectable(a: AnalysisStatus) {
    if (selected.includes(a.id)) return true;
    if (!hasResults(a.status) || a.composite_score === null) return false;
    return picked.length === 0 || a.company_id === picked[0]?.company_id;
  }

  return (
    <>
      <PageHead title="Assessment history" subtitle="Tick two finished assessments of one company to compare them." />
      {all.length === 0 ? (
        <div className="card">
          <EmptyState title="No assessments yet">
            Open a <Link to="/companies">company</Link> and start an analysis.
          </EmptyState>
        </div>
      ) : (
        <>
          {earlier && later && (
            <section className="card" aria-labelledby="comparison">
              <div className="row between">
                <h2 id="comparison">Comparison: {nameById.get(earlier.company_id) ?? "Unknown company"}</h2>
                <button type="button" className="btn small" onClick={() => setSelected([])}>
                  Clear selection
                </button>
              </div>
              <Comparison earlier={earlier} later={later} />
            </section>
          )}
          <section className="card" aria-label="Assessments">
            <div className="form-grid">
              <div className="field">
                <label htmlFor="h-company">Company</label>
                <select id="h-company" value={companyId} onChange={(e) => setCompanyId(e.target.value)}>
                  <option value="">All companies</option>
                  {companies.data.items.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor="h-status">Status</label>
                <select id="h-status" value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="">All statuses</option>
                  {statuses.map((s) => (
                    <option key={s} value={s}>
                      {titleCase(s)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {shown.length === 0 ? (
              <EmptyState title="No assessments match these filters" />
            ) : (
              <div className="table-wrap">
                <table className="stack-sm">
                  <thead>
                    <tr>
                      <th>Compare</th>
                      <th>Company</th>
                      <th>Started</th>
                      <th>Status</th>
                      <th className="num">Composite</th>
                      <th>Severity</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((a) => {
                      const name = nameById.get(a.company_id) ?? "Unknown company";
                      return (
                        <tr key={a.id}>
                          <td data-label="Compare">
                            <input
                              type="checkbox"
                              aria-label={`Compare ${name}, ${fmtDateTime(a.started_at)}`}
                              checked={selected.includes(a.id)}
                              disabled={!selectable(a)}
                              onChange={() => toggle(a.id)}
                            />
                          </td>
                          <td data-label="Company">
                            <Link to={`/analyses/${a.id}`}>{name}</Link>
                          </td>
                          <td className="small" data-label="Started">
                            {fmtDateTime(a.started_at)}
                          </td>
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
                              EM_DASH
                            )}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <p className="small muted" style={{ marginBottom: 0 }}>
              Shows up to the 50 latest assessments of each company.
            </p>
          </section>
        </>
      )}
    </>
  );
}
