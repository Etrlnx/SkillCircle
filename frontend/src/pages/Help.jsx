import { useContext, useEffect, useState } from 'react'
import { api, CAMPUS_ZONE } from '../api.js'
import { useAuth } from '../App.jsx'
import { LangContext, LOCALES, useT } from '../i18n.js'
import { CATEGORIES } from '../Safety.jsx'

// Help tickets: open one about anything, and read the admins' replies.
const NEW_TICKET = { category: '', session: '', reason: '' }

export default function Help() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [form, setForm] = useState(NEW_TICKET)
  const [error, setError] = useState('')
  const [sent, setSent] = useState(false)
  const [busy, setBusy] = useState(false)

  const load = () => Promise.all([api('/reports'), api('/sessions'), api('/skills')])
    .then(([tickets, sessions, skills]) => setData({
      tickets, sessions: sessions.reverse(), names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
    }))
    .catch((err) => setError(err.message))
  useEffect(() => { load() }, [])

  const set = (key) => (e) => { setSent(false); setForm({ ...form, [key]: e.target.value }) }

  async function send(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const { category, reason, session } = form
      await api('/reports', { method: 'POST', body: { category, reason, ...(session && { session_id: Number(session) }) } })
      setForm(NEW_TICKET)
      setSent(true)
      await load()
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  if (!data) return error ? <p className="error">{t(error)}</p> : <p>{t('Loading…')}</p>

  const when = (iso) => new Date(iso).toLocaleDateString(locale, { timeZone: CAMPUS_ZONE, dateStyle: 'medium' })

  return (
    <>
      <section className="card">
        <h2>{t('Raise a ticket')}</h2>
        <form onSubmit={send}>
          <label>
            {t('What is it about?')}
            <select value={form.category} required onChange={set('category')}>
              <option value="">{t('Choose one')}</option>
              {Object.entries(CATEGORIES).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          </label>
          {data.sessions.length > 0 && (
            <label>
              {t('About a session (optional)')}
              <select value={form.session} onChange={set('session')}>
                <option value="">{t('No particular session')}</option>
                {data.sessions.map((s) => (
                  <option key={s.id} value={s.id}>
                    {data.names[s.skill] ?? s.skill} · {s.learner_id === user.id ? s.teacher : s.learner} · {when(s.starts_at)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label>
            {t('What happened?')}
            <textarea rows={4} maxLength={1000} required value={form.reason} onChange={set('reason')} />
          </label>
          {error && <p className="error" role="alert">{t(error)}</p>}
          {sent && <p className="ok" role="status">{t('Ticket sent to the admins.')}</p>}
          <button disabled={busy}>{t('Send ticket')}</button>
        </form>
      </section>

      <section className="card">
        <h2>{t('My tickets')}</h2>
        {data.tickets.length === 0 && <p className="muted">{t('No tickets yet.')}</p>}
        <ul className="list">
          {data.tickets.map((r) => (
            <li key={r.id} className="session">
              <strong>{t(CATEGORIES[r.category])}</strong>
              {r.reported && ` · ${r.reported}`}
              <span className="muted"> · {when(r.at)}</span>{' '}
              <span className={r.status === 'open' ? 'warn' : 'ok'}>
                {t(r.status === 'open' ? 'Waiting for a reply' : 'Resolved')}
              </span>
              <p className="prompt">{r.reason}</p>
              {r.refund === 'done' && <p className="ok">{t('Credits refunded')}</p>}
              {r.reply && <p className="prompt">{t('Reply: {reply}', { reply: r.reply })}</p>}
            </li>
          ))}
        </ul>
      </section>
    </>
  )
}
