import { useEffect, useRef, useState } from "react";
import { reducedMotion } from "./motion";
import data from "./stress.json";

const W = 800;
const H = 420;
const MAX = 18e6;
const TICKS = [0, 5e6, 10e6, 15e6];
const RULES = [
  { key: "runway", label: "Cash runway under 6 months" },
  { key: "dscr", label: "Debt service cover under 1.2" },
  { key: "interest", label: "Interest cover under 1.5" },
] as const;

const x = (i: number) => (i / 11) * W;
const y = (v: number) => H - (v / MAX) * H;
const points = (v: number[]) => v.map((n, i) => `${x(i).toFixed(1)} ${y(n).toFixed(1)}`);
const line = (v: number[]) => `M${points(v).join("L")}`;
const money = (n: number) => (n === 0 ? "₹0" : `${n < 0 ? "−" : ""}₹${(Math.abs(n) / 1e6).toFixed(1)}m`);
const months = (n: number) => (n === 0 ? "None" : `${n} of 12 months`);

/** Moves the plotted line to its new shape. Printed figures never pass through this. */
function useMorph(target: number[]) {
  const [shown, setShown] = useState(target);
  const current = useRef(target);
  useEffect(() => {
    const from = current.current;
    if (from === target) return;
    const length = reducedMotion() ? 0 : 700;
    const start = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const t = length ? Math.min(Math.max((now - start) / length, 0), 1) : 1;
      const eased = t < 0.5 ? 4 * t ** 3 : 1 - (-2 * t + 2) ** 3 / 2;
      current.current = t === 1 ? target : target.map((v, i) => (from[i] ?? v) + (v - (from[i] ?? v)) * eased);
      setShown(current.current);
      if (t < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [target]);
  return shown;
}

export function StressLab() {
  const [id, setId] = useState("recession");
  const s = data.scenarios.find((d) => d.id === id) ?? data.scenarios[0]!;
  const cash = useMorph(s.cash);
  const base = data.baseline;

  return (
    <div className="lab">
      <fieldset>
        <legend className="sr-only">Choose a shock</legend>
        {data.scenarios.map((o) => (
          <label key={o.id}>
            <input type="radio" name="shock" value={o.id} checked={o.id === id} onChange={() => setId(o.id)} />
            <span><strong>{o.name}</strong><small>{o.shock}</small></span>
          </label>
        ))}
      </fieldset>
      <div className="out">
        <figure>
          <figcaption><strong>Cash at the end of each month</strong><span className="key"><i />As it is</span><span className="key hot"><i />Under stress</span></figcaption>
          <div className="plot">
            <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" role="img" aria-labelledby="lp-stress-say">
              {TICKS.map((v) => <line key={v} x1="0" x2={W} y1={y(v)} y2={y(v)} />)}
              <path className="gap" d={`${line(base.cash)}L${points(cash).reverse().join("L")}Z`} />
              <path className="base" d={line(base.cash)} />
              <path className="hot" d={line(cash)} />
            </svg>
            {TICKS.map((v) => <span key={v} className="tick" style={{ top: `${(y(v) / H) * 100}%` }}>{v ? `₹${v / 1e6}m` : "₹0"}</span>)}
          </div>
          <p className="months" aria-hidden="true"><span>Month 1</span><span>Month 6</span><span>Month 12</span></p>
        </figure>
        <p className="sr-only" id="lp-stress-say" aria-live="polite">
          {`${s.name}: cash after 12 months is ${money(s.cash[11] ?? 0)}, against ${money(base.cash[11] ?? 0)} without the shock.`}
        </p>
        <table>
          <caption className="sr-only">Results over 12 months, without and with the shock</caption>
          <thead><tr><th scope="col">Over 12 months</th><th scope="col">As it is</th><th scope="col">Under stress</th></tr></thead>
          <tbody>
            <tr className="big"><th scope="row">Operating earnings (EBITDA)</th><td>{money(base.ebitda)}</td><td>{money(s.ebitda)}</td></tr>
            <tr className="big"><th scope="row">Drawn on the credit line</th><td>₹0</td><td>{money(s.borrowed)}</td></tr>
            {RULES.map((r) => (
              // Some limits are already broken before the shock; only a worse count is marked.
              <tr key={r.key}><th scope="row">{r.label}</th><td>{months(base.breaches[r.key])}</td><td className={s.breaches[r.key] > base.breaches[r.key] ? "worse" : undefined}>{months(s.breaches[r.key])}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
