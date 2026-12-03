import type { Explanations } from "../api/types";

export interface MetricMeta {
  name: string | null;
  unit: string | null;
}

type Row = Record<string, unknown>;

/**
 * Metric names and units by formula id, taken from the explanations' deterministic layer.
 * The /risks endpoint does not carry units, so both views read them from the same source.
 */
export function buildMetricMeta(explanations: Explanations | undefined): Map<string, MetricMeta> {
  const meta = new Map<string, MetricMeta>();
  const layer = explanations?.layers.find((l) => l.layer === "deterministic");
  const dimensions = layer?.payload["dimensions"];
  if (!Array.isArray(dimensions)) return meta;
  for (const dimension of dimensions as Row[]) {
    const metrics = dimension["metrics"];
    if (!Array.isArray(metrics)) continue;
    for (const metric of metrics as Row[]) {
      const id = metric["formula_id"];
      if (typeof id !== "string") continue;
      meta.set(id, {
        name: typeof metric["name"] === "string" ? metric["name"] : null,
        unit: typeof metric["unit"] === "string" ? metric["unit"] : null,
      });
    }
  }
  return meta;
}
