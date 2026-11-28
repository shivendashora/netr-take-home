# Morning brief: React page

The page for Part 2, built with React + [Recharts](https://recharts.org) (charts) and [lucide-react](https://lucide.dev) (icons),
served by the Python API (`python -m webapp`). Light/dark follows the system, with a toggle in the top bar.

```bash
npm install
npm run build      # writes dist/, which `python -m webapp` serves on http://127.0.0.1:8010
npm run dev        # for editing: http://127.0.0.1:5173, with /api forwarded to the Python server (keep it running)
```

| File | What it shows |
|---|---|
| `src/App.jsx` | loads the data and lays out the page |
| `src/api.js` | calls to the Python API (`/api/meta`, `/api/summary`, `/api/trend`, `/api/losses`, ...) |
| `src/components/TopBar.jsx` | sticky bar: section links, how much was measured, light/dark toggle |
| `src/components/Hero.jsx` | the one-line summary plus three insight cards (visibility, competitor, stock) |
| `src/components/ui.jsx` | shared pieces: `Section` card, `Delta` change badge |
| `src/components/KpiTiles.jsx` | organic / sponsored / sellable share with 14-day sparklines, and the out-of-stock count |
| `src/components/TrendChart.jsx` | 14-day share chart with keyword / city / store filters and a table view |
| `src/components/LossesTable.jsx` | where we lost ground, with causes |
| `src/components/StockAlerts.jsx` | products out of stock that shouldn't be |
| `src/components/Competitors.jsx` | every brand's share over 14 days, and this week vs last week |
| `src/components/AskBox.jsx` | the ask-box, with the data lookups behind every answer |
| `src/components/Coverage.jsx` | what was and wasn't measured |
| `src/theme.js`, `src/format.js` | chart colours (light/dark, colour-blind checked) and number/date formatting |
