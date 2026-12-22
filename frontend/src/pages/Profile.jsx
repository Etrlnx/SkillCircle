import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'

const LANGUAGES = [['hindi', 'Hindi'], ['english', 'English'], ['tamil', 'Tamil']]
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const SLOTS = ['Morning', 'Afternoon', 'Evening']
const TARGETS = { 3: 'Comfortable', 4: 'Confident', 5: 'Expert' }

// One list of skill rows (to teach or to learn), each a skill plus a level.
function SkillRows({ title, rows, setRows, skills, levelKey, levels, exclude, needQuiz }) {
  const used = new Set([...rows.map((r) => r.skill), ...exclude])
  const free = skills.filter((s) => !used.has(s.id))
  const update = (i, patch) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  return (
    <fieldset>
      <legend>{title}</legend>
      {rows.map((row, i) => (
        <div className="row" key={row.skill}>
          <select aria-label="Skill" value={row.skill} onChange={(e) => update(i, { skill: e.target.value })}>
            {skills.filter((s) => s.id === row.skill || !used.has(s.id)).map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
          <select aria-label="Level" value={row[levelKey]} onChange={(e) => update(i, { [levelKey]: Number(e.target.value) })}>
            {Object.entries(levels).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          {needQuiz.includes(row.skill) && <Link to={`/quiz/placement?skill=${row.skill}`}>Take quiz</Link>}
          <button type="button" className="link" onClick={() => setRows(rows.filter((_, j) => j !== i))}>Remove</button>
        </div>
      ))}
      {free.length > 0 && (
        <button type="button" className="secondary"
                onClick={() => setRows([...rows, { skill: free[0].id, [levelKey]: Number(Object.keys(levels)[0]) }])}>
          Add skill
        </button>
      )}
    </fieldset>
  )
}

export default function Profile() {
  const { user, setUser } = useAuth()
  const [skills, setSkills] = useState([])
  const [form, setForm] = useState(null)
  const [status, setStatus] = useState({})
  const [needQuiz, setNeedQuiz] = useState([])

  useEffect(() => {
    Promise.all([api('/profile'), api('/skills')]).then(([p, s]) => {
      setSkills(s)
      setNeedQuiz(p.placement_needed)
      setForm({
        name: p.name,
        education_level: p.education_level,
        spoken: new Set(p.languages.map((l) => l.language)),
        preferred: p.languages.find((l) => l.preferred)?.language ?? '',
        availability: new Set(p.availability.map(([d, s]) => `${d}-${s}`)),
        offered: p.offered,
        goals: p.goals,
      })
    }).catch((err) => setStatus({ error: err.message }))
  }, [])

  if (!form) return status.error ? <p className="error">{status.error}</p> : <p>Loading…</p>

  const set = (patch) => setForm({ ...form, ...patch })
  const toggle = (setName, key) => {
    const next = new Set(form[setName])
    next.has(key) ? next.delete(key) : next.add(key)
    set({ [setName]: next })
  }

  async function save(e) {
    e.preventDefault()
    setStatus({})
    try {
      await api('/profile', {
        method: 'PUT',
        body: {
          name: form.name,
          education_level: form.education_level,
          languages: [...form.spoken].map((language) => ({ language, preferred: language === form.preferred })),
          availability: [...form.availability].map((k) => k.split('-').map(Number)),
        },
      })
      const p = await api('/profile/skills', { method: 'PUT', body: { offered: form.offered, goals: form.goals } })
      setNeedQuiz(p.placement_needed)
      setUser({ ...user, name: form.name })
      setStatus({ saved: true })
    } catch (err) {
      setStatus({ error: err.message })
    }
  }

  const levels = { 1: '1 Beginner', 2: '2', 3: '3', 4: '4', 5: '5 Expert' }

  return (
    <form className="card" onSubmit={save}>
      <h1>Your profile</h1>
      <label>Name<input value={form.name} onChange={(e) => set({ name: e.target.value })} required maxLength={100} /></label>
      <label>
        Education level
        <input value={form.education_level} placeholder="e.g. B.Tech CSE, year 2" maxLength={100}
               onChange={(e) => set({ education_level: e.target.value })} />
      </label>

      <fieldset>
        <legend>Languages</legend>
        {LANGUAGES.map(([code, label]) => (
          <div className="row" key={code}>
            <label className="check">
              <input type="checkbox" checked={form.spoken.has(code)}
                     onChange={() => {
                       const spoken = new Set(form.spoken)
                       spoken.has(code) ? spoken.delete(code) : spoken.add(code)
                       set({ spoken, preferred: spoken.has(form.preferred) ? form.preferred : '' })
                     }} />
              {label}
            </label>
            <label className="check">
              <input type="radio" name="preferred" disabled={!form.spoken.has(code)} checked={form.preferred === code}
                     onChange={() => set({ preferred: code })} />
              Preferred
            </label>
          </div>
        ))}
      </fieldset>

      <fieldset>
        <legend>When are you free?</legend>
        <table className="grid">
          <thead><tr><th></th>{DAYS.map((d) => <th key={d} scope="col">{d}</th>)}</tr></thead>
          <tbody>
            {SLOTS.map((slot, s) => (
              <tr key={slot}>
                <th scope="row">{slot}</th>
                {DAYS.map((day, d) => (
                  <td key={day}>
                    <input type="checkbox" aria-label={`${day} ${slot}`} checked={form.availability.has(`${d}-${s}`)}
                           onChange={() => toggle('availability', `${d}-${s}`)} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </fieldset>

      <SkillRows title="Skills I can teach" rows={form.offered} setRows={(offered) => set({ offered })}
                 skills={skills} levelKey="reported_level" levels={levels} exclude={form.goals.map((g) => g.skill)}
                 needQuiz={form.offered.map((o) => o.skill)} />
      <p className="muted">
        You can only teach a skill at 85% mastery: take its quiz (prerequisites first) before adding it here.{' '}
        <Link to="/skills">Open the skill tree</Link>
      </p>
      <SkillRows title="Skills I want to learn" rows={form.goals} setRows={(goals) => set({ goals })}
                 skills={skills} levelKey="target_level" levels={TARGETS} exclude={form.offered.map((o) => o.skill)}
                 needQuiz={needQuiz} />

      {status.error && <p className="error" role="alert">{status.error}</p>}
      {status.saved && <p className="ok" role="status">Saved.</p>}
      <button>Save profile</button>
    </form>
  )
}
