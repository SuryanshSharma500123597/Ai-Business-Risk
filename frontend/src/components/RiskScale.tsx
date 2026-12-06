/** The 0-100 scale with the backend's severity bands; one mark per score. */
export function RiskScale({ marks }: { marks: { key: string; score: number; label: string }[] }) {
  return (
    <div>
      <div className="scale-marks">
        {marks.map((m) => (
          <i key={m.key} title={m.label} style={{ left: `${Math.max(0, Math.min(100, m.score))}%` }} />
        ))}
      </div>
      <div className="scale">
        <span className="low">Low</span>
        <span className="moderate">Moderate</span>
        <span className="high">High</span>
        <span className="critical">Critical</span>
      </div>
    </div>
  );
}
