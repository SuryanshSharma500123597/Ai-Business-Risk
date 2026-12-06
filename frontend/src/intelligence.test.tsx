import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Outlet, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setToken } from "./api/client";
import { AiExplanationCard } from "./components/AiExplanation";
import { PeriodLengthNotice } from "./components/PeriodLengthNotice";
import { SpecialistFindings } from "./components/SpecialistFindings";
import { WhatIf } from "./components/WhatIf";
import { envelope, mockApi, renderWithProviders, USER, type MockHandler } from "./test/utils";

const FINDINGS = {
  items: [
    {
      agent: "financial",
      dimensions: ["liquidity"],
      data_status: "analysed",
      severity: "High",
      data_coverage: 0.5,
      summary: "Evaluated 1 of 2 indicators from company data.",
      ai_commentary: null,
      ai_commentary_note: "Degraded: specialist commentary is turned off.",
      evidence: [
        {
          metric_id: "current_ratio",
          name: "Current Ratio",
          dimension: "liquidity",
          value: 0.9,
          unit: "ratio",
          score: 70,
          severity: "High",
          basis: "observed",
        },
      ],
      unavailable: [
        { metric_id: "quick_ratio", name: "Quick Ratio", dimension: "liquidity", reason: "required input is missing" },
      ],
    },
    {
      agent: "macro",
      dimensions: ["macro"],
      data_status: "unavailable",
      severity: null,
      data_coverage: 0,
      summary: "Unavailable: no macroeconomic series is connected.",
      ai_commentary: null,
      ai_commentary_note: null,
      evidence: [],
      unavailable: [],
    },
  ],
};

const OPTIONS = {
  levers: [
    { field: "opex_change_pct", label: "Operating expenses", unit: "%", minimum: -15, maximum: 0, meaning: "Lower." },
    { field: "ar_days_change", label: "Collection period", unit: "days", minimum: -15, maximum: 0, meaning: "Sooner." },
  ],
  targets: [{ metric: "min_cash", label: "Lowest cash balance" }],
  horizon_months: 12,
  min_horizon_months: 6,
  max_horizon_months: 36,
  default_ramp_months: 3,
  currency: "INR",
  baseline_breaches: ["dscr_below_1_2"],
  baseline_summary: { min_cash: 100 },
};

const COMPARISON = {
  label: "Simulated, not observed or forecast.",
  score_note: "The composite risk score is not recalculated.",
  horizon_months: 12,
  ramp_months: 3,
  currency: "INR",
  changes: [{ field: "opex_change_pct", label: "Operating expenses", unit: "%", value: -6 }],
  indicators: [{ metric: "ebitda", scope: "end", unit: "INR", baseline: 100, simulated: 112, difference: 12 }],
  warnings: [
    {
      rule: "dscr_below_1_2",
      threshold: 1.2,
      baseline_status: "breached",
      simulated_status: "not_breached",
      baseline_months: 12,
      simulated_months: 0,
    },
  ],
};

const API = "/api/v1/analyses/a1";
const routes = (over: Record<string, MockHandler>) =>
  mockApi({ "GET /api/v1/auth/me": { body: USER }, ...over });

beforeEach(() => setToken("tok"));
afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
});

describe("period-length notice", () => {
  const show = (frequency: string) => {
    const { calls } = routes({
      "GET /api/v1/companies/c1": { body: { id: "c1", periods: [{ frequency }] } },
    });
    renderWithProviders(
      <Routes>
        <Route element={<Outlet context={{ analysisId: "a1", analysis: { company_id: "c1" } }} />}>
          <Route path="/" element={<PeriodLengthNotice />} />
        </Route>
      </Routes>,
    );
    return calls;
  };

  it("names the eleven affected indicators for monthly data", async () => {
    show("monthly");
    const note = await screen.findByRole("note");
    for (const name of [
      "DSO", "DIO", "DPO", "cash conversion cycle", "debt/EBITDA", "ROA", "ROE",
      "rate sensitivity", "DSCR", "Altman Z-score", "receivable trend",
    ]) {
      expect(note).toHaveTextContent(name);
    }
    expect(note).toHaveTextContent("Eleven indicators");
  });

  it("is not shown for annual data", async () => {
    const calls = show("annual");
    await waitFor(() => expect(calls.some((c) => c.key === "GET /api/v1/companies/c1")).toBe(true));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });
});

describe("specialist findings", () => {
  it("shows each agent's evidence, source metric and missing data", async () => {
    routes({ [`GET ${API}/findings`]: { body: FINDINGS } });
    renderWithProviders(<SpecialistFindings analysisId="a1" />);

    const financial = await screen.findByRole("article", { name: "Financial risk agent" });
    expect(within(financial).getByText("current_ratio")).toBeInTheDocument();
    expect(within(financial).getByText("Company data")).toBeInTheDocument();
    expect(financial).toHaveTextContent("Quick Ratio: required input is missing");
    expect(financial).toHaveTextContent("AI commentary not included");
    const macro = screen.getByRole("article", { name: "Macroeconomic risk agent" });
    expect(macro).toHaveTextContent("Data unavailable");
    expect(within(macro).queryByRole("table")).not.toBeInTheDocument();
  });

  it("states empty and error results", async () => {
    routes({ [`GET ${API}/findings`]: { body: { items: [] } } });
    const first = renderWithProviders(<SpecialistFindings analysisId="a1" />);
    expect(await screen.findByText(/No specialist findings were recorded/)).toBeInTheDocument();
    first.unmount();
    routes({ [`GET ${API}/findings`]: { status: 500, body: envelope("INTERNAL_ERROR", "internal server error") } });
    renderWithProviders(<SpecialistFindings analysisId="a1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent("internal server error");
  });
});

describe("plain-language explanation", () => {
  it("calls the AI service only when asked and labels a fallback", async () => {
    const { calls } = routes({
      [`POST ${API}/ai-explanation`]: {
        body: {
          source: "deterministic",
          fallback_reason: "no AI provider is configured",
          facts: ["Composite risk score: 41.0 out of 100 (Moderate)"],
          sections: [{ key: "overall", title: "Overall risk profile", body: "The score is 41.0." }],
          items: [],
          omitted_items: 0,
          unavailable: [],
          unavailable_omitted: 0,
          disclaimer: "Not financial advice.",
        },
      },
    });
    renderWithProviders(<AiExplanationCard analysisId="a1" />);
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Explain these results" }));
    expect(await screen.findByText("Written by the application, not AI")).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("no AI provider is configured");
    expect(screen.getByRole("heading", { name: "Observed facts" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Interpretation" })).toBeInTheDocument();
  });

  const item = (id: string, name: string, basis: string, writtenBy: string) => ({
    id,
    name,
    dimension: "Liquidity",
    evidence: `${name} (risk score 70.0, High)`,
    basis,
    basis_note: basis === "partly_assumed" ? "inventory was not entered" : "",
    written_by: writtenBy,
    implication: `Implication for ${name}.`,
    investigate: `Check ${name}.`,
  });

  const explain = async (over: Record<string, unknown>) => {
    routes({
      [`POST ${API}/ai-explanation`]: {
        body: {
          source: "ai",
          fallback_reason: null,
          facts: ["Read with care: a backend warning."],
          sections: [
            { key: "overall", title: "Overall risk profile", body: "The score is 41.0." },
            { key: "implications", title: "Possible implications", body: "joined text" },
            { key: "investigate", title: "Areas to investigate", body: "joined text" },
          ],
          items: [],
          omitted_items: 0,
          unavailable: [],
          unavailable_omitted: 0,
          disclaimer: "Not financial advice.",
          ...over,
        },
      },
    });
    renderWithProviders(<AiExplanationCard analysisId="a1" />);
    await userEvent.click(screen.getByRole("button", { name: "Explain these results" }));
    await screen.findByRole("heading", { name: "Interpretation" });
  };

  it("shows each indicator with its provenance and who wrote it", async () => {
    await explain({
      items: [
        item("I1", "Alpha", "observed", "ai"),
        item("I2", "Beta", "partly_assumed", "application"),
        item("I3", "Gamma", "assumption", "ai"),
        item("I4", "Delta", "unknown", "application"),
      ],
    });
    const expected = [
      ["Alpha", "Observed", "AI interpretation"],
      ["Beta", "Partly assumed", "Application text"],
      ["Gamma", "Assumption", "AI interpretation"],
      ["Delta", "Provenance not recorded", "Application text"],
    ] as const;
    for (const [name, provenance, writer] of expected) {
      const article = within(screen.getByRole("article", { name }));
      expect(article.getByText(provenance)).toBeInTheDocument();
      expect(article.getByText(writer)).toBeInTheDocument();
      expect(screen.getByRole("article", { name })).toHaveTextContent(`Implication for ${name}.`);
    }
    expect(screen.getByRole("article", { name: "Beta" })).toHaveTextContent(
      "What is assumed: inventory was not entered.",
    );
    expect(screen.getByText(/passed the checks for 2 of 4 indicators/)).toHaveTextContent(
      "The other 2 show general application text",
    );
    expect(screen.getByText("Read with care: a backend warning.")).toBeInTheDocument();
    expect(screen.queryByText("joined text")).not.toBeInTheDocument();
  });

  it("shows the not-annualised note only on the affected indicator", async () => {
    const note = "Not annualised: computed from one month.";
    await explain({
      items: [
        { ...item("I1", "Alpha", "observed", "ai"), reading_note: note },
        item("I2", "Beta", "observed", "application"),
      ],
    });
    expect(screen.getByRole("article", { name: "Alpha" })).toHaveTextContent(note);
    expect(screen.getByRole("article", { name: "Beta" })).not.toHaveTextContent("Not annualised");
  });

  it("states what is unavailable or not listed", async () => {
    await explain({
      source: "deterministic",
      fallback_reason: "the AI service did not respond",
      unavailable: ["Quick Ratio: required input is missing"],
      unavailable_omitted: 3,
      omitted_items: 2,
    });
    expect(screen.getByText(/No indicator is listed for interpretation/)).toHaveTextContent(
      "does not show that the company has no risk",
    );
    expect(screen.getByText("Quick Ratio: required input is missing")).toBeInTheDocument();
    expect(screen.getByText("3 more are not listed here.")).toBeInTheDocument();
    expect(screen.getByText(/2 more High or Critical indicators/)).toBeInTheDocument();
    expect(screen.queryByText("AI interpretation")).not.toBeInTheDocument();
  });

  it("shows a request failure", async () => {
    routes({ [`POST ${API}/ai-explanation`]: { status: 409, body: envelope("RUN_STATE_INVALID", "no results yet") } });
    renderWithProviders(<AiExplanationCard analysisId="a1" />);
    await userEvent.click(screen.getByRole("button", { name: "Explain these results" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no results yet");
  });
});

describe("what-if simulation", () => {
  it("says why it is unavailable", async () => {
    routes({
      [`GET ${API}/counterfactuals`]: {
        status: 422,
        body: envelope("VALIDATION_ERROR", "at least 12 periods are needed"),
      },
    });
    renderWithProviders(<WhatIf analysisId="a1" />);
    expect(await screen.findByRole("note")).toHaveTextContent("at least 12 periods are needed");
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });

  it("checks the bounds before sending and compares with the baseline", async () => {
    const { calls } = routes({
      [`GET ${API}/counterfactuals`]: { body: OPTIONS },
      [`POST ${API}/counterfactuals`]: { body: COMPARISON },
    });
    renderWithProviders(<WhatIf analysisId="a1" />);
    const user = userEvent.setup();
    const field = await screen.findByLabelText("Operating expenses (%)");
    await user.type(field, "-40");
    await user.click(screen.getByRole("button", { name: "Compare with baseline" }));
    expect(screen.getByRole("alert")).toHaveTextContent("between -15 and 0");
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);

    await user.clear(field);
    await user.type(field, "-6");
    await user.click(screen.getByRole("button", { name: "Compare with baseline" }));
    const table = await screen.findByRole("table", { name: "Baseline and simulated indicators" });
    expect(table).toHaveTextContent("112");
    expect(screen.getByRole("note")).toHaveTextContent("Simulated, not observed");
    const post = calls.find((c) => c.key === `POST ${API}/counterfactuals`);
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      changes: { opex_change_pct: -6 },
      horizon_months: 12,
      ramp_months: 3,
    });
  });

  it("states when no intervention is feasible", async () => {
    const { calls } = routes({
      [`GET ${API}/counterfactuals`]: { body: OPTIONS },
      [`POST ${API}/minimum-intervention`]: {
        body: {
          status: "not_feasible",
          goal: "No month breaches: dscr_below_1_2",
          explanation: "No combination of the permitted changes within their ranges meets this goal.",
          method_note: "It is not a proven optimum.",
          label: "Simulated.",
          changes: [],
          tried: 35,
          unmet_at_maximum: ["dscr_below_1_2"],
          comparison: null,
        },
      },
    });
    renderWithProviders(<WhatIf analysisId="a1" />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("checkbox", { name: "Collection period" }));
    await user.click(screen.getByRole("button", { name: "Find smallest change" }));
    expect(await screen.findByRole("heading", { name: "No feasible intervention" })).toBeInTheDocument();
    expect(screen.getByText(/not a proven optimum/)).toBeInTheDocument();
    const post = calls.find((c) => c.key === `POST ${API}/minimum-intervention`);
    expect(JSON.parse(String(post?.init?.body))).toMatchObject({
      goal: { type: "clear_breaches" },
      levers: ["opex_change_pct"],
    });
  });
});
