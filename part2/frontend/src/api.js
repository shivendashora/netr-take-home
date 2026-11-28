// Small wrappers around the Python API (webapp/api.py). Shares come back as 0-1 fractions; null = not measured.

async function get(path) {
  const res = await fetch(path)
  const data = await res.json()
  if (!res.ok || data.error) throw new Error(data.error || `HTTP ${res.status}`)
  return data
}

export const api = {
  meta: () => get('/api/meta'),
  summary: () => get('/api/summary'),
  losses: () => get('/api/losses'),
  stockAlerts: () => get('/api/stock-alerts'),
  competitors: () => get('/api/competitors'),
  coverage: () => get('/api/coverage'),
  trend: (filters) => get('/api/trend?' + new URLSearchParams(Object.entries(filters).filter(([, v]) => v))),
  ask: async (question, history) => {
    const res = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, history }),
    })
    const data = await res.json()
    if (data.error) throw new Error(data.error)
    return data
  },
}
