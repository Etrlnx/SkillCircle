import { useCallback, useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { LangContext, LOCALES, useT } from '../i18n.js'
import Safety from '../Safety.jsx'
import { SLOTS } from './Profile.jsx'

// Booking from shared free times, confirming and reviewing (M10), for both the learner and the teacher,
// with the session quizzes and your scores as a teacher.
const DAYS_AHEAD = 14
const MODES = { online: 'Online', in_person: 'In person' }

// a gain of 0.25 is 25 percentage points
const points = (gain) => (gain > 0 ? '+' : '') + Math.round(gain * 100)
const pad = (n) => String(n).padStart(2, '0')

// wall-clock time with this browser's offset, so the server can tell which free slot it falls in
function withOffset(date) {
  const offset = -date.getTimezoneOffset()
  const size = Math.abs(offset)
  return `${date.toLocaleDateString('en-CA')}T${pad(date.getHours())}:${pad(date.getMinutes())}:00`
    + `${offset < 0 ? '-' : '+'}${pad(Math.floor(size / 60))}:${pad(size % 60)}`
}

// Every date in the next two weeks that falls on a shared slot, with the start times still to come.
function freeTimes(slots, slotHours) {
  const now = new Date()
  return Array.from({ length: DAYS_AHEAD }, (_, ahead) => {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() + ahead)
    const day = (date.getDay() + 6) % 7 // the grid starts on Monday
    return slots.filter(([d]) => d === day).map(([, slot]) => {
      const [first, end] = slotHours[slot]
      const times = Array.from({ length: (end - first) * 2 }, (_, i) =>
        new Date(date.getFullYear(), date.getMonth(), date.getDate(), first, i * 30))
      return { key: `${date.toLocaleDateString('en-CA')}-${slot}`, date, slot, times: times.filter((x) => x > now) }
    })
  }).flat().filter((x) => x.times.length > 0)
}

function Booking({ booking, names, onBooked }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [form, setForm] = useState({ who: 0, when: '', time: '', hours: 1, mode: 'online', location: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (patch) => setForm({ ...form, ...patch })

  const option = booking.options[form.who] ?? booking.options[0]
  const days = freeTimes(option.slots, booking.slot_hours)
  const day = days.find((d) => d.key === form.when) ?? days[0]
  const time = day?.times.find((x) => String(x.getTime()) === form.time) ?? day?.times[0]
  const lengths = Array.from({ length: booking.max_hours * 2 }, (_, i) => (i + 1) / 2)

  async function book(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await api('/sessions', {
        method: 'POST',
        body: {
          teacher_id: option.teacher_id, skill: option.skill, starts_at: withOffset(time),
          hours: Number(form.hours), mode: form.mode, location: form.location,
        },
      })
      set({ location: '' })
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
    onBooked()
  }

  return (
    <form onSubmit={book}>
      <label>
        {t('With')}
        <select value={form.who} onChange={(e) => set({ who: Number(e.target.value), when: '', time: '' })}>
          {booking.options.map((o, i) => (
            <option key={`${o.teacher_id}-${o.skill}`} value={i}>{o.name} · {names[o.skill] ?? o.skill}</option>
          ))}
        </select>
      </label>
      {option.blocked && <p className="warn">{t(option.blocked)}</p>}
      {!option.blocked && !day && (
        <p className="warn">
          {t('You have no free time in common with {name} in the next two weeks.', { name: option.name })}{' '}
          <Link to="/profile">{t('Change when you are free')}</Link>
        </p>
      )}
      {!option.blocked && day && (
        <>
          <label>
            {t('Day')}
            <select value={day.key} onChange={(e) => set({ when: e.target.value, time: '' })}>
              {days.map((d) => (
                <option key={d.key} value={d.key}>
                  {d.date.toLocaleDateString(locale, { weekday: 'short', day: 'numeric', month: 'short' })} · {t(SLOTS[d.slot])}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('Start time')}
            <select value={String(time.getTime())} onChange={(e) => set({ time: e.target.value })}>
              {day.times.map((x) => (
                <option key={x.getTime()} value={String(x.getTime())}>
                  {x.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' })}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('Length')}
            <select value={form.hours} onChange={(e) => set({ hours: e.target.value })}>
              {lengths.map((h) => <option key={h} value={h}>{t('{hours} h', { hours: h })}</option>)}
            </select>
          </label>
          <label>
            {t('How you will meet')}
            <select value={form.mode} onChange={(e) => set({ mode: e.target.value })}>
              {Object.entries(MODES).map(([value, label]) => <option key={value} value={value}>{t(label)}</option>)}
            </select>
          </label>
          <label>
            {t(form.mode === 'in_person' ? 'Where you will meet' : 'Meeting link (optional)')}
            <input value={form.location} maxLength={200} required={form.mode === 'in_person'}
                   onChange={(e) => set({ location: e.target.value })} />
          </label>
          <button disabled={busy}>{t('Book session')}</button>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
    </form>
  )
}

// "What happened?", with the learner's review when the session took place.
function Confirm({ session, learner, other, onDone }) {
  const t = useT()
  const theirs = learner ? session.teacher_confirmed : session.learner_confirmed
  const outcomes = {
    completed: 'It took place',
    [learner ? 'no_show_learner' : 'no_show_teacher']: "I didn't attend",
    [learner ? 'no_show_teacher' : 'no_show_learner']: "{name} didn't attend",
    no_show_both: 'Neither of us attended',
  }
  const [form, setForm] = useState({ outcome: theirs ? session.status : 'completed', rating: '', comment: '' })
  const [error, setError] = useState('')
  const set = (patch) => setForm({ ...form, ...patch })
  const review = learner && form.outcome === 'completed'

  async function save(e) {
    e.preventDefault()
    setError('')
    try {
      await api(`/sessions/${session.id}/confirm`, {
        method: 'POST',
        body: { outcome: form.outcome, ...(review && { rating: Number(form.rating), comment: form.comment }) },
      })
      onDone()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <form onSubmit={save}>
      {theirs && <p className="muted">{t('{name} has answered: “{answer}”', { name: other, answer: t(outcomes[session.status], { name: other }) })}</p>}
      <label>
        {t('What happened?')}
        <select value={form.outcome} onChange={(e) => set({ outcome: e.target.value })}>
          {Object.entries(outcomes).map(([value, label]) => <option key={value} value={value}>{t(label, { name: other })}</option>)}
        </select>
      </label>
      {review && (
        <>
          <label>
            {t('Your rating')}
            <select value={form.rating} required onChange={(e) => set({ rating: e.target.value })}>
              <option value="">{t('Choose 1 to 5')}</option>
              {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{'★'.repeat(n)} {n}/5</option>)}
            </select>
          </label>
          <label>
            {t('Comment (optional)')}
            <textarea rows={2} maxLength={1000} value={form.comment} onChange={(e) => set({ comment: e.target.value })} />
          </label>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button>{t('Confirm')}</button>
    </form>
  )
}

function Session({ session: s, names, onChange }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const { user } = useAuth()
  const [error, setError] = useState('')
  const learner = s.learner_id === user.id
  const other = learner ? s.teacher : s.learner
  const otherId = learner ? s.teacher_id : s.learner_id
  const mine = learner ? s.learner_confirmed : s.teacher_confirmed
  const start = new Date(s.starts_at)
  const end = new Date(start.getTime() + s.hours * 3600000)
  const now = new Date()
  const cancelled = s.status === 'cancelled'
  const happened = s.status === 'scheduled' || s.status === 'completed'
  const agreedBoth = s.learner_confirmed && s.teacher_confirmed
  const choosesExam = !learner && s.status === 'scheduled' && now < start

  async function setExam(on) {
    setError('')
    try {
      await api(`/sessions/${s.id}/exam`, { method: 'PUT', body: { on } })
    } catch (err) {
      setError(err.message)
    }
    onChange()
  }

  async function cancel() {
    setError('')
    try {
      await api(`/sessions/${s.id}/cancel`, { method: 'POST' })
    } catch (err) {
      setError(err.message)
    }
    onChange()
  }

  const state = cancelled ? 'Cancelled'
    : s.settled ? 'Done: credits settled'
      : agreedBoth ? 'Confirmed. Credits move only once the pre- and post-quiz are both done.'
        : mine ? 'Waiting for {name} to confirm' : null

  return (
    <li className="session">
      <strong>{names[s.skill] ?? s.skill}</strong>
      {' · '}{t(learner ? '{name} teaches you' : 'You teach {name}', { name: other })}
      <br />
      {start.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' })} · {t('{hours} h', { hours: s.hours })}
      {' · '}{t(MODES[s.mode])}{s.location && `: ${s.location}`}
      {s.swap && <span className="muted"> · {t('swap, no credits')}</span>}
      {state && <><br /><span className="muted">{t(state, { name: other })}</span></>}
      {s.review && (
        <>
          <br />
          <span className="muted">{t('Review')}: {'★'.repeat(s.review.rating)} {s.review.rating}/5</span>
          {s.review.comment && <span className="muted"> · {s.review.comment}</span>}
        </>
      )}
      {choosesExam ? (
        <label className="check">
          <input type="checkbox" checked={s.exam} disabled={s.exam_locked} onChange={(e) => setExam(e.target.checked)} />
          <span>
            {t('Exam mode for the session quizzes')}
            {s.exam_locked && <span className="muted"> · {t('locked: the pre-quiz has been opened')}</span>}
          </span>
        </label>
      ) : s.exam && happened && !s.settled && <><br /><span className="muted">{t('Exam mode is on for the quizzes.')}</span></>}
      <div className="row">
        {learner && happened && now < start && <Link to={`/quiz/pre?session=${s.id}`}>{t('Pre-quiz')}</Link>}
        {learner && happened && now >= end && !s.settled && <Link to={`/quiz/post?session=${s.id}`}>{t('Post-quiz')}</Link>}
        {s.status === 'scheduled' && now < start && (
          <button type="button" className="secondary" onClick={cancel}>{t('Cancel session')}</button>
        )}
        <Safety userId={otherId} name={other} onBlocked={onChange} />
      </div>
      {error && <p className="error" role="alert">{t(error)}</p>}
      {!cancelled && !s.settled && !mine && now >= start && (
        <Confirm session={s} learner={learner} other={other} onDone={onChange} />
      )}
    </li>
  )
}

export default function Sessions() {
  const t = useT()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(
    () => Promise.all([api('/sessions'), api('/skills'), api('/teaching-scores'), api('/booking-options'), api('/credits')])
      .then(([sessions, skills, teaching, booking, credits]) => setData({
        sessions, teaching, booking,
        balance: credits.balance - credits.committed, // what is left after the sessions already booked
        names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
      }))
      .catch((err) => setError(err.message)),
    [],
  )
  useEffect(() => { load() }, [load])

  if (error) return <p className="error">{t(error)}</p>
  if (!data) return <p>{t('Loading…')}</p>

  const over = (s) => s.status === 'cancelled' || new Date(s.starts_at).getTime() + s.hours * 3600000 <= Date.now()
  const lists = [
    ['Upcoming', data.sessions.filter((s) => !over(s))],
    ['Past', data.sessions.filter(over).reverse()],
  ]

  return (
    <section className="card">
      <h1>{t('Sessions')}</h1>
      <p className="muted">{t('Credits you can spend: {credits}. A session costs 1 per hour unless it is a swap.', { credits: data.balance })}</p>
      <h2>{t('Book a session')}</h2>
      {data.booking.options.length > 0
        ? <Booking booking={data.booking} names={data.names} onBooked={load} />
        : <p className="muted">{t('You can book once a teacher accepts your request.')} <Link to="/matches">{t('Matches')}</Link></p>}

      <p className="muted">
        {t('Take the pre-quiz before a session starts and the post-quiz after it ends. Credits move only when both are done.')}
      </p>
      {data.sessions.length === 0 && <p>{t('No sessions yet.')}</p>}
      {lists.map(([title, sessions]) => sessions.length > 0 && (
        <div key={title}>
          <h2>{t(title)}</h2>
          <ul className="list">
            {sessions.map((s) => <Session key={s.id} session={s} names={data.names} onChange={load} />)}
          </ul>
        </div>
      ))}
      {data.teaching.topics.length > 0 && (
        <>
          <h2>{t('Your teaching scores')}</h2>
          <p className="muted">{t('The average rise from pre-quiz to post-quiz score in your sessions.')}</p>
          <ul className="list">
            {data.teaching.topics.map((x) => (
              <li key={x.skill} className="row">
                <span>{data.names[x.skill] ?? x.skill}</span>
                <span>
                  {x.scored
                    ? t('{gain} points over {count} sessions', { gain: points(x.score), count: x.sessions })
                    : t('Not scored yet: {count} of {needed} sessions', { count: x.sessions, needed: data.teaching.min_sessions })}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
