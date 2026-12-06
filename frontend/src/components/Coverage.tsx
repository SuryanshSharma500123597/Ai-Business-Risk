import type { DimensionCoverage, PossibleRange } from "../api/types";
import { fmtScore, titleCase } from "../lib/format";
import { Notice, SeverityBadge } from "./ui";

/** How many indicators a run left out for lack of history or because an amount was not entered. */
export function leftOut(run: { indicators_missing_history?: number | null; indicators_missing_input?: number | null }) {
  return (run.indicators_missing_history ?? 0) + (run.indicators_missing_input ?? 0);
}

/** The same count from a run's per-dimension coverage; zero when none was recorded. */
export function leftOutOf(coverage?: Record<string, DimensionCoverage> | null) {
  return Object.values(coverage ?? {}).reduce(
    (sum, d) => sum + d.insufficient_history.length + (d.missing_input?.length ?? 0),
    0,
  );
}

/** True only when the run is known to have left nothing out; only such scores are ranked or compared. */
export function isComparable(range: PossibleRange | null | undefined) {
  return !!range && range.indicators_left_out === 0;
}

export function isUndetermined(range: PossibleRange | null | undefined) {
  return !!range && !range.category_determined;
}

export function rangeText(range: PossibleRange) {
  return `Possible range ${fmtScore(range.low)} to ${fmtScore(range.high)}`;
}

/** The category badge, or a plain statement that none is assigned. */
export function Category({ severity, range }: { severity: string | null | undefined; range?: PossibleRange | null }) {
  if (isUndetermined(range)) {
    return (
      <span className="badge none">
        Not determined ({range!.low_category} to {range!.high_category})
      </span>
    );
  }
  return <SeverityBadge severity={severity || null} />;
}

/** Shown beside a score that left indicators out: how many, and where it could lie. */
export function LimitedData({ count, range }: { count: number | null | undefined; range?: PossibleRange | null }) {
  if (!count) return null;
  return (
    <small className="limited-data">
      {" "}
      Incomplete data: {count} {count === 1 ? "indicator" : "indicators"} not calculated.
      {range && ` ${rangeText(range)}.`}
    </small>
  );
}

/** Names every indicator left out, so a lower score is not read as safer. */
export function CoverageNotice({
  coverage,
  range,
}: {
  coverage?: Record<string, DimensionCoverage> | null;
  range?: PossibleRange | null;
}) {
  const gaps = Object.entries(coverage ?? {})
    .map(([dimension, d]) => ({
      dimension,
      d,
      missing: [...d.insufficient_history, ...(d.missing_input ?? [])],
    }))
    .filter((gap) => gap.missing.length > 0);
  const count = gaps.reduce((sum, gap) => sum + gap.missing.length, 0);
  if (count === 0) return null;
  return (
    <Notice tone="warn">
      <strong>
        Incomplete data: {count} {count === 1 ? "indicator was" : "indicators were"} not calculated for lack of
        data.
      </strong>{" "}
      The scores rest on the remaining indicators only. Missing information is not evidence of low risk, and
      these scores should not be compared with a company that has complete data.
      {range && range.indicators_left_out > 0 && (
        <p>
          {rangeText(range)}, if each indicator left out had any score from 0 to 100.{" "}
          {range.category_determined
            ? `Every value in the range is ${range.low_category}.`
            : `The range runs from ${range.low_category} to ${range.high_category}, so no category is assigned.`}
        </p>
      )}
      <ul className="small">
        {gaps.map(({ dimension, d, missing }) => (
          <li key={dimension}>
            {titleCase(dimension)} ({d.scored} of {d.total} indicators scored
            {d.scored === 0 ? "; the whole dimension is left out" : ""}):
            <ul>
              {missing.map((m) => (
                <li key={m.formula_id}>
                  {m.name}. {m.reason.charAt(0).toUpperCase() + m.reason.slice(1)}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </Notice>
  );
}
