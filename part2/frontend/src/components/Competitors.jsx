import { useState } from 'react'
import { Megaphone, Swords } from 'lucide-react'
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { day, pct } from '../format'
import { brandColors, useTheme } from '../theme'
import ChartTooltip from './ChartTooltip'
import { Delta, Section } from './ui'

// Every brand's first-screen share: who's moving, a 14-day chart, and a this-week ranking.
export default function Competitors({ data, ours }) {
  const theme = useTheme()
  const [focus, setFocus] = useState(null)          // hover a legend entry or a ranking row to bring one brand forward
  const brands = data.brands.map((b) => b.brand)
  const colors = brandColors(theme, brands, ours)
  const max = Math.max(...data.brands.map((b) => b.this_week || 0), 0.01)

  return (
    <Section id="competitors" icon={Swords} title="Competitors" sub="First-screen share of every brand, all keywords and stores">
      {data.top_mover && (
        <div className="callout">
          <Megaphone size={16} />
          <div><b>{data.top_mover}</b> is the biggest gainer:{' '}
            {data.where.map((w) => `${w.keyword} in ${w.city} ${pct(w.before)} → ${pct(w.now)} since ${day(w.since)}`).join('; ')}.</div>
        </div>
      )}
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data.series} margin={{ top: 6, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={theme.grid} vertical={false} />
          <XAxis dataKey="day" tickFormatter={day} stroke={theme.axis} tick={{ fontSize: 12 }} tickLine={false} minTickGap={18} axisLine={{ stroke: theme.grid }} />
          <YAxis tickFormatter={(v) => `${Math.round(v * 100)}%`} stroke={theme.axis} tick={{ fontSize: 12 }}
                 axisLine={false} tickLine={false} width={40} />
          <Tooltip content={<ChartTooltip />} cursor={{ stroke: theme.axis, strokeDasharray: '3 3' }} />
          <Legend iconType="plainline" wrapperStyle={{ fontSize: 12.5, paddingTop: 4 }}
                  onMouseEnter={(e) => setFocus(e.dataKey)} onMouseLeave={() => setFocus(null)} />
          {brands.map((b) => (
            <Line key={b} dataKey={b} name={b} stroke={colors[b]} dot={false} isAnimationActive={false}
                  strokeWidth={b === ours ? 3 : 2} strokeOpacity={focus && focus !== b ? 0.15 : 1}
                  activeDot={{ r: 4, stroke: theme.surface, strokeWidth: 2 }} />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <div className="rank">
        <div className="rank-row tiny faint" style={{ fontWeight: 600 }}><span>BRAND</span><span>THIS WEEK</span><span /><span>VS LAST</span></div>
        {data.brands.map((r) => (
          <div key={r.brand} className={`rank-row ${r.brand === ours ? 'ours' : ''}`}
               onMouseEnter={() => setFocus(r.brand)} onMouseLeave={() => setFocus(null)}>
            <span><span className="swatch" style={{ background: colors[r.brand] }} />{r.brand}</span>
            <div className="rank-bar"><span style={{ width: `${((r.this_week || 0) / max) * 100}%`, background: colors[r.brand] }} /></div>
            <b>{pct(r.this_week)}</b>
            <Delta value={r.change} />
          </div>
        ))}
      </div>
    </Section>
  )
}
