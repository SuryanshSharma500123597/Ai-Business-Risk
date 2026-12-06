// Manual monthly financial periods: field list and the checks run before anything is sent.
// The rules mirror the backend (data_engine/contracts.py, validate/manual_input.py,
// validate/identities.py), which stays authoritative: it checks every submission again.
// Nothing here computes a financial result, fills a blank or rescales a number.

export interface FieldDef {
  key: string;
  label: string;
}

export const FIELD_GROUPS: { title: string; fields: FieldDef[] }[] = [
  {
    title: "Income statement",
    fields: [
      { key: "revenue", label: "Revenue" },
      { key: "cogs", label: "Cost of goods sold" },
      { key: "gross_profit", label: "Gross profit" },
      { key: "opex", label: "Operating expenses" },
      { key: "ebitda", label: "EBITDA" },
      { key: "da", label: "Depreciation and amortisation" },
      { key: "ebit", label: "EBIT" },
      { key: "interest_expense", label: "Interest expense" },
      { key: "tax", label: "Tax" },
      { key: "net_income", label: "Net income" },
    ],
  },
  {
    title: "Balance sheet",
    fields: [
      { key: "cash", label: "Cash" },
      { key: "receivables", label: "Receivables" },
      { key: "inventory", label: "Inventory" },
      { key: "payables", label: "Payables" },
      { key: "current_assets", label: "Current assets" },
      { key: "current_liabilities", label: "Current liabilities" },
      { key: "total_assets", label: "Total assets" },
      { key: "total_liabilities", label: "Total liabilities" },
      { key: "equity", label: "Equity" },
      { key: "total_debt", label: "Total debt" },
      { key: "st_debt", label: "Short-term debt" },
      { key: "lt_debt", label: "Long-term debt" },
    ],
  },
  {
    title: "Cash flow",
    fields: [
      { key: "capex", label: "Capital expenditure" },
      { key: "ocf", label: "Operating cash flow" },
      { key: "fcf", label: "Free cash flow" },
      { key: "dividends", label: "Dividends" },
    ],
  },
];

export const FIELDS: FieldDef[] = FIELD_GROUPS.flatMap((g) => g.fields);

const LABELS: Record<string, string> = Object.fromEntries(FIELDS.map((f) => [f.key, f.label]));
export const fieldLabel = (key: string): string => LABELS[key] ?? key;

/** The nine concepts of the 70% coverage gate, judged on the latest period. */
export const REQUIRED_FIELDS = [
  "revenue",
  "cogs",
  "cash",
  "current_assets",
  "current_liabilities",
  "total_assets",
  "total_liabilities",
  "equity",
  "interest_expense",
];
export const COVERAGE_GATE_PCT = 70;

const NON_NEGATIVE = new Set([
  "revenue",
  "cash",
  "receivables",
  "inventory",
  "payables",
  "current_assets",
  "current_liabilities",
  "total_assets",
  "total_liabilities",
  "total_debt",
  "st_debt",
  "lt_debt",
]);

/** What the digital twin needs before a scenario can be stress-tested. */
export const STRESS_MONTHS = 12;
const STRESS_EVERY_MONTH = ["revenue", "cogs", "opex"];
const STRESS_LATEST = ["cash", "total_debt"];

export const MAX_MONTHS = 120;
const IDENTITY_TOLERANCE = 0.005;

/** Values typed so far: month ("2025-01") -> field -> text. A blank is "not recorded". */
export type EntryValues = Record<string, Record<string, string>>;

export interface StoredPeriod {
  period_start: string;
  period_end: string;
  frequency: string;
}

export interface PeriodInput {
  period_start: string;
  period_end: string;
  frequency: "monthly";
  source: "manual";
  [field: string]: string | number;
}

const MONTH_PATTERN = /^(\d{4})-(0[1-9]|1[0-2])$/;

export function isMonth(value: string): boolean {
  return MONTH_PATTERN.test(value);
}

const pad = (n: number): string => String(n).padStart(2, "0");

export function addMonths(month: string, count: number): string {
  const [year = 0, number = 1] = month.split("-").map(Number);
  const index = year * 12 + (number - 1) + count;
  return `${Math.floor(index / 12)}-${pad((index % 12) + 1)}`;
}

export function monthRange(first: string, count: number): string[] {
  return isMonth(first) ? Array.from({ length: count }, (_, i) => addMonths(first, i)) : [];
}

export function monthBounds(month: string): { period_start: string; period_end: string } {
  const [year = 0, number = 1] = month.split("-").map(Number);
  const days = new Date(Date.UTC(year, number, 0)).getUTCDate();
  return { period_start: `${month}-01`, period_end: `${month}-${pad(days)}` };
}

export function monthLabel(month: string): string {
  const [year = 0, number = 1] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1, 1)).toLocaleDateString("en-GB", {
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function localDate(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** The month after the latest stored period, or twelve finished months for an empty company. */
export function defaultRange(stored: StoredPeriod[], today: Date): { first: string; count: number } {
  const ends = stored.map((p) => p.period_end).sort();
  const latest = ends[ends.length - 1];
  if (latest) return { first: addMonths(latest.slice(0, 7), 1), count: 1 };
  const thisMonth = localDate(today).slice(0, 7);
  return { first: addMonths(thisMonth, -STRESS_MONTHS), count: STRESS_MONTHS };
}

/** A number as typed (commas and spaces allowed), null when blank, NaN when not a number. */
export function parseAmount(text: string): number | null {
  const cleaned = text.replace(/[,\s]/g, "");
  if (cleaned === "") return null;
  if (!/^-?(\d+(\.\d*)?|\.\d+)$/.test(cleaned)) return Number.NaN;
  const value = Number(cleaned);
  return Number.isFinite(value) ? value : Number.NaN;
}

function relativeOk(a: number, b: number): boolean {
  return Math.abs(a - b) <= IDENTITY_TOLERANCE * Math.max(Math.abs(a), Math.abs(b), 1);
}

function identityProblems(v: Record<string, number | undefined>): string[] {
  const problems: string[] = [];
  const { total_assets: ta, total_liabilities: tl, equity, gross_profit: gp, revenue, cogs } = v;
  const { current_assets: ca, cash, receivables, total_debt: debt, st_debt: st, lt_debt: lt } = v;
  if (ta !== undefined && tl !== undefined && equity !== undefined && !relativeOk(ta, tl + equity)) {
    problems.push("total assets must equal total liabilities plus equity");
  }
  if (gp !== undefined && revenue !== undefined && cogs !== undefined && !relativeOk(gp, revenue - cogs)) {
    problems.push("gross profit must equal revenue minus cost of goods sold");
  }
  if (ca !== undefined && cash !== undefined && receivables !== undefined && (ca < cash || ca < receivables)) {
    problems.push("current assets cannot be less than cash or receivables");
  }
  if (debt !== undefined && st !== undefined && lt !== undefined && !relativeOk(debt, st + lt)) {
    problems.push("total debt must equal short-term plus long-term debt");
  }
  return problems;
}

export interface EntryCheck {
  /** Blocking: the backend would refuse the submission. */
  errors: string[];
  /** Not blocking: what the entered data will not be able to do, or looks unusual. */
  notes: string[];
  /** Cells with a problem, as "month:field". */
  badCells: Set<string>;
  periods: PeriodInput[];
}

export function checkEntry(
  months: string[],
  values: EntryValues,
  stored: StoredPeriod[],
  today: Date,
): EntryCheck {
  const errors: string[] = [];
  const notes: string[] = [];
  const badCells = new Set<string>();
  const periods: PeriodInput[] = [];

  if (months.length === 0) errors.push("Choose the first month (year and month, for example 2025-01).");
  if (months.length > MAX_MONTHS) errors.push(`At most ${MAX_MONTHS} months can be saved at once.`);
  if (stored.some((p) => p.frequency !== "monthly")) {
    errors.push("This company already holds periods that are not monthly; monthly periods cannot be mixed with them.");
  }

  for (const month of months) {
    const name = monthLabel(month);
    const bounds = monthBounds(month);
    if (bounds.period_end > localDate(today)) errors.push(`${name} has not finished yet.`);
    if (stored.some((p) => bounds.period_start <= p.period_end && p.period_start <= bounds.period_end)) {
      errors.push(`${name} overlaps a period that is already stored.`);
    }
    const parsed: Record<string, number | undefined> = {};
    let broken = false;
    for (const { key, label } of FIELDS) {
      const value = parseAmount(values[month]?.[key] ?? "");
      if (value === null) continue;
      if (Number.isNaN(value)) {
        errors.push(`${name}: ${label} is not a number.`);
      } else if (value < 0 && NON_NEGATIVE.has(key)) {
        errors.push(`${name}: ${label} cannot be negative.`);
      } else {
        parsed[key] = value;
        continue;
      }
      broken = true;
      badCells.add(`${month}:${key}`);
    }
    if (!broken && Object.keys(parsed).length === 0) errors.push(`${name} has no values. Fill it in or remove it.`);
    for (const problem of identityProblems(parsed)) errors.push(`${name}: ${problem}.`);
    periods.push({ ...bounds, frequency: "monthly", source: "manual", ...(parsed as Record<string, number>) });
  }

  const latest = periods[periods.length - 1];
  const storedLatest = stored.map((p) => p.period_end).sort().pop() ?? "";
  if (latest && latest.period_end > storedLatest) {
    const missing = REQUIRED_FIELDS.filter((key) => latest[key] === undefined);
    const coverage = (100 * (REQUIRED_FIELDS.length - missing.length)) / REQUIRED_FIELDS.length;
    if (coverage < COVERAGE_GATE_PCT) {
      errors.push(
        `The latest month needs more of the required values. Missing: ${missing.map(fieldLabel).join(", ")}.`,
      );
    } else if (missing.length > 0) {
      notes.push(`The latest month lacks ${missing.map(fieldLabel).join(", ")}. Metrics that need them will be unavailable.`);
    }
  }

  const total = stored.length + periods.length;
  if (total < STRESS_MONTHS) {
    notes.push(
      `Stress testing needs at least ${STRESS_MONTHS} monthly periods; this company would have ${total}. The risk profile still works.`,
    );
  }
  const window = periods.slice(-STRESS_MONTHS);
  const gaps = STRESS_EVERY_MONTH.filter((key) => window.some((p) => p[key] === undefined)).map(
    (key) => `${fieldLabel(key)} in every month`,
  );
  if (latest && latest.period_end > storedLatest) {
    gaps.push(...STRESS_LATEST.filter((key) => latest[key] === undefined).map((key) => `${fieldLabel(key)} in the latest month`));
  }
  if (gaps.length > 0) notes.push(`Stress testing also needs ${gaps.join(", ")}.`);

  return { errors, notes, badCells, periods };
}

/** Table state proposed by an uploaded file: the months, and the figures as text. */
export function entryFromExtraction(result: {
  months: string[];
  values: Record<string, Record<string, number>>;
}): { first: string; count: number; values: EntryValues; filled: number } {
  const values: EntryValues = {};
  let filled = 0;
  for (const month of result.months) {
    values[month] = {};
    for (const [field, value] of Object.entries(result.values[month] ?? {})) {
      values[month][field] = String(value);
      filled += 1;
    }
  }
  return { first: result.months[0] ?? "", count: result.months.length, values, filled };
}
