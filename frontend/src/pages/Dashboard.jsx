import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import Calendar from '../Calendar.jsx'
import { useT } from '../i18n.js'

function Tiles({ items }) {
  const t = useT()
  return (
    <dl className="tiles">
      {items.map(([label, value]) => (
        <div key={label}><dt>{t(label)}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  )
}

// what a new user does before their first session: [key in /dashboard's setup, text, page]
const STEPS = [
  ['verified', 'Verify your college', '/profile'], ['free_times', 'Set your free times', '/profile'],
  ['quiz', 'Take a quiz', '/skills'], ['match', 'Find a match', '/matches'],
]

// Gone once every step is done.
function Checklist({ done }) {
  const t = useT()
  if (STEPS.every(([key]) => done[key])) return null
  return (
    <section className="card">
      <h2>{t('Getting started')}</h2>
      <ol className="list">
        {STEPS.map(([key, text, to]) => (
          <li key={key}>
            {done[key] ? <span className="muted">✓ {t(text)} · {t('Done')}</span> : <Link to={to}>{t(text)}</Link>}
          </li>
        ))}
      </ol>
    </section>
  )
}

export default function Dashboard() {
  const t = useT()
  const { user } = useAuth()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api('/dashboard'), api('/skill-tree'), api('/progress'), api('/teaching-scores'), api('/credits')])
      .then(([me, tree, progress, teaching, credits]) => {
        const hours = Object.fromEntries(progress.map((x) => [x.skill, x.hours_learned]))
        setData({
          me,
          teaching,
          credits: credits.balance - credits.committed,
          names: Object.fromEntries(tree.nodes.map((n) => [n.id, n.name])),
          // every skill the user has started on: quizzed, wanted or studied
          skills: tree.nodes.filter((n) => n.mastery > 0 || n.goal || hours[n.id])
            .map((n) => ({ ...n, hours: hours[n.id] ?? 0 })),
        })
      })
      .catch((err) => setError(err.message))
  }, [])

  if (!data) return error ? <p className="error" role="alert">{t(error)}</p> : <p>{t('Loading…')}</p>
  const { me, teaching } = data

  return (
    <>
      {user.role !== 'admin' && <Checklist done={me.setup} />}
      <section className="card">
        <p className="streak">🔥 {t('{count}-week streak', { count: me.streak })}</p>
        <p className="muted">
          {t(me.active_this_week ? 'You have had a session this week.' : 'Teach or learn in a session this week to keep your streak going.')}
        </p>
        <Tiles items={[
          ['Sessions learned', me.sessions_learned], ['Hours learned', me.hours_learned],
          ['Upcoming sessions', me.upcoming], ['Credits to spend', data.credits],
        ]} />
      </section>

      <Calendar />

      <section className="card">
        <h2>{t('Your skills')}</h2>
        {data.skills.length === 0 && <p className="muted">{t('No progress yet.')} <Link to="/skills">{t('Open the skill tree')}</Link></p>}
        <ul className="list">
          {data.skills.map((s) => (
            <li key={s.id} className="progress-row">
              <span>{s.name}{s.hours > 0 && <span className="muted"> · {t('{hours} h', { hours: s.hours })}</span>}</span>
              <progress value={s.mastery} max="1" aria-label={s.name} />
              <span>{Math.round(s.mastery * 100)}%</span>
            </li>
          ))}
        </ul>
        {data.skills.length > 0 && (
          <div className="actions end"><Link className="btn" to="/skills">{t('See skill tree')}</Link></div>
        )}
      </section>

      {me.teacher && (
        <section className="card">
          <h2>{t('Teaching')}</h2>
          <Tiles items={[
            ['Average rating', me.rating === null ? '–' : `★ ${me.rating.toFixed(1)}`], ['Ratings', me.rating_count],
            ['Sessions taught', me.sessions_taught], ['Hours taught', me.hours_taught], ['Students', me.students],
          ]} />
          {teaching.topics.length === 0 && (
            <p className="muted">{t('Add the skills you teach on your profile.')} <Link to="/profile">{t('Profile')}</Link></p>
          )}
          {teaching.topics.length > 0 && (
            <>
              <h3>{t('Your teaching scores')}</h3>
              <ul className="list">
                {teaching.topics.map((x) => (
                  <li key={x.skill} className="row">
                    <span className="grow">{data.names[x.skill] ?? x.skill}</span>
                    <span>
                      {x.scored
                        // a gain of 0.25 is 25 percentage points
                        ? t('{gain} points over {count} sessions', { gain: `${x.score > 0 ? '+' : ''}${Math.round(x.score * 100)}`, count: x.sessions })
                        : t('Not scored yet: {count} of {needed} sessions', { count: x.sessions, needed: teaching.min_sessions })}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </section>
      )}
    </>
  )
}
