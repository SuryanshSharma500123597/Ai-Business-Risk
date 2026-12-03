import { fmtNumber } from "../lib/format";
import { exampleMonths, monthlyShockForTotal, revenuePath } from "../lib/shock";

const DEFAULT_EXAMPLE_PCT = -15;

/**
 * Explains how the digital twin applies percentage shocks, with a worked example that follows
 * the revenue shock currently typed in the form. Explanation only: it changes no calculation.
 */
export function ShockExplainer({
  revenueShockPct,
  horizon,
  ramp,
}: {
  revenueShockPct: number;
  horizon: number;
  ramp: number;
}) {
  const usingDefault = !Number.isFinite(revenueShockPct) || revenueShockPct === 0;
  const pct = usingDefault ? DEFAULT_EXAMPLE_PCT : revenueShockPct;
  const months = Number.isInteger(horizon) && horizon >= 1 && horizon <= 36 ? horizon : 12;
  const rampMonths = Number.isInteger(ramp) && ramp >= 0 && ramp <= months ? ramp : 0;
  const path = revenuePath(pct, months, rampMonths);
  const shown = exampleMonths(months);
  const final = path[path.length - 1] ?? 1;
  const total = (final - 1) * 100;
  const monthly = monthlyShockForTotal(pct, months);

  return (
    <section className="card" aria-labelledby="shock-explainer">
      <h2 id="shock-explainer">How percentage shocks work</h2>
      <p>
        <strong>Revenue shocks compound every month.</strong> The twin applies the revenue shock (and the
        revenue effect of an FX shock) to the previous month’s revenue, month after month. A revenue change of{" "}
        {fmtNumber(pct, 1)}% is therefore not a one-time {fmtNumber(pct, 1)}% change: revenue is multiplied by{" "}
        {fmtNumber(1 + pct / 100, 3)} each month.
      </p>
      <div className="table-wrap">
        <table aria-label="Worked example of a compounding revenue shock">
          <caption className="small muted" style={{ textAlign: "left", paddingBottom: "0.4rem" }}>
            Example: revenue change {fmtNumber(pct, 1)}%
            {usingDefault ? " (a sample value; type your own below)" : " (your current value)"}, horizon {months}{" "}
            months{rampMonths > 0 ? `, ${rampMonths}-month ramp` : ""}. Baseline growth is ignored.
          </caption>
          <thead>
            <tr>
              <th>Month</th>
              {shown.map((m) => (
                <th key={m} className="num">
                  {m}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Revenue vs. start</th>
              {shown.map((m) => (
                <td key={m} className="num">
                  {fmtNumber((path[m - 1] ?? 1) * 100, 1)}%
                </td>
              ))}
            </tr>
            <tr>
              <th scope="row">Change vs. start</th>
              {shown.map((m) => (
                <td key={m} className="num">
                  {fmtNumber(((path[m - 1] ?? 1) - 1) * 100, 1)}%
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <ul className="small" style={{ marginBottom: 0 }}>
        <li>
          After {months} months revenue is {fmtNumber(final * 100, 1)}% of where it started (
          {fmtNumber(total, 1)}%).
          {rampMonths === 0 && (
            <>
              {" "}
              If you meant a <em>total</em> change of {fmtNumber(pct, 1)}% over {months} months, enter about{" "}
              {fmtNumber(monthly, 2)}% per month instead.
            </>
          )}
        </li>
        <li>
          Cost shocks (cost of goods, operating expense, commodity) and the interest-rate, receivable-days and
          capex shocks are applied to the level and stay there: they do not compound. A ramp phases a shock in
          over its first months; after that it applies in full each month.
        </li>
        <li>This is how the frozen model is specified; scenario and stress results come from the same calculation.</li>
      </ul>
    </section>
  );
}
