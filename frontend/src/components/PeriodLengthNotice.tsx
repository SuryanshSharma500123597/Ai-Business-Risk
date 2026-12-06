import { useCompany } from "../api/queries";
import { useAnalysisContext } from "../pages/AnalysisLayout";
import { Notice } from "./ui";

const PERIOD_WORD: Record<string, string> = { monthly: "month", quarterly: "quarter" };

/**
 * Says how the period length of monthly or quarterly data was treated. Runs of engine 1.x (or of no
 * recorded version) set some indicators against one period's flow and keep that warning; their
 * stored scores are never recalculated. See docs/01_architecture/risk-engine.md.
 */
export function PeriodLengthNotice() {
  const { analysis } = useAnalysisContext();
  const company = useCompany(analysis.company_id);
  const periods = company.data?.periods ?? [];
  const word = PERIOD_WORD[periods[periods.length - 1]?.frequency ?? ""];
  if (!word) return null;
  const version = analysis.registry_version;
  if (version && !version.startsWith("1.")) {
    return (
      <Notice tone="info">
        <strong>{word === "month" ? "Monthly" : "Quarterly"} data.</strong> Indicators that use revenue, cost or
        earnings are calculated over the latest twelve months; balances are the latest figures. Anomaly drivers
        still describe single {word}s.
      </Notice>
    );
  }
  return (
    <Notice tone="warn">
      <strong>Known limitation for {word}ly data.</strong> This assessment was calculated by an earlier engine
      version and is kept as it was. Eleven indicators use a single {word} of revenue,
      cost or earnings without annualising it: DSO, DIO, DPO, cash conversion cycle, debt/EBITDA, ROA, ROE,
      rate sensitivity, DSCR, Altman Z-score and receivable trend. Their values and bands, the financial
      strength, credit, market and operational scores, and the composite score and category can differ
      materially from an annual basis. Scores are shown as the application calculates them. Stress-test
      results use a separate monthly simulation and are not affected.
    </Notice>
  );
}
