import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { describeError } from "../api/client";
import { useDeleteCompany, useUpdateCompany } from "../api/queries";
import { CURRENCIES, SECTORS, type CompanyDetail, type CompanyUpdateInput } from "../api/types";
import { sectorLabel } from "../lib/format";

/** Edit and delete a company with the existing PUT and DELETE endpoints. */
export function CompanySettings({ company }: { company: CompanyDetail }) {
  const navigate = useNavigate();
  const update = useUpdateCompany(company.id);
  const remove = useDeleteCompany();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState(company.name);
  const [description, setDescription] = useState(company.description ?? "");
  const [sector, setSector] = useState(company.sector);
  const [currency, setCurrency] = useState(company.currency);
  const [message, setMessage] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const locked = company.period_count > 0;

  function toggle() {
    if (!open) {
      setName(company.name);
      setDescription(company.description ?? "");
      setSector(company.sector);
      setCurrency(company.currency);
    }
    setMessage(null);
    setProblem(null);
    setOpen(!open);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    setMessage(null);
    setProblem(null);
    if (!name.trim()) {
      setProblem("Enter a company name.");
      return;
    }
    const input: CompanyUpdateInput = {};
    if (name.trim() !== company.name) input.name = name.trim();
    if (description.trim() !== (company.description ?? "")) input.description = description.trim() || null;
    if (!locked && sector !== company.sector) input.sector = sector;
    if (!locked && currency !== company.currency) input.currency = currency;
    if (Object.keys(input).length === 0) {
      setMessage("Nothing has changed.");
      return;
    }
    update.mutate(input, {
      onSuccess: () => setMessage("Changes saved."),
      onError: (err) => setProblem(describeError(err)),
    });
  }

  function onDelete() {
    if (window.confirm(`Delete “${company.name}” and all of its analyses? This cannot be undone.`)) {
      remove.mutate(company.id, {
        onSuccess: () => navigate("/companies"),
        onError: (err) => setProblem(describeError(err)),
      });
    }
  }

  return (
    <div className="no-print" style={{ marginBottom: "1rem" }}>
      <button type="button" className="btn small" aria-expanded={open} onClick={toggle}>
        {open ? "Close company details" : "Edit company details"}
      </button>
      {open && (
        <form className="card" style={{ marginTop: "0.6rem" }} onSubmit={onSubmit} aria-label="Edit company" noValidate>
          <h2>Company details</h2>
          <div className="form-grid">
            <div className="field">
              <label htmlFor="e-name">Company name</label>
              <input id="e-name" value={name} maxLength={255} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="e-sector">Sector</label>
              <select id="e-sector" value={sector} disabled={locked} onChange={(e) => setSector(e.target.value)}>
                {SECTORS.map((s) => (
                  <option key={s} value={s}>
                    {sectorLabel(s)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="e-currency">Currency</label>
              <select id="e-currency" value={currency} disabled={locked} onChange={(e) => setCurrency(e.target.value)}>
                {CURRENCIES.map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </div>
          </div>
          {locked && (
            <p className="small muted">Sector and currency are fixed because financial periods are already stored.</p>
          )}
          <div className="field">
            <label htmlFor="e-desc">Business description</label>
            <textarea id="e-desc" rows={3} value={description} maxLength={1000} onChange={(e) => setDescription(e.target.value)} />
          </div>
          {problem && (
            <div className="state error" role="alert" style={{ marginBottom: "0.85rem" }}>
              {problem}
            </div>
          )}
          {message && (
            <p className="small" role="status">
              {message}
            </p>
          )}
          <div className="row between">
            <button type="submit" className="btn primary" disabled={update.isPending}>
              {update.isPending ? "Saving…" : "Save changes"}
            </button>
            <button type="button" className="btn danger" disabled={remove.isPending} onClick={onDelete}>
              {remove.isPending ? "Deleting…" : "Delete company"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
