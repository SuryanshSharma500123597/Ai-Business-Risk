import { dimensions } from "./content";
import { RINGS, ringPath } from "./shape";

const VALUES = dimensions.map((d) => d.score);
const LEVELS = Array.from({ length: RINGS }, (_, i) => (i + 1) / RINGS);
const ALT = `Seven-sided risk profile. ${dimensions.map((d) => `${d.name} ${d.score.toFixed(1)}`).join(", ")}.`;

/** Contour lines run from the centre, through the score profile, out to 100 on every side. */
export function Profile({ decorative = false }: { decorative?: boolean }) {
  return (
    <svg viewBox="0 0 800 800" data-profile={VALUES.join(",")} {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": ALT })}>
      <g fill="none" stroke="var(--teal)" strokeWidth="1.6">
        {LEVELS.map((k) => (
          <path key={k} data-k={k} d={ringPath(VALUES, k)} stroke={k <= 0.4 ? "var(--amber)" : undefined} opacity={k <= 0.4 ? 0.35 + k * 1.2 : 0.85 - (k - 0.4) * 0.7} />
        ))}
      </g>
      <path d={ringPath(VALUES, 0.4)} fill="var(--amber)" fillOpacity="0.16" stroke="var(--amber)" strokeWidth="4" strokeLinejoin="round" />
    </svg>
  );
}
