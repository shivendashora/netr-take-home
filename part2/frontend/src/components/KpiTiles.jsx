import { Area, AreaChart, ResponsiveContainer, Tooltip, YAxis } from 'recharts'
import { PackageX } from 'lucide-react'
import { pct } from '../format'
import { useTheme } from '../theme'
import ChartTooltip from './ChartTooltip'
import { Delta } from './ui'

const TILES = [
  { key: 'organic', title: 'Organic share', note: 'Earned slots in positions 1-8' },
  { key: 'sponsored', title: 'Sponsored share', note: 'Paid ad slots in positions 1-8' },
  { key: 'sellable', title: 'Sellable share', note: 'All slots, in-stock products only' },
]

// 14-day area sparkline, one series (the tile title names it). Gaps = days not measured.
function Sparkline({ id, series, name }) {
  const theme = useTheme()
  const color = theme.series[0]
  return (
    <ResponsiveContainer width="100%" height={64}>
      <AreaChart data={series} margin={{ top: 8, right: 4, bottom: 0, left: 4 }}>
        <defs>
          <linearGradient id={`g-${id}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity={0.28} />
            <stop offset="100%" stopColor={color} stopOpacity={0} />
          </linearGradient>
        </defs>
        <YAxis hide domain={['dataMin - 0.015', 'dataMax + 0.015']} />
        <Tooltip content={<ChartTooltip />} cursor={{ stroke: theme.axis, strokeDasharray: '3 3' }} />
        <Area dataKey="value" name={name} stroke={color} strokeWidth={2} fill={`url(#g-${id})`} dot={false}
              activeDot={{ r: 4, stroke: theme.surface, strokeWidth: 2 }} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export default function KpiTiles({ kpis, outOfStock, alerts }) {
  return (
    <div className="kpis section">
      {TILES.map(({ key, title, note }) => {
        const k = kpis[key]
        return (
          <div className="card kpi" key={key}>
            <div className="kpi-top">{title}<span className="tiny faint">yesterday</span></div>
            <div className="kpi-value">{pct(k.yesterday)}</div>
            <div className="kpi-compare"><Delta value={k.change_vs_last_week} /> vs {pct(k.last_week)} last week</div>
            <Sparkline id={key} series={k.series} name={title} />
            <div className="kpi-note">{note} · 14 days</div>
          </div>
        )
      })}
      <div className={`card kpi ${outOfStock.products ? 'alert' : ''}`}>
        <div className="kpi-top">Out of stock now<PackageX size={16} /></div>
        <div className="kpi-value">{outOfStock.products || 0}</div>
        <div className="kpi-compare">
          {outOfStock.products ? `product${outOfStock.products > 1 ? 's' : ''} at ${outOfStock.stores} store${outOfStock.stores > 1 ? 's' : ''}` : 'nothing persistent'}
        </div>
        <div className="store-chips">
          {alerts.flatMap((a) => a.store_names).map((s) => <span key={s} className="pill crit">{s}</span>)}
        </div>
        <div className="kpi-note">Our products out of stock 3+ days in a row</div>
      </div>
    </div>
  )
}
