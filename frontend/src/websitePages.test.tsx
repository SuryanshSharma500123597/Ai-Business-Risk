import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { render } from "@testing-library/react";
import { ScoreGauge } from "./components/ScoreGauge";
import { envelope, mockApi, renderWithProviders, USER } from "./test/utils";

const COMPANY = {
  id: "c1",
  name: "Acme Works",
  sector: "retail",
  currency: "INR",
  data_origin: "manual",
  created_at: "2026-12-01T00:00:00Z",
};

const DETAIL = {
  ...COMPANY,
  description: null,
  generator_config: null,
  updated_at: "2026-12-01T00:00:00Z",
  period_count: 2,
  periods: [],
  coverage_report: null,
};

const complete = (score: number) => ({
  low: score,
  high: score,
  low_category: "Moderate",
  high_category: "Moderate",
  category_determined: true,
  indicators_left_out: 0,
});

function run(id: string, score: number, startedAt: string) {
  return {
    id,
    company_id: "c1",
    status: "completed",
    composite_score: score,
    severity: "Moderate",
    engine_version: "e1",
    registry_version: "r1",
    graph_version: "g1",
    started_at: startedAt,
    finished_at: startedAt,
    error: null,
    pending_scenario_id: null,
  };
}

function risks(composite: number, liquidity: number) {
  return {
    detail_available: true,
    dimensions: { liquidity: { score: liquidity, severity: "Moderate", metrics: [], possible_range: complete(liquidity) } },
    composite: {
      score: composite,
      severity: "Moderate",
      possible_range: complete(composite),
      weights_used: { liquidity: 1 },
      weights_version: "w1",
      contributions: { liquidity: composite },
      sensitivity: { per_weight: [], score_range: null, rank_stability: null },
    },
    factors: [],
  };
}

beforeEach(() => {
  window.sessionStorage.clear();
  setToken(null);
});
afterEach(() => vi.unstubAllGlobals());

function signedIn(routes: Parameters<typeof mockApi>[0]) {
  setToken("tok");
  return mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: { status: "ok", db: true, llm: "not_configured", version: "1" } },
    "GET /api/v1/companies": { body: { total: 1, items: [COMPANY] } },
    "GET /api/v1/companies/c1": { body: DETAIL },
    ...routes,
  });
}

describe("assessment history", () => {
  it("compares two stored runs of one company, earlier first", async () => {
    signedIn({
      "GET /api/v1/companies/c1/analyses": {
        body: { total: 2, items: [run("a2", 48, "2026-12-03T00:00:00Z"), run("a1", 40, "2026-12-01T00:00:00Z")] },
      },
      "GET /api/v1/analyses/a1/risks": { body: risks(40, 30) },
      "GET /api/v1/analyses/a2/risks": { body: risks(48, 25) },
    });
    renderWithProviders(<App />, "/history");
    const user = userEvent.setup();
    const boxes = await screen.findAllByRole("checkbox");
    expect(boxes).toHaveLength(2);
    await user.click(boxes[0]!);
    await user.click(boxes[1]!);
    const comparison = await screen.findByRole("region", { name: /Comparison: Acme Works/ });
    const composite = (await within(comparison).findByRole("rowheader", { name: "Composite score" })).closest("tr")!;
    expect(composite).toHaveTextContent("40.048.0+8.0");
    const liquidity = within(comparison).getByRole("rowheader", { name: "Liquidity" }).closest("tr")!;
    expect(liquidity).toHaveTextContent("30.025.0-5.0");
    expect(within(comparison).queryByText(/not evidence of lower risk/)).not.toBeInTheDocument();
  });

  it("shows no change when a compared run left indicators out", async () => {
    const gap = {
      credit: {
        scored: 4,
        total: 5,
        insufficient_history: [],
        missing_input: [{ formula_id: "dso", name: "DSO", reason: "not entered" }],
      },
    };
    const partial = { low: 30, high: 58, low_category: "Moderate", high_category: "High", category_determined: false, indicators_left_out: 1 };
    const incomplete = risks(38, 25);
    signedIn({
      "GET /api/v1/companies/c1/analyses": {
        body: { total: 2, items: [run("a2", 38, "2026-12-03T00:00:00Z"), run("a1", 40, "2026-12-01T00:00:00Z")] },
      },
      "GET /api/v1/analyses/a1/risks": { body: risks(40, 30) },
      "GET /api/v1/analyses/a2/risks": {
        body: { ...incomplete, composite: { ...incomplete.composite, possible_range: partial }, coverage: gap },
      },
    });
    renderWithProviders(<App />, "/history");
    const user = userEvent.setup();
    const boxes = await screen.findAllByRole("checkbox");
    await user.click(boxes[0]!);
    await user.click(boxes[1]!);
    expect(await screen.findByText(/0 in the earlier run, 1 in the later one/)).toBeInTheDocument();
    const comparison = screen.getByRole("region", { name: /Comparison: Acme Works/ });
    const composite = within(comparison).getByRole("rowheader", { name: "Composite score" }).closest("tr")!;
    expect(composite).toHaveTextContent("Not comparable");
    expect(composite).toHaveTextContent("Possible range 30.0 to 58.0");
    expect(composite).not.toHaveTextContent("-2.0");
  });

  it("says when there is nothing to show", async () => {
    signedIn({ "GET /api/v1/companies/c1/analyses": { body: { total: 0, items: [] } } });
    renderWithProviders(<App />, "/history");
    expect(await screen.findByText("No assessments yet")).toBeInTheDocument();
  });
});

describe("company details", () => {
  it("sends only the changed fields and keeps sector locked once periods exist", async () => {
    const { calls } = signedIn({
      "GET /api/v1/companies/c1/analyses": { body: { total: 0, items: [] } },
      "PUT /api/v1/companies/c1": { body: { ...DETAIL, name: "Acme Retail" } },
    });
    renderWithProviders(<App />, "/companies/c1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit company details" }));
    expect(screen.getByLabelText("Sector")).toBeDisabled();
    await user.clear(screen.getByLabelText("Company name"));
    await user.type(screen.getByLabelText("Company name"), "Acme Retail");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Changes saved.")).toBeInTheDocument();
    const put = calls.find((c) => c.key === "PUT /api/v1/companies/c1");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ name: "Acme Retail" });
  });

  it("does not delete without confirmation", async () => {
    const { calls } = signedIn({ "GET /api/v1/companies/c1/analyses": { body: { total: 0, items: [] } } });
    vi.stubGlobal("confirm", vi.fn(() => false));
    renderWithProviders(<App />, "/companies/c1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Edit company details" }));
    await user.click(screen.getByRole("button", { name: "Delete company" }));
    expect(calls.some((c) => c.key.startsWith("DELETE"))).toBe(false);
  });
});

describe("report tab", () => {
  it("shows the stored scores and says when the run has no report", async () => {
    signedIn({
      "GET /api/v1/analyses/a1": { body: run("a1", 40, "2026-12-01T00:00:00Z") },
      "GET /api/v1/analyses/a1/risks": { body: risks(40, 30) },
      "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
      "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "no report") },
    });
    const print = vi.fn();
    vi.stubGlobal("print", print);
    renderWithProviders(<App />, "/analyses/a1/report");
    expect(await screen.findByText("No report for this run")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /Assessment summary/ })).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "Print report" }));
    await waitFor(() => expect(print).toHaveBeenCalled());
  });
});

describe("registration form", () => {
  it("ticks off password rules and can reveal the password", async () => {
    mockApi({});
    renderWithProviders(<App />, "/login");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    const field = screen.getByLabelText("Password");
    await user.type(field, "abc");
    expect(screen.getByText("A lowercase letter").closest("li")).toHaveClass("met");
    expect(screen.getByText("A digit").closest("li")).not.toHaveClass("met");
    await user.click(screen.getByRole("button", { name: "Show" }));
    expect(field).toHaveAttribute("type", "text");
  });
});

describe("score gauge", () => {
  it("never presents a missing score as zero", () => {
    render(<ScoreGauge score={null} />);
    expect(screen.getByRole("img", { name: "Risk gauge: not scored" })).toBeInTheDocument();
    expect(screen.queryByText("0.0")).not.toBeInTheDocument();
  });
});
