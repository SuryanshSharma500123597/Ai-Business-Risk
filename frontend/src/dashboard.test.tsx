import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { envelope, mockApi, renderWithProviders, USER } from "./test/utils";

const company = (id: string, name: string) => ({
  id,
  name,
  sector: "retail",
  currency: "INR",
  data_origin: "manual",
  created_at: "2026-12-01T00:00:00Z",
});

/** A run known to have left nothing out, so its score may be ranked and compared. */
const complete = (score: number) => ({
  low: score,
  high: score,
  low_category: "Moderate",
  high_category: "Moderate",
  category_determined: true,
  indicators_left_out: 0,
});

const run = (id: string, companyId: string, score: number, startedAt: string) => ({
  possible_range: complete(score),
  id,
  company_id: companyId,
  status: "completed",
  composite_score: score,
  severity: score < 50 ? "Moderate" : "High",
  engine_version: "e1",
  registry_version: "r1",
  graph_version: "g1",
  started_at: startedAt,
  finished_at: startedAt,
  error: null,
  pending_scenario_id: null,
});

const RISKS = {
  detail_available: true,
  dimensions: { liquidity: { score: 61, severity: "High", metrics: [] } },
  composite: { score: 61, severity: "High", weights_used: {}, weights_version: "w1", contributions: {}, sensitivity: {} },
  factors: [
    { dimension: "liquidity", factor: "Current Ratio", formula_id: "x", value: 0.8, score: 70, severity: "High", explanation: "Stored explanation text." },
  ],
};

beforeEach(() => {
  window.sessionStorage.clear();
  setToken("tok");
});
afterEach(() => vi.unstubAllGlobals());

function dashboard(routes: Parameters<typeof mockApi>[0] = {}) {
  mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: { status: "ok", db: true, llm: "configured", version: "1" } },
    "GET /api/v1/companies": { body: { total: 2, items: [company("c1", "Alpha"), company("c2", "Beta")] } },
    "GET /api/v1/companies/c1/analyses": { body: { total: 1, items: [run("a1", "c1", 30, "2026-12-03T00:00:00Z")] } },
    "GET /api/v1/companies/c2/analyses": { body: { total: 1, items: [run("a2", "c2", 61, "2026-12-02T00:00:00Z")] } },
    "GET /api/v1/analyses/a1/risks": { body: RISKS },
    "GET /api/v1/analyses/a2/risks": { body: RISKS },
    ...routes,
  });
  renderWithProviders(<App />, "/");
}

const companyTable = async () => within(await screen.findByRole("region", { name: "Company risk" }));
const names = (table: Awaited<ReturnType<typeof companyTable>>) =>
  table.getAllByRole("link").map((link) => link.textContent);

describe("dashboard", () => {
  it("sorts and filters companies, riskiest first by default", async () => {
    dashboard();
    const table = await companyTable();
    const user = userEvent.setup();
    expect(names(table)).toEqual(["Beta", "Alpha"]);
    await user.click(table.getByRole("button", { name: /Company/ }));
    expect(names(table)).toEqual(["Alpha", "Beta"]);
    expect(table.getByRole("columnheader", { name: /Company/ })).toHaveAttribute("aria-sort", "ascending");
    await user.type(table.getByRole("searchbox"), "bet");
    expect(names(table)).toEqual(["Beta"]);
    await user.type(table.getByRole("searchbox"), "zz");
    expect(table.getByText("No companies match these filters")).toBeInTheDocument();
    await user.click(table.getByRole("button", { name: "Reset" }));
    expect(names(table)).toHaveLength(2);
  });

  it("filters by severity and opens a company's own dimension scores", async () => {
    dashboard();
    const table = await companyTable();
    const user = userEvent.setup();
    await user.click(table.getByRole("button", { name: /^High/ }));
    expect(names(table)).toEqual(["Beta"]);
    const toggle = table.getByRole("button", { name: "Dimensions of Beta" });
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(await table.findByRole("link", { name: "Company profile" })).toHaveAttribute("href", "/companies/c2");
    expect(table.getByText("Liquidity")).toBeInTheDocument();
  });

  it("expands an indicator to show the stored explanation", async () => {
    dashboard();
    const button = await screen.findByRole("button", { name: /Current Ratio/ });
    expect(screen.queryByText("Stored explanation text.")).not.toBeInTheDocument();
    await userEvent.setup().click(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText("Stored explanation text.")).toBeInTheDocument();
  });

  it("keeps the rest of the page when the breakdown cannot be loaded", async () => {
    dashboard({ "GET /api/v1/analyses/a1/risks": { status: 500, body: envelope("INTERNAL_ERROR", "risk detail failed") } });
    expect(await screen.findByText("risk detail failed")).toBeInTheDocument();
    expect(names(await companyTable())).toHaveLength(2);
  });

  it("does not show zero counts when assessments fail to load", async () => {
    dashboard({ "GET /api/v1/companies/c1/analyses": { status: 500, body: envelope("INTERNAL_ERROR", "no analyses") } });
    expect(await screen.findByRole("alert")).toHaveTextContent("no analyses");
    expect(screen.getByText("Completed").nextElementSibling).toHaveTextContent("—");
  });
});

describe("dashboard with every risk band", () => {
  it("counts each band, offers a filter for each, and says who is not listed", async () => {
    const bands = [
      ["c1", "Calm", 10, "Low"],
      ["c2", "Middle", 40, "Moderate"],
      ["c3", "Warm", 60, "High"],
      ["c4", "Hot", 90, "Critical"],
    ] as const;
    const routes: Parameters<typeof mockApi>[0] = {
      "GET /api/v1/companies": {
        body: { total: 5, items: [...bands.map(([id, name]) => company(id, name)), company("c5", "Unscored")] },
      },
      "GET /api/v1/companies/c5/analyses": { body: { total: 0, items: [] } },
    };
    for (const [id, , score, severity] of bands) {
      routes[`GET /api/v1/companies/${id}/analyses`] = {
        body: { total: 1, items: [{ ...run(`r-${id}`, id, score, "2026-12-01T00:00:00Z"), severity }] },
      };
    }
    dashboard(routes);
    const table = await companyTable();
    expect(names(table)).toEqual(["View all companies", "Hot", "Warm", "Middle", "Calm"]);
    for (const [, name, , severity] of bands) {
      const chip = table.getByRole("button", { name: `${severity} 1` });
      await userEvent.setup().click(chip);
      expect(names(table).filter((n) => n !== "View all companies")).toEqual([name]);
    }
    expect(screen.getByText(/1 of 5 companies have no scored assessment/)).toBeInTheDocument();
    const mix = screen.getByRole("heading", { name: "Companies by severity" }).parentElement!;
    for (const item of within(mix).getAllByRole("listitem")) expect(item).toHaveTextContent(/1$/);
  });
});
