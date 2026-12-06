import { fmtScore, scoreTone } from "../lib/format";

/** Backend severity bands on the 0-100 scale; used only to draw the track. */
const BANDS = [
  { tone: "low", from: 0, to: 25 },
  { tone: "moderate", from: 25, to: 50 },
  { tone: "high", from: 50, to: 75 },
  { tone: "critical", from: 75, to: 100 },
] as const;

const ARC = "M 12 100 A 88 88 0 0 1 188 100";

/**
 * Semicircle gauge for a stored composite score. The printed number is the API's value from the
 * first frame; only the arc sweeps in (and not at all with reduced motion).
 */
export function ScoreGauge({ score }: { score: number | null | undefined }) {
  const known = typeof score === "number" && Number.isFinite(score);
  const value = known ? Math.max(0, Math.min(100, score)) : 0;
  const tone = scoreTone(score);
  return (
    <div className="gauge">
      <svg
        viewBox="0 0 200 112"
        role="img"
        aria-label={known ? `Risk gauge: ${fmtScore(score)} out of 100` : "Risk gauge: not scored"}
      >
        {BANDS.map((b) => (
          <path
            key={b.tone}
            className={`gauge-band ${b.tone}`}
            d={ARC}
            pathLength={100}
            strokeDasharray={`0 ${b.from} ${b.to - b.from - 0.8} 200`}
          />
        ))}
        {known && value > 0 && (
          <path className={`gauge-value ${tone}`} d={ARC} pathLength={100} strokeDasharray={`${value} 200`} />
        )}
      </svg>
      <div className={`score-hero ${tone}`}>{fmtScore(score)}</div>
    </div>
  );
}
