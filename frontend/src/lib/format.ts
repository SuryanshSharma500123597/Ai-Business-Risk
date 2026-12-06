export const EM_DASH = "—";

export function fmtNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EM_DASH;
  return value.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

export function fmtScore(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EM_DASH;
  return value.toFixed(1);
}

export function fmtPct(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EM_DASH;
  return `${value.toFixed(digits)}%`;
}

/** A fraction (0.25) as a percentage string. */
export function fmtFraction(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EM_DASH;
  return `${(value * 100).toFixed(digits)}%`;
}

export function fmtMoney(value: number | null | undefined, currency: string): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return EM_DASH;
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency",
      currency,
      maximumFractionDigits: 0,
    }).format(value);
  } catch {
    return `${fmtNumber(value, 0)} ${currency}`;
  }
}

export function fmtDateTime(value: string | null | undefined): string {
  if (!value) return EM_DASH;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

export function fmtDate(value: string | null | undefined): string {
  if (!value) return EM_DASH;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString();
}

export function fmtDuration(startedAt: string | null, finishedAt: string | null): string {
  if (!startedAt || !finishedAt) return EM_DASH;
  const ms = new Date(finishedAt).getTime() - new Date(startedAt).getTime();
  if (!Number.isFinite(ms) || ms < 0) return EM_DASH;
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`;
}

/** Words that are acronyms or have a fixed spelling in labels. */
const WORDS: Record<string, string> = {
  fx: "FX",
  saas: "SaaS",
  ebitda: "EBITDA",
  ebit: "EBIT",
  dscr: "DSCR",
  dso: "DSO",
  dio: "DIO",
  dpo: "DPO",
  ccc: "CCC",
  roa: "ROA",
  roe: "ROE",
  hhi: "HHI",
  var: "VaR",
  ar: "AR",
  cogs: "COGS",
  ml: "ML",
  id: "ID",
};

/** "fx_shock" -> "FX Shock", "net_income" -> "Net Income". */
export function titleCase(value: string): string {
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .split(" ")
    .map((word) => WORDS[word.toLowerCase()] ?? word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

const SECTOR_LABELS: Record<string, string> = {
  manufacturing: "Manufacturing",
  retail: "Retail",
  services_saas: "Services (SaaS)",
};

/** Business-sector label: "services_saas" -> "Services (SaaS)". */
export function sectorLabel(sector: string): string {
  return SECTOR_LABELS[sector] ?? titleCase(sector);
}

/** Display text for the unit strings the backend sends (risk-engine metric units, KPI units). */
const UNIT_LABELS: Record<string, string> = {
  percent: "%",
  ratio: "ratio",
  days: "days",
  months: "months",
  percentage_points: "pp",
  sigmas: "σ",
  days_per_year: "days/yr",
  index: "index",
  score: "points",
  count: "",
};

export function unitLabel(unit: string | null | undefined): string {
  if (!unit) return "";
  return UNIT_LABELS[unit] ?? unit; // currency codes (INR, USD) and unknown units pass through
}

/** A metric value followed by its unit: "2.433%", "0.065 ratio", "38.9 pp". */
export function fmtWithUnit(value: number | null | undefined, unit: string | null | undefined, digits = 3): string {
  const text = fmtNumber(value, digits);
  if (text === EM_DASH) return text;
  const label = unitLabel(unit);
  if (!label) return text;
  return label === "%" ? `${text}%` : `${text} ${label}`;
}

export function severityTone(severity: string | null | undefined): "low" | "moderate" | "high" | "critical" | "none" {
  switch ((severity ?? "").toLowerCase()) {
    case "low":
      return "low";
    case "moderate":
      return "moderate";
    case "high":
      return "high";
    case "critical":
      return "critical";
    default:
      return "none";
  }
}

/** Score band colour token (same bands as the backend: <25, <50, <75, else). */
export function scoreTone(score: number | null | undefined): "low" | "moderate" | "high" | "critical" | "none" {
  if (score === null || score === undefined || !Number.isFinite(score)) return "none";
  if (score < 25) return "low";
  if (score < 50) return "moderate";
  if (score < 75) return "high";
  return "critical";
}

/** "3 Dec 2026": unambiguous in every locale. */
export function fmtDay(value: string | null | undefined): string {
  if (!value) return EM_DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "3 Dec 2026, 18:07". */
export function fmtMoment(value: string | null | undefined): string {
  if (!value) return EM_DASH;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${fmtDay(value)}, ${date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}`;
}
