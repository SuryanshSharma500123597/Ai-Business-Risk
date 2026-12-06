import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { ApiError, describeError } from "../api/client";
import { useAddFinancials, useCompany, useExtractDocument, useStartAnalysis, type ExtractedFigures } from "../api/queries";
import type { CompanyDetail } from "../api/types";
import { ErrorState, Loading, Notice, PageHead } from "../components/ui";
import {
  FIELD_GROUPS,
  FIELDS,
  MAX_MONTHS,
  REQUIRED_FIELDS,
  checkEntry,
  entryFromExtraction,
  defaultRange,
  monthLabel,
  monthRange,
  type EntryCheck,
  type EntryValues,
} from "../lib/financials";

interface ServerProblem {
  code?: string;
  detail?: string;
  period_index?: number | null;
}

/** These codes number periods across the stored and the new months, not the new ones only. */
const WHOLE_SERIES_CODES = new Set(["ACCOUNTING_IDENTITY", "PERIOD_DATE_RANGE"]);

/** The backend's rule failures, each with the month it refers to. */
function serverProblems(error: unknown, company: CompanyDetail, months: string[]): string[] {
  if (!(error instanceof ApiError)) return [];
  const list = (error.details as { errors?: ServerProblem[] }).errors;
  if (!Array.isArray(list)) return [];
  const series = [...company.periods.map((p) => p.period_end.slice(0, 7)), ...months].sort();
  return list
    .filter((problem) => typeof problem.detail === "string")
    .map((problem) => {
      const from = problem.code && WHOLE_SERIES_CODES.has(problem.code) ? series : months;
      const month = typeof problem.period_index === "number" ? from[problem.period_index] : undefined;
      return month ? `${monthLabel(month)}: ${problem.detail}` : (problem.detail as string);
    });
}

function ProblemList({ title, items, tone }: { title: string; items: string[]; tone: "error" | "warn" }) {
  if (items.length === 0) return null;
  return (
    <Notice tone={tone}>
      <strong>{title}</strong>
      <ul>
        {items.slice(0, 12).map((item, i) => (
          <li key={i}>{item}</li>
        ))}
        {items.length > 12 && <li>…and {items.length - 12} more.</li>}
      </ul>
    </Notice>
  );
}

function Entry({ company }: { company: CompanyDetail }) {
  const save = useAddFinancials(company.id);
  const startAnalysis = useStartAnalysis(company.id);
  const navigate = useNavigate();
  const [runError, setRunError] = useState<string | null>(null);
  const location = useLocation();
  const [fromFile] = useState(() => {
    const state = location.state as { extracted?: ExtractedFigures; fileName?: string } | null;
    return state?.extracted && state.extracted.months.length > 0
      ? { entry: entryFromExtraction(state.extracted), extracted: state.extracted, name: state.fileName ?? "The file" }
      : null;
  });
  const [initial] = useState(() => defaultRange(company.periods, new Date()));
  const [first, setFirst] = useState(fromFile?.entry.first ?? initial.first);
  const [count, setCount] = useState(fromFile?.entry.count ?? initial.count);
  const [values, setValues] = useState<EntryValues>(fromFile?.entry.values ?? {});
  const [review, setReview] = useState<EntryCheck | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);

  const months = monthRange(first, count);
  const extract = useExtractDocument(company.id);
  const [uploadInfo, setUploadInfo] = useState<{ name: string; filled: number; warnings: string[]; unmapped: string[] } | null>(
    fromFile
      ? { name: fromFile.name, filled: fromFile.entry.filled, warnings: fromFile.extracted.warnings, unmapped: fromFile.extracted.unmapped }
      : null,
  );

  function onFile(file: File | undefined) {
    if (!file) return;
    extract.mutate(file, {
      onSuccess: (result) => {
        const entry = entryFromExtraction(result);
        setFirst(entry.first || first);
        setCount(entry.count);
        setValues(entry.values);
        setProblems([]);
        setUploadInfo({ name: file.name, filled: entry.filled, warnings: result.warnings, unmapped: result.unmapped });
      },
    });
  }

  function downloadTemplate() {
    const head = ["Line item", ...monthRange(first, 3)].join(",");
    const rows = FIELDS.map((f) => `${f.label},,,`).join("\n");
    const url = URL.createObjectURL(new Blob([`${head}\n${rows}\n`], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "financial-data-template.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  function setValue(month: string, field: string, text: string) {
    setValues((v) => ({ ...v, [month]: { ...v[month], [field]: text } }));
  }

  function onReview(event: FormEvent) {
    event.preventDefault();
    const check = checkEntry(months, values, company.periods, new Date());
    setProblems(check.errors);
    setConfirmed(false);
    save.reset();
    setReview(check.errors.length === 0 ? check : null);
  }

  function onSave() {
    if (!review) return;
    save.mutate({ periods: review.periods, currency: company.currency, unit: "units" });
  }

  /** Save the reviewed figures, then start an assessment with default settings. */
  function onSaveAndRun() {
    if (!review) return;
    setRunError(null);
    save.mutate(
      { periods: review.periods, currency: company.currency, unit: "units" },
      { onSuccess: () => runNow() },
    );
  }

  function runNow() {
    setRunError(null);
    startAnalysis.mutate(
      { include_ml: false, scenario: { mode: "none" } },
      {
        onSuccess: (accepted) => navigate(`/analyses/${accepted.analysis_id}`),
        onError: (err) => setRunError(describeError(err)),
      },
    );
  }

  if (save.isSuccess) {
    const result = save.data;
    return (
      <div className="card" role="status">
        <h2>Saved</h2>
        <p>
          {result.periods_added} month{result.periods_added === 1 ? "" : "s"} saved. The company now has{" "}
          {result.period_count} stored period{result.period_count === 1 ? "" : "s"}.
        </p>
        <ProblemList title="Please check" items={result.coverage_report.warnings} tone="warn" />
        {runError && (
          <div className="state error" role="alert">
            {runError}
          </div>
        )}
        <div className="row">
          <button type="button" className="btn primary" onClick={runNow} disabled={startAnalysis.isPending}>
            {startAnalysis.isPending ? "Starting…" : "Run risk assessment now"}
          </button>
          <Link className="btn" to={`/companies/${company.id}`}>
            Go to the company
          </Link>
        </div>
      </div>
    );
  }

  if (review) {
    const used = FIELDS.filter((f) => review.periods.some((p) => p[f.key] !== undefined));
    const refused = save.isError ? serverProblems(save.error, company, months) : [];
    return (
      <section className="card" aria-labelledby="review-title">
        <h2 id="review-title">Review before saving</h2>
        <p className="muted small">
          Amounts are in {company.currency}. A dash means “not recorded”; it is not saved as zero. Saved periods cannot be
          edited or removed one by one.
        </p>
        <ProblemList title="Note" items={review.notes} tone="warn" />
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Field</th>
                {months.map((m) => (
                  <th scope="col" className="num" key={m}>
                    {monthLabel(m)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {used.map((f) => (
                <tr key={f.key}>
                  <th scope="row">{f.label}</th>
                  {review.periods.map((p) => (
                    <td className="num" key={p.period_end}>
                      {p[f.key] === undefined ? "—" : Number(p[f.key]).toLocaleString("en-US", { maximumFractionDigits: 6 })}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="field checkbox-row" style={{ marginTop: "0.85rem" }}>
          <input id="confirm-units" type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <label htmlFor="confirm-units">
            These amounts are in {company.currency}, in whole units (not thousands, lakhs or millions).
          </label>
        </div>
        {save.isError && (
          <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
            <strong>Nothing was saved.</strong> {refused.length > 0 ? save.error.message : describeError(save.error)}
            {refused.length > 0 && (
              <ul>
                {refused.map((p, i) => (
                  <li key={i}>{p}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        <div className="row">
          <button type="button" className="btn primary" onClick={onSave} disabled={!confirmed || save.isPending}>
            {save.isPending ? "Saving…" : `Save ${review.periods.length} month${review.periods.length === 1 ? "" : "s"}`}
          </button>
          <button type="button" className="btn" onClick={onSaveAndRun} disabled={!confirmed || save.isPending || startAnalysis.isPending}>
            Save and run assessment
          </button>
          <button type="button" className="btn" onClick={() => setReview(null)} disabled={save.isPending}>
            Back to editing
          </button>
        </div>
      </section>
    );
  }

  const badCells = problems.length ? checkEntry(months, values, company.periods, new Date()).badCells : new Set<string>();

  return (
    <form className="card" onSubmit={onReview} aria-label="Enter financial data" noValidate>
      <div className="card" style={{ marginBottom: "1rem" }}>
        <h3>Upload a file</h3>
        <p className="muted small">
          Upload a CSV or Excel (.xlsx) file with months across the top and one line item per row (for example Revenue,
          Cash, Total assets). The figures are filled in below so you can check and correct them; nothing is saved until
          you review and confirm. Amounts must be whole {company.currency}, not thousands or lakhs.
        </p>
        <div className="row">
          <label className="btn primary" htmlFor="upload-file">
            {extract.isPending ? "Reading…" : "Choose file"}
          </label>
          <input
            id="upload-file"
            type="file"
            accept=".csv,.xlsx"
            style={{ position: "absolute", opacity: 0, width: 1, height: 1 }}
            disabled={extract.isPending}
            onChange={(e) => {
              onFile(e.target.files?.[0]);
              e.target.value = "";
            }}
          />
          <button type="button" className="btn" onClick={downloadTemplate}>
            Download template
          </button>
        </div>
        {extract.isError && (
          <div className="state error" role="alert" style={{ marginTop: "0.75rem" }}>
            {describeError(extract.error)}
          </div>
        )}
        {uploadInfo && (
          <div role="status" style={{ marginTop: "0.75rem" }}>
            <strong>{uploadInfo.name}:</strong> {uploadInfo.filled} figure{uploadInfo.filled === 1 ? "" : "s"} read. Check
            them in the table below.
            <ProblemList title="Please check" items={uploadInfo.warnings} tone="warn" />
            {uploadInfo.unmapped.length > 0 && (
              <p className="muted small">Not recognised and ignored: {uploadInfo.unmapped.slice(0, 10).join(", ")}</p>
            )}
          </div>
        )}
      </div>
      <h2>Monthly figures</h2>
      <p className="muted small">
        Enter whole {company.currency} amounts; commas are allowed. Leave a box empty when you do not have the figure.
        Fields marked * count towards the required data of the latest month. Balance sheet figures must add up (assets =
        liabilities + equity). Customer, supplier and exposure details cannot be entered here.
      </p>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="first-month">First month</label>
          <input id="first-month" type="month" placeholder="YYYY-MM" value={first} onChange={(e) => setFirst(e.target.value)} />
        </div>
        <div className="field">
          <span className="label">Months</span>
          <div className="row">
            <strong aria-live="polite">{count}</strong>
            <button type="button" className="btn small" onClick={() => setCount((c) => Math.min(MAX_MONTHS, c + 1))}>
              Add month
            </button>
            <button type="button" className="btn small" disabled={count <= 1} onClick={() => setCount((c) => Math.max(1, c - 1))}>
              Remove last month
            </button>
          </div>
          <span className="hint">Months are consecutive.</span>
        </div>
      </div>
      <ProblemList title="Fix these before continuing" items={problems} tone="error" />
      <div className="table-wrap entry-grid">
        <table>
          <thead>
            <tr>
              <th scope="col">Field</th>
              {months.map((m) => (
                <th scope="col" key={m}>
                  {monthLabel(m)}
                </th>
              ))}
            </tr>
          </thead>
          {FIELD_GROUPS.map((group) => (
            <tbody key={group.title}>
              <tr>
                <th scope="rowgroup" colSpan={months.length + 1}>
                  {group.title}
                </th>
              </tr>
              {group.fields.map((f) => (
                <tr key={f.key}>
                  <th scope="row">
                    {f.label}
                    {REQUIRED_FIELDS.includes(f.key) ? " *" : ""}
                  </th>
                  {months.map((m) => (
                    <td key={m}>
                      <input
                        inputMode="decimal"
                        aria-label={`${f.label}, ${monthLabel(m)}`}
                        aria-invalid={badCells.has(`${m}:${f.key}`)}
                        value={values[m]?.[f.key] ?? ""}
                        onChange={(e) => setValue(m, f.key, e.target.value)}
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
      <ProblemList title="Fix these before continuing" items={problems} tone="error" />
      <button type="submit" className="btn primary" style={{ marginTop: "0.85rem" }}>
        Review figures
      </button>
    </form>
  );
}

export function FinancialsEntryPage() {
  const { companyId } = useParams();
  const company = useCompany(companyId);

  if (company.isPending) return <Loading label="Loading company" />;
  if (company.isError) return <ErrorState error={company.error} onRetry={() => void company.refetch()} />;
  const c = company.data;

  return (
    <>
      <PageHead
        breadcrumbs={
          <>
            <Link to="/companies">Companies</Link> / <Link to={`/companies/${c.id}`}>{c.name}</Link>
          </>
        }
        title="Add financial data"
        subtitle={`${c.name} · ${c.currency} · ${c.period_count} stored period${c.period_count === 1 ? "" : "s"}`}
      />
      {c.data_origin === "manual" ? (
        <Entry key={c.id} company={c} />
      ) : (
        <Notice tone="warn">
          Financial figures can only be entered for a company created for manual data. This one holds generated data.
        </Notice>
      )}
    </>
  );
}
