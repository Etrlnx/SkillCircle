import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { useT } from '../i18n.js'

// Ranked teachers for each learning goal (M7), and the match requests sent and received.
const REASONS = {
  teaching: 'their learners improve',
  level_fit: 'a step ahead of you',
  reliability: 'turns up to sessions',
  availability: 'free when you are',
  goal_fit: 'reaches your target level',
}
const STATUS = { pending: 'Waiting for a reply', accepted: 'Accepted', declined: 'Declined', cancelled: 'Cancelled' }
const OPEN = ['pending', 'accepted']
const SWAP = {
  active: 'Swap: no credits while neither of you is more than {hours} hours ahead',
  on_accept: 'Accepting makes this a swap: no credits while neither of you is more than {hours} hours ahead',
}

export default function Matches() {
  const t = useT()
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const load = useCallback(
    () => Promise.all([api('/matches'), api('/match-requests'), api('/skills')])
      .then(([goals, requests, skills]) => setData({
        goals, requests, names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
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

  return (
    <section className="card">
      <h1>{t('Matches')}</h1>
      {error && <p className="error">{t(error)}</p>}
      {data.goals.length === 0 && (
        <p>{t('Add a skill you want to learn to see matches.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {data.goals.map((goal) => (
        <div key={goal.skill}>
          <h2>{skill(goal.skill)}</h2>
          {goal.blocked && <p className="muted">{t(goal.blocked)}</p>}
          {!goal.blocked && goal.teachers.length === 0 && <p className="muted">{t('No matching teacher yet.')}</p>}
          <ul className="list">
            {goal.teachers.map((x) => (
              <li key={x.teacher_id} className="row">
                <span>
                  <strong>{x.name}</strong> · {t('match {score}/100', { score: x.score })}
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
                <li key={r.id} className="row">
                  <span>
                    {t(teaching ? '{name} wants to learn {skill} from you' : 'You asked {name} to teach you {skill}',
                      { name: r.name, skill: skill(r.skill) })}
                    <span className="muted"> · {t(STATUS[r.status])}</span>
                    {r.swap ? note(SWAP[r.swap], [], r.swap_gap) : mutual(r.mutual, teaching)}
                  </span>
                  <span>
                    {r.status === 'pending' && teaching && (
                      <>
                        <button onClick={answer('accept')}>{t('Accept')}</button>{' '}
                        <button className="secondary" onClick={answer('decline')}>{t('Decline')}</button>
                      </>
                    )}
                    {(r.status === 'accepted' || (r.status === 'pending' && !teaching)) && (
                      <button className="secondary" onClick={answer('cancel')}>{t('Cancel')}</button>
                    )}
                  </span>
                </li>
              )
            })}
          </ul>
        </>
      )}
    </section>
  )
}
