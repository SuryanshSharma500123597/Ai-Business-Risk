import { describe, expect, it } from "vitest";
import type { StressTest } from "../api/types";
import { toPayload, validateForm } from "../pages/CompaniesPage";
import { passwordProblem } from "../pages/LoginPage";
import { buildParams } from "../pages/ScenarioLabPage";
import { trajectoryOption, waterfallOption } from "../pages/StressPage";
import { fmtNumber, fmtScore, scoreTone, severityTone, titleCase } from "./format";

describe("format helpers", () => {
  it("shows an em dash for missing or non-finite numbers", () => {
    expect(fmtScore(null)).toBe("—");
    expect(fmtNumber(Number.NaN)).toBe("—");
    expect(fmtScore(42.26)).toBe("42.3");
  });

  it("uses the backend's severity bands for score colours", () => {
    expect(scoreTone(10)).toBe("low");
    expect(scoreTone(25)).toBe("moderate");
    expect(scoreTone(50)).toBe("high");
    expect(scoreTone(75)).toBe("critical");
    expect(scoreTone(null)).toBe("none");
    expect(severityTone("Critical")).toBe("critical");
    expect(severityTone(undefined)).toBe("none");
  });

  it("title-cases snake_case identifiers", () => {
    expect(titleCase("financial_strength")).toBe("Financial Strength");
  });
});

describe("password rule (mirrors the backend policy)", () => {
  it("rejects weak passwords and accepts a compliant one", () => {
    expect(passwordProblem("Ab1")).toMatch(/8 characters/);
    expect(passwordProblem("alllowercase1")).toMatch(/uppercase/);
    expect(passwordProblem("ALLUPPERCASE1")).toMatch(/lowercase/);
    expect(passwordProblem("NoDigitsHere")).toMatch(/digit/);
    expect(passwordProblem("Str0ngPassw0rd")).toBeNull();
  });
});

describe("company form", () => {
  const base = {
    name: "Acme",
    sector: "manufacturing",
    currency: "INR",
    description: "",
    size: "medium",
    health: "stable",
    frequency: "monthly",
    periods: 24,
    growth: 0.5,
    concentration: "moderate",
    seed: 1001,
  } as const;

  it("accepts the frozen generator limits and rejects values outside them", () => {
    expect(validateForm({ ...base })).toBeNull();
    expect(validateForm({ ...base, periods: 11 })).toMatch(/12 to 36/);
    expect(validateForm({ ...base, frequency: "annual", periods: 24 })).toMatch(/3 to 10/);
    expect(validateForm({ ...base, name: "  " })).toMatch(/name/);
    expect(validateForm({ ...base, seed: -1 })).toMatch(/seed/);
    expect(validateForm({ ...base, growth: 4 })).toMatch(/growth/);
  });

  it("builds the payload the API expects (synthetic origin, generator_config with seed)", () => {
    const payload = toPayload({ ...base, name: " Acme ", description: " note " });
    expect(payload).toMatchObject({
      name: "Acme",
      sector: "manufacturing",
      currency: "INR",
      description: "note",
      data_origin: "synthetic",
      generator_config: { size: "medium", health: "stable", periods: 24, frequency: "monthly", seed: 1001 },
    });
  });
});

describe("scenario form", () => {
  const values = {
    name: "Recession",
    horizon_months: "12",
    ramp_months: "0",
    revenue_change_pct: "-15",
    cogs_change_pct: "0",
    opex_change_pct: "0",
    interest_rate_change_pp: "2",
    fx_change_pct: "0",
    commodity_price_change_pct: "0",
    supplier_disruption_pct: "0",
    capex_change_pct: "0",
    ar_days_change: "0",
    one_off_cost: "0",
  };

  it("builds numeric params", () => {
    const built = buildParams(values);
    expect("params" in built && built.params).toMatchObject({
      name: "Recession",
      horizon_months: 12,
      revenue_change_pct: -15,
      interest_rate_change_pp: 2,
    });
  });

  it("rejects invalid input before calling the server", () => {
    expect(buildParams({ ...values, name: "" })).toEqual({ error: "Give the scenario a name." });
    expect(buildParams({ ...values, horizon_months: "40" })).toMatchObject({ error: expect.stringMatching(/36/) });
    expect(buildParams({ ...values, ramp_months: "6", horizon_months: "3" })).toMatchObject({
      error: expect.stringMatching(/ramp/i),
    });
    expect(buildParams({ ...values, revenue_change_pct: "" })).toMatchObject({ error: expect.stringMatching(/number/) });
  });
});

describe("stress chart options", () => {
  const point = (i: number, cash: number, ebitda: number) => ({
    period_index: i,
    period_end: `2027-0${i + 1}-28`,
    revenue: 0,
    gross_profit: 0,
    ebitda,
    ebit: 0,
    net_income: 0,
    cash,
    debt: 0,
    receivables: 0,
    inventory: 0,
    payables: 0,
    dscr: null,
    interest_coverage: null,
    runway_months: null,
    funding_gap: false,
  });
  const test = {
    baseline: { trajectory: [point(0, 100, 10), point(1, 110, 12)], kpis: {} },
    stressed: { trajectory: [point(0, 90, 5), point(1, 80, 2)], kpis: {} },
    waterfall: [
      { component: "revenue_effect", delta_ebitda: -50, delta_ni: null, note: "" },
      { component: "interest_effect", delta_ebitda: 4, delta_ni: null, note: "" },
    ],
  } as unknown as StressTest;

  it("plots baseline and stressed series from the API values only", () => {
    const option = trajectoryOption(test) as { series: { name: string; data: number[] }[] };
    expect(option.series.map((s) => s.name)).toEqual([
      "Cash, baseline",
      "Cash, stressed",
      "EBITDA, baseline",
      "EBITDA, stressed",
    ]);
    expect(option.series[1]?.data).toEqual([90, 80]);
  });

  it("colours the bridge by sign", () => {
    const option = waterfallOption(test) as { series: { data: { value: number }[] }[] };
    expect(option.series[0]?.data.map((d) => d.value)).toEqual([-50, 4]);
  });
});
