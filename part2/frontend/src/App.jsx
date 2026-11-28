import { useEffect, useState } from 'react'
import { api } from './api'
import AskBox from './components/AskBox'
import Competitors from './components/Competitors'
import Coverage from './components/Coverage'
import Hero from './components/Hero'
import KpiTiles from './components/KpiTiles'
import LossesTable from './components/LossesTable'
import StockAlerts from './components/StockAlerts'
import TopBar from './components/TopBar'
import TrendChart from './components/TrendChart'

// Grey placeholders in the page's shape while the data loads.
function Loading() {
  return (
    <main>
      <div className="skeleton" style={{ height: 210 }} />
      <div className="kpis section">{[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 180 }} />)}</div>
      <div className="skeleton section" style={{ height: 360 }} />
    </main>
  )
}

// The morning page: one message first, then the numbers behind it, then the ask-box and what was measured.
export default function App() {
  const [d, setD] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    Promise.all([api.meta(), api.summary(), api.losses(), api.stockAlerts(), api.competitors(), api.coverage()])
      .then(([meta, summary, losses, alerts, competitors, coverage]) =>
        setD({ meta, summary, losses: losses.rows, alerts: alerts.alerts, competitors, coverage }))
      .catch((e) => setError(e.message))
  }, [])

  if (error) return <main><div className="card error">Couldn't load the data: {error}. Is the API running (python -m webapp)?</div></main>
  if (!d) return <Loading />

  const { meta, summary, coverage, competitors, alerts } = d
  const measured = (coverage.counts.measured || 0) + (coverage.counts.partial || 0)
  const searchable = coverage.total - (coverage.counts.no_results || 0)
  // events marked on the trend chart, found in the data (not hardcoded): when the top competitor's push began
  const starts = (competitors.where || []).map((w) => w.since).filter(Boolean).sort()
  const events = competitors.top_mover && starts.length ? [{ day: starts[0], label: `${competitors.top_mover} push starts` }] : []

  return (
    <>
      <TopBar brand={meta.brand} latest={meta.latest_day} measured={measured} searchable={searchable} />
      <main>
        <Hero summary={summary} competitors={competitors} alerts={alerts} />
        <KpiTiles kpis={summary.kpis} outOfStock={summary.out_of_stock} alerts={alerts} />
        <TrendChart meta={meta} events={events} />
        <LossesTable rows={d.losses} />
        <div className="grid-2">
          <StockAlerts alerts={alerts} />
          <Competitors data={competitors} ours={meta.brand} />
        </div>
        <AskBox />
        <Coverage coverage={coverage} stores={meta.stores} />
        <footer>QuickShelf data · {meta.days[0]} to {meta.latest_day} · {meta.stores.length} stores · {meta.keywords.length} keywords</footer>
      </main>
    </>
  )
}
