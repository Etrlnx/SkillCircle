import { useCallback, useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'

// The admin's view (M10): reports, unsettled sessions, users, skills, and the way to question review.
const RESOLUTIONS = {
  completed: 'It took place',
  no_show_learner: 'The learner did not attend',
  no_show_teacher: 'The teacher did not attend',
  no_show_both: 'Neither attended',
  cancelled: 'Cancel it',
}
const NEW_SKILL = { id: '', name: '', domain: '', difficulty: 0.5, prereqs: [] }

function Unsettled({ session: s, name, onDone }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [outcome, setOutcome] = useState('')
  const said = (confirmed, who) => (confirmed
    ? t('{name} has answered: “{answer}”', { name: who, answer: t(RESOLUTIONS[s.status]) })
    : t('{name} has not answered', { name: who }))

  return (
    <li className="session">
      <strong>{name}</strong> · {t('{name} teaches {learner}', { name: s.teacher, learner: s.learner })}
      <br />
      {new Date(s.starts_at).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })} · {t('{hours} h', { hours: s.hours })}
      <br />
      <span className="muted">{said(s.learner_confirmed, s.learner)} · {said(s.teacher_confirmed, s.teacher)}</span>
      <div className="row">
        <select aria-label={t('What happened?')} value={outcome} onChange={(e) => setOutcome(e.target.value)}>
          <option value="">{t('What happened?')}</option>
          {Object.entries(RESOLUTIONS).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
        </select>
        <button type="button" disabled={!outcome} onClick={() => onDone(`/admin/sessions/${s.id}/resolve`, { outcome })}>
          {t('Resolve')}
        </button>
      </div>
    </li>
  )
}

export default function Admin() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [skill, setSkill] = useState(NEW_SKILL)
  const [error, setError] = useState('')

  const load = useCallback(
    () => Promise.all([api('/admin/reports'), api('/admin/sessions'), api('/admin/users'), api('/skills')])
      .then(([reports, sessions, users, skills]) => setData({ reports, sessions, users, skills }))
      .catch((err) => setError(err.message)),
    [],
  )
  useEffect(() => { load() }, [load])

  async function send(path, body, done) {
    setError('')
    try {
      await api(path, { method: 'POST', body })
      done?.()
    } catch (err) {
      setError(err.message)
    }
    await load()
  }

  if (!data) return error ? <p className="error">{t(error)}</p> : <p>{t('Loading…')}</p>

  const names = Object.fromEntries(data.skills.map((s) => [s.id, s.name]))
  const set = (key) => (e) => setSkill({ ...skill, [key]: e.target.value })

  function addSkill(e) {
    e.preventDefault()
    send('/admin/skills', { ...skill, difficulty: Number(skill.difficulty) }, () => setSkill(NEW_SKILL))
  }

  return (
    <section className="card">
      <h1>{t('Admin')}</h1>
      <p><Link to="/review">{t('Question review')}</Link></p>
      {error && <p className="error" role="alert">{t(error)}</p>}

      <h2>{t('Reports')}</h2>
      {data.reports.length === 0 && <p className="muted">{t('No reports.')}</p>}
      <ul className="list">
        {data.reports.map((r) => (
          <li key={r.id} className="session">
            {t('{name} reported {other}', { name: r.reporter, other: r.reported })}
            <span className="muted"> · {new Date(r.at).toLocaleDateString(locale)}</span>
            <p className="prompt">{r.reason}</p>
            {r.status === 'open'
              ? <button type="button" className="secondary" onClick={() => send(`/admin/reports/${r.id}/resolve`)}>{t('Mark resolved')}</button>
              : <span className="ok">{t('Resolved')}</span>}
          </li>
        ))}
      </ul>

      <h2>{t('Unsettled sessions')}</h2>
      {data.sessions.length === 0 && <p className="muted">{t('Nothing waiting.')}</p>}
      <ul className="list">
        {data.sessions.map((s) => <Unsettled key={s.id} session={s} name={names[s.skill] ?? s.skill} onDone={send} />)}
      </ul>

      <h2>{t('Users')}</h2>
      <ul className="list">
        {data.users.map((u) => (
          <li key={u.id} className="session">
            <strong>{u.name}</strong> <span className="muted">{u.email}</span>
            {u.role === 'admin' && ` (${t('admin')})`}
            {u.reports > 0 && <span className="warn"> · {t('reports: {count}', { count: u.reports })}</span>}
          </li>
        ))}
      </ul>

      <h2>{t('Skills')}</h2>
      <details>
        <summary>{t('{count} skills', { count: data.skills.length })}</summary>
        <ul>
          {data.skills.map((s) => (
            <li key={s.id}>
              {s.name} <span className="muted">· {s.domain}{s.prereqs.length > 0 && ` · ← ${s.prereqs.map((p) => names[p] ?? p).join(', ')}`}</span>
            </li>
          ))}
        </ul>
      </details>
      <form onSubmit={addSkill}>
        <h3>{t('Add a skill')}</h3>
        <label>{t('Id (like data_cleaning)')}<input value={skill.id} onChange={set('id')} required maxLength={50} pattern="[a-z0-9_]+" /></label>
        <label>{t('Name')}<input value={skill.name} onChange={set('name')} required maxLength={100} /></label>
        <label>{t('Domain')}<input value={skill.domain} onChange={set('domain')} required maxLength={50} list="domains" /></label>
        <datalist id="domains">{[...new Set(data.skills.map((s) => s.domain))].map((d) => <option key={d} value={d} />)}</datalist>
        <label>
          {t('Difficulty (0 to 1)')}
          <input type="number" min="0" max="1" step="0.05" value={skill.difficulty} onChange={set('difficulty')} required />
        </label>
        <label>
          {t('Prerequisites')}
          <select multiple size={6} value={skill.prereqs}
                  onChange={(e) => setSkill({ ...skill, prereqs: [...e.target.selectedOptions].map((o) => o.value) })}>
            {data.skills.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <button>{t('Add skill')}</button>
      </form>
    </section>
  )
}
