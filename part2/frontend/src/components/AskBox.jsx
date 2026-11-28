import { useState } from 'react'
import { Bot, Database, MessageSquare, Send } from 'lucide-react'
import { api } from '../api'
import { Section } from './ui'

const EXAMPLES = [
  'How did we do on protein bar this week?',
  'Why did we lose ground in Whitefield?',
  "Is anything out of stock that shouldn't be?",
  "What couldn't we measure?",
]

// The ask-box, as a chat. Every answer lists the data lookups behind it, so each number can be checked.
export default function AskBox() {
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [items, setItems] = useState([])            // oldest first, like a chat
  const [history, setHistory] = useState([])        // last few turns, sent back for follow-up questions

  async function submit(q) {
    q = q.trim()
    if (!q || busy) return
    setBusy(true)
    setQuestion('')
    setItems((xs) => [...xs, { q, pending: true }])
    try {
      const r = await api.ask(q, history)
      setItems((xs) => [...xs.slice(0, -1), { q, answer: r.answer, trace: r.trace, model: r.model }])
      setHistory((h) => [...h, { role: 'user', content: q }, { role: 'assistant', content: r.answer }].slice(-8))
    } catch (e) {
      setItems((xs) => [...xs.slice(0, -1), { q, error: e.message }])
    }
    setBusy(false)
  }

  return (
    <Section id="ask" icon={MessageSquare} title="Ask about the data"
             sub="Answers come only from this data, and each one shows the lookups it used.">
      <div className="chat">
        {items.length > 0 && (
          <div className="thread">
            {items.map((it, i) => (
              <div key={i} className="thread">
                <div className="msg user"><div className="bubble">{it.q}</div></div>
                <div className="msg bot">
                  <div className="avatar"><Bot size={16} /></div>
                  <div className="bubble">
                    {it.pending && <span className="typing"><span /><span /><span /></span>}
                    {it.error && <span className="error">Couldn't answer: {it.error}</span>}
                    {it.answer}
                    {it.trace && (
                      <details className="lookups">
                        <summary><Database size={13} />{it.trace.length} data lookup{it.trace.length === 1 ? '' : 's'} · {it.model}</summary>
                        <ol>
                          {it.trace.map((t, j) => (
                            <li key={j}>
                              <b>{t.tool}</b> <code>{JSON.stringify(t.input)}</code>
                              <pre>{JSON.stringify(t.output, null, 1).slice(0, 4000)}</pre>
                            </li>
                          ))}
                        </ol>
                      </details>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
        <form className="chat-input" onSubmit={(e) => { e.preventDefault(); submit(question) }}>
          <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Ask anything, e.g. how did we do on oats in Pune?" />
          <button disabled={busy || !question.trim()}><Send size={15} />{busy ? 'Thinking' : 'Ask'}</button>
        </form>
        <div className="suggestions">
          {EXAMPLES.map((x) => <button key={x} type="button" disabled={busy} onClick={() => submit(x)}>{x}</button>)}
        </div>
      </div>
    </Section>
  )
}
