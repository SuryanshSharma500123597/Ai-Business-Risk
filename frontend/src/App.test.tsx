import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { envelope, mockApi, renderWithProviders, USER } from "./test/utils";

// ECharts needs a canvas, which jsdom does not have; every chart is also shown as a table.
vi.mock("./components/Chart", () => ({
  Chart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
  chartTheme: () => ({ text: "", muted: "", border: "", accent: "", critical: "", high: "", low: "" }),
  cssVar: (_: string, fallback: string) => fallback,
}));

const HEALTH = { status: "ok", db: true, llm: "configured", version: "0.1.0" };
const COMPANY = { id: "c1", name: "Acme Works", sector: "manufacturing", currency: "INR", data_origin: "synthetic", created_at: "2026-12-01T00:00:00Z" };
const analysis = (over: Record<string, unknown> = {}) => ({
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
  ...over,
});
const RISKS = {
  detail_available: true,
  dimensions: {
    liquidity: { score: 60, severity: "High", metrics: [{ formula_id: "current_ratio", value: 0.9, score: 60, band_source: "anchors", contribution: 30 }] },
    credit: { score: 20, severity: "Low", metrics: [] },
  },
  composite: {
    score: 42.5,
    severity: "Moderate",
    weights_used: { liquidity: 0.5, credit: 0.5 },
    weights_version: "default-1",
    contributions: { liquidity: 30, credit: 10 },
    sensitivity: { per_weight: [{ dimension: "liquidity", minus20: 40, plus20: 45 }], score_range: 5, rank_stability: null },
  },
  factors: [],
};

beforeEach(() => {
  setToken(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("authentication", () => {
  it("sends a signed-out visitor to the login page", async () => {
    mockApi({});
    renderWithProviders(<App />, "/companies");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("signs in, stores the token and shows the dashboard with real API data", async () => {
    const { calls } = mockApi({
      "POST /api/v1/auth/login": { body: { access_token: "tok", token_type: "bearer", expires_in: 3600, user: USER } },
      "GET /api/v1/health": { body: HEALTH },
      "GET /api/v1/companies": { body: { total: 1, items: [COMPANY] } },
      "GET /api/v1/companies/c1/analyses": { body: { total: 1, items: [analysis()] } },
    });
    renderWithProviders(<App />, "/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "analyst@example.com");
    await user.type(screen.getByLabelText("Password"), "Str0ngPassw0rd");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    expect((await screen.findAllByRole("link", { name: "Acme Works" })).length).toBeGreaterThanOrEqual(1);
    expect(window.sessionStorage.getItem("abr.token")).toBe("tok");
    const companyCall = calls.find((c) => c.key === "GET /api/v1/companies");
    expect((companyCall?.init?.headers as Record<string, string>)["Authorization"]).toBe("Bearer tok");
  });

  it("shows the server's message when the credentials are wrong", async () => {
    mockApi({ "POST /api/v1/auth/login": { status: 401, body: envelope("UNAUTHORIZED", "Invalid email or password.") } });
    renderWithProviders(<App />, "/login");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email"), "a@b.co");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid email or password.");
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("checks the password policy before registering", async () => {
    const { calls } = mockApi({});
    renderWithProviders(<App />, "/login");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    await user.type(screen.getByLabelText("Email"), "new@b.co");
    await user.type(screen.getByLabelText("Password"), "weak");
    await user.click(screen.getByRole("button", { name: "Register" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/8 characters/);
    expect(calls.some((c) => c.key.includes("register"))).toBe(false);
  });
});

function authenticated(routes: Parameters<typeof mockApi>[0]) {
  setToken("tok");
  return mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: HEALTH },
    "GET /api/v1/companies/c1": {
      body: { ...COMPANY, description: null, generator_config: null, updated_at: "x", period_count: 0, periods: [], coverage_report: null },
    },
    ...routes,
  });
}

describe("dashboard states", () => {
  it("shows an empty state when there are no companies", async () => {
    authenticated({ "GET /api/v1/companies": { body: { total: 0, items: [] } } });
    renderWithProviders(<App />, "/");
    expect(await screen.findByText("No companies yet")).toBeInTheDocument();
  });

  it("shows an error state with a retry when the API fails", async () => {
    authenticated({ "GET /api/v1/companies": { status: 500, body: envelope("INTERNAL_ERROR", "internal server error") } });
    renderWithProviders(<App />, "/");
    expect(await screen.findByRole("alert")).toHaveTextContent("internal server error");
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});

describe("analysis progress and results", () => {
  it("polls a running analysis until it completes, then shows the risk results", async () => {
    let polls = 0;
    authenticated({
      "GET /api/v1/analyses/a1": () => {
        polls += 1;
        return { body: polls === 1 ? analysis({ status: "running", composite_score: null, severity: null, finished_at: null }) : analysis() };
      },
      "GET /api/v1/analyses/a1/risks": { body: RISKS },
      "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
      "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "this analysis has no report") },
      "GET /api/v1/analyses/a1/anomalies": { body: { enabled: false, items: [] } },
    });
    renderWithProviders(<App />, "/analyses/a1");

    expect(await screen.findByRole("status", { name: "Analysis progress" })).toHaveTextContent("Running");
    expect(screen.getByRole("button", { name: "Cancel analysis" })).toBeInTheDocument();

    // The next poll (2 s later) returns the finished analysis.
    expect(await screen.findByRole("heading", { name: "Composite risk score" }, { timeout: 5000 })).toBeInTheDocument();
    expect(polls).toBeGreaterThanOrEqual(2);
    expect(screen.queryByRole("status", { name: "Analysis progress" })).not.toBeInTheDocument();
    const dims = screen.getByRole("heading", { name: "Dimensions" }).closest("section")!;
    expect(within(dims).getAllByText("Liquidity").length).toBeGreaterThanOrEqual(1);
    expect(await screen.findByText("No report for this run")).toBeInTheDocument();
    expect(dims).not.toHaveTextContent("Not scored for lack of data");
  }, 10000);

  it("says which dimensions had no data when the weights are re-scaled", async () => {
    const weights_used = { liquidity: 0.4, credit: 0.4, concentration: 0.2 };
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/risks": { body: { ...RISKS, composite: { ...RISKS.composite, weights_used } } },
      "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
      "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "this analysis has no report") },
      "GET /api/v1/analyses/a1/anomalies": { body: { enabled: false, items: [] } },
    });
    renderWithProviders(<App />, "/analyses/a1");
    expect(await screen.findByText(/Not scored for lack of data: Concentration\./)).toBeInTheDocument();
  });

  it("explains a failed analysis with the server's error", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": {
        body: analysis({ status: "failed", composite_score: null, severity: null, error: { code: "DATA_COVERAGE_LOW", message: "coverage below 70%" } }),
      },
    });
    renderWithProviders(<App />, "/analyses/a1");
    expect(await screen.findByText(/coverage below 70%/)).toBeInTheDocument();
    expect(screen.getByText(/No results yet/)).toBeInTheDocument();
  });

  it("flags a paused run that waits for scenario confirmation", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis({ status: "running", composite_score: null, severity: null, finished_at: null, pending_scenario_id: "s9" }) },
    });
    renderWithProviders(<App />, "/analyses/a1");
    expect(await screen.findByText(/waiting for your confirmation/)).toBeInTheDocument();
  });
});

describe("scenario lab and stress testing", () => {
  const STRESS = {
    id: "st1",
    analysis_id: "a1",
    scenario_id: "s1",
    scenario_name: "Recession",
    horizon_months: 12,
    policy: { breach_policy_id: null, thresholds: { runway_months: 6, dscr: 1.2, interest_coverage: 1.5 } },
    baseline: { trajectory: [], kpis: {} },
    stressed: { trajectory: [], kpis: {} },
    kpi_comparison: [{ metric: "revenue", scope: "end", baseline: 1000, stressed: 850, delta_absolute: -150, delta_pct: -0.15, delta_pct_reason: "", unit: "INR", higher_better: true }],
    breaches: [{ rule: "runway_below_policy", metric: "runway_months", threshold: 6, observed: 3.2, periods: [8, 9], status: "breached", reason: "" }],
    waterfall: [{ component: "revenue_effect", delta_ebitda: -120, delta_ni: null, note: "" }],
    below_bridge: [],
    interaction_residual: 0,
    dimension_deltas: null,
    dimension_deltas_note: null,
    versions: { twin: "1.0" },
    notes: {},
    dataset_sha256: "abc",
    result_hash: "0123456789abcdef",
    created_at: "2026-12-02T10:05:00Z",
  };
  const PARAMS = { name: "Revenue shock", horizon_months: 12, ramp_months: 0, revenue_change_pct: -15, interest_rate_change_pp: 2 };
  const scenarioItem = (over: Record<string, unknown> = {}) => ({
    id: "s1",
    name: "Recession",
    type: "form",
    origin: "standalone",
    status: "validated",
    params: PARAMS,
    clamped: [],
    mapping_notes: [],
    source_text: null,
    created_at: "2026-12-02T10:01:00Z",
    updated_at: "2026-12-02T10:01:00Z",
    ...over,
  });
  const page = (items: unknown[]) => ({ total: items.length, items });
  const summary = (over: Record<string, unknown> = {}) => ({
    id: "st1",
    analysis_id: "a1",
    scenario_id: "s1",
    scenario_name: "Recession",
    horizon_months: 12,
    breach_policy_id: null,
    breached_rules: ["runway_below_policy"],
    rules_evaluated: 6,
    result_hash: "0123456789abcdef",
    created_at: "2026-12-02T10:05:00Z",
    ...over,
  });

  it("translates a description, shows the mapped parameters, and only then lets the user confirm", async () => {
    // The server holds the history: the list answers from this state, as the real API does.
    const stored: Record<string, unknown>[] = [];
    const { calls } = authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": () => ({ body: page([...stored].reverse()) }),
      "POST /api/v1/analyses/a1/scenarios": () => {
        stored.push(
          scenarioItem({ name: "Revenue shock", type: "ai", status: "awaiting_confirmation", mapping_notes: ["mapped the revenue decline"], source_text: "revenue falls 15% and rates rise 2 points" }),
        );
        return {
          status: 201,
          body: { scenario_id: "s1", translated_params: PARAMS, mapping_notes: ["mapped the revenue decline"], status: "awaiting_confirmation" },
        };
      },
      "POST /api/v1/scenarios/s1/confirm": () => {
        stored[0] = { ...stored[0], status: "validated" };
        return { body: { scenario_id: "s1", validated_params: PARAMS, clamped: [] } };
      },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Scenario description"), "revenue falls 15% and rates rise 2 points");
    await user.click(screen.getByRole("button", { name: "Translate" }));

    expect(await screen.findByText("mapped the revenue decline")).toBeInTheDocument();
    expect(screen.getByText("-15 %")).toBeInTheDocument();
    expect(screen.getByText(/revenue falls 15% and rates rise 2 points/, { selector: "p" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Run stress test" })).not.toBeInTheDocument(); // not before confirmation
    expect(calls.some((c) => c.key === "POST /api/v1/scenarios/s1/confirm")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Confirm parameters" }));
    expect(await screen.findByRole("link", { name: "Run stress test" })).toBeInTheDocument();
    expect(screen.getByText("Confirmed")).toBeInTheDocument(); // an AI scenario that is validated
    expect(calls.filter((c) => c.key === "POST /api/v1/scenarios/s1/confirm")).toHaveLength(1);
  });

  it("creates a scenario from the form, validating locally first", async () => {
    const stored: Record<string, unknown>[] = [];
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [{ preset_id: "recession", name: "recession", params: { revenue_change_pct: -15, ar_days_change: 10 }, description: "d" }] },
      "GET /api/v1/analyses/a1/scenarios": () => ({ body: page(stored) }),
      "POST /api/v1/analyses/a1/scenarios": (init) => {
        const sent = JSON.parse(String(init?.body)) as { params: Record<string, unknown> };
        stored.push(scenarioItem({ id: "s2", params: sent.params, clamped: ["revenue_change_pct"] }));
        return { status: 201, body: { scenario_id: "s2", validated_params: sent.params, clamped: ["revenue_change_pct"] } };
      },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Recession" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Recession");
    expect(screen.getByLabelText("Revenue change (%)")).toHaveValue(-15);
    await user.clear(screen.getByLabelText("Horizon (months)"));
    await user.type(screen.getByLabelText("Horizon (months)"), "99");
    await user.click(screen.getByRole("button", { name: "Create scenario" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/1 to 36/);

    await user.clear(screen.getByLabelText("Horizon (months)"));
    await user.type(screen.getByLabelText("Horizon (months)"), "12");
    await user.click(screen.getByRole("button", { name: "Create scenario" }));
    expect(await screen.findByText(/Clamped to the allowed range: revenue_change_pct/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Run stress test" })).toBeInTheDocument();
  });

  it("disables AI translation when no LLM is configured", async () => {
    authenticated({
      "GET /api/v1/health": { body: { ...HEALTH, llm: "not_configured" } },
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": { body: page([]) },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    expect(await screen.findByRole("button", { name: "Translate" })).toBeDisabled();
  });

  it("loads the stored scenario history from the server, newest first, with origin and status", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": {
        body: page([
          scenarioItem({ id: "s3", name: "Added later", origin: "standalone", created_at: "2026-12-02T10:03:00Z" }),
          scenarioItem({ id: "s2", name: "Sent with the analysis", type: "preset", origin: "run", created_at: "2026-12-02T10:02:00Z" }),
          scenarioItem({ id: "s1", name: "Dropped", type: "ai", status: "cancelled", created_at: "2026-12-02T10:01:00Z" }),
        ]),
      },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const list = (await screen.findByRole("heading", { name: "Scenarios for this analysis" })).closest("section")!;
    const titles = (await within(list).findAllByRole("article")).map((a) => within(a).getByText(/Added later|Sent with the analysis|Dropped/).textContent);
    expect(titles).toEqual(["Added later", "Sent with the analysis", "Dropped"]); // the server's order is kept
    expect(within(list).getByText(/Created with the analysis/)).toBeInTheDocument();
    expect(within(list).getAllByText(/Added after the analysis/)).toHaveLength(2); // s3 and the cancelled s1
    expect(within(list).getByText("Cancelled")).toBeInTheDocument();
    expect(within(list).getAllByRole("link", { name: "Run stress test" })).toHaveLength(2); // not for the cancelled one
    expect(window.localStorage.length).toBe(0); // nothing is kept in the browser any more
  });

  it("shows an empty state and an error state for the scenario history", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": { body: page([]) },
    });
    const first = renderWithProviders(<App />, "/analyses/a1/scenarios");
    expect(await screen.findByText("No scenarios yet")).toBeInTheDocument();
    first.unmount();

    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": { status: 500, body: envelope("INTERNAL_ERROR", "internal server error") },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const list = (await screen.findByRole("heading", { name: "Scenarios for this analysis" })).closest("section")!;
    const alert = await within(list).findByRole("alert");
    expect(alert).toHaveTextContent("internal server error");
    expect(within(alert).getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("lets the user review and confirm a paused run's translated scenario before the run continues", async () => {
    const stored = [scenarioItem({ id: "s9", name: "AI revenue shock", type: "ai", origin: "run", status: "awaiting_confirmation", mapping_notes: ["mapped the revenue decline"], source_text: "revenue drops about 12%" })];
    const { calls } = authenticated({
      "GET /api/v1/analyses/a1": { body: analysis({ status: "running", composite_score: null, severity: null, finished_at: null, pending_scenario_id: "s9" }) },
      "GET /api/v1/scenarios/presets": { body: [] },
      "GET /api/v1/analyses/a1/scenarios": () => ({ body: page(stored) }),
      "POST /api/v1/scenarios/s9/confirm": { body: { scenario_id: "s9", validated_params: PARAMS, clamped: [] } },
    });
    renderWithProviders(<App />, "/analyses/a1/scenarios");
    const pending = (await screen.findByRole("heading", { name: "Scenario awaiting your confirmation" })).closest("section")!;
    // The translated parameters are shown BEFORE anything is confirmed.
    expect(await within(pending).findByText("mapped the revenue decline")).toBeInTheDocument();
    expect(within(pending).getByText("-15 %")).toBeInTheDocument();
    expect(within(pending).getByText(/revenue drops about 12%/)).toBeInTheDocument();
    expect(calls.some((c) => c.key === "POST /api/v1/scenarios/s9/confirm")).toBe(false);
    await userEvent.setup().click(within(pending).getByRole("button", { name: "Confirm and continue the run" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "POST /api/v1/scenarios/s9/confirm")).toHaveLength(1));
  });

  it("runs a stress test for a stored scenario and shows KPIs and breaches", async () => {
    const tests: Record<string, unknown>[] = [];
    const { calls } = authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": { body: page([scenarioItem()]) },
      "GET /api/v1/analyses/a1/stress-tests": () => ({ body: page([...tests].reverse()) }),
      "POST /api/v1/analyses/a1/stress-tests": () => {
        tests.push(summary());
        return { body: STRESS };
      },
      "GET /api/v1/stress-tests/st1": { body: STRESS },
    });
    renderWithProviders(<App />, "/analyses/a1/stress");
    const user = userEvent.setup();
    expect(await screen.findByText("No stress tests yet")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Run stress test" }));

    expect(await screen.findByRole("heading", { name: "KPI comparison" })).toBeInTheDocument();
    expect(screen.getByText("1 threshold breach")).toBeInTheDocument();
    expect(screen.getByText("Breached")).toBeInTheDocument();
    expect(screen.getByText("-15.0%")).toBeInTheDocument(); // delta_pct is a fraction in the API
    expect(screen.getByText(/not produced by the backend yet/)).toBeInTheDocument();
    const sent = calls.find((c) => c.key === "POST /api/v1/analyses/a1/stress-tests");
    expect(JSON.parse(String(sent?.init?.body))).toEqual({ scenario_id: "s1" });
    // The new test now appears in the server's history.
    const history = screen.getByRole("heading", { name: "Stress tests for this analysis" }).closest("section")!;
    expect(await within(history).findByRole("button", { name: /Recession · .* · 1 breach/ })).toBeInTheDocument();
    expect(window.localStorage.length).toBe(0);
  });

  it("shows the 999-month runway marker as no cash burn, with no change computed from it", async () => {
    const runway = { metric: "runway", scope: "trough", baseline: 999, stressed: 8.95, delta_absolute: -990.05, delta_pct: -0.991, delta_pct_reason: "", unit: "months", higher_better: true };
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": { body: page([scenarioItem()]) },
      "GET /api/v1/analyses/a1/stress-tests": { body: page([summary()]) },
      "GET /api/v1/stress-tests/st1": { body: { ...STRESS, kpi_comparison: [runway] } },
    });
    renderWithProviders(<App />, "/analyses/a1/stress");
    const table = (await screen.findByRole("heading", { name: "KPI comparison" })).closest("section")!;
    expect(table).toHaveTextContent("No cash burn");
    expect(table).toHaveTextContent("8.95");
    expect(table).not.toHaveTextContent("999");
    expect(table).not.toHaveTextContent("990");
  });

  it("restores earlier stress tests from the server and switches between them", async () => {
    const other = { ...STRESS, id: "st0", scenario_name: "Older", breaches: [], result_hash: "feedfacefeedface" };
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": { body: page([scenarioItem()]) },
      "GET /api/v1/analyses/a1/stress-tests": {
        body: page([summary(), summary({ id: "st0", scenario_name: "Older", breached_rules: [], result_hash: "feedfacefeedface", created_at: "2026-12-02T09:00:00Z" })]),
      },
      "GET /api/v1/stress-tests/st1": { body: STRESS },
      "GET /api/v1/stress-tests/st0": { body: other },
    });
    renderWithProviders(<App />, "/analyses/a1/stress");
    // The newest stored test opens by itself after a page load: no run, no browser storage.
    expect(await screen.findByRole("heading", { name: /Recession · 12 months/ })).toBeInTheDocument();
    const history = screen.getByRole("heading", { name: "Stress tests for this analysis" }).closest("section")!;
    expect(within(history).getAllByRole("button")).toHaveLength(2);
    await userEvent.setup().click(within(history).getByRole("button", { name: /Older · .* · no breaches/ }));
    expect(await screen.findByRole("heading", { name: /Older · 12 months/ })).toBeInTheDocument();
    expect(screen.getByText("No breaches")).toBeInTheDocument();
  });

  it("only offers validated scenarios for a stress test, including a confirmed AI one", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": {
        body: page([
          scenarioItem({ id: "s1", name: "Plain" }),
          scenarioItem({ id: "s2", name: "Confirmed AI", type: "ai" }),
          scenarioItem({ id: "s3", name: "Waiting", type: "ai", status: "awaiting_confirmation" }),
          scenarioItem({ id: "s4", name: "Dropped", status: "cancelled" }),
        ]),
      },
      "GET /api/v1/analyses/a1/stress-tests": { body: page([]) },
    });
    renderWithProviders(<App />, "/analyses/a1/stress?scenario=s2");
    const select = await screen.findByLabelText("Scenario");
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual(["Plain", "Confirmed AI"]);
    expect(select).toHaveValue("s2"); // the Scenario Lab link preselects its scenario
  });

  it("shows empty and error states for the stress history and the scenario list", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": { body: page([]) },
      "GET /api/v1/analyses/a1/stress-tests": { status: 500, body: envelope("INTERNAL_ERROR", "internal server error") },
    });
    renderWithProviders(<App />, "/analyses/a1/stress");
    expect(await screen.findByText("No usable scenarios yet")).toBeInTheDocument();
    const history = (await screen.findByRole("heading", { name: "Stress tests for this analysis" })).closest("section")!;
    expect(await within(history).findByRole("alert")).toHaveTextContent("internal server error");
  });

  it("shows the server's error when a stress test is rejected", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/scenarios": { body: page([scenarioItem()]) },
      "GET /api/v1/analyses/a1/stress-tests": { body: page([]) },
      "POST /api/v1/analyses/a1/stress-tests": { status: 409, body: envelope("SCENARIO_PENDING_CONFIRM", "scenario must be confirmed first") },
    });
    renderWithProviders(<App />, "/analyses/a1/stress");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Run stress test" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("scenario must be confirmed first");
  });
});

describe("trace and audit", () => {
  it("renders steps, guardrail events and an honest note when no LLM was used", async () => {
    authenticated({
      "GET /api/v1/analyses/a1": { body: analysis() },
      "GET /api/v1/analyses/a1/trace": {
        body: {
          run: { id: "r1", graph_version: "g1", status: "completed", started_at: "2026-12-02T10:00:00Z", ended_at: "2026-12-02T10:00:04Z" },
          steps: [{ seq: 1, node: "validate_data", agent: null, status: "ok", input_summary: null, output_summary: { keys: ["liquidity"], llm_calls: 0 }, tool_calls: [], latency_ms: 12, error: null }],
          llm_calls: [],
          guardrail_events: [{ seq: 1, rule: "numeric_verifier", severity: "info", action: "verified", detail: "all numbers match" }],
          usage: { instrumented: true, steps: 1, steps_failed: 0, llm_calls: 0, calls_without_usage: 0, tokens_in: 0, tokens_out: 0, llm_latency_ms: 0 },
        },
      },
    });
    renderWithProviders(<App />, "/analyses/a1/trace");
    expect(await screen.findByText("Validate Data")).toBeInTheDocument();
    expect(screen.getByText('{"keys":["liquidity"],"llm_calls":0}')).toBeInTheDocument(); // object summaries must not crash the page
    expect(screen.getByText("all numbers match")).toBeInTheDocument();
    expect(screen.getByText("No LLM calls")).toBeInTheDocument();
  });

  it("lists audit entries and pages through them", async () => {
    const { calls } = authenticated({
      "GET /api/v1/audit": {
        body: { total: 60, items: [{ id: 1, ts: "2026-12-02T10:00:00Z", actor: "u1", action: "company.create", object_type: "company", object_id: "abcdef123456", payload: { periods: 24 } }] },
      },
    });
    renderWithProviders(<App />, "/audit");
    expect(await screen.findByText("company.create")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "GET /api/v1/audit").length).toBeGreaterThanOrEqual(2));
  });
});
