import { useCallback, useContext, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, CAMPUS_ZONE, serverNow } from '../api.js'
import { useAuth } from '../App.jsx'
import { LangContext, LOCALES, useT } from '../i18n.js'
import Safety from '../Safety.jsx'
import Groups from './Groups.jsx'
import { NEXT_DAY_BEFORE, PERIODS } from './Profile.jsx'

// Booking from shared free times, confirming and reviewing (M10), for both the learner and the teacher,
// with the session quizzes and your scores as a teacher.
const DAYS_AHEAD = 14
const JOIN_EARLY = 30 * 60000
const REFRESH = 15000

// from when it can be joined until it ends
const joinableNow = (s) => {
  const now = serverNow()
  return s.status === 'scheduled' && now >= new Date(s.starts_at) - JOIN_EARLY && now < new Date(s.ends_at)
}
const MODES = { online: 'Online', in_person: 'In person' }

// a gain of 0.25 is 25 percentage points
const points = (gain) => (gain > 0 ? '+' : '') + Math.round(gain * 100)
// Free slots are campus time (IST, no daylight saving) wherever the browser is: wall(x) reads the campus
// clock through x's getUTC* methods.
const IST = 330 * 60000
const HALF_HOUR = 30 * 60000
const wall = (x) => new Date(x.getTime() + IST)

// the grid's slot a moment falls in (core/matching.py slot_of): 00:00 to 04:00 belongs to the day before
export function slotKey(x) {
  const at = wall(x)
  const day = new Date(Date.UTC(at.getUTCFullYear(), at.getUTCMonth(),
    at.getUTCDate() - (at.getUTCHours() < NEXT_DAY_BEFORE ? 1 : 0)))
  return `${(day.getUTCDay() + 6) % 7}-${at.getUTCHours() + (at.getUTCMinutes() >= 30 ? 0.5 : 0)}` // the grid starts on Monday
}

// whether every half hour a session runs into is in the shared free slots
export function fits(free, start, hours) {
  const end = start.getTime() + hours * 3600000
  for (let at = Math.floor(start.getTime() / HALF_HOUR) * HALF_HOUR; at < end; at += HALF_HOUR) {
    if (!free.has(slotKey(new Date(at)))) return false
  }
  return true
}

// whether a session runs into the hours when people may only meet online, 20:00 to 06:00
export function atNight(start, hours) {
  const from = wall(start).getUTCHours() + wall(start).getUTCMinutes() / 60
  return from < 6 || from + hours > 20
}

// Each period in the next two weeks with a shared free time still to come. Yesterday counts too: its evening
// runs into today.
export function freeTimes(free) {
  const now = serverNow()
  const today = wall(now)
  // the campus clock's h:minute, i days after yesterday
  const at = (i, h, minute = 0) => new Date(
    Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate() + i - 1, h, minute) - IST)
  return Array.from({ length: DAYS_AHEAD + 1 }, (_, i) => {
    const date = at(i, 12) // noon, so it formats as that day
    return PERIODS.map((period) => {
      const times = period.hours.flatMap((h) => [0, 30].map((minute) => at(h < NEXT_DAY_BEFORE ? i + 1 : i, h, minute)))
      return { key: `${wall(date).toISOString().slice(0, 10)}-${period.name}`, date, period: period.name,
               times: times.filter((x) => x > now && fits(free, x, 0.5)) }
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
  const free = new Set(option.slots.map(([d, h]) => `${d}-${h}`))
  const days = freeTimes(free)
  const date = (x) => x.toLocaleDateString(locale, { timeZone: CAMPUS_ZONE, weekday: 'short', day: 'numeric', month: 'short' })
  const day = days.find((d) => d.key === form.when) ?? days[0]
  const time = day?.times.find((x) => String(x.getTime()) === form.time) ?? day?.times[0]
  // only the lengths that stay inside the free hours from this start
  const lengths = Array.from({ length: booking.max_hours * 2 }, (_, i) => (i + 1) / 2)
    .filter((h) => time && fits(free, time, h))
  const hours = lengths.includes(Number(form.hours)) ? Number(form.hours) : lengths.filter((h) => h <= 1).pop()
  const night = Boolean(time) && atNight(time, hours)
  const mode = night ? 'online' : form.mode

  async function book(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await api('/sessions', {
        method: 'POST',
        body: {
          teacher_id: option.teacher_id, skill: option.skill, starts_at: time.toISOString(),
          hours, mode, location: form.location,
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
                  {date(d.date)} · {t(d.period)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t('Start time')}
            <select value={String(time.getTime())} onChange={(e) => set({ time: e.target.value })}>
              {day.times.map((x) => (
                <option key={x.getTime()} value={String(x.getTime())}>
                  {x.toLocaleTimeString(locale, { timeZone: CAMPUS_ZONE, hour: 'numeric', minute: '2-digit' })}
                  {wall(x).getUTCDate() !== wall(day.date).getUTCDate() && ` · ${date(x)}`}
                </option>
              ))}
            </select>
          </label>
          <p className="muted">{t('Times are India time (IST).')}</p>
          {wall(time).getUTCDate() !== wall(day.date).getUTCDate() && (
            <p className="warn">{t('This session is on the next day: {date}.', { date: date(time) })}</p>
          )}
          <label>
            {t('Length')}
            <select value={hours} onChange={(e) => set({ hours: e.target.value })}>
              {lengths.map((h) => <option key={h} value={h}>{t('{hours} h', { hours: h })}</option>)}
            </select>
          </label>
          <label>
            {t('How you will meet')}
            <select value={mode} onChange={(e) => set({ mode: e.target.value })}>
              {Object.entries(MODES).map(([value, label]) => (
                <option key={value} value={value} disabled={night && value === 'in_person'}>{t(label)}</option>
              ))}
            </select>
          </label>
          {night && <p className="muted">{t('Sessions from 20:00 to 06:00 are online only.')}</p>}
          <label>
            {t(mode === 'in_person' ? 'Where you will meet' : 'Meeting link (optional)')}
            <input value={form.location} maxLength={200} required={mode === 'in_person'}
                   onChange={(e) => set({ location: e.target.value })} />
          </label>
          {option.price && (
            <p className="muted">
              {t("Price: {total} credits ({price} an hour). Starter credits can't pay a teacher account.",
                { total: Math.round(option.price.per_hour * hours), price: option.price.per_hour })}
              {option.price.discount > 0 && ` ${t('{percent}% off: you have mastered every prerequisite', { percent: option.price.discount })}.`}
              {option.swap && ` ${t('A session that counts as part of your swap has no price.')}`}
            </p>
          )}
          <button disabled={busy}>{t('Book session')}</button>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
    </form>
  )
}

// "What happened?", with the learner's review when the session took place.
export function Confirm({ session, learner, other, onDone }) {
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
            {t('Your feedback')}
            <textarea rows={2} maxLength={1000} required value={form.comment} onChange={(e) => set({ comment: e.target.value })} />
          </label>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button>{t('Confirm')}</button>
    </form>
  )
}

// The meeting link or place, which can be added or changed until the session ends: `path` is where it is saved.
// Each rise of `ask` opens the form, for someone who tried to join without a link.
export function MeetingPlace({ location, mode, path, onChange, ask = 0 }) {
  const t = useT()
  const [text, setText] = useState(location)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const online = mode === 'online'
  useEffect(() => setText(location), [location])
  const box = useRef(null)
  useEffect(() => {
    if (!ask) return
    box.current.open = true
    box.current.querySelector('input').focus()
  }, [ask])

  async function save(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      onChange(await api(path, { method: 'PUT', body: { location: text } }))
      e.target.closest('details').open = false
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  return (
    <>
      {online && !location && <p className="warn">{t('No meeting link yet.')}</p>}
      <details ref={box}>
        <summary>{t(!online ? 'Change the place' : location ? 'Change the meeting link' : 'Add a meeting link')}</summary>
        <form onSubmit={save}>
          <label>
            {t(online ? 'Meeting link' : 'Where you will meet')}
            <input value={text} maxLength={200} required={!online} onChange={(e) => setText(e.target.value)} />
          </label>
          {error && <p className="error" role="alert">{t(error)}</p>}
          <button disabled={busy}>{t('Save')}</button>
        </form>
      </details>
    </>
  )
}

// A web address becomes a link; anything else someone typed stays text.
export const place = (location) => (/^https?:\/\//i.test(location)
  ? <a href={location} target="_blank" rel="noopener noreferrer">{location}</a> : location)

function Session({ session: s, names, onChange }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const { user } = useAuth()
  const [error, setError] = useState('')
  const learner = s.learner_id === user.id
  const other = learner ? s.teacher : s.learner
  const otherId = learner ? s.teacher_id : s.learner_id
  const mine = learner ? s.learner_confirmed : s.teacher_confirmed
  const start = new Date(s.starts_at) // as booked; it may begin earlier
  const began = new Date(s.began_at)
  const quizFrom = new Date(s.quiz_opens_at)
  const end = new Date(s.ends_at)
  const now = serverNow()
  const cancelled = s.status === 'cancelled'
  const happened = s.status === 'scheduled' || s.status === 'completed'
  const agreedBoth = s.learner_confirmed && s.teacher_confirmed
  const choosesExam = !learner && s.status === 'scheduled' && now < began
  const joinable = joinableNow(s)
  const live = s.status === 'scheduled' && now >= began && now < end
  const joined = learner ? s.learner_joined : s.teacher_joined
  const otherJoined = learner ? s.teacher_joined : s.learner_joined
  const [asked, setAsked] = useState(0) // how often they tried to join with no link to open
  const needsLink = s.mode === 'online' && !s.location
  const hostAdds = s.group && learner // only the host can set where a group meets
  const canEnd = live && now < quizFrom && !s.group && s.learner_joined && s.teacher_joined

  async function setExam(on) {
    setError('')
    try {
      await api(`/sessions/${s.id}/exam`, { method: 'PUT', body: { on } })
    } catch (err) {
      setError(err.message)
    }
    onChange()
  }

  async function send(action) {
    setError('')
    try {
      await api(`/sessions/${s.id}/${action}`, { method: 'POST' })
    } catch (err) {
      setError(err.message)
    }
    onChange()
  }

  function join() {
    if (needsLink) {
      setAsked(asked + 1)
      onChange() // the other person may have added one since this page loaded
      return
    }
    // opened straight from the click, or the browser would block it
    if (/^https?:\/\//i.test(s.location)) window.open(s.location, '_blank', 'noopener,noreferrer')
    send('join')
  }

  const state = cancelled ? 'Cancelled'
    : s.refunded ? 'Refunded by an admin'
    : s.settled ? 'Done: credits settled'
      : agreedBoth ? 'Confirmed. Credits move once the post-quiz is done or its time is over.'
        : mine ? 'Waiting for {name} to confirm' : null

  return (
    <li className="session">
      <strong>{names[s.skill] ?? s.skill}</strong>
      {' · '}{t(learner ? '{name} teaches you' : 'You teach {name}', { name: other })}
      <br />
      {start.toLocaleString(locale, { timeZone: CAMPUS_ZONE, dateStyle: 'medium', timeStyle: 'short' })} · {t('{hours} h', { hours: s.hours })}
      {' · '}{t(MODES[s.mode])}{s.location && <>: {place(s.location)}</>}
      {s.swap && <span className="muted"> · {t('swap, no credits')}</span>}
      {s.group && <span className="muted"> · {t('Group session')}</span>}
      {state && <><br /><span className="muted">{t(state, { name: other })}</span></>}
      {s.price && happened && (
        <>
          <br />
          <span className="muted">
            {t('Price: {total} credits', { total: s.price.total })}
            {s.price.discount > 0 && ` · ${t('{percent}% prerequisite discount', { percent: s.price.discount })}`}
          </span>
        </>
      )}
      {s.quiz_scores && (s.quiz_scores.pre || s.quiz_scores.post) && (
        <>
          <br />
          <span className="muted">
            {t("Learner's quizzes: before {pre}, after {post}", {
              pre: s.quiz_scores.pre?.join('/') ?? '–', post: s.quiz_scores.post?.join('/') ?? '–',
            })}
          </span>
        </>
      )}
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
      {joinable && (
        <>
          {live && (
            <p>
              {now < quizFrom ? t('In progress.')
                : t('Post-quiz time: the session ends when it is submitted or time runs out.')}
            </p>
          )}
          {otherJoined && <p className="muted">{t('{name} has joined.', { name: other })}</p>}
          {joined && !otherJoined && <p className="muted">{t('{name} has not joined yet.', { name: other })}</p>}
          {now < began && !s.group && <p className="muted">{t('It starts early once you are both in and the pre-quiz is done.')}</p>}
          {canEnd && s.end_asked_by && (
            <p className="warn">
              {t(s.end_asked_by === user.id ? 'Waiting for {name} to end it too.' : '{name} wants to end the session.', { name: other })}
            </p>
          )}
        </>
      )}
      {s.status === 'scheduled' && now < end && !hostAdds && (
        <MeetingPlace location={s.location} mode={s.mode} path={`/sessions/${s.id}/location`} onChange={onChange} ask={asked} />
      )}
      {joinable && !joined && needsLink && asked > 0 && (
        <p className="error" role="alert">
          {t(hostAdds ? 'The host has not added a meeting link yet. Try again soon.' : 'Add a meeting link first, then join.')}
        </p>
      )}
      <div className="row">
        {joinable && (joined
          ? <span className="ok" role="status">✓ {t('Joined')}</span>
          : s.rate_first
            ? <span className="warn" role="status">{t('Rate your last session before joining this one.')}</span>
            : <button type="button" onClick={join}>{t('Join session')}</button>)}
        {canEnd && s.end_asked_by !== user.id && (
          <button type="button" className="secondary" onClick={() => send('end')}>{t('End session')}</button>
        )}
        {learner && happened && now < began && <Link to={`/quiz/pre?session=${s.id}`}>{t('Pre-quiz')}</Link>}
        {learner && happened && now >= quizFrom && now < end && <Link to={`/quiz/post?session=${s.id}`}>{t('Post-quiz')}</Link>}
        {s.status === 'scheduled' && now < began && (
          <button type="button" className="secondary" onClick={() => send('cancel')}>{t('Cancel session')}</button>
        )}
        <Safety userId={otherId} name={other} sessionId={s.id} teaching={!learner} onBlocked={onChange} />
      </div>
      {error && <p className="error" role="alert">{t(error)}</p>}
      {!cancelled && !s.settled && !mine && now >= end && (
        <Confirm session={s} learner={learner} other={other} onDone={onChange} />
      )}
    </li>
  )
}

export default function Sessions() {
  const t = useT()
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(
    () => Promise.all([api('/sessions'), api('/skills'), api('/teaching-scores'), api('/booking-options'), api('/credits')])
      .then(([sessions, skills, teaching, booking, credits]) => setData({
        sessions, teaching, booking,
        balance: credits.balance - credits.committed, // what is left after the sessions already booked
        starterDue: credits.starter_due,
        names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
      }))
      .catch((err) => setError(err.message)),
    [],
  )
  useEffect(() => { load() }, [load])
  const [, setTick] = useState(0)
  const live = Boolean(data?.sessions.some(joinableNow))
  useEffect(() => {
    // Redraws so buttons appear on time. While a session can be joined it also asks the server, as the other person may
    // have joined or ended it, which starts the quiz's clock; at other times it doesn't, so an idle login still runs out.
    const timer = setInterval(() => {
      setTick((n) => n + 1)
      if (!live) return
      api('/sessions').then((sessions) => setData((d) => (
        JSON.stringify(sessions) === JSON.stringify(d.sessions) ? d : { ...d, sessions } // new ones reload the groups too
      ))).catch(() => {}) // the page stays as it is: the next try is seconds away
    }, REFRESH)
    addEventListener('focus', load)
    return () => {
      clearInterval(timer)
      removeEventListener('focus', load)
    }
  }, [load, live])

  if (error) return <p className="error">{t(error)}</p>
  if (!data) return <p>{t('Loading…')}</p>

  const over = (s) => s.status === 'cancelled' || new Date(s.ends_at) <= serverNow()
  const toRate = (s) => s.learner_id === user.id && s.status !== 'cancelled' && s.settled === false
    && !s.learner_answer && new Date(s.ends_at) <= serverNow()
  const list = (title, sessions) => sessions.length > 0 && (
    <>
      <h2>{t(title)}</h2>
      <ul className="list">
        {sessions.map((s) => <Session key={s.id} session={s} names={data.names} onChange={load} />)}
      </ul>
    </>
  )

  return (
    <section className="card">
      {list('Current and upcoming', data.sessions.filter((s) => !over(s)))}
      {list('Rate your sessions', data.sessions.filter(toRate))}
      <p className="muted">
        {t('Take the pre-quiz before a session starts and the post-quiz in its last minutes.')}
      </p>

      <h2>{t('Book a session')}</h2>
      <p className="muted">
        {t('Credits you can spend: {credits}. A student teacher costs 1 per hour, a teacher account has its own price, and swaps are free.', { credits: data.balance })}{' '}
        <Link to="/shop">{t('Shop')}</Link>
      </p>
      {data.starterDue && (
        <p className="warn">{t('Verify your college to get your 3 starter credits.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {data.booking.options.length > 0
        ? <Booking booking={data.booking} names={data.names} onBooked={load} />
        : <p className="muted">{t('You can book once a teacher accepts your request.')} <Link to="/matches">{t('Matches')}</Link></p>}

      <Groups names={data.names} version={data.sessions} onChange={load} />

      {data.sessions.length === 0 && <p>{t('No sessions yet.')}</p>}
      {list('Past', data.sessions.filter((s) => over(s) && !toRate(s)).reverse())}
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
