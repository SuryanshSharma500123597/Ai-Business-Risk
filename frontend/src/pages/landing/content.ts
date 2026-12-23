export const REPO = "https://github.com/SuryanshSharma500123597/Ai-Business-Risk";

export type NavItem = { label: string; href: string; note?: string; items?: { label: string; href: string; note: string }[] };

export const nav: NavItem[] = [
  {
    label: "Product",
    href: "#score",
    items: [
      { label: "Risk score", href: "#score", note: "Seven dimensions, 40 metrics" },
      { label: "Stress tests", href: "#stress", note: "Eight ready-made shocks" },
      { label: "The app", href: "#app", note: "Web and Android" },
      { label: "Audit trail", href: "#trail", note: "Every step on record" },
    ],
  },
  { label: "How AI is used", href: "#ai" },
  { label: "Limits", href: "#limits" },
];

export type Severity = "Low" | "Moderate" | "High" | "Critical";
/** Bands from the product: under 25, under 50, under 75, 75 and above. */
export const severity = (score: number): Severity =>
  score < 25 ? "Low" : score < 50 ? "Moderate" : score < 75 ? "High" : "Critical";

/**
 * Public copy. Check it against README.md when a feature or limit changes.
 * Scores: the app's dashboard for "Demo Software (synthetic)", 6 Dec 2026.
 * Metrics: backend/risk_engine/registry.py. `pending` metrics need market or macro
 * data that the app does not fetch yet (README, "Data limits").
 */
export const dimensions = [
  {
    name: "Liquidity", score: 62.6, asks: "Can it pay what falls due soon?",
    metrics: ["Current ratio", "Quick ratio", "Cash ratio", "Cash runway", "Short-term obligation cover"], pending: [],
  },
  {
    name: "Financial strength", score: 55.5, asks: "Does it earn enough to carry its debt?",
    metrics: ["Gross margin", "Operating margin", "Net margin", "Return on assets", "Return on equity", "Debt to equity", "Debt to EBITDA", "Interest coverage", "Debt service coverage"], pending: [],
  },
  {
    name: "Concentration", score: 55.2, asks: "How much rests on a few customers?",
    metrics: ["Concentration index (HHI)", "Largest customer", "Top three customers"], pending: [],
  },
  {
    name: "Credit", score: 43.8, asks: "Will customers pay, and on time?",
    metrics: ["Days sales outstanding", "Receivables concentration", "Receivables trend", "Altman Z-score"], pending: ["Merton distance to default"],
  },
  {
    name: "Macro", score: 35.0, asks: "How exposed is it to the wider economy?",
    metrics: ["GDP sensitivity"], pending: ["Inflation pass-through", "Rate environment gap", "FX volatility"],
  },
  {
    name: "Operational", score: 32.9, asks: "Do stock, suppliers and costs flex?",
    metrics: ["Days inventory", "Days payables", "Cash conversion cycle", "Supplier concentration", "Operating cost rigidity", "Single-source flags"], pending: [],
  },
  {
    name: "Market", score: 21.1, asks: "What do rates, currencies and prices do to it?",
    metrics: ["Rate sensitivity", "FX exposure", "Commodity exposure", "Revenue volatility"], pending: ["Equity volatility", "Beta", "Value at risk (95%)", "Expected shortfall (95%)"],
  },
];
export const composite = 43.7;

export const trail = [
  { title: "Check the data", text: "Below 70% of the required figures, the run stops." },
  { title: "Ask the specialists", text: "Financial, market, operational and macro reviewers report findings and gaps." },
  { title: "Compute the score", text: "The engine turns the metrics into seven scores and one composite." },
  { title: "Confirm the scenario", text: "A scenario typed in plain English waits until you approve it." },
  { title: "Run the stress test", text: "The same company, with and without the shock, month by month." },
  { title: "Verify the numbers", text: "Figures in the report are checked against the engine’s output." },
];

export const limits = [
  { title: "It isn’t financial advice", text: "It supports a decision. It doesn’t replace a professional risk review." },
  { title: "A score isn’t a probability", text: "Bands are engineering thresholds. A 60 doesn’t mean a 60% chance of failure." },
  { title: "Eight metrics have no data yet", text: "The app doesn’t fetch live market or macro data, so 32 of the 40 metrics can be scored at most." },
  { title: "Bankruptcy models are experimental", text: "About 19 of every 20 flags are wrong. They never touch the score." },
  { title: "Simulations aren’t forecasts", text: "A stress test shows what the model’s equations imply, not what will happen." },
  { title: "It isn’t a production release", text: "It hasn’t been deployed or load-tested. Use it for study and demonstration." },
];

/** Every section link, flattened for the footer. */
export const sectionLinks = nav.flatMap((n): { label: string; href: string }[] => n.items ?? [n]);
