import { Moon, ShieldCheck, Sun, TriangleAlert } from 'lucide-react'
import { day } from '../format'
import { useTheme } from '../theme'

const LINKS = [['overview', 'Overview'], ['trend', 'Trend'], ['losses', 'Where we lost'], ['stock', 'Stock'],
  ['competitors', 'Competitors'], ['ask', 'Ask'], ['data', 'Data quality']]

// Sticky bar: brand, section links, how much was measured, and the light/dark toggle.
export default function TopBar({ brand, latest, measured, searchable }) {
  const theme = useTheme()
  const full = measured === searchable
  return (
    <div className="topbar">
      <div className="topbar-inner">
        <div className="brandmark">
          <div className="logo">{brand.slice(0, 2).toUpperCase()}</div>
          <div>{brand}<div className="sub">Morning brief · {day(latest)}</div></div>
        </div>
        <nav className="nav">{LINKS.map(([id, label]) => <a key={id} href={`#${id}`}>{label}</a>)}</nav>
        <div className="topbar-right">
          <a href="#data" className={`pill ${full ? 'ok' : 'warn'}`} style={{ textDecoration: 'none' }}
             title="Searches whose first screen (positions 1-8) was measured">
            {full ? <ShieldCheck size={14} /> : <TriangleAlert size={14} />}{measured}/{searchable} measured
          </a>
          <button className="iconbtn" onClick={theme.toggle} aria-label="Toggle light/dark">
            {theme.mode === 'dark' ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </div>
    </div>
  )
}
