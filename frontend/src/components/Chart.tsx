import { lazy, Suspense } from "react";
import type { ChartProps } from "./ChartCanvas";

// ECharts is large, so it is loaded only when a page actually draws a chart.
const ChartCanvas = lazy(() => import("./ChartCanvas"));

/** Resolve a CSS custom property to a concrete colour (ECharts needs real values). */
export function cssVar(name: string, fallback: string): string {
  if (typeof window === "undefined") return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

export function chartTheme() {
  return {
    text: cssVar("--text", "#17202e"),
    muted: cssVar("--text-muted", "#5b6678"),
    border: cssVar("--border", "#d9e0ea"),
    accent: cssVar("--accent", "#1f5fbf"),
    critical: cssVar("--risk-critical", "#c0272d"),
    high: cssVar("--risk-high", "#d9622b"),
    low: cssVar("--risk-low", "#1f8a4c"),
  };
}

export function Chart(props: ChartProps) {
  return (
    <Suspense fallback={<div className="state" style={{ height: props.height ?? 320 }}>Loading chart…</div>}>
      <ChartCanvas {...props} />
    </Suspense>
  );
}
