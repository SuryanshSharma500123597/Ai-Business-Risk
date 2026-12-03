import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { buildMetricMeta } from "./lib/metricMeta";
import { fmtWithUnit, sectorLabel, titleCase, unitLabel } from "./lib/format";
import { exampleMonths, monthlyShockForTotal, revenuePath } from "./lib/shock";
import { envelope, mockApi, renderWithProviders, USER } from "./test/utils";

vi.mock("./components/Chart", () => ({
  Chart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
  chartTheme: () => ({ text: "", muted: "", border: "", accent: "", critical: "", high: "", low: "" }),
  cssVar: (_: string, fallback: string) => fallback,
}));

const HEALTH = { status: "ok", db: true, llm: "not_configured", version: "0.1.0" };
const ANALYSIS = {
  id: "a1",
  company_id: "c1",
  status: "completed",
  composite_score: 42.5,
  severity: "Moderate",
  engine_version: "1.0",
  registry_version: "1.2.0",
  graph_version: "g1",
  started_at: "2026-12-02T10:00:00Z",
  finished_at: "2026-12-02T10:00:04Z",
  error: null,
  pending_scenario_id: null,
};

beforeEach(() => setToken(null));
afterEach(() => vi.unstubAllGlobals());

function signedIn(routes: Parameters<typeof mockApi>[0]) {
  setToken("tok");
  return mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: HEALTH },
    ...routes,
  });
}

describe("labels", () => {
  it("spells acronyms and the SaaS sector properly", () => {
    expect(titleCase("fx_shock")).toBe("FX Shock");
    expect(titleCase("ebitda")).toBe("EBITDA");
    expect(titleCase("ar_days_change")).toBe("AR Days Change");
    expect(titleCase("net_income")).toBe("Net Income");
    expect(sectorLabel("services_saas")).toBe("Services (SaaS)");
    expect(sectorLabel("manufacturing")).toBe("Manufacturing");
    expect(sectorLabel("new_sector")).toBe("New Sector");
  });

  it("formats values with the backend's units", () => {
    expect(unitLabel("percent")).toBe("%");
    expect(unitLabel("percentage_points")).toBe("pp");
    expect(unitLabel("INR")).toBe("INR");
    expect(unitLabel(null)).toBe("");
    expect(fmtWithUnit(2.4333, "percent")).toBe("2.433%");
    expect(fmtWithUnit(0.065, "ratio")).toBe("0.065 ratio");
    expect(fmtWithUnit(517.129, "days")).toBe("517.129 days");
    expect(fmtWithUnit(12, "count")).toBe("12");
    expect(fmtWithUnit(null, "percent")).toBe("—");
  });

  it("reads metric names and units from the explanations", () => {
    const meta = buildMetricMeta({
      layers: [
        {
          layer: "deterministic",
          caveats: [],
          payload: { status: "available", dimensions: [{ metrics: [{ formula_id: "dso", name: "Days Sales Outstanding", unit: "days" }] }] },
        },
      ],
    });
    expect(meta.get("dso")).toEqual({ name: "Days Sales Outstanding", unit: "days" });
    expect(buildMetricMeta(undefined).size).toBe(0);
  });
});

describe("shock worked example", () => {
  it("compounds a monthly revenue shock", () => {
    const path = revenuePath(-15, 12, 0);
    expect(path[0]).toBeCloseTo(0.85, 10);
    expect(path[2]).toBeCloseTo(0.85 ** 3, 10);
    expect(path[11]).toBeCloseTo(0.85 ** 12, 10); // 14.2% of the start: about -85.8%
  });

  it("phases the shock in linearly with a ramp, then applies it in full", () => {
    const path = revenuePath(-20, 6, 4);
    expect(path[0]).toBeCloseTo(1 - 0.2 * 0.25, 10);
    expect(path[1]).toBeCloseTo((1 - 0.05) * (1 - 0.1), 10);
    expect(path[5]).toBeCloseTo(path[4]! * 0.8, 10); // fully applied once the ramp has ended
  });

  it("picks readable example months and the equivalent monthly shock", () => {
    expect(exampleMonths(12)).toEqual([1, 3, 6, 12]);
    expect(exampleMonths(18)).toEqual([1, 3, 6, 12, 18]);
    expect(exampleMonths(1)).toEqual([1]);
    expect(monthlyShockForTotal(-15, 12)).toBeCloseTo(-1.345, 2);
    expect(monthlyShockForTotal(-85.78, 12)).toBeCloseTo(-15, 1);
  });
});

describe("error recovery", () => {
  it("shows no Retry on a 404, and offers a way back", async () => {
    signedIn({ "GET /api/v1/analyses/gone": { status: 404, body: envelope("NOT_FOUND", "analysis not found") } });
    renderWithProviders(<App />, "/analyses/gone");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("analysis not found");
    expect(within(alert).queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
    expect(within(alert).getByRole("link", { name: "Go to dashboard" })).toHaveAttribute("href", "/");
    expect(within(alert).getByRole("link", { name: "View companies" })).toHaveAttribute("href", "/companies");
    expect(alert).toHaveTextContent(/deleted|another account/);
  });

  it("keeps Retry for server errors, which can recover", async () => {
    signedIn({ "GET /api/v1/analyses/a1": { status: 500, body: envelope("INTERNAL_ERROR", "internal server error") } });
    renderWithProviders(<App />, "/analyses/a1");
    const alert = await screen.findByRole("alert");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(within(alert).getByRole("link", { name: "Go to dashboard" })).toBeInTheDocument();
  });

  it("shows a real not-found page for an unknown address", async () => {
    signedIn({ "GET /api/v1/companies": { body: { total: 0, items: [] } } });
    renderWithProviders(<App />, "/no/such/page");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByText("/no/such/page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to dashboard" })).toBeInTheDocument();
  });
});

describe("registration", () => {
  it("shows the server's neutral message for an existing address", async () => {
    mockApi({
      "POST /api/v1/auth/register": {
        status: 422,
        body: envelope("VALIDATION_ERROR", "registration could not be completed; if you already have an account, sign in instead"),
      },
    });
    renderWithProviders(<App />, "/login");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    await user.type(screen.getByLabelText("Email"), "taken@example.com");
    await user.type(screen.getByLabelText("Password"), "Str0ngPassw0rd");
    await user.click(screen.getByRole("button", { name: "Register" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/registration could not be completed/);
    expect(alert).not.toHaveTextContent(/already registered/i);
    expect(alert).not.toHaveTextContent("taken@example.com");
  });
});

describe("risk results show units", () => {
  const RISKS = {
    detail_available: true,
    dimensions: {
      financial_strength: {
        score: 70,
        severity: "High",
        metrics: [
          { formula_id: "operating_margin", value: 2.433, score: 87.1, band_source: "anchors", contribution: 10 },
          { formula_id: "dscr", value: 0.065, score: 95, band_source: "anchors", contribution: 12 },
        ],
      },
      operational: {
        score: 50,
        severity: "High",
        metrics: [{ formula_id: "ccc", value: 517.129, score: 90, band_source: "anchors", contribution: 9 }],
      },
    },
    composite: {
      score: 60,
      severity: "High",
      weights_used: { financial_strength: 0.5, operational: 0.5 },
      weights_version: "w1",
      contributions: { financial_strength: 35, operational: 25 },
      sensitivity: { per_weight: [], score_range: 1, rank_stability: null },
    },
    factors: [
      { dimension: "financial_strength", factor: "Operating Margin", formula_id: "operating_margin", value: 2.433, score: 87.1, severity: "Critical", explanation: null },
      { dimension: "operational", factor: "Cash Conversion Cycle (CCC)", formula_id: "ccc", value: 517.129, score: 90, severity: "Critical", explanation: null },
    ],
  };
  const EXPLANATIONS = {
    layers: [
      {
        layer: "deterministic",
        caveats: [],
        payload: {
          status: "available",
          method: "m",
          dimensions: [
            {
              dimension: "financial_strength",
              score: 70,
              weight: 0.5,
              contribution: 35,
              share_of_composite: 0.58,
              metrics: [
                { formula_id: "operating_margin", name: "Operating Margin", unit: "percent", score: 87.1, value: 2.433, contribution_to_composite: 5 },
                { formula_id: "dscr", name: "Debt Service Coverage Ratio (DSCR)", unit: "ratio", score: 95, value: 0.065, contribution_to_composite: 6 },
              ],
            },
            {
              dimension: "operational",
              score: 50,
              weight: 0.5,
              contribution: 25,
              share_of_composite: 0.42,
              metrics: [{ formula_id: "ccc", name: "Cash Conversion Cycle (CCC)", unit: "days", score: 90, value: 517.129, contribution_to_composite: 4 }],
            },
          ],
          additivity: { sum_of_dimension_contributions: 60, composite: 60, residual: 0 },
        },
      },
    ],
  };

  it("shows the same unit beside a value on the results and explanation tabs", async () => {
    signedIn({
      "GET /api/v1/analyses/a1": { body: ANALYSIS },
      "GET /api/v1/analyses/a1/risks": { body: RISKS },
      "GET /api/v1/analyses/a1/explanations": { body: EXPLANATIONS },
      "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
      "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "no report") },
      "GET /api/v1/analyses/a1/anomalies": { body: { enabled: false, items: [] } },
    });
    const first = renderWithProviders(<App />, "/analyses/a1");
    const factors = (await screen.findByRole("heading", { name: "Top risk factors" })).closest("section")!;
    expect(await within(factors).findByText("2.433%")).toBeInTheDocument();
    expect(within(factors).getByText("517.129 days")).toBeInTheDocument();
    const dims = screen.getByRole("heading", { name: "Dimensions" }).closest("section")!;
    expect(within(dims).getByText("0.065 ratio")).toBeInTheDocument();
    expect(within(dims).getByText("Debt Service Coverage Ratio (DSCR)")).toBeInTheDocument();
    first.unmount();

    renderWithProviders(<App />, "/analyses/a1/explanations");
    expect((await screen.findAllByText("2.433%")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("517.129 days").length).toBeGreaterThan(0);
  });

  it("still renders the scores when the units cannot be loaded", async () => {
    signedIn({
      "GET /api/v1/analyses/a1": { body: ANALYSIS },
      "GET /api/v1/analyses/a1/risks": { body: RISKS },
      "GET /api/v1/analyses/a1/explanations": { status: 500, body: envelope("INTERNAL_ERROR", "boom") },
      "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
      "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "no report") },
      "GET /api/v1/analyses/a1/anomalies": { body: { enabled: false, items: [] } },
    });
    renderWithProviders(<App />, "/analyses/a1");
    const factors = (await screen.findByRole("heading", { name: "Top risk factors" })).closest("section")!;
    expect(within(factors).getByText("2.433")).toBeInTheDocument(); // value without a unit, not a crash
  });
});

describe("scenario shock explanation", () => {
  it("explains compounding with an example that follows the form", async () => {
    signedIn({
      "GET /api/v1/analyses/a1": { body: ANALYSIS },
      "GET /api/v1/scenarios/presets": {
        body: [{ preset_id: "recession", name: "recession", params: { revenue_change_pct: -15, ar_days_change: 10 }, description: "d" }],
      },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const explainer = (await screen.findByRole("heading", { name: "How percentage shocks work" })).closest("section")!;
    expect(explainer).toHaveTextContent(/Revenue shocks compound every month/);
    // Sample value until the user types one: -15% over 12 months leaves 14.2% of the start.
    const table = within(explainer).getByRole("table");
    expect(within(table).getByText("85%")).toBeInTheDocument();
    expect(within(table).getByText("14.2%")).toBeInTheDocument();
    expect(within(table).getByText("-85.8%")).toBeInTheDocument();
    expect(explainer).toHaveTextContent(/total change of -15% over 12 months, enter about -1\.35% per month/);

    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Recession" }));
    await user.clear(screen.getByLabelText("Revenue change (%)"));
    await user.type(screen.getByLabelText("Revenue change (%)"), "-5");
    await user.clear(screen.getByLabelText("Horizon (months)"));
    await user.type(screen.getByLabelText("Horizon (months)"), "6");
    expect(within(explainer).getByText("73.5%")).toBeInTheDocument(); // 0.95^6 = 73.5%
    expect(screen.getAllByText(/applied every month \(compounds\)/)).toHaveLength(2); // revenue and FX fields
  });
});
