import { Fragment, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { LANGUAGES, useT } from '../i18n.js'

export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
export const SLOTS = ['Morning', 'Afternoon', 'Evening']
const TARGETS = { 3: 'Comfortable', 4: 'Confident', 5: 'Expert' }

// One list of skill rows (to teach or to learn), each a skill plus a level.
function SkillRows({ title, rows, setRows, skills, levelKey, levels, exclude, needQuiz, warnPrereqs }) {
  const t = useT()
  const used = new Set([...rows.map((r) => r.skill), ...exclude])
  const free = skills.filter((s) => !used.has(s.id))
  const update = (i, patch) => setRows(rows.map((r, j) => (j === i ? { ...r, ...patch } : r)))
  return (
    <fieldset>
      <legend>{t(title)}</legend>
      {rows.map((row, i) => {
        const skill = skills.find((s) => s.id === row.skill)
        // path: every unmastered skill up to this one, prerequisites first
        const first = warnPrereqs ? skill.path.filter((id) => id !== skill.id) : []
        return (
          <Fragment key={row.skill}>
            <div className="row">
              <select aria-label={t('Skill')} value={row.skill} onChange={(e) => update(i, { skill: e.target.value })}>
                {skills.filter((s) => s.id === row.skill || !used.has(s.id)).map((s) => (
                  <option key={s.id} value={s.id}>{s.name}</option>
                ))}
              </select>
              <select aria-label={t('Level')} value={row[levelKey]} onChange={(e) => update(i, { [levelKey]: Number(e.target.value) })}>
                {Object.entries(levels).map(([v, label]) => <option key={v} value={v}>{t(label)}</option>)}
              </select>
              {needQuiz.includes(row.skill) && <Link to={`/quiz/placement?skill=${row.skill}`}>{t('Take quiz')}</Link>}
              <button type="button" className="link" onClick={() => setRows(rows.filter((_, j) => j !== i))}>{t('Remove')}</button>
            </div>
            {first.length > 0 && (
              <div className="prereq-warning" role="status">
                {t('Master these before you can teach {skill}:', { skill: skill.name })}
                <ol>
                  {first.map((id) => (
                    <li key={id}><Link to={`/quiz/placement?skill=${id}`}>{skills.find((s) => s.id === id).name}</Link></li>
                  ))}
                </ol>
              </div>
            )}
          </Fragment>
        )
      })}
      {free.length > 0 && (
        <button type="button" className="secondary"
                onClick={() => setRows([...rows, { skill: free[0].id, [levelKey]: Number(Object.keys(levels)[0]) }])}>
          {t('Add skill')}
        </button>
      )}
    </fieldset>
  )
}

// People you blocked, with the way back.
function Blocked() {
  const t = useT()
  const [people, setPeople] = useState([])
  const [error, setError] = useState('')
  const load = () => api('/blocks').then(setPeople).catch((err) => setError(err.message))
  useEffect(() => { load() }, [])

  async function unblock(id) {
    try {
      await api(`/blocks/${id}`, { method: 'DELETE' })
    } catch (err) {
      setError(err.message)
    }
    load()
  }

  if (people.length === 0 && !error) return null
  return (
    <section className="card">
      <h2>{t('Blocked people')}</h2>
      {error && <p className="error" role="alert">{t(error)}</p>}
      <ul className="list">
        {people.map((p) => (
          <li key={p.user_id} className="row">
            <span className="grow">{p.name}</span>
            <button type="button" className="secondary" onClick={() => unblock(p.user_id)}>{t('Unblock')}</button>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default function Profile() {
  const t = useT()
  const { user, setUser } = useAuth()
  const [skills, setSkills] = useState([])
  const [form, setForm] = useState(null)
  const [status, setStatus] = useState({})
  const [needQuiz, setNeedQuiz] = useState([])
  const [streak, setStreak] = useState(0)

  useEffect(() => {
    Promise.all([api('/profile'), api('/skill-tree'), api('/dashboard')]).then(([p, tree, me]) => {
      setSkills(tree.nodes)
      setStreak(me.streak)
      setNeedQuiz(p.placement_needed)
      setForm({
        name: p.name,
        education_level: p.education_level,
        show_streak: p.show_streak,
        spoken: new Set(p.languages.map((l) => l.language)),
        availability: new Set(p.availability.map(([d, s]) => `${d}-${s}`)),
        offered: p.offered,
        goals: p.goals,
      })
    }).catch((err) => setStatus({ error: err.message }))
  }, [])

  if (!form) return status.error ? <p className="error">{t(status.error)}</p> : <p>{t('Loading…')}</p>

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
          show_streak: form.show_streak,
          languages: [...form.spoken].map((language) => ({ language })),
          availability: [...form.availability].map((k) => k.split('-').map(Number)),
        },
      })
      const p = await api('/profile/skills', { method: 'PUT', body: { offered: form.offered, goals: form.goals } })
      setNeedQuiz(p.placement_needed)
      setUser({ ...user, name: form.name, languages: [...form.spoken] })
      setStatus({ saved: true })
    } catch (err) {
      setStatus({ error: err.message })
    }
  }

  const levels = { 1: '1 Beginner', 2: '2', 3: '3', 4: '4', 5: '5 Expert' }

  return (
    <>
    <form className="card" onSubmit={save}>
      <h1>{t('Your profile')}</h1>
      <label>{t('Name')}<input value={form.name} onChange={(e) => set({ name: e.target.value })} required maxLength={100} /></label>
      <label>
        {t('Education level')}
        <input value={form.education_level} placeholder={t('e.g. B.Tech CSE, year 2')} maxLength={100}
               onChange={(e) => set({ education_level: e.target.value })} />
      </label>

      <fieldset>
        <legend>{t('Streak')}</legend>
        <p className="streak">🔥 {t('{count}-week streak', { count: streak })}</p>
        <label className="check">
          <input type="checkbox" checked={form.show_streak} onChange={(e) => set({ show_streak: e.target.checked })} />
          {t('Show my streak to others')}
        </label>
      </fieldset>

      <fieldset>
        <legend>{t('Languages')}</legend>
        {Object.entries(LANGUAGES).map(([code, label]) => (
          <label className="check option" key={code}>
            <input type="checkbox" checked={form.spoken.has(code)} onChange={() => toggle('spoken', code)} />
            {label}
          </label>
        ))}
      </fieldset>

      <fieldset>
        <legend>{t('When are you free?')}</legend>
        <table className="grid">
          <thead><tr><th></th>{SLOTS.map((slot) => <th key={slot} scope="col">{t(slot)}</th>)}</tr></thead>
          <tbody>
            {DAYS.map((day, d) => (
              <tr key={day}>
                <th scope="row">{t(day)}</th>
                {SLOTS.map((slot, s) => (
                  <td key={slot}>
                    <input type="checkbox" aria-label={`${t(day)} ${t(slot)}`} checked={form.availability.has(`${d}-${s}`)}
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
                 needQuiz={form.offered.map((o) => o.skill)} warnPrereqs />
      <p className="muted">
        {t('You can only teach a skill at 85% mastery: take its quiz (prerequisites first) before adding it here.')}{' '}
        <Link to="/skills">{t('Open the skill tree')}</Link>
      </p>
      <SkillRows title="Skills I want to learn" rows={form.goals} setRows={(goals) => set({ goals })}
                 skills={skills} levelKey="target_level" levels={TARGETS} exclude={form.offered.map((o) => o.skill)}
                 needQuiz={needQuiz} />

      {status.error && <p className="error" role="alert">{t(status.error)}</p>}
      {status.saved && <p className="ok" role="status">{t('Saved.')}</p>}
      <button>{t('Save profile')}</button>
    </form>
    <Blocked />
    </>
  )
}
