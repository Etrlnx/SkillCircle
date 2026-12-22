import { useEffect, useState } from 'react'
import { api } from '../api.js'

const DIFFICULTIES = ['easy', 'medium', 'hard']
const STATUSES = ['pending', 'approved', 'rejected']

function Question({ initial, name }) {
  const [q, setQ] = useState(initial)
  const [message, setMessage] = useState({})
  const set = (patch) => setQ({ ...q, ...patch })

  async function save(status) {
    setMessage({})
    const { prompt, options, answer_index, explanation, difficulty } = q
    try {
      const saved = await api(`/admin/questions/${q.id}`, {
        method: 'PUT', body: { prompt, options, answer_index, explanation, difficulty, status },
      })
      setQ(saved)
      setMessage({ saved: true })
    } catch (err) {
      setMessage({ error: err.message })
    }
  }

  return (
    <fieldset>
      <legend>{name} · {q.status}</legend>
      <label>Question<textarea rows={3} value={q.prompt} onChange={(e) => set({ prompt: e.target.value })} /></label>
      {q.options.map((option, i) => (
        <div className="row" key={i}>
          <input type="radio" name={`answer${q.id}`} aria-label={`Option ${i + 1} is correct`}
                 checked={q.answer_index === i} onChange={() => set({ answer_index: i })} />
          <input className="grow" aria-label={`Option ${i + 1}`} value={option}
                 onChange={(e) => set({ options: q.options.map((o, j) => (j === i ? e.target.value : o)) })} />
        </div>
      ))}
      <label>Explanation<textarea rows={2} value={q.explanation} onChange={(e) => set({ explanation: e.target.value })} /></label>
      <div className="row">
        <select aria-label="Difficulty" value={q.difficulty} onChange={(e) => set({ difficulty: e.target.value })}>
          {DIFFICULTIES.map((d) => <option key={d}>{d}</option>)}
        </select>
        <button type="button" onClick={() => save('approved')}>Approve</button>
        <button type="button" className="secondary" onClick={() => save(q.status)}>Save</button>
        <button type="button" className="link" onClick={() => save('rejected')}>Reject</button>
        {message.saved && <span className="ok" role="status">Saved.</span>}
      </div>
      {message.error && <p className="error" role="alert">{message.error}</p>}
    </fieldset>
  )
}

export default function Review() {
  const [skills, setSkills] = useState([])
  const [status, setStatus] = useState('pending')
  const [skill, setSkill] = useState('')
  const [questions, setQuestions] = useState(null)
  const [gen, setGen] = useState({ skill: '', difficulty: 'easy', count: 5 })
  const [busy, setBusy] = useState(false)
  const [version, setVersion] = useState(0) // bump to reload the list
  const [error, setError] = useState('')

  useEffect(() => {
    api('/skills').then((s) => {
      setSkills(s)
      setGen((g) => ({ ...g, skill: g.skill || s[0].id }))
    }).catch((err) => setError(err.message))
  }, [])

  useEffect(() => {
    let stale = false
    setQuestions(null)
    api(`/admin/questions?${new URLSearchParams({ status, skill })}`)
      .then((q) => { if (!stale) setQuestions(q) })
      .catch((err) => setError(err.message))
    return () => { stale = true }
  }, [status, skill, version])

  async function generate(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api('/admin/questions/generate', { method: 'POST', body: gen })
      setStatus('pending')
      setSkill(gen.skill)
      setVersion((v) => v + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const names = Object.fromEntries(skills.map((s) => [s.id, s.name]))
  const options = skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)

  return (
    <section className="card">
      <h1>Question review</h1>
      <form className="row wrap" onSubmit={generate}>
        <select aria-label="Skill to generate for" value={gen.skill} onChange={(e) => setGen({ ...gen, skill: e.target.value })}>
          {options}
        </select>
        <select aria-label="Difficulty to generate" value={gen.difficulty} onChange={(e) => setGen({ ...gen, difficulty: e.target.value })}>
          {DIFFICULTIES.map((d) => <option key={d}>{d}</option>)}
        </select>
        <input type="number" aria-label="How many" min={1} max={10} required value={gen.count}
               onChange={(e) => setGen({ ...gen, count: Number(e.target.value) })} />
        <button disabled={busy || !gen.skill}>{busy ? 'Generating…' : 'Generate drafts'}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}

      <div className="row wrap">
        <select aria-label="Show status" value={status} onChange={(e) => setStatus(e.target.value)}>
          {STATUSES.map((s) => <option key={s}>{s}</option>)}
        </select>
        <select aria-label="Show skill" value={skill} onChange={(e) => setSkill(e.target.value)}>
          <option value="">All skills</option>
          {options}
        </select>
      </div>
      {!questions ? <p>Loading…</p> : questions.length === 0 ? <p className="muted">No {status} questions.</p>
        : questions.map((q) => (
          <Question key={q.id} initial={q} name={names[q.skill] ?? q.skill} />
        ))}
    </section>
  )
}
