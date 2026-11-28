// Formatting helpers shared by every component.

export const pct = (v) => (v === null || v === undefined ? 'not measured' : `${(100 * v).toFixed(1)}%`)

export const day = (iso) => {
  if (!iso) return '–'
  const d = new Date(iso + 'T00:00:00')
  return `${d.getDate()} ${d.toLocaleString('en', { month: 'short' })}`
}

export const num = (n) => n.toLocaleString('en-IN')

// Change in percentage points, with direction shown by arrow + word, not colour alone.
export function changeOf(v) {
  if (v === null || v === undefined) return { cls: 'muted', text: 'no comparison' }
  const pts = 100 * v
  if (Math.abs(pts) < 0.5) return { cls: 'flat', text: '▶ flat' }
  return pts < 0 ? { cls: 'down', text: `▼ ${Math.abs(pts).toFixed(1)} pts` } : { cls: 'up', text: `▲ ${pts.toFixed(1)} pts` }
}

export const CAUSE_LABEL = {
  our_stock: 'Our stock',
  competitor_ads: 'Competitor ads',
  competitor_organic: 'Competitor organic',
  our_ads: 'Our ads',
  organic_drop: 'Organic ranking',
}
