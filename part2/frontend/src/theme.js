import { createContext, createElement, useContext, useEffect, useState } from 'react'

// Chart colours. SVG attributes can't read CSS variables reliably, so charts get plain hex values for the
// current mode. The categorical order is fixed and was checked with the palette validator
// (colour-blind and normal-vision separation pass in light and dark).
const PALETTE = {
  light: {
    series: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17'],
    grid: '#ebebe7', axis: '#8a8a85', text: '#191919', surface: '#ffffff', crit: '#c0302f',
  },
  dark: {
    series: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23'],
    grid: '#2a2a2a', axis: '#8c8c8c', text: '#efefef', surface: '#1b1b1d', crit: '#eb6263',
  },
}

const ThemeContext = createContext(null)
const systemDark = () => window.matchMedia('(prefers-color-scheme: dark)').matches

// Light/dark follows the system until the user picks one with the toggle (remembered in localStorage).
export function ThemeProvider({ children }) {
  const [choice, setChoice] = useState(() => localStorage.getItem('theme'))     // 'light' | 'dark' | null
  const [sysDark, setSysDark] = useState(systemDark)
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = (e) => setSysDark(e.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  const mode = choice || (sysDark ? 'dark' : 'light')
  useEffect(() => { document.documentElement.dataset.theme = mode }, [mode])
  const toggle = () => {
    const next = mode === 'dark' ? 'light' : 'dark'
    localStorage.setItem('theme', next)
    setChoice(next)
  }
  return createElement(ThemeContext.Provider, { value: { mode, toggle, ...PALETTE[mode] } }, children)
}

export const useTheme = () => useContext(ThemeContext)

// Brands always get the same colour, whatever is filtered or ranked: our brand first, then A-Z.
export function brandColors(theme, brands, ours) {
  const order = [ours, ...brands.filter((b) => b !== ours).sort()]
  return Object.fromEntries(order.map((b, i) => [b, theme.series[i % theme.series.length]]))
}
