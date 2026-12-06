import { fmtScore, scoreTone } from "../lib/format";
import { Chart, chartTheme, cssVar } from "./Chart";
import { RiskScale } from "./RiskScale";

/** Latest composite score per company, from the analyses the dashboard already loaded. */
export function RiskOverview({ items }: { items: { id: string; name: string; score: number }[] }) {
  const theme = chartTheme();
  const shown = items.slice(0, 12);
  const option = {
    grid: { left: 8, right: 40, top: 8, bottom: 8, containLabel: true },
    tooltip: { trigger: "item", valueFormatter: (v: unknown) => `${fmtScore(Number(v))} of 100` },
    xAxis: { type: "value", min: 0, max: 100, axisLabel: { color: theme.muted, hideOverlap: true }, splitLine: { lineStyle: { color: theme.border } } },
    yAxis: {
      type: "category",
      inverse: true,
      data: shown.map((i) => i.name),
      axisTick: { show: false },
      axisLine: { show: false },
      axisLabel: { color: theme.text, width: 150, overflow: "truncate" },
    },
    series: [
      {
        type: "bar",
        name: "Composite score",
        barMaxWidth: 14,
        label: { show: true, position: "right", color: theme.text, formatter: (p: { value: number }) => fmtScore(p.value) },
        data: shown.map((i) => ({
          value: i.score,
          itemStyle: { color: cssVar(`--risk-${scoreTone(i.score)}`, theme.accent), borderRadius: [0, 4, 4, 0] },
        })),
      },
    ],
  };
  return (
    <section className="card" aria-labelledby="risk-overview">
      <h2 id="risk-overview">Where companies sit on the risk scale</h2>
      <RiskScale marks={[]} />
      <p className="small muted">Latest composite score of each company. Higher means more risk.</p>
      <Chart option={option} height={Math.max(120, shown.length * 34 + 40)} label="Bar chart of the latest composite risk score for each company" />
      {items.length > shown.length && (
        <p className="small muted">Chart shows the {shown.length} highest of {items.length} companies; the table below lists all.</p>
      )}
    </section>
  );
}
