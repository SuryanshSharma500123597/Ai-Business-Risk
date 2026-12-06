import { fireEvent, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { ApiError, describeError, setToken } from "./api/client";
import { addMonths, checkEntry, defaultRange, monthBounds, parseAmount, type EntryValues } from "./lib/financials";
import { envelope, mockApi, renderWithProviders, USER, type MockHandler } from "./test/utils";

vi.mock("./components/Chart", () => ({
  Chart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
  chartTheme: () => ({ text: "", muted: "", border: "", accent: "", critical: "", high: "", low: "" }),
  cssVar: (_: string, fallback: string) => fallback,
}));

const TODAY = new Date(2026, 5, 15);
const REQUIRED = {
  revenue: "1000",
  cogs: "600",
  cash: "500",
  current_assets: "1,100",
  current_liabilities: "600",
  total_assets: "3,000",
  total_liabilities: "1,400",
  equity: "1,600",
  interest_expense: "10",
};
const LABELS: [string, string][] = [
  ["Revenue", REQUIRED.revenue],
  ["Cost of goods sold", REQUIRED.cogs],
  ["Cash", REQUIRED.cash],
  ["Current assets", REQUIRED.current_assets],
  ["Current liabilities", REQUIRED.current_liabilities],
  ["Total assets", REQUIRED.total_assets],
  ["Total liabilities", REQUIRED.total_liabilities],
  ["Equity", REQUIRED.equity],
  ["Interest expense", REQUIRED.interest_expense],
];

const STORED = {
  period_start: "2025-01-01",
  period_end: "2025-01-31",
  fiscal_year: null,
  quarter: null,
  frequency: "monthly",
  source: "manual",
};
const company = (over: Record<string, unknown> = {}) => ({
  id: "c1",
  name: "Hand Entered",
  sector: "manufacturing",
  currency: "INR",
  data_origin: "manual",
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  description: null,
  generator_config: null,
  period_count: 1,
  periods: [STORED],
  coverage_report: null,
  ...over,
});

const routes = (over: Record<string, MockHandler> = {}): Record<string, MockHandler> => ({
  "GET /api/v1/auth/me": { body: USER },
  "GET /api/v1/health": { body: { status: "ok", db: true, llm: "not_configured", version: "0.1.0" } },
  "GET /api/v1/companies": { body: { total: 0, items: [] } },
  "GET /api/v1/companies/c1": { body: company() },
  "GET /api/v1/companies/c1/analyses": { body: { total: 0, items: [] } },
  "GET /api/v1/scenarios/presets": { body: [] },
  ...over,
});

beforeEach(() => setToken("tok"));
afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
});

const check = (month: Record<string, string>, months = ["2025-02"]) => {
  const values: EntryValues = Object.fromEntries(months.map((m) => [m, month]));
  return checkEntry(months, values, [STORED], TODAY);
};

describe("manual entry rules", () => {
  it("derives month dates and default ranges", () => {
    expect(monthBounds("2024-02")).toEqual({ period_start: "2024-02-01", period_end: "2024-02-29" });
    expect(addMonths("2025-11", 3)).toBe("2026-02");
    expect(defaultRange([STORED], TODAY)).toEqual({ first: "2025-02", count: 1 });
    expect(defaultRange([], TODAY)).toEqual({ first: "2025-06", count: 12 });
  });

  it("reads numbers without inventing any", () => {
    expect(parseAmount("1,23,456.5")).toBe(123456.5);
    expect(parseAmount("  ")).toBeNull();
    expect(parseAmount("12k")).toBeNaN();
    expect(parseAmount("1e5")).toBeNaN();
  });

  it("builds a payload that leaves blank fields out", () => {
    const result = check({ ...REQUIRED, opex: "", dividends: "0" });
    expect(result.errors).toEqual([]);
    expect(result.periods).toEqual([
      expect.objectContaining({
        period_start: "2025-02-01",
        period_end: "2025-02-28",
        frequency: "monthly",
        source: "manual",
        total_assets: 3000,
        dividends: 0,
      }),
    ]);
    expect(result.periods[0]).not.toHaveProperty("opex");
    expect(result.notes.join(" ")).toContain("at least 12 monthly periods");
    expect(result.notes.join(" ")).toContain("Operating expenses in every month");
  });

  it.each([
    [{ ...REQUIRED, revenue: "a lot" }, "Revenue is not a number"],
    [{ ...REQUIRED, cash: "-1" }, "Cash cannot be negative"],
    [{ ...REQUIRED, equity: "900" }, "total assets must equal total liabilities plus equity"],
    [{ ...REQUIRED, gross_profit: "10" }, "gross profit must equal"],
    [{ ...REQUIRED, total_debt: "700", st_debt: "100", lt_debt: "100" }, "total debt must equal"],
    [{ revenue: "1000" }, "latest month needs more of the required values"],
    [{}, "has no values"],
  ])("rejects %o", (month, message) => {
    expect(check(month).errors.join(" ")).toContain(message);
  });

  it("rejects an overlap, an unfinished month and mixed frequencies", () => {
    expect(check(REQUIRED, ["2025-01"]).errors.join(" ")).toContain("overlaps");
    expect(check(REQUIRED, ["2026-06"]).errors.join(" ")).toContain("not finished");
    const annual = { period_start: "2023-01-01", period_end: "2023-12-31", frequency: "annual" };
    expect(checkEntry(["2025-02"], { "2025-02": REQUIRED }, [annual], TODAY).errors.join(" ")).toContain("not monthly");
  });

  it("shows the data rules' messages and the missing concepts of the coverage gate", () => {
    const rule = new ApiError(422, "VALIDATION_ERROR", "invalid data", { errors: [{ detail: "periods overlap" }] });
    expect(describeError(rule)).toBe("invalid data (periods overlap)");
    const gate = new ApiError(409, "DATA_COVERAGE_LOW", "too little data", { missing: ["cash", "equity"] });
    expect(describeError(gate)).toBe("too little data (missing: cash, equity)");
  });
});

describe("manual entry screens", () => {
  it("creates a manual company and opens the entry screen", async () => {
    const { calls } = mockApi(
      routes({
        "POST /api/v1/companies": { status: 201, body: company({ period_count: 0, periods: [] }) },
        "GET /api/v1/companies/c1": { body: company({ period_count: 0, periods: [] }) },
      }),
    );
    renderWithProviders(<App />, "/companies");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Enter company data manually" }));
    await user.click(screen.getByRole("button", { name: "Create and add data" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a company name.");
    await user.type(screen.getByLabelText("Name"), "Hand Entered");
    await user.click(screen.getByRole("button", { name: "Create and add data" }));

    expect(await screen.findByRole("heading", { name: "Add financial data" })).toBeInTheDocument();
    const post = calls.find((c) => c.key === "POST /api/v1/companies");
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      name: "Hand Entered",
      sector: "manufacturing",
      currency: "INR",
      data_origin: "manual",
    });
  });

  async function fillAndReview() {
    const user = userEvent.setup();
    await screen.findByRole("form", { name: "Enter financial data" });
    for (const [label, value] of LABELS) {
      fireEvent.change(screen.getByLabelText(`${label}, Feb 2025`), { target: { value } });
    }
    await user.click(screen.getByRole("button", { name: "Review figures" }));
    return user;
  }

  it("blocks invalid figures before any request", async () => {
    const { calls } = mockApi(routes());
    renderWithProviders(<App />, "/companies/c1/financials");
    const user = userEvent.setup();
    await screen.findByRole("form", { name: "Enter financial data" });
    fireEvent.change(screen.getByLabelText("Revenue, Feb 2025"), { target: { value: "abc" } });
    await user.click(screen.getByRole("button", { name: "Review figures" }));
    expect(screen.getAllByRole("alert")[0]).toHaveTextContent("Revenue is not a number");
    expect(screen.getByLabelText("Revenue, Feb 2025")).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByRole("heading", { name: "Review before saving" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);
  });

  it("saves only after review and confirmation", async () => {
    const { calls } = mockApi(
      routes({
        "POST /api/v1/companies/c1/financials": {
          status: 201,
          body: {
            company_id: "c1",
            periods_added: 1,
            period_count: 2,
            coverage_report: { required_pct: 100, optional_pct: 10, missing_required: [], warnings: [] },
          },
        },
      }),
    );
    renderWithProviders(<App />, "/companies/c1/financials");
    const user = await fillAndReview();

    expect(screen.getByRole("heading", { name: "Review before saving" })).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save 1 month" });
    expect(save).toBeDisabled();
    expect(calls.some((c) => c.key.startsWith("POST"))).toBe(false);
    await user.click(screen.getByRole("checkbox"));
    await user.click(save);

    expect(await screen.findByRole("heading", { name: "Saved" })).toBeInTheDocument();
    const post = calls.find((c) => c.key === "POST /api/v1/companies/c1/financials");
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      currency: "INR",
      unit: "units",
      periods: [
        {
          period_start: "2025-02-01",
          period_end: "2025-02-28",
          frequency: "monthly",
          source: "manual",
          revenue: 1000,
          cogs: 600,
          cash: 500,
          current_assets: 1100,
          current_liabilities: 600,
          total_assets: 3000,
          total_liabilities: 1400,
          equity: 1600,
          interest_expense: 10,
        },
      ],
    });
  });

  it("names the month the server refused and keeps the figures", async () => {
    mockApi(
      routes({
        "POST /api/v1/companies/c1/financials": {
          status: 422,
          body: envelope("VALIDATION_ERROR", "financial data failed validation", {
            // index 1 of the stored month plus the new one is the new month
            errors: [{ severity: "error", code: "ACCOUNTING_IDENTITY", detail: "balance sheet", period_index: 1 }],
          }),
        },
      }),
    );
    renderWithProviders(<App />, "/companies/c1/financials");
    const user = await fillAndReview();
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Save 1 month" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Nothing was saved.");
    expect(alert).toHaveTextContent("Feb 2025: balance sheet");
    await user.click(screen.getByRole("button", { name: "Back to editing" }));
    expect(screen.getByLabelText("Revenue, Feb 2025")).toHaveValue(REQUIRED.revenue);
  });

  it("does not offer entry for a synthetic company", async () => {
    mockApi(routes({ "GET /api/v1/companies/c1": { body: company({ data_origin: "synthetic" }) } }));
    renderWithProviders(<App />, "/companies/c1/financials");
    expect(await screen.findByText(/only be entered for a company created for manual data/)).toBeInTheDocument();
    expect(screen.queryByRole("form")).not.toBeInTheDocument();
  });

  it("asks for data before an empty manual company can be analysed", async () => {
    mockApi(routes({ "GET /api/v1/companies/c1": { body: company({ period_count: 0, periods: [] }) } }));
    renderWithProviders(<App />, "/companies/c1");
    expect(await screen.findByRole("link", { name: "Add financial data" })).toHaveAttribute(
      "href",
      "/companies/c1/financials",
    );
    expect(screen.queryByRole("form", { name: "Start analysis" })).not.toBeInTheDocument();
  });
});
