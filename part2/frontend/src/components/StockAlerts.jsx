import { CircleCheck, PackageX, TriangleAlert } from 'lucide-react'
import { day, num } from '../format'
import { Section } from './ui'

// Our products out of stock 3+ days in a row at a store where they used to be in stock.
export default function StockAlerts({ alerts }) {
  return (
    <Section id="stock" icon={PackageX} title="Out of stock that shouldn't be"
             sub="3+ days in a row, after being in stock. One-off stock-outs are normal noise and aren't flagged.">
      {!alerts.length ? (
        <div className="empty"><CircleCheck size={18} />No product has been out of stock 3+ days in a row.</div>
      ) : alerts.map((a) => (
        <div className="alert-card" key={a.product_id}>
          <span className="pill crit"><TriangleAlert size={13} />Since {day(a.since)}</span>
          <h3>{a.title}</h3>
          <div className="small muted">Out at {a.store_names.join(' & ')} · in stock at {a.in_stock_elsewhere} other stores</div>
          <div className="facts">
            <div className="fact"><div className="n">{a.days}</div><div className="l">days in a row</div></div>
            <div className="fact"><div className="n">{a.stores.length}</div><div className="l">stores affected</div></div>
            <div className="fact"><div className="n">{num(a.monthly_searches)}</div><div className="l">searches/mo at risk</div></div>
          </div>
          <div className="small muted" style={{ marginTop: 10 }}>Shows up for: {a.keywords.join(', ')}</div>
        </div>
      ))}
    </Section>
  )
}
