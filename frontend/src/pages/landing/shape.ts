/** Geometry shared by the rendered SVG and the ripple in motion.ts. */
const SIDES = 7;
export const RINGS = 34;
const C = 400;
const R = 372;

export function ringPath(values: number[], k: number, wobble: (i: number) => number = () => 0): string {
  // k from 0 (centre) to 1 (outer heptagon); the score profile sits at k = 0.4.
  let d = "";
  for (let i = 0; i < SIDES; i++) {
    const p = values[i]! / 100;
    const r = (k <= 0.4 ? (k / 0.4) * p : p + ((k - 0.4) / 0.6) * (1 - p)) * R + wobble(i);
    const a = (i / SIDES) * Math.PI * 2 - Math.PI / 2;
    d += `${i ? "L" : "M"}${(C + Math.cos(a) * r).toFixed(1)} ${(C + Math.sin(a) * r).toFixed(1)}`;
  }
  return d + "Z";
}
export const vertex = (i: number, r: number) => {
  const a = (i / SIDES) * Math.PI * 2 - Math.PI / 2;
  return { x: C + Math.cos(a) * r * R, y: C + Math.sin(a) * r * R };
};
