import { useCallback, useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, CAMPUS_ZONE } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'
import { CATEGORIES } from '../Safety.jsx'

// The admin's view (M10): help tickets, unsettled sessions, users, skills, and the way to question review.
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
  const said = (answer, who) => (answer
    ? t('{name} has answered: “{answer}”', { name: who, answer: t(RESOLUTIONS[answer]) })
    : t('{name} has not answered', { name: who }))

  return (
    <li className="session">
      <strong>{name}</strong> · {t('{name} teaches {learner}', { name: s.teacher, learner: s.learner })}
      <br />
      {new Date(s.starts_at).toLocaleString(locale, { timeZone: CAMPUS_ZONE, dateStyle: 'medium', timeStyle: 'short' })} · {t('{hours} h', { hours: s.hours })}
      <br />
      <span className="muted">{said(s.learner_answer, s.learner)} · {said(s.teacher_answer, s.teacher)}</span>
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

// An open ticket closes only with a written reply.
function Reply({ id, aboutSession, onDone }) {
  const t = useT()
  const [reply, setReply] = useState('')
  const [decision, setDecision] = useState('')
  return (
    <form onSubmit={(e) => { e.preventDefault(); onDone(`/admin/reports/${id}/resolve`, { reply, decision: decision || undefined }) }}>
      {aboutSession && (
        <select aria-label={t("The learner's topic")} value={decision} onChange={(e) => setDecision(e.target.value)}>
          <option value="">{t('Leave the warnings as they are')}</option>
          <option value="block">{t('Block this topic for the learner')}</option>
          <option value="clear">{t("Clear the learner's warnings")}</option>
        </select>
      )}
      <label>{t('Your reply')}<textarea rows={2} maxLength={1000} required value={reply} onChange={(e) => setReply(e.target.value)} /></label>
      <button className="secondary">{t('Reply and resolve')}</button>
    </form>
  )
}

const PRIORITIES = { urgent: 'Urgent', high: 'High', medium: 'Medium', low: 'Low' }

// The queue: the most urgent open ticket first (the server sorts).
function Ticket({ ticket: r, onDone }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]

  function refund() {
    const question = 'Refund this session? The learner gets the credits back and the teacher loses what they earned. This cannot be undone.'
    if (window.confirm(t(question))) onDone(`/admin/reports/${r.id}/refund`)
  }

  return (
    <li className="session">
      <strong>{t(CATEGORIES[r.category])}</strong> ·{' '}
      {r.reported ? t('{name} reported {other}', { name: r.reporter, other: r.reported }) : r.reporter}
      <span className="muted"> · {new Date(r.at).toLocaleDateString(locale)}</span>
      {r.session_id && <span className="muted"> · {t('Session {id}', { id: r.session_id })}</span>}
      <p className="prompt">{r.reason}</p>
      {r.block_advised && <p className="warn">{t('The teacher recommends blocking this topic.')}</p>}
      <div className="row">
        {r.status === 'open' && (
          <select aria-label={t('Priority')} value={r.priority}
                  onChange={(e) => onDone(`/admin/reports/${r.id}/priority`, { priority: e.target.value })}>
            {Object.entries(PRIORITIES).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
          </select>
        )}
        {r.refund === 'open' && <button type="button" className="secondary" onClick={refund}>{t('Refund credits')}</button>}
        {r.refund === 'done' && <span className="ok">{t('Credits refunded')}</span>}
      </div>
      {r.status === 'open'
        ? <Reply id={r.id} aboutSession={!!r.session_id} onDone={onDone} />
        : <p><span className="ok">{t('Resolved')}</span> {r.reply}</p>}
    </li>
  )
}

const BANDS = { basic: 'Basic courses', intermediate: 'Intermediate courses', advanced: 'Advanced courses' }

// Price per hour = rate for the teacher's level x multiplier for the course, up to the cap (core/pricing.py).
function Pricing() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [form, setForm] = useState(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const show = (next) => { setData(next); setForm(next.settings) }
  useEffect(() => { api('/admin/pricing').then(show).catch((err) => setError(err.message)) }, [])

  async function put(path, body) {
    setError('')
    setSaved(false)
    try {
      show(await api(path, { method: 'PUT', body }))
      setSaved(true)
    } catch (err) {
      setError(err.message)
    }
  }

  if (!form) return error ? <p className="error" role="alert">{t(error)}</p> : <p>{t('Loading…')}</p>

  const set = (patch) => { setSaved(false); setForm({ ...form, ...patch }) }
  const field = (label, value, change, step = 1) => (
    <label key={label}>
      {label}
      <input type="number" min="0" step={step} required value={value}
             onChange={(e) => change(e.target.value === '' ? '' : Number(e.target.value))} />
    </label>
  )

  return (
    <>
      <h2>{t('Pricing')}</h2>
      <p className="muted">{t('Only teacher accounts have a price, in credits. New rates apply to new bookings.')}</p>
      <form onSubmit={(e) => { e.preventDefault(); put('/admin/pricing', form) }}>
        {form.rates.map((rate, i) => field(t('Level {level} rate (credits per hour)', { level: i + 1 }), rate,
          (v) => set({ rates: form.rates.map((r, j) => (j === i ? v : r)) })))}
        {form.group_rates.map((rate, i) => field(t('Level {level} group seat (credits per hour)', { level: i + 1 }), rate,
          (v) => set({ group_rates: form.group_rates.map((r, j) => (j === i ? v : r)) })))}
        {Object.entries(BANDS).map(([band, label]) => field(t('{band}: multiplier', { band: t(label) }), form.multipliers[band],
          (v) => set({ multipliers: { ...form.multipliers, [band]: v } }), 0.05))}
        {field(t('Price cap (credits per hour)'), form.cap, (v) => set({ cap: v }))}
        <label className="check">
          <input type="checkbox" checked={form.discount_on} onChange={(e) => set({ discount_on: e.target.checked })} />
          {t('Allow the prerequisite discount')}
        </label>
        {field(t('Discount (percent)'), form.discount, (v) => set({ discount: v }))}
        <button>{t('Save prices')}</button>
        {saved && <p className="ok" role="status">{t('Saved.')}</p>}
        {error && <p className="error" role="alert">{t(error)}</p>}
      </form>

      <h3>{t('Teacher price levels')}</h3>
      {data.teachers.length === 0 && <p className="muted">{t('No teacher accounts.')}</p>}
      <ul className="list">
        {data.teachers.map((x) => (
          <li key={x.user_id} className="row">
            <span className="grow">{x.name} <span className="muted">{[x.qualification, x.institution].filter(Boolean).join(', ')}</span></span>
            <select aria-label={t('Price level for {name}', { name: x.name })} value={x.level}
                    onChange={(e) => put(`/admin/teachers/${x.user_id}/level`, { level: Number(e.target.value) })}>
              {[1, 2, 3].map((n) => <option key={n} value={n}>{t('Level {level}', { level: n })}</option>)}
            </select>
          </li>
        ))}
      </ul>

      {data.history.length > 0 && (
        <details>
          <summary>{t('Past rate changes')}</summary>
          <ul>
            {data.history.map((c) => (
              <li key={c.at}>
                {new Date(c.at).toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })} · {c.by} ·{' '}
                {c.settings.rates.join(' / ')} · ×{Object.values(c.settings.multipliers).join(' / ×')} ·{' '}
                {t('cap {cap} credits', { cap: c.settings.cap })} ·{' '}
                {c.settings.discount_on ? t('{percent}% discount', { percent: c.settings.discount }) : t('no discount')}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}

// Cash-outs waiting for the admin to send the money (outside the app) or reject them.
function Payouts() {
  const t = useT()
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  useEffect(() => { api('/shop/payouts').then(setRows).catch((err) => setError(err.message)) }, [])

  async function decide(id, paid) {
    setError('')
    try {
      setRows(await api(`/shop/payouts/${id}`, { method: 'POST', body: { paid } }))
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <>
      <h2>{t('Cash-outs to pay')}</h2>
      {error && <p className="error" role="alert">{t(error)}</p>}
      {rows.length === 0 && <p className="muted">{t('Nothing waiting.')}</p>}
      <ul className="list">
        {rows.map((x) => (
          <li key={x.id} className="session">
            <strong>{x.name}</strong> · {t('{credits} credits for ₹{rupees}', x)}
            {x.open_tickets > 0 && <p className="warn">{t('Open help tickets about this teacher: {count}', { count: x.open_tickets })}</p>}
            {x.balance < 0 && <p className="warn">{t('A refund has left this balance below zero.')}</p>}
            <p className="muted">{t('Teaching credits earned: {earned}, of which at most {bought} were bought.', { earned: x.earned, bought: x.from_bought })}</p>
            <ul className="muted">
              {x.payers.map((p) => (
                <li key={p.user_id}>
                  {t('{name}: paid {paid}, has bought {bought}, joined {date}', { name: p.name, paid: p.paid, bought: p.bought, date: p.joined })}
                  {' · '}{t(p.verified ? 'college verified' : 'not college verified')}
                </li>
              ))}
            </ul>
            <div className="row">
              <button type="button" onClick={() => decide(x.id, true)}>{t('Mark as paid')}</button>
              <button type="button" className="secondary" onClick={() => decide(x.id, false)}>{t('Reject')}</button>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

// Teachers' college ID cards waiting for a decision.
function Verifications() {
  const t = useT()
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  useEffect(() => { api('/admin/verifications').then(setRows).catch((err) => setError(err.message)) }, [])

  async function decide(id, approve) {
    setError('')
    try {
      setRows(await api(`/admin/verifications/${id}`, { method: 'POST', body: { approve } }))
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <>
      <h2>{t('ID cards to review')}</h2>
      {error && <p className="error" role="alert">{t(error)}</p>}
      {rows.length === 0 && <p className="muted">{t('Nothing waiting.')}</p>}
      <ul className="list">
        {rows.map((x) => (
          <li key={x.user_id} className="session">
            <strong>{x.name}</strong> <span className="muted">{x.institution}</span>
            <p>{t('ID number: {number}', { number: x.id_number })}</p>
            <img src={`/api/admin/verifications/${x.user_id}/image`} alt={t('ID card of {name}', { name: x.name })}
                 style={{ maxWidth: '100%' }} />
            <div className="row">
              <button type="button" onClick={() => decide(x.user_id, true)}>{t('Approve')}</button>
              <button type="button" className="secondary" onClick={() => decide(x.user_id, false)}>{t('Reject')}</button>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

// One account, with the way to keep it out and to let it back in.
function Person({ person: u, onDone }) {
  const t = useT()
  const [reason, setReason] = useState(null) // null: the form is closed
  const suspended = u.suspended !== null

  function suspend(e) {
    e.preventDefault()
    onDone(`/admin/users/${u.id}/suspend`, { reason }, () => setReason(null))
  }

  return (
    <li className="session">
      <strong>{u.name}</strong> <span className="muted">{u.email}</span>
      {u.role === 'admin' && ` (${t('admin')})`}
      {u.reports > 0 && <span className="warn"> · {t('reports: {count}', { count: u.reports })}</span>}{' '}
      {suspended ? (
        <>
          <span className="warn">{t('Suspended: {reason}', { reason: u.suspended })}</span>{' '}
          <button type="button" className="link" aria-label={t('Lift the suspension of {name}', { name: u.name })}
                  onClick={() => onDone(`/admin/users/${u.id}/unsuspend`, {})}>{t('Lift')}</button>
        </>
      ) : u.role !== 'admin' && (
        <button type="button" className="link" aria-label={t('Suspend {name}', { name: u.name })} aria-expanded={reason !== null}
                onClick={() => setReason(reason === null ? '' : null)}>{t('Suspend')}</button>
      )}
      {!suspended && reason !== null && (
        <form onSubmit={suspend}>
          <label>
            {t('Reason (they read it when they try to log in)')}
            <input value={reason} required maxLength={500} onChange={(e) => setReason(e.target.value)} />
          </label>
          <p className="muted">{t('They are logged out, and their requests, swaps and upcoming sessions are cancelled. Lifting it does not bring those back.')}</p>
          <button className="danger">{t('Suspend')}</button>
        </form>
      )}
    </li>
  )
}

export default function Admin() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [skill, setSkill] = useState(NEW_SKILL)
  const [error, setError] = useState('')
  const [provider, setProvider] = useState('')
  useEffect(() => { api('/admin/ai-provider').then((r) => setProvider(r.provider)).catch(() => {}) }, [])

  async function choose(e) {
    setError('')
    try {
      setProvider((await api('/admin/ai-provider', { method: 'PUT', body: { provider: e.target.value } })).provider)
    } catch (err) {
      setError(err.message)
    }
  }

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
      <p><Link to="/review">{t('Question review')}</Link></p>
      {error && <p className="error" role="alert">{t(error)}</p>}

      <h2>{t('AI model')}</h2>
      <select aria-label={t('AI model')} value={provider} onChange={choose}>
        <option value="ollama">{t('Local Qwen (Ollama)')}</option>
        <option value="gemini">Gemini</option>
      </select>
      <p className="muted">{t('Irrelevant data is never shared through the Gemini API. It gets only what each request needs, never names, mobile numbers, emails or ID numbers.')}</p>

      <Verifications />

      <Payouts />

      <Pricing />

      <h2>{t('Help tickets')}</h2>
      <p className="muted">{t('Most urgent first. Aim to answer within 2 days.')}</p>
      {data.reports.length === 0 && <p className="muted">{t('No tickets yet.')}</p>}
      <ul className="list">
        {data.reports.map((r) => <Ticket key={r.id} ticket={r} onDone={send} />)}
      </ul>

      <h2>{t('Unsettled sessions')}</h2>
      {data.sessions.length === 0 && <p className="muted">{t('Nothing waiting.')}</p>}
      <ul className="list">
        {data.sessions.map((s) => <Unsettled key={s.id} session={s} name={names[s.skill] ?? s.skill} onDone={send} />)}
      </ul>

      <h2>{t('Users')}</h2>
      <ul className="list">
        {data.users.map((u) => <Person key={u.id} person={u} onDone={send} />)}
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
