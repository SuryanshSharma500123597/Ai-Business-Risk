import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { BankruptcyModels } from "./components/BankruptcyModels";
import { Category, CoverageNotice, isComparable, leftOut, LimitedData } from "./components/Coverage";
import { mockApi, renderWithProviders, USER } from "./test/utils";

const COVERAGE = {
  credit: {
    scored: 0,
    total: 5,
    insufficient_history: [
      { formula_id: "dscr", name: "Debt Service Coverage Ratio", reason: "Not enough history: 8 of 12 months." },
    ],
  },
};
const MONTH = { period_start: "2026-11-01", period_end: "2026-11-30", frequency: "monthly", source: "manual" };

function openOverview(registryVersion: string) {
  setToken("tok");
  mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: { status: "ok", db: true, llm: "configured", version: "0.1.0" } },
    "GET /api/v1/companies/c1": {
      body: {
        id: "c1", name: "Acme Works", sector: "manufacturing", currency: "INR", data_origin: "manual",
        created_at: "x", updated_at: "x", description: null, generator_config: null, period_count: 1,
        periods: [MONTH], coverage_report: null,
      },
    },
    "GET /api/v1/analyses/a1": {
      body: {
        id: "a1", company_id: "c1", status: "completed", composite_score: 42.5, severity: "Moderate",
        engine_version: "1.0", registry_version: registryVersion, graph_version: "g1",
        started_at: "2026-12-02T10:00:00Z", finished_at: "2026-12-02T10:00:04Z", error: null,
        pending_scenario_id: null,
      },
    },
  });
  renderWithProviders(<App />, "/analyses/a1");
}

afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
});

describe("coverage of indicators left out for lack of history", () => {
  it("names each one and says the scores may understate risk", () => {
    renderWithProviders(<CoverageNotice coverage={COVERAGE} />, "/");
    expect(screen.getByText(/Incomplete data: 1 indicator was not calculated/)).toBeInTheDocument();
    expect(screen.getByText(/not evidence of low risk/)).toBeInTheDocument();
    expect(screen.getByText(/0 of 5 indicators scored; the whole dimension is left out/)).toBeInTheDocument();
    expect(screen.getByText(/8 of 12 months/)).toBeInTheDocument();
  });

  it("lists amounts that were never entered and counts them with short history", () => {
    renderWithProviders(
      <CoverageNotice
        coverage={{
          market: {
            scored: 1,
            total: 8,
            insufficient_history: [],
            missing_input: [{ formula_id: "fx_exposure_score", name: "FX Exposure Score", reason: "Not entered: fx." }],
          },
        }}
      />,
      "/",
    );
    expect(screen.getByText(/FX Exposure Score\. Not entered/)).toBeInTheDocument();
    expect(leftOut({ indicators_missing_history: 2, indicators_missing_input: 3 })).toBe(5);
    expect(leftOut({ indicators_missing_history: 2 })).toBe(2);
    expect(leftOut({})).toBe(0);
  });

  it("says nothing when coverage is complete or was not recorded", () => {
    const { container } = renderWithProviders(
      <>
        <CoverageNotice coverage={null} />
        <CoverageNotice coverage={{ credit: { scored: 5, total: 5, insufficient_history: [] } }} />
        <LimitedData count={0} />
        <LimitedData count={null} />
      </>,
      "/",
    );
    expect(container).toHaveTextContent("");
  });
});

describe("period notice by engine version", () => {
  it("keeps the old warning on a run made by an earlier engine", async () => {
    openOverview("1.2.0");
    expect(await screen.findByText("Known limitation for monthly data.")).toBeInTheDocument();
  });

  it("describes the twelve-month basis on a run made by engine 2", async () => {
    openOverview("2.0.0");
    expect(await screen.findByText(/calculated over the latest twelve months/)).toBeInTheDocument();
    expect(screen.queryByText(/Known limitation/)).not.toBeInTheDocument();
  });
});

describe("possible range and ranking", () => {
  const range = (left: number, determined: boolean) => ({
    low: 22,
    high: determined ? 24 : 61,
    low_category: "Low",
    high_category: determined ? "Low" : "High",
    category_determined: determined,
    indicators_left_out: left,
  });

  it("assigns no category when the range spans more than one", () => {
    renderWithProviders(<Category severity="" range={range(3, false)} />, "/");
    expect(screen.getByText("Not determined (Low to High)")).toBeInTheDocument();
  });

  it("keeps the category when every value of the range falls in it", () => {
    renderWithProviders(<Category severity="Low" range={range(1, true)} />, "/");
    expect(screen.getByText("Low")).toBeInTheDocument();
  });

  it("treats only a known, complete run as comparable", () => {
    expect(isComparable(range(0, true))).toBe(true);
    expect(isComparable(range(1, true))).toBe(false);
    expect(isComparable(null)).toBe(false);
    expect(isComparable(undefined)).toBe(false);
  });

  it("shows how many indicators are missing and where the score could lie", () => {
    renderWithProviders(<LimitedData count={3} range={range(3, false)} />, "/");
    expect(screen.getByText(/3 indicators not calculated. Possible range 22.0 to 61.0/)).toBeInTheDocument();
  });

  it("explains in the notice why no category is assigned", () => {
    renderWithProviders(<CoverageNotice coverage={COVERAGE} range={range(1, false)} />, "/");
    expect(screen.getByText(/The range runs from Low to High, so no category is assigned/)).toBeInTheDocument();
  });
});

describe("dashboard ranking with incomplete data", () => {
  it("ranks only complete scores and does not single out a partial one", async () => {
    setToken("tok");
    const company = (id: string, name: string) => ({ id, name, sector: "retail", currency: "INR", data_origin: "manual", created_at: "x" });
    const run = (id: string, companyId: string, score: number, left: number) => ({
      id, company_id: companyId, status: "completed", composite_score: score, severity: left ? null : "Moderate",
      engine_version: "e", registry_version: "3.0.0", graph_version: "g", started_at: "2026-12-03T00:00:00Z",
      finished_at: "2026-12-03T00:00:00Z", error: null, pending_scenario_id: null, indicators_missing_input: left,
      possible_range: { low: left ? 20 : score, high: left ? 80 : score, low_category: left ? "Low" : "Moderate",
        high_category: left ? "Critical" : "Moderate", category_determined: !left, indicators_left_out: left },
    });
    mockApi({
      "GET /api/v1/auth/me": { body: USER },
      "GET /api/v1/health": { body: { status: "ok", db: true, llm: "configured", version: "1" } },
      "GET /api/v1/companies": { body: { total: 3, items: [company("c1", "Complete Low"), company("c2", "Complete High"), company("c3", "Partial Top")] } },
      "GET /api/v1/companies/c1/analyses": { body: { total: 1, items: [run("a1", "c1", 30, 0)] } },
      "GET /api/v1/companies/c2/analyses": { body: { total: 1, items: [run("a2", "c2", 45, 0)] } },
      "GET /api/v1/companies/c3/analyses": { body: { total: 1, items: [run("a3", "c3", 70, 4)] } },
    });
    renderWithProviders(<App />, "/");
    const table = within(await screen.findByRole("region", { name: "Company risk" }));
    // the partial score is the largest number, but it is listed last and not ranked
    expect(table.getAllByRole("link").map((l) => l.textContent)).toEqual(["Complete High", "Complete Low", "Partial Top"]);
    expect(table.getByText(/Not ranked: incomplete data/)).toBeInTheDocument();
    expect(table.getByRole("button", { name: /Not determined/ })).toBeInTheDocument();
    expect(screen.getByText(/Complete High, the highest latest composite score/)).toBeInTheDocument();
  });
});

describe("experimental bankruptcy models", () => {
  const base = {
    version: "v", task: "Would it file?", reason: "", missing_inputs: [], basis: "annual_statement", period_end: "x",
    warnings: [], limitations: ["About 19 of every 20 flags are wrong."], models: [],
  };
  const show = (body: unknown) => {
    setToken("tok");
    mockApi({ "GET /api/v1/analyses/a1/bankruptcy-models": { body } });
    renderWithProviders(<BankruptcyModels analysisId="a1" />, "/");
  };

  it("shows each model's own result with the limitations", async () => {
    const model = { name: "CatBoost", chosen: true, status: "scored", flagged: true, model_score: 0.0512,
      flag_threshold: 0.0278, recall: 0.41, precision: 0.047, error: null };
    show({ ...base, status: "scored", models: [model, { ...model, name: "Random Forest", chosen: false, status: "unavailable", flagged: null, model_score: null, flag_threshold: null, error: "model file is not installed" }] });
    expect(await screen.findByText("Flagged")).toBeInTheDocument();
    expect(screen.getByText("Unavailable: model file is not installed")).toBeInTheDocument();
    expect(screen.getByText("experimental")).toBeInTheDocument();
    expect(screen.getByText(/19 of every 20 flags are wrong/)).toBeInTheDocument();
    expect(screen.getByText(/not the financial risk score/)).toBeInTheDocument();
  });

  it("names the missing amounts instead of predicting", async () => {
    show({ ...base, status: "insufficient_inputs", missing_inputs: ["ocf", "lt_debt"] });
    expect(await screen.findByText("No prediction.")).toBeInTheDocument();
    expect(screen.getByText(/Enter these amounts/)).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});
