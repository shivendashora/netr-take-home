import { CircleCheck, Clock, Database, Info, TriangleAlert } from 'lucide-react'
import { day } from '../format'
import { Section } from './ui'

const STATUS = { partial: 'Partly measured', no_results: 'No results (real)', not_measured: 'Not measured', not_crawled: 'Not crawled' }

// What was and wasn't measured, plus the data checks. This is what makes every other number trustworthy.
export default function Coverage({ coverage, stores }) {
  const name = Object.fromEntries(stores.map((s) => [s.id, s.name]))
  const c = coverage.counts
  const stats = [
    [c.measured || 0, 'fully measured'],
    [c.partial || 0, 'first screen only'],
    [c.no_results || 0, 'real empty searches'],
    [(c.not_measured || 0) + (c.not_crawled || 0), 'not measured'],
  ]
  return (
    <Section id="data" icon={Database} title="What we could and couldn't measure"
             sub="Anything not measured is left out of every number on this page, never counted as 0."
             actions={<span className="pill"><Clock size={13} />Crawl finished {(coverage.last_crawl || '–').slice(0, 16).replace('T', ' ')} UTC</span>}>
      <div className="cov-stats">
        {stats.map(([n, l]) => <div className="cov-stat" key={l}><div className="n">{n}</div><div className="l">searches {l}</div></div>)}
      </div>
      {coverage.gaps.length > 0 && (
        <div className="gaps">
          {coverage.gaps.map((g, i) => (
            <div className="gap" key={i}>
              <Info size={16} style={{ flex: 'none', marginTop: 2, color: 'var(--accent)' }} />
              <div><b>{STATUS[g.status] || g.status}</b> ·{' '}
                {g.days.length === 1 ? day(g.days[0]) : `${day(g.days[0])}–${day(g.days[g.days.length - 1])}`} · {g.searches} searches at{' '}
                {g.stores.map((s) => name[s] || s).join(', ')}. <span className="muted">{g.reason}</span></div>
            </div>
          ))}
        </div>
      )}
      <div className="checklist">
        {coverage.checks.map((x) => (
          <div key={x.name} className={`check ${x.status === 'pass' ? 'pass' : 'warn'}`}>
            {x.status === 'pass' ? <CircleCheck size={16} /> : <TriangleAlert size={16} />}<span>{x.detail}</span>
          </div>
        ))}
      </div>
    </Section>
  )
}
