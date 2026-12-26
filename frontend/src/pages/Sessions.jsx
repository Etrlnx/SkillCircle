import { useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { LangContext, LOCALES, useT } from '../i18n.js'

// The learner's sessions, with the quiz that is open now, and your scores as a teacher.
// Booking and confirming screens are still to come.
// a gain of 0.25 is 25 percentage points
const points = (gain) => (gain > 0 ? '+' : '') + Math.round(gain * 100)

export default function Sessions() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api('/sessions'), api('/skills'), api('/teaching-scores')])
      .then(([sessions, skills, teaching]) => setData({
        sessions: sessions.filter((s) => s.learner_id === user.id),
        teaching,
        names: Object.fromEntries(skills.map((s) => [s.id, s.name])),
      }))
      .catch((err) => setError(err.message))
  }, [user.id])

  if (error) return <p className="error">{t(error)}</p>
  if (!data) return <p>{t('Loading…')}</p>

  return (
    <section className="card">
      <h1>{t('Your learning sessions')}</h1>
      <p className="muted">
        {t('Take the pre-quiz before a session starts and the post-quiz after it ends. Credits move only when both are done.')}
      </p>
      {data.sessions.length === 0 && <p>{t('No sessions yet.')}</p>}
      <ul className="list">
        {data.sessions.map((s) => {
          const start = new Date(s.starts_at)
          const end = new Date(start.getTime() + s.hours * 3600000)
          const happened = s.status === 'scheduled' || s.status === 'completed'
          return (
            <li key={s.id} className="row">
              <span>{data.names[s.skill] ?? s.skill} · {start.toLocaleString(locale)} · {t('{hours} h', { hours: s.hours })}</span>
              {happened && new Date() < start && <Link to={`/quiz/pre?session=${s.id}`}>{t('Pre-quiz')}</Link>}
              {happened && new Date() >= end && <Link to={`/quiz/post?session=${s.id}`}>{t('Post-quiz')}</Link>}
            </li>
          )
        })}
      </ul>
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
