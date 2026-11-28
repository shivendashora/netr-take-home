import { day, pct } from '../format'

// Hover card shared by every chart: the day, then one line per series with its colour swatch.
export default function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  const rows = [...payload].sort((a, b) => (b.value ?? -1) - (a.value ?? -1))
  return (
    <div className="chart-tip">
      <div className="d">{day(label)}</div>
      {rows.map((p) => (
        <div className="row" key={p.dataKey}>
          <span><span className="swatch" style={{ background: p.color }} />{p.name}</span>
          <b>{pct(p.value)}</b>
        </div>
      ))}
    </div>
  )
}
