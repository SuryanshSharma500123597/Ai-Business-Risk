import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { describeError } from "../api/client";
import { useCompanies, useCreateCompany, useDeleteCompany, useExtractDocumentStandalone } from "../api/queries";
import {
  CONCENTRATIONS,
  CURRENCIES,
  FREQUENCIES,
  HEALTH_STATES,
  SECTORS,
  SIZES,
  type CompanyCreateInput,
} from "../api/types";
import { EmptyState, ErrorState, Loading, PageHead } from "../components/ui";
import { fmtDate, sectorLabel, titleCase } from "../lib/format";

interface FormState {
  name: string;
  sector: (typeof SECTORS)[number];
  currency: (typeof CURRENCIES)[number];
  description: string;
  size: (typeof SIZES)[number];
  health: (typeof HEALTH_STATES)[number];
  frequency: (typeof FREQUENCIES)[number];
  periods: number;
  growth: number;
  concentration: (typeof CONCENTRATIONS)[number];
  seed: number;
}

const INITIAL: FormState = {
  name: "",
  sector: "manufacturing",
  currency: "INR",
  description: "",
  size: "medium",
  health: "stable",
  frequency: "monthly",
  periods: 24,
  growth: 0.5,
  concentration: "moderate",
  seed: 1001,
};

/** Frozen generator limits (backend/data_engine/contracts.py SyntheticCompanyConfig). */
export const PERIOD_LIMITS = {
  monthly: { min: 12, max: 36 },
  annual: { min: 3, max: 10 },
} as const;

export function validateForm(form: FormState): string | null {
  if (!form.name.trim()) return "Enter a company name.";
  const limits = PERIOD_LIMITS[form.frequency];
  if (!Number.isInteger(form.periods) || form.periods < limits.min || form.periods > limits.max) {
    return `${titleCase(form.frequency)} data needs ${limits.min} to ${limits.max} periods.`;
  }
  if (!Number.isFinite(form.growth) || form.growth < -3 || form.growth > 3) {
    return "Monthly growth drift must be between -3 and 3 percent.";
  }
  if (!Number.isInteger(form.seed) || form.seed < 0) return "The seed must be a whole number, 0 or higher.";
  return null;
}

export function toPayload(form: FormState): CompanyCreateInput {
  return {
    name: form.name.trim(),
    sector: form.sector,
    currency: form.currency,
    description: form.description.trim() || undefined,
    data_origin: "synthetic",
    generator_config: {
      size: form.size,
      health: form.health,
      periods: form.periods,
      frequency: form.frequency,
      growth_drift_monthly_pct: form.growth,
      concentration: form.concentration,
      seed: form.seed,
    },
  };
}

/** A company with no data yet; its monthly figures are entered on the next screen. */
function ManualCompanyForm() {
  const create = useCreateCompany();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [sector, setSector] = useState<FormState["sector"]>(INITIAL.sector);
  const [currency, setCurrency] = useState<FormState["currency"]>(INITIAL.currency);
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Enter a company name.");
      return;
    }
    setError(null);
    create.mutate(
      {
        name: name.trim(),
        sector,
        currency,
        description: description.trim() || undefined,
        data_origin: "manual",
      },
      {
        onSuccess: (company) => navigate(`/companies/${company.id}/financials`),
        onError: (err) => setError(describeError(err)),
      },
    );
  }

  return (
    <form className="card" onSubmit={onSubmit} aria-label="Enter company data manually" noValidate>
      <h2>Create a company for your own data</h2>
      <p className="muted small">Sector and currency apply to every figure you enter for this company.</p>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="m-name">Name</label>
          <input id="m-name" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="m-sector">Sector</label>
          <select id="m-sector" value={sector} onChange={(e) => setSector(e.target.value as FormState["sector"])}>
            {SECTORS.map((s) => (
              <option key={s} value={s}>
                {sectorLabel(s)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="m-currency">Currency</label>
          <select id="m-currency" value={currency} onChange={(e) => setCurrency(e.target.value as FormState["currency"])}>
            {CURRENCIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="field">
        <label htmlFor="m-desc">Description (optional)</label>
        <input id="m-desc" value={description} maxLength={1000} onChange={(e) => setDescription(e.target.value)} />
      </div>
      {error && (
        <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
          {error}
        </div>
      )}
      <button type="submit" className="btn primary" disabled={create.isPending}>
        {create.isPending ? "Creating…" : "Create and add data"}
      </button>
    </form>
  );
}

/** Create a manual company and read its first figures from a file in one step. */
function UploadCompanyForm() {
  const create = useCreateCompany();
  const extract = useExtractDocumentStandalone();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [sector, setSector] = useState<FormState["sector"]>(INITIAL.sector);
  const [currency, setCurrency] = useState<FormState["currency"]>(INITIAL.currency);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);

  function onFile(picked: File | undefined) {
    if (!picked) return;
    setFile(picked);
    setError(null);
    extract.reset();
    extract.mutate(picked);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) {
      setError("Enter a company name.");
      return;
    }
    if (!file || !extract.data) {
      setError("Choose a CSV or Excel file that can be read.");
      return;
    }
    const extracted = extract.data;
    setError(null);
    create.mutate(
      { name: name.trim(), sector, currency, data_origin: "manual" },
      {
        onSuccess: (company) =>
          navigate(`/companies/${company.id}/financials`, { state: { extracted, fileName: file.name } }),
        onError: (err) => setError(describeError(err)),
      },
    );
  }

  return (
    <form className="card" onSubmit={onSubmit} aria-label="Create company from a file" noValidate>
      <h2>Create a company from an uploaded file</h2>
      <p className="muted small">
        Upload a CSV or Excel (.xlsx) file with months across the top and one line item per row. The figures are read
        first; you check and correct them on the next screen before anything is saved. Amounts must be whole currency
        units, not thousands or lakhs.
      </p>
      <div className="form-grid">
        <div className="field">
          <label htmlFor="u-name">Name</label>
          <input id="u-name" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="u-sector">Sector</label>
          <select id="u-sector" value={sector} onChange={(e) => setSector(e.target.value as FormState["sector"])}>
            {SECTORS.map((s) => (
              <option key={s} value={s}>
                {sectorLabel(s)}
              </option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="u-currency">Currency</label>
          <select id="u-currency" value={currency} onChange={(e) => setCurrency(e.target.value as FormState["currency"])}>
            {CURRENCIES.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </div>
        <div className="field">
          <label htmlFor="u-file">File (.csv or .xlsx)</label>
          <input id="u-file" type="file" accept=".csv,.xlsx" onChange={(e) => onFile(e.target.files?.[0])} />
          {extract.isPending && <span className="hint">Reading…</span>}
          {extract.isSuccess && (
            <span className="hint">
              {extract.data.months.length} month{extract.data.months.length === 1 ? "" : "s"} found ({extract.data.months[0]} to{" "}
              {extract.data.months[extract.data.months.length - 1]}).
            </span>
          )}
        </div>
      </div>
      {extract.isError && (
        <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
          {describeError(extract.error)}
        </div>
      )}
      {error && (
        <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
          {error}
        </div>
      )}
      <button type="submit" className="btn primary" disabled={create.isPending || extract.isPending || !extract.isSuccess}>
        {create.isPending ? "Creating…" : "Create company and review data"}
      </button>
    </form>
  );
}

export function CompaniesPage() {
  const companies = useCompanies();
  const create = useCreateCompany();
  const remove = useDeleteCompany();
  const navigate = useNavigate();
  const [form, setForm] = useState<FormState>(INITIAL);
  const [formError, setFormError] = useState<string | null>(null);
  const [openForm, setOpenForm] = useState<"manual" | "synthetic" | "upload" | null>(null);
  const showForm = openForm === "synthetic";

  function patch<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    const problem = validateForm(form);
    setFormError(problem);
    if (problem) return;
    create.mutate(toPayload(form), {
      onSuccess: (company) => navigate(`/companies/${company.id}`),
      onError: (err) => setFormError(describeError(err)),
    });
  }

  return (
    <>
      <PageHead
        title="Companies"
        subtitle="Enter your own monthly figures, or generate a synthetic company: the same settings and seed always give the same synthetic financials."
        actions={
          <div className="row">
            <button
              type="button"
              className="btn"
              onClick={() => setOpenForm((v) => (v === "upload" ? null : "upload"))}
              aria-expanded={openForm === "upload"}
            >
              {openForm === "upload" ? "Close upload form" : "Create company from file"}
            </button>
            <button
              type="button"
              className="btn"
              onClick={() => setOpenForm((v) => (v === "manual" ? null : "manual"))}
              aria-expanded={openForm === "manual"}
            >
              {openForm === "manual" ? "Close manual form" : "Enter company data manually"}
            </button>
            <button
              type="button"
              className="btn primary"
              onClick={() => setOpenForm((v) => (v === "synthetic" ? null : "synthetic"))}
              aria-expanded={showForm}
            >
              {showForm ? "Close form" : "Generate synthetic company"}
            </button>
          </div>
        }
      />

      {openForm === "manual" && <ManualCompanyForm />}
      {openForm === "upload" && <UploadCompanyForm />}

      {showForm && (
        <form className="card" onSubmit={onSubmit} aria-label="Generate synthetic company" noValidate>
          <h2>Generate a synthetic company</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="c-name">Name</label>
              <input id="c-name" value={form.name} maxLength={255} onChange={(e) => patch("name", e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="c-sector">Sector</label>
              <select id="c-sector" value={form.sector} onChange={(e) => patch("sector", e.target.value as FormState["sector"])}>
                {SECTORS.map((s) => (
                  <option key={s} value={s}>
                    {sectorLabel(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-currency">Currency</label>
              <select id="c-currency" value={form.currency} onChange={(e) => patch("currency", e.target.value as FormState["currency"])}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-size">Size</label>
              <select id="c-size" value={form.size} onChange={(e) => patch("size", e.target.value as FormState["size"])}>
                {SIZES.map((s) => (
                  <option key={s} value={s}>
                    {titleCase(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-health">Financial health</label>
              <select id="c-health" value={form.health} onChange={(e) => patch("health", e.target.value as FormState["health"])}>
                {HEALTH_STATES.map((s) => (
                  <option key={s} value={s}>
                    {titleCase(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-concentration">Concentration</label>
              <select
                id="c-concentration"
                value={form.concentration}
                onChange={(e) => patch("concentration", e.target.value as FormState["concentration"])}
              >
                {CONCENTRATIONS.map((s) => (
                  <option key={s} value={s}>
                    {titleCase(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-frequency">Frequency</label>
              <select
                id="c-frequency"
                value={form.frequency}
                onChange={(e) => {
                  const frequency = e.target.value as FormState["frequency"];
                  setForm((f) => ({ ...f, frequency, periods: frequency === "annual" ? 5 : 24 }));
                }}
              >
                {FREQUENCIES.map((s) => (
                  <option key={s} value={s}>
                    {titleCase(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="c-periods">Periods</label>
              <input
                id="c-periods"
                type="number"
                value={form.periods}
                min={PERIOD_LIMITS[form.frequency].min}
                max={PERIOD_LIMITS[form.frequency].max}
                onChange={(e) => patch("periods", Number(e.target.value))}
              />
              <span className="hint">
                {PERIOD_LIMITS[form.frequency].min} to {PERIOD_LIMITS[form.frequency].max} {form.frequency === "annual" ? "years" : "months"}
                . The Isolation Forest needs a long monthly series.
              </span>
            </div>
            <div className="field">
              <label htmlFor="c-growth">Monthly growth drift (%)</label>
              <input
                id="c-growth"
                type="number"
                step="0.1"
                min={-3}
                max={3}
                value={form.growth}
                onChange={(e) => patch("growth", Number(e.target.value))}
              />
            </div>
            <div className="field">
              <label htmlFor="c-seed">Seed</label>
              <input id="c-seed" type="number" min={0} value={form.seed} onChange={(e) => patch("seed", Number(e.target.value))} />
              <span className="hint">Same settings and seed reproduce the same company.</span>
            </div>
          </div>
          <div className="field">
            <label htmlFor="c-desc">Description (optional)</label>
            <input id="c-desc" value={form.description} maxLength={1000} onChange={(e) => patch("description", e.target.value)} />
          </div>
          {formError && (
            <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
              {formError}
            </div>
          )}
          <button type="submit" className="btn primary" disabled={create.isPending}>
            {create.isPending ? "Generating…" : "Generate company"}
          </button>
        </form>
      )}

      <div className="card">
        {companies.isPending ? (
          <Loading label="Loading companies" />
        ) : companies.isError ? (
          <ErrorState error={companies.error} onRetry={() => void companies.refetch()} />
        ) : companies.data.items.length === 0 ? (
          <EmptyState title="No companies yet">
            Use “Enter company data manually” or “Generate synthetic company” to create one.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="stack-sm">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Sector</th>
                  <th>Currency</th>
                  <th>Origin</th>
                  <th>Created</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {companies.data.items.map((c) => (
                  <tr key={c.id}>
                    <td>
                      <Link to={`/companies/${c.id}`}>{c.name}</Link>
                    </td>
                    <td data-label="Sector">{sectorLabel(c.sector)}</td>
                    <td data-label="Currency">{c.currency}</td>
                    <td data-label="Origin">{titleCase(c.data_origin)}</td>
                    <td className="small muted" data-label="Created">{fmtDate(c.created_at)}</td>
                    <td className="num">
                      {c.data_origin === "manual" && (
                        <Link className="btn small primary" to={`/companies/${c.id}/financials`} style={{ marginRight: "0.5rem" }}>
                          Upload Excel
                        </Link>
                      )}
                      <button
                        type="button"
                        className="btn small danger"
                        disabled={remove.isPending}
                        onClick={() => {
                          if (window.confirm(`Delete “${c.name}” and all of its analyses? This cannot be undone.`)) {
                            remove.mutate(c.id);
                          }
                        }}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {remove.isError && <ErrorState error={remove.error} compact />}
          </div>
        )}
      </div>
    </>
  );
}
