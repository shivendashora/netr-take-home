import { Megaphone, PackageX, ShieldCheck, Sparkles, TrendingDown, TrendingUp } from 'lucide-react'
import { day, pct } from '../format'
import { Delta } from './ui'

// The one message a brand manager reads in 30 seconds, then three cards that back it up.
export default function Hero({ summary, competitors, alerts }) {
  const all = summary.kpis.all
  const falling = (all.change_vs_last_week ?? 0) < 0
  const mover = competitors.top_mover
  const where = competitors.where || []
  const gain = where.length ? where.reduce((s, w) => s + (w.now - w.before), 0) / where.length : 0
  const alert = alerts[0]

  return (
    <section id="overview" className="card hero">
      <div className="eyebrow"><Sparkles size={14} />Today's summary</div>
      <h1>{summary.headline}</h1>
      <div className="insights">
        <div className="insight">
          <div className={`ico ${falling ? 'crit' : 'ok'}`}>{falling ? <TrendingDown size={18} /> : <TrendingUp size={18} />}</div>
          <div>
            <div className="label">Visibility</div>
            <div className="value">{pct(all.yesterday)} <Delta value={all.change_vs_last_week} /></div>
            <div className="detail">first-screen share yesterday, vs {pct(all.last_week)} last week</div>
          </div>
        </div>
        <div className="insight">
          <div className={`ico ${mover ? 'warn' : 'ok'}`}>{mover ? <Megaphone size={18} /> : <ShieldCheck size={18} />}</div>
          <div>
            <div className="label">Competitor</div>
            <div className="value">{mover ? `${mover} +${Math.round(gain * 100)} pts` : 'No big movers'}</div>
            <div className="detail">
              {mover ? `on ${[...new Set(where.map((w) => w.keyword))].join(', ')} in ${[...new Set(where.map((w) => w.city))].join(', ')} since ${day(where[0]?.since)}`
                : 'no brand gained 15+ points anywhere'}
            </div>
          </div>
        </div>
        <div className="insight">
          <div className={`ico ${alert ? 'crit' : 'ok'}`}>{alert ? <PackageX size={18} /> : <ShieldCheck size={18} />}</div>
          <div>
            <div className="label">Stock</div>
            <div className="value">{alert ? `${alerts.length} product${alerts.length > 1 ? 's' : ''} out` : 'All in stock'}</div>
            <div className="detail">{alert ? `${alert.title} at ${alert.store_names.join(' & ')} since ${day(alert.since)}`
              : 'nothing out of stock 3+ days in a row'}</div>
          </div>
        </div>
      </div>
    </section>
  )
}
