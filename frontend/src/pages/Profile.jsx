import { Fragment, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { LANGUAGES, useT } from '../i18n.js'
import Verify from '../Verify.jsx'

export const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
// The hours of a day, which runs from 04:00 to 04:00: a period's hours are the clock hour each starts.
export const PERIODS = [
  { name: 'Morning', hours: [4, 5, 6, 7, 8, 9, 10, 11] },
  { name: 'Noon', hours: [12, 13, 14, 15] },
  { name: 'Evening', hours: [16, 17, 18, 19, 20, 21, 22, 23, 0, 1, 2, 3] },
]
export const NEXT_DAY_BEFORE = 4 // hours under this are early the next calendar day
// 9.5 is "9:30 AM"
export const clock = (hour) => {
  const h = Math.floor(hour) % 24
  return `${h % 12 || 12}:${hour % 1 ? '30' : '00'} ${h < 12 ? 'AM' : 'PM'}`
}

// Within a day, times are counted from 4 (04:00) to 28 (04:00 the next morning), so a night stays in one piece.
const DAY_START = NEXT_DAY_BEFORE
const DAY_END = DAY_START + 24
const HALF = 0.5

// [from, to] for each unbroken run of half-hour slots, given as the clock hours they start at
export function rangesOf(halves) {
  const at = [...new Set(halves.map((h) => (h < DAY_START ? h + 24 : h)))].sort((a, b) => a - b)
  return at.filter((h) => !at.includes(h - HALF)).map((from) => {
    let to = from
    while (at.includes(to)) to += HALF
    return [from, to]
  })
}

// The saved free hours, [day, start] pairs, as each day's list of [from, to]; overlapping ones are joined.
export const daysOf = (slots) => DAYS.map((_, d) => rangesOf(
  slots.filter(([day]) => day === d).flatMap(([, h]) => [h, (h + HALF) % 24])))

// And back: every free hour that starts in a range, each once.
export function slotsOf(days) {
  const keys = new Set()
  days.forEach((ranges, d) => ranges.forEach(([from, to]) => {
    for (let h = from; h <= to - 1; h += HALF) keys.add(`${d}-${h % 24}`)
  }))
  return [...keys].map((k) => k.split('-').map(Number))
}

// Pick a day, then set its free times with two sliders each. `free` holds each day's list of [from, to].
function FreeHours({ free, setFree }) {
  const t = useT()
  const [day, setDay] = useState(0)
  const ranges = free[day]
  const change = (next) => setFree(free.map((x, d) => (d === day ? next : x)))
  const move = (i, range) => change(ranges.map((r, j) => (j === i ? range : r)))
  const said = (h) => clock(h) + (h >= 24 ? ` (${t(DAYS[(day + 1) % 7])})` : '')
  const overlap = ranges.some(([from, to], i) => ranges.some(([a, b], j) => i < j && from < b && a < to))

  function add() {
    const from = Math.min(ranges.length ? Math.max(...ranges.map(([, to]) => to)) : 9, DAY_END - 1)
    change([...ranges, [from, from + 1]])
  }

  const slider = (label, value, min, onChange) => (
    <label className="grow">
      <span>{t(label)} <strong>{said(value)}</strong></span>
      <input type="range" min={min} max={min + 23} step={HALF} value={value} aria-label={t(label)}
             aria-valuetext={said(value)} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  )

  return (
    <>
      <div className="chips" role="group" aria-label={t('Day')}>
        {DAYS.map((name, d) => (
          <button type="button" key={name} className={d === day ? '' : 'secondary'} aria-pressed={d === day}
                  onClick={() => setDay(d)}>
            {t(name)}{free[d].length > 0 && <span className="count">{free[d].length}</span>}
          </button>
        ))}
      </div>
      {ranges.length === 0 && <p className="muted">{t('Not free on this day.')}</p>}
      {ranges.map(([from, to], i) => (
        <div className="row" key={i} role="group" aria-label={`${said(from)} – ${said(to)}`}>
          {slider('From', from, DAY_START, (h) => move(i, [h, Math.max(to, h + 1)]))}
          {slider('To', to, DAY_START + 1, (h) => move(i, [Math.min(from, h - 1), h]))}
          <button type="button" className="link" onClick={() => change(ranges.filter((_, j) => j !== i))}>{t('Remove')}</button>
        </div>
      ))}
      {overlap && <p className="muted" role="status">{t('These times overlap. They will be joined when you save.')}</p>}
      <button type="button" className="secondary" onClick={add}>{t('Add a time')}</button>
      <p className="muted">{t('Each time is at least 1 hour. A day runs from 4:00 AM to 4:00 AM the next day.')}</p>
    </>
  )
}
const TARGETS = { 3: 'Comfortable', 4: 'Confident', 5: 'Expert' }

// One list of skill rows (to teach or to learn), each a skill plus a level.
function SkillRows({ title, rows, setRows, skills, levelKey, levels, exclude, needQuiz, warnPrereqs, passed }) {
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
        const first = skill.path.filter((id) => id !== skill.id)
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
              {passed && skill.mastered && !passed.includes(row.skill) && (
                <Link to={`/quiz/teach?skill=${row.skill}`}>{t('Take teaching test')}</Link>
              )}
              <button type="button" className="link" onClick={() => setRows(rows.filter((_, j) => j !== i))}>{t('Remove')}</button>
            </div>
            {first.length > 0 && (
              /* a rule for teaching, only advice for learning */
              <div className={warnPrereqs ? 'prereq-warning' : 'prereq-warning suggestion'} role="status">
                {t(warnPrereqs ? 'Master these before you can teach {skill}:' : '{skill} builds on other skills. Try to understand or master these first:', { skill: skill.name })}
                <ol>
                  {first.map((id) => (
                    <li key={id}><Link to={`/quiz/placement?skill=${id}`}>{skills.find((s) => s.id === id).name}</Link></li>
                  ))}
                </ol>
                <Link className="btn secondary" to="/skills">{t('See skill tree')}</Link>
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

// Deleting the account for good. The password is asked again, as the page may have been left open.
function DeleteAccount() {
  const t = useT()
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function remove(e) {
    e.preventDefault()
    if (!window.confirm(t('Delete your account for good? This can’t be undone.'))) return
    setError('')
    setBusy(true)
    try {
      await api('/auth/delete', { method: 'POST', body: { password } })
      location.assign('/') // a full load, as for logging out
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <section className="card">
      <h2>{t('Delete account')}</h2>
      <p>{t('Your profile, quiz results, study plans and notifications are deleted. Requests, swaps and upcoming sessions are cancelled, and any credits you have left are lost.')}</p>
      <p className="muted">
        {t('Past sessions stay in the other person’s history as “Deleted user”.')}{' '}
        <Link to="/privacy">{t('What we store and who sees it')}</Link>
      </p>
      <form onSubmit={remove}>
        <label>
          {t('Your password')}
          <input type="password" value={password} required autoComplete="current-password"
                 onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p className="error" role="alert">{t(error)}</p>}
        <button className="danger" disabled={busy}>{t('Delete my account')}</button>
      </form>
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
  const [passed, setPassed] = useState([])
  const [streak, setStreak] = useState(0)

  useEffect(() => {
    Promise.all([api('/profile'), api('/skill-tree'), api('/dashboard')]).then(([p, tree, me]) => {
      setSkills(tree.nodes)
      setStreak(me.streak)
      setNeedQuiz(p.placement_needed)
      setPassed(p.teaching_passed)
      setForm({
        name: p.name,
        education_level: p.education_level,
        show_streak: p.show_streak,
        teacher: p.teacher, // null for students
        spoken: new Set(p.languages.map((l) => l.language)),
        availability: daysOf(p.availability),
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
      const saved = await api('/profile', {
        method: 'PUT',
        body: {
          name: form.name,
          education_level: form.education_level,
          show_streak: form.show_streak,
          teacher: form.teacher,
          languages: [...form.spoken].map((language) => ({ language })),
          availability: slotsOf(form.availability),
        },
      })
      const p = await api('/profile/skills', { method: 'PUT', body: { offered: form.offered, goals: form.goals } })
      setForm((f) => ({ ...f, availability: daysOf(saved.availability) })) // overlapping times come back joined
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
    <Verify />
    <form className="card" onSubmit={save}>
      <label>{t('Name')}<input value={form.name} onChange={(e) => set({ name: e.target.value })} required maxLength={100} /></label>
      {form.teacher ? (
        <fieldset>
          <legend>{t('Teacher account')}</legend>
          <label>
            {t('Qualification')}
            <input value={form.teacher.qualification} required maxLength={100} placeholder={t('e.g. M.Tech, PhD')}
                   onChange={(e) => set({ teacher: { ...form.teacher, qualification: e.target.value } })} />
          </label>
          <label>
            {t('College or institution')}
            <input value={form.teacher.institution} maxLength={100}
                   onChange={(e) => set({ teacher: { ...form.teacher, institution: e.target.value } })} />
          </label>
          <p className="muted">{t('Your price level is {level} of 3. An admin sets it.', { level: form.teacher.level })}</p>
          <label className="check">
            <input type="checkbox" checked={form.teacher.offers_discount}
                   onChange={(e) => set({ teacher: { ...form.teacher, offers_discount: e.target.checked } })} />
            {t('Give the prerequisite discount to students who have mastered every prerequisite')}
          </label>
        </fieldset>
      ) : (
        <label>
          {t('Education level')}
          <input value={form.education_level} placeholder={t('e.g. B.Tech CSE, year 2')} maxLength={100}
                 onChange={(e) => set({ education_level: e.target.value })} />
        </label>
      )}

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
        <p className="muted">{t('Times are India time (IST).')}</p>
        <FreeHours free={form.availability} setFree={(availability) => set({ availability })} />
      </fieldset>

      <SkillRows title="Skills I can teach" rows={form.offered} setRows={(offered) => set({ offered })}
                 skills={skills} levelKey="reported_level" levels={levels} exclude={form.goals.map((g) => g.skill)}
                 needQuiz={form.offered.map((o) => o.skill).filter((id) => !skills.find((s) => s.id === id).mastered)}
                 passed={passed} warnPrereqs />
      <p className="muted">
        {t('To teach a skill, reach 85% mastery in its quiz (prerequisites first), then pass its teaching test. Skills without a passed test get no new requests.')}{' '}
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
    <DeleteAccount />
    </>
  )
}
