import { screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";
import { setToken } from "./api/client";
import { envelope, mockApi, renderWithProviders, USER } from "./test/utils";

vi.mock("./components/Chart", () => ({
  Chart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
  chartTheme: () => ({ text: "", muted: "", border: "", accent: "", critical: "", high: "", low: "" }),
  cssVar: (_: string, fallback: string) => fallback,
}));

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
const RISKS = {
  detail_available: true,
  composite: {
    score: 42.5,
    severity: "Moderate",
    weights_used: {},
    weights_version: "default-1",
    contributions: {},
    sensitivity: { per_weight: [], score_range: null, rank_stability: null },
  },
  dimensions: {},
  factors: [],
};

beforeEach(() => setToken("tok"));
afterEach(() => vi.unstubAllGlobals());

function routes(anomalies: unknown, explanations: unknown = { layers: [] }) {
  mockApi({
    "GET /api/v1/auth/me": { body: USER },
    "GET /api/v1/health": { body: { status: "ok", db: true, llm: "not_configured", version: "0.1.0" } },
    "GET /api/v1/analyses/a1": { body: ANALYSIS },
    "GET /api/v1/analyses/a1/risks": { body: RISKS },
    "GET /api/v1/analyses/a1/mitigations": { body: { items: [] } },
    "GET /api/v1/analyses/a1/report": { status: 404, body: envelope("NOT_FOUND", "no report") },
    "GET /api/v1/analyses/a1/anomalies": { body: anomalies },
    "GET /api/v1/analyses/a1/explanations": { body: explanations },
  });
}

const section = async () =>
  (await screen.findByRole("heading", { name: /^Anomalies/ })).closest("section")!;

describe("anomaly results", () => {
  it("says why anomaly detection did not run", async () => {
    routes({ enabled: false, items: [], status: "skipped", reason: "only 5 complete feature row(s)" });
    renderWithProviders(<App />, "/analyses/a1");
    expect(await section()).toHaveTextContent("was skipped for this run. only 5 complete feature row(s)");
  });

  it("reports a failed run, unscored periods and a missing explanation", async () => {
    routes({ enabled: false, items: [], status: "failed", reason: "anomaly detection failed (ValueError)" });
    const first = renderWithProviders(<App />, "/analyses/a1");
    expect(await section()).toHaveTextContent("Anomaly detection failed for this run.");
    first.unmount();

    routes({
      enabled: true,
      status: "completed",
      items: [{ period: "2025-06-30", score: 0.7, top_drivers: [] }],
      run: { unscored_periods: [{ period: "2024-01-31" }, { period: "2024-02-29" }] },
    });
    renderWithProviders(<App />, "/analyses/a1");
    const shown = await section();
    expect(within(shown).getByText("Explanation unavailable")).toBeInTheDocument();
    expect(shown).toHaveTextContent("Periods not scored by the model: 2");
  });

  it("names the method and shows no direction for the fallback", async () => {
    const driver = { rank: 1, feature: "gross_margin", attribution: 0.2, direction: "not_available" };
    routes(
      { enabled: true, items: [], status: "completed" },
      {
        layers: [
          {
            layer: "shap",
            payload: {
              status: "available",
              anomalies: [
                { period: "2025-06-30", score: 0.7, method: "permutation_importance", drivers: [driver] },
                { period: "2025-07-31", score: 0.6, method: null, drivers: [] },
              ],
            },
            caveats: [],
          },
        ],
      },
    );
    renderWithProviders(<App />, "/analyses/a1/explanations");
    expect(await screen.findByText(/Method: Permutation importance/)).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Not available" })).toBeInTheDocument();
    expect(screen.getByText("Explanation unavailable for this period.")).toBeInTheDocument();
    expect(screen.queryByText(/Pushes/)).not.toBeInTheDocument();
  });
});
