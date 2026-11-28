import { useEffect, useState } from 'react'
import { ChartLine, Table2 } from 'lucide-react'
import {
  CartesianGrid, LabelList, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { api } from '../api'
import { day, num, pct } from '../format'
import { useTheme } from '../theme'
import ChartTooltip from './ChartTooltip'
import { Section } from './ui'

const SERIES = [
  { key: 'organic', name: 'Organic' },
  { key: 'sponsored', name: 'Sponsored' },
  { key: 'sellable', name: 'Sellable' },
]

// Name each line at its right end, so identity never depends on colour alone.
const endLabel = (name, color, lastIndex) => (props) =>
  props.index === lastIndex && props.value != null ? (
    <text x={props.x + 8} y={props.y + 4} fill={color} fontSize={12} fontWeight={650}>{name}</text>
  ) : null

export default function TrendChart({ meta, events }) {
  const theme = useTheme()
  const [filters, setFilters] = useState({ keyword: '', city: '', store: '' })
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [view, setView] = useState('chart')

  useEffect(() => {
    let live = true
    api.trend(filters).then((d) => live && (setData(d.points), setError(null))).catch((e) => live && setError(e.message))
    return () => { live = false }
  }, [filters])

  const set = (k) => (e) => setFilters({ ...filters, [k]: e.target.value, ...(k === 'city' ? { store: '' } : {}) })
  const stores = meta.stores.filter((s) => !filters.city || s.city === filters.city)
  const last = data ? data.length - 1 : 0

  const controls = (
    <div className="filters">
      <select value={filters.keyword} onChange={set('keyword')} aria-label="Keyword">
        <option value="">All keywords</option>
        {meta.keywords.map((k) => <option key={k.keyword} value={k.keyword}>{k.keyword} · {num(k.monthly_searches)}/mo</option>)}
      </select>
      <select value={filters.city} onChange={set('city')} aria-label="City">
        <option value="">All cities</option>
        {meta.cities.map((c) => <option key={c}>{c}</option>)}
      </select>
      <select value={filters.store} onChange={set('store')} aria-label="Store">
        <option value="">All stores</option>
        {stores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      </select>
      <div className="segmented">
        <button className={view === 'chart' ? 'on' : ''} onClick={() => setView('chart')}><ChartLine size={14} />Chart</button>
        <button className={view === 'table' ? 'on' : ''} onClick={() => setView('table')}><Table2 size={14} />Table</button>
      </div>
    </div>
  )

  return (
    <Section id="trend" icon={ChartLine} title={`${meta.brand} first-screen share, last 14 days`}
             sub="Share of positions 1-8, weighted by monthly searches. Unmeasured days are gaps, never zeros." actions={controls}>
      {error && <p className="error">{error}</p>}
      {data && view === 'chart' && (
        <ResponsiveContainer width="100%" height={300}>
          <LineChart data={data} margin={{ top: 18, right: 90, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={theme.grid} vertical={false} />
            <XAxis dataKey="day" tickFormatter={day} stroke={theme.axis} tick={{ fontSize: 12 }} tickLine={false} minTickGap={18}
                   axisLine={{ stroke: theme.grid }} />
            <YAxis tickFormatter={(v) => `${Math.round(v * 100)}%`} stroke={theme.axis} tick={{ fontSize: 12 }}
                   axisLine={false} tickLine={false} width={44} />
            <Tooltip content={<ChartTooltip />} cursor={{ stroke: theme.axis, strokeDasharray: '3 3' }} />
            <Legend iconType="plainline" wrapperStyle={{ fontSize: 13, paddingTop: 6 }} />
            {events.map((e) => (
              <ReferenceLine key={e.day + e.label} x={e.day} stroke={theme.axis} strokeDasharray="4 4"
                             label={{ value: e.label, position: 'insideTopLeft', fill: theme.axis, fontSize: 11 }} />
            ))}
            {SERIES.map((s, i) => (
              <Line key={s.key} dataKey={s.key} name={s.name} stroke={theme.series[i]} strokeWidth={2.25} dot={false}
                    activeDot={{ r: 4.5, stroke: theme.surface, strokeWidth: 2 }} isAnimationActive={false} connectNulls={false}>
                <LabelList dataKey={s.key} content={endLabel(s.name, theme.series[i], last)} />
              </Line>
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
      {data && view === 'table' && (
        <table>
          <thead><tr><th>Day</th>{SERIES.map((s) => <th key={s.key}>{s.name}</th>)}<th>All slots</th></tr></thead>
          <tbody>
            {data.map((r) => (
              <tr key={r.day}><td>{day(r.day)}</td>{SERIES.map((s) => <td key={s.key}>{pct(r[s.key])}</td>)}<td>{pct(r.all)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  )
}
