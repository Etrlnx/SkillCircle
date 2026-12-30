import { useCallback, useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { LangContext, LOCALES, useT } from '../i18n.js'
import Safety from '../Safety.jsx'
import { clock, DAYS, NEXT_DAY_BEFORE } from './Profile.jsx'

// Swap cycles (M8), ranked teachers for each learning goal (M7), and the match requests sent and received.
export const REASONS = {
  teaching: 'their learners improve',
  level_fit: 'a step ahead of you',
  reliability: 'turns up to sessions',
  availability: 'free when you are',
  goal_fit: 'reaches your target level', rating: 'well rated by learners' }
// asked before the two clicks that also cancel booked sessions
const LEAVE_WARNING = "Leave this swap? It ends for everyone in it, and its upcoming free sessions are cancelled. This can't be undone."
const CANCEL_WARNING = "Cancel this request? Upcoming sessions booked for it are cancelled, and any swap it is part of ends. This can't be undone."
const STATUS = { pending: 'Waiting for a reply', accepted: 'Accepted', declined: 'Declined', cancelled: 'Cancelled' }
const OPEN = ['pending', 'accepted']
const SWAP = {
  active: 'Swap: no credits while neither of you is more than {hours} hours ahead',
  on_accept: 'Accepting makes this a swap: no credits while neither of you is more than {hours} hours ahead',
}

export default function Matches() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(
    () => Promise.all([api('/matches'), api('/match-requests'), api('/cycles'), api('/skills')])
      .then(([goals, requests, cycles, skills]) => setData({
        goals, requests, cycles, names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
      }))
      .catch((err) => setError(err.message)),
    [],
  )
  useEffect(() => { load() }, [load])

  async function send(path, body) {
    setError('')
    try {
      await api(path, { method: 'POST', body })
    } catch (err) {
      setError(err.message)
    }
    await load() // the list may have changed under us even when the call failed
  }

  if (!data) return error ? <p className="error">{t(error)}</p> : <p>{t('Loading…')}</p>

  const skill = (id) => data.names[id] ?? id
  // shown beside a teacher account's name; the details are their own claim
  const badge = (account) => account && (
    <span className="muted"> · {account.college_verified
      ? t('Teacher account (college verified {domain})', { domain: account.college_domain }).replace(' )', ')')
      : t('Teacher account (not verified)')}: {[account.qualification, account.institution].filter(Boolean).join(', ')}</span>
  )
  // text has {skills}: who can teach whom depends on which side of the match you are on
  const note = (text, ids = [], hours) => (
    <><br /><span className="muted">{t(text, { skills: ids.map(skill).join(', '), hours })}</span></>
  )
  const mutual = (ids, teaching = false) => ids.length > 0 && note(
    teaching ? 'Mutual: they can teach you {skills}' : 'Mutual: they want to learn {skills} from you', ids,
  )
  const asked = (teacher, id) => data.requests.find(
    (r) => r.learner_id === user.id && r.teacher_id === teacher && r.skill === id && OPEN.includes(r.status),
  )

  // the people you teach or learn from in a cycle, once each (in a two-person swap they are the same one)
  const partners = (c) => [...new Map(c.steps.flatMap((s) => (s.teacher_id === user.id ? [[s.learner_id, s.learner]]
    : s.learner_id === user.id ? [[s.teacher_id, s.teacher]] : [])))]

  // "day-hour" slots as ranges, days with the same ranges together: "Mon, Tue 06:00–09:00, 22:00–02:00"
  const freeRanges = (slots) => {
    const byRanges = new Map()
    DAYS.forEach((day, d) => {
      // counted from 04:00, where the day starts, so a night that passes midnight stays one range
      const at = slots.map((x) => x.split('-').map(Number)).filter(([x]) => x === d)
        .map(([, h]) => (h < NEXT_DAY_BEFORE ? h + 24 : h)).sort((a, b) => a - b)
      const ranges = at.filter((h) => !at.includes(h - 1)).map((from) => {
        let to = from
        while (at.includes(to)) to += 1
        return `${clock(from)}–${clock(to)}`
      }).join(', ')
      if (ranges) byRanges.set(ranges, [...(byRanges.get(ranges) ?? []), t(day)])
    })
    return [...byRanges].map(([ranges, days]) => `${days.join(', ')} ${ranges}`).join('; ')
  }

  // one line per teaching pair, worded for the reader, with their shared free times
  const step = (s) => {
    const mine = s.teacher_id === user.id ? 'You teach {name} {skill}'
      : s.learner_id === user.id ? '{name} teaches you {skill}' : '{name} teaches {learner} {skill}'
    return t(mine, { name: s.teacher_id === user.id ? s.learner : s.teacher, learner: s.learner, skill: skill(s.skill) })
      + (s.times.length ? ` · ${t('free together: {times}', { times: freeRanges(s.times) })}` : '')
  }

  return (
    <section className="card">
      {user.teacher && <p className="muted">{t('As a teacher, you learn only from other teachers.')}</p>}
      {error && <p className="error">{t(error)}</p>}
      {data.cycles.length > 0 && (
        <>
          <h2>{t('Swaps')}</h2>
          <ul className="list">
            {data.cycles.map((c) => {
              const answer = (action) => () => send(`/cycles/${c.id}/${action}`)
              const proposed = c.status === 'proposed'
              return (
                <li key={c.id} className="row stacked">
                  <span>
                    <strong>
                      {proposed
                        ? t('Proposed: everyone must accept by {time}',
                          { time: new Date(c.expires_at).toLocaleString(locale) })
                        : t('Active: no credits while nobody is more than {hours} hours ahead of what they have taught',
                          { hours: c.swap_gap })}
                    </strong>
                    {c.steps.map((s) => (
                      <span key={s.teacher_id}>
                        <br />{step(s)}
                        {proposed && s.accepted && <span className="muted"> · {t('Accepted')}</span>}
                      </span>
                    ))}
                  </span>
                  {partners(c).map(([id, name]) => (
                    <span key={id}>{name} <Safety userId={id} name={name} onBlocked={load} /></span>
                  ))}
                  <span>
                    {proposed && !c.accepted && <><button onClick={answer('accept')}>{t('Accept')}</button>{' '}</>}
                    <button className="secondary"
                            onClick={() => (proposed || window.confirm(t(LEAVE_WARNING))) && answer('leave')()}>
                      {t(proposed && !c.accepted ? 'Decline' : 'Leave')}
                    </button>
                  </span>
                </li>
              )
            })}
          </ul>
        </>
      )}
      {data.goals.length === 0 && (
        <p>{t('Add a skill you want to learn to see matches.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {data.goals.map((goal) => (
        <div key={goal.skill}>
          <h2>{skill(goal.skill)}</h2>
          {goal.blocked && <p className="muted">{t(goal.blocked)} <Link to="/plan">{t('Study plan')}</Link></p>}
          {!goal.blocked && goal.teachers.length === 0 && <p className="muted">{t('No matching teacher yet.')}</p>}
          {goal.teachers.some((x) => x.price) && (
            <p className="muted">{t('A seat in a group session costs less than a teacher’s one-to-one price.')} <Link to="/sessions">{t('Group sessions')}</Link></p>
          )}
          <ul className="list">
            {goal.teachers.map((x) => (
              <li key={x.teacher_id} className="row stacked">
                <span>
                  <strong>{x.name}</strong> · {t('match {score}/100', { score: x.score })}
                  {badge(x.account)}
                  {x.price && <span className="muted"> · {t('{price} credits an hour', { price: x.price.per_hour })}</span>}
                  {x.price?.discount > 0 && <span className="ok"> · {t('{percent}% off: you have mastered every prerequisite', { percent: x.price.discount })}</span>}
                  {x.rating && <span className="muted"> · ★ {x.rating} ({x.rating_count})</span>}
                  {x.streak > 0 && <span className="muted"> · 🔥 {t('{count}-week streak', { count: x.streak })}</span>}
                  {x.reasons.length > 0 && (
                    <span className="muted"> · {x.reasons.map((r) => t(REASONS[r])).join(', ')}</span>
                  )}
                  {mutual(x.mutual)}
                </span>
                {asked(x.teacher_id, goal.skill)
                  ? <span className="muted">{t(STATUS[asked(x.teacher_id, goal.skill).status])}</span>
                  : <button onClick={() => send('/match-requests', { teacher_id: x.teacher_id, skill: goal.skill })}>
                      {t('Send request')}
                    </button>}
                <Safety userId={x.teacher_id} name={x.name} onBlocked={load} />
              </li>
            ))}
          </ul>
        </div>
      ))}
      {data.requests.length > 0 && (
        <>
          <h2>{t('Requests')}</h2>
          <ul className="list">
            {data.requests.map((r) => {
              const teaching = r.teacher_id === user.id
              const answer = (action) => () => send(`/match-requests/${r.id}/${action}`)
              return (
                <li key={r.id} className="row stacked">
                  <span>
                    {t(teaching ? '{name} wants to learn {skill} from you' : 'You asked {name} to teach you {skill}',
                      { name: r.name, skill: skill(r.skill) })}
                    <span className="muted"> · {t(STATUS[r.status])}</span>
                    {badge(r.account)}
                    {r.swap ? note(SWAP[r.swap], [], r.swap_gap) : mutual(r.mutual, teaching)}
                  </span>
                  <span>
                    {r.status === 'pending' && teaching && (
                      <>
                        <button onClick={answer('accept')}>{t('Accept')}</button>{' '}
                        <button className="secondary" onClick={answer('decline')}>{t('Decline')}</button>
                      </>
                    )}
                    {r.status === 'accepted' && !teaching && <><Link to="/sessions">{t('Book a session')}</Link>{' '}</>}
                    {(r.status === 'accepted' || (r.status === 'pending' && !teaching)) && (
                      <button className="secondary"
                              onClick={() => (r.status !== 'accepted' || window.confirm(t(CANCEL_WARNING))) && answer('cancel')()}>
                        {t('Cancel')}
                      </button>
                    )}
                  </span>
                  <Safety userId={teaching ? r.learner_id : r.teacher_id} name={r.name} onBlocked={load} />
                </li>
              )
            })}
          </ul>
        </>
      )}
    </section>
  )
}
