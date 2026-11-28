import { MapPin, Megaphone, PackageX, Swords, TrendingDown } from 'lucide-react'
import { day, num, pct } from '../format'
import { Section } from './ui'

// Each cause gets a tag with an icon; stock is listed first because it's checked first.
const CAUSE = {
  our_stock: { label: 'Our stock', cls: 'stock', Icon: PackageX },
  competitor_ads: { label: 'Competitor ads', cls: 'ads', Icon: Megaphone },
  competitor_organic: { label: 'Competitor organic', cls: 'organic', Icon: Swords },
  our_ads: { label: 'Our ads', cls: 'ads', Icon: Megaphone },
  organic_drop: { label: 'Organic ranking', cls: 'organic', Icon: TrendingDown },
}

// Before vs now as two thin bars on the same scale (0-60%), so the size of the drop is visible at a glance.
function BeforeNow({ before, now }) {
  const w = (v) => `${Math.min(100, ((v ?? 0) / 0.6) * 100)}%`
  return (
    <div className="bars">
      <div className="barrow"><span>Before</span><div className="bar before"><span style={{ width: w(before) }} /></div><b>{pct(before)}</b></div>
      <div className="barrow"><span>Now</span><div className="bar now"><span style={{ width: w(now) }} /></div><b>{pct(now)}</b></div>
    </div>
  )
}

export default function LossesTable({ rows }) {
  return (
    <Section id="losses" icon={TrendingDown} title="Where we lost ground"
             sub="Last 3 days vs the week before, biggest search-weighted losses first. Stock is checked before blaming competitors.">
      {!rows.length ? <div className="empty">No meaningful drops vs last week.</div> : (
        <table>
          <thead><tr><th>Search</th><th>First-screen share</th><th>Organic · Sponsored</th><th>Since</th><th>Why</th></tr></thead>
          <tbody>
            {rows.slice(0, 6).map((l, i) => (
              <tr key={i}>
                <td>
                  <div className="kw">{l.keyword}</div>
                  <div className="where"><MapPin size={13} />
                    {l.stores.length <= 3 ? `${l.city}: ${l.store_names.join(', ')}` : `${l.city} · ${l.stores.length} stores`}</div>
                  <div className="tiny faint">{num(l.monthly_searches)} searches/mo</div>
                </td>
                <td><BeforeNow before={l.before.all} now={l.now.all} /></td>
                <td className="split">
                  Organic {pct(l.before.organic)} → <b>{pct(l.now.organic)}</b><br />
                  Sponsored {pct(l.before.sponsored)} → <b>{pct(l.now.sponsored)}</b>
                </td>
                <td style={{ whiteSpace: 'nowrap' }}>{day(l.since)}</td>
                <td>
                  <div className="reasons">
                    {l.reasons.length ? l.reasons.map((r, j) => {
                      const c = CAUSE[r.cause] || { label: r.cause, cls: 'neutral', Icon: TrendingDown }
                      return <div className="reason" key={j}><span className={`tag ${c.cls}`}><c.Icon size={12} />{c.label}</span>{r.detail}</div>
                    }) : <span className="tag neutral">No clear cause · likely day-to-day movement</span>}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Section>
  )
}
