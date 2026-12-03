// Worked example for the scenario-shock explanation. It mirrors how the frozen digital twin
// applies a revenue shock (backend/simulation/twin.py): every month, revenue is multiplied by
// (1 + shock x ramp weight), so the shock compounds. Baseline growth is ignored here, and
// nothing in this file feeds any calculation: it only explains.

/** Revenue as a share of the starting level after each month (index 0 is month 1). */
export function revenuePath(shockPct: number, months: number, rampMonths: number): number[] {
  const path: number[] = [];
  let level = 1;
  for (let t = 1; t <= months; t += 1) {
    const ramp = rampMonths <= 0 ? 1 : Math.min(1, t / rampMonths);
    level *= 1 + (shockPct / 100) * ramp;
    path.push(level);
  }
  return path;
}

/** The months worth showing in a compact table (1, 3, 6, 12, ... and the last one). */
export function exampleMonths(horizon: number): number[] {
  const months = [1, 3, 6, 12, 18, 24, 36].filter((m) => m < horizon);
  months.push(horizon);
  return months;
}

/** The monthly shock (percent) that gives a chosen total change over n months, without ramp. */
export function monthlyShockForTotal(totalPct: number, months: number): number {
  return (Math.pow(1 + totalPct / 100, 1 / months) - 1) * 100;
}
