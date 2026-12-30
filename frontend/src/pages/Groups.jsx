import { useContext, useEffect, useState } from 'react'
import { api, CAMPUS_ZONE } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'
import { MeetingPlace, place } from './Sessions.jsx'

// Group sessions, shown on the Sessions page: take a seat, or (teacher accounts) open a group.
const EMPTY = { skill: '', starts_at: '', hours: 1, seats: 8, mode: 'online', location: '' }

export default function Groups({ names, version, onChange }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [form, setForm] = useState(EMPTY)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (patch) => setForm({ ...form, ...patch })
  // read again whenever the page's sessions change: a seat may have been given up there
  useEffect(() => { api('/groups').then(setData).catch((err) => setError(err.message)) }, [version])

  async function send(path, body) {
    setError('')
    setBusy(true)
    try {
      setData(await api(path, { method: 'POST', body }))
      setForm(EMPTY)
      onChange()
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  function open(e) {
    e.preventDefault()
    // the time has no offset, so the server reads it as India time
    send('/groups', { ...form, skill: form.skill || data.host_skills[0].skill, hours: Number(form.hours), seats: Number(form.seats) })
  }

  if (!data) return error ? <p className="error" role="alert">{t(error)}</p> : null

  return (
    <>
      <h2>{t('Group sessions')}</h2>
      <p className="muted">
        {t('A seat costs less than one-to-one. A group with fewer than {count} students at its start is cancelled and nobody pays.', { count: data.min_seats })}
      </p>
      {error && <p className="error" role="alert">{t(error)}</p>}
      {data.groups.length === 0 && <p className="muted">{t('No group sessions are open.')}</p>}
      <ul className="list">
        {data.groups.map((x) => (
          <li key={x.id} className="session">
            <strong>{names[x.skill] ?? x.skill}</strong>
            {' · '}{x.hosting ? t('You host') : x.teacher}
            <br />
            {new Date(x.starts_at).toLocaleString(locale, { timeZone: CAMPUS_ZONE, dateStyle: 'medium', timeStyle: 'short' })} · {t('{hours} h', { hours: x.hours })}
            {' · '}{t(x.mode === 'online' ? 'Online' : 'In person')}{x.location && <>: {place(x.location)}</>}
            <br />
            <span className="muted">
              {t('{taken} of {seats} seats taken', x)} · {t('{total} credits a seat', x)}
              {x.joined && ` · ${t('You have a seat')}`}
            </span>
            {x.hosting && (
              <MeetingPlace location={x.location} mode={x.mode} path={`/groups/${x.id}/location`}
                            onChange={(groups) => { setData(groups); onChange() }} />
            )}
            {x.hosting && (
              <div className="row">
                <button type="button" className="secondary" disabled={busy} onClick={() => send(`/groups/${x.id}/cancel`)}>{t('Cancel session')}</button>
              </div>
            )}
            {!x.hosting && !x.joined && x.taken < x.seats && (
              <div className="row">
                <button type="button" disabled={busy} onClick={() => send(`/groups/${x.id}/join`)}>{t('Join for {total} credits', x)}</button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {data.host_skills.length > 0 && (
        <details>
          <summary>{t('Host a group session')}</summary>
          <form onSubmit={open}>
            <label>
              {t('Skill')}
              <select value={form.skill} onChange={(e) => set({ skill: e.target.value })}>
                {data.host_skills.map((x) => (
                  <option key={x.skill} value={x.skill}>{names[x.skill] ?? x.skill} · {t('{per_hour} credits a seat an hour', x)}</option>
                ))}
              </select>
            </label>
            <label>
              {t('Start time (India time)')}
              <input type="datetime-local" step="1800" required value={form.starts_at} onChange={(e) => set({ starts_at: e.target.value })} />
            </label>
            <label>
              {t('Length')}
              <select value={form.hours} onChange={(e) => set({ hours: e.target.value })}>
                {[0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4].map((h) => <option key={h} value={h}>{t('{hours} h', { hours: h })}</option>)}
              </select>
            </label>
            <label>
              {t('Seats')}
              <input type="number" min={data.min_seats} max={data.max_seats} required value={form.seats} onChange={(e) => set({ seats: e.target.value })} />
            </label>
            <label>
              {t('How you will meet')}
              <select value={form.mode} onChange={(e) => set({ mode: e.target.value })}>
                <option value="online">{t('Online')}</option>
                <option value="in_person">{t('In person')}</option>
              </select>
            </label>
            <label>
              {t(form.mode === 'in_person' ? 'Where you will meet' : 'Meeting link (optional)')}
              <input value={form.location} maxLength={200} required={form.mode === 'in_person'} onChange={(e) => set({ location: e.target.value })} />
            </label>
            <button disabled={busy}>{t('Open group')}</button>
          </form>
        </details>
      )}
    </>
  )
}
