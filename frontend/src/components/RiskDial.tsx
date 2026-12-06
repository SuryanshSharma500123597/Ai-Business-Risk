import { fmtScore, severityTone } from "../lib/format";

const TICKS = 60;
const SWEEP = 240;
const START = 150;
const BAND_LIMITS = [25, 50, 75];

function point(angle: number, radius: number): [number, number] {
  const rad = (angle * Math.PI) / 180;
  return [110 + radius * Math.cos(rad), 108 + radius * Math.sin(rad)];
}

/**
 * Segmented 0-100 dial. Ticks are lit up to the stored score; the longer outer marks are the
 * backend's band limits. Nothing animates: the value is complete on the first frame.
 */
export function RiskDial({ score, severity }: { score: number | null | undefined; severity: string | null }) {
  const known = typeof score === "number" && Number.isFinite(score);
  const value = known ? Math.max(0, Math.min(100, score)) : 0;
  return (
    <div className={`dial ${severityTone(severity)}`}>
      <svg
        viewBox="0 0 220 172"
        role="img"
        aria-label={known ? `Composite risk ${fmtScore(score)} out of 100` : "Composite risk not scored"}
      >
        {Array.from({ length: TICKS }, (_, i) => {
          const angle = START + ((i + 0.5) / TICKS) * SWEEP;
          const [x1, y1] = point(angle, 78);
          const [x2, y2] = point(angle, 96);
          const lit = known && ((i + 0.5) / TICKS) * 100 <= value;
          return <line key={i} className={lit ? "tick lit" : "tick"} x1={x1} y1={y1} x2={x2} y2={y2} />;
        })}
        {BAND_LIMITS.map((limit) => {
          const angle = START + (limit / 100) * SWEEP;
          const [x1, y1] = point(angle, 99);
          const [x2, y2] = point(angle, 105);
          return <line key={limit} className="limit" x1={x1} y1={y1} x2={x2} y2={y2} />;
        })}
        <text className="end" x="30" y="168">
          0
        </text>
        <text className="end" x="190" y="168">
          100
        </text>
      </svg>
      <div className="dial-value">
        <strong>{fmtScore(score)}</strong>
        <span>{known ? "of 100" : "not scored"}</span>
      </div>
    </div>
  );
}
