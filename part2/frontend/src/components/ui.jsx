import { Minus, TrendingDown, TrendingUp } from 'lucide-react'
import { changeOf } from '../format'

// Change in points, shown with an arrow icon and a word so direction never depends on colour alone.
export function Delta({ value }) {
  const ch = changeOf(value)
  const Icon = ch.cls === 'down' ? TrendingDown : ch.cls === 'up' ? TrendingUp : Minus
  return (
    <span className={`delta ${ch.cls === 'muted' ? 'flat' : ch.cls}`}>
      <Icon size={13} strokeWidth={2.5} />{ch.text.replace(/^[▼▲▶] /, '')}
    </span>
  )
}

// A titled card section. `id` makes it reachable from the top bar.
export function Section({ id, icon: Icon, title, sub, actions, children, className = '' }) {
  return (
    <section id={id} className={`card section ${className}`}>
      <div className="card-head">
        <div>
          <h2 className="card-title">{Icon && <Icon size={18} />}{title}</h2>
          {sub && <p className="card-sub">{sub}</p>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}
