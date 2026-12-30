import { useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'
import { REASONS } from './Matches.jsx'

// Study plans (M9): the steps up to a goal skill, each with hours, a date, a peer and practice notes
// the learner can edit. The server rebuilds a plan when the learner gets stuck on one of its steps.
const MAX_TEXT = 2000
const FIELDS = [['activities', 'Practice activities'], ['revision', 'Revision']]

// local midnight, so the date shown is the date sent in every time zone
const day = (iso, locale) => new Date(`${iso}T00:00`).toLocaleDateString(locale)
const tomorrow = () => new Date(Date.now() + 86400000).toLocaleDateString('en-CA') // YYYY-MM-DD

function Step({ step, plan, names, onSaved }) {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [draft, setDraft] = useState(null)
  const [error, setError] = useState('')
  const name = (id) => names[id] ?? id
  const weakest = step.weak_prerequisites[0]

  async function save(e) {
    e.preventDefault()
    setError('')
    try {
      onSaved(await api(`/study-plans/${plan.id}/steps/${step.skill}`, { method: 'PUT', body: draft }))
      setDraft(null)
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <li className="step">
      <h3>
        {name(step.skill)}
        <span className="muted"> · {t('{hours} h', { hours: step.hours })} · {t('by {date}', { date: day(step.done_by, locale) })}</span>
        {step.done && <span className="ok"> · {t('(mastered)')}</span>}
      </h3>
      {step.stuck && (
        <p className="warn">
          {t("You're stuck here: the expected hours are used up and your mastery has hardly moved.")}{' '}
          {weakest && (
            <Link to={`/quiz/placement?skill=${weakest}`}>
              {t('Pass the quiz for {skills} to book more sessions.', { skills: name(weakest) })}
            </Link>
          )}
        </p>
      )}
      {!step.done && (
        <p>
          {step.peer ? (
            <>
              {t(step.stuck ? 'Try another teacher:' : 'Recommended peer:')} <strong>{step.peer.name}</strong>
              <span className="muted">
                {' '}· {t('match {score}/100', { score: step.peer.score })}
                {step.peer.reasons.length > 0 && ` · ${step.peer.reasons.map((r) => t(REASONS[r])).join(', ')}`}
              </span>
              {' '}
              {step.in_goals
                ? <Link to="/matches">{t('Send a request')}</Link>
                : <Link to="/profile">{t('Add this skill to your goals to send a request')}</Link>}
            </>
          ) : <span className="muted">{t(step.stuck ? 'No other matching teacher yet.' : 'No matching teacher yet.')}</span>}
        </p>
      )}
      {draft ? (
        <form onSubmit={save}>
          {FIELDS.map(([key, label]) => (
            <label key={key}>
              {t(label)}
              <textarea rows={4} maxLength={MAX_TEXT} value={draft[key]}
                        onChange={(e) => setDraft({ ...draft, [key]: e.target.value })} />
            </label>
          ))}
          {error && <p className="error">{t(error)}</p>}
          <button>{t('Save')}</button>{' '}
          <button type="button" className="secondary" onClick={() => setDraft(null)}>{t('Cancel')}</button>
        </form>
      ) : (
        <>
          {FIELDS.filter(([key]) => step[key]).map(([key, label]) => (
            <div key={key}>
              <strong>{t(label)}</strong>
              <p className="prompt">{step[key]}</p>
            </div>
          ))}
          <button className="secondary" onClick={() => setDraft({ activities: step.activities, revision: step.revision })}>
            {t('Edit notes')}
          </button>
        </>
      )}
    </li>
  )
}

export default function StudyPlan() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [form, setForm] = useState({ goal: '', hours: 6, date: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api('/study-plans'), api('/skill-tree')])
      .then(([plans, { nodes }]) => {
        const open = nodes.filter((n) => !n.mastered)
        setData({ plans, open, names: Object.fromEntries(nodes.map((n) => [n.id, n.name])) })
        setForm((f) => ({ ...f, goal: (open.find((n) => n.goal) ?? open[0])?.id ?? '' }))
        // newly stuck on a step: the plan is rewritten, which can take the model a while, with the old one on show
        if (plans.some((p) => p.outdated)) {
          return api('/study-plans/refresh', { method: 'POST' }).then((fresh) => setData((d) => ({ ...d, plans: fresh })))
        }
      })
      .catch((err) => setError(err.message))
  }, [])

  const put = (plan) => setData((d) => ({
    ...d,
    plans: d.plans.some((p) => p.id === plan.id)
      ? d.plans.map((p) => (p.id === plan.id ? plan : p))
      : [plan, ...d.plans],
  }))

  async function make(goal, hours, date) {
    setError('')
    setBusy(true)
    try {
      put(await api('/study-plans', { method: 'POST', body: { goal, hours_per_week: Number(hours), target_date: date } }))
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  if (!data) return error ? <p className="error">{t(error)}</p> : <p>{t('Loading…')}</p>

  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })
  const existing = data.plans.some((p) => p.goal === form.goal)

  return (
    <section className="card">
      <p className="muted">
        {t('Pick a goal. The plan puts the skills you still need in order, with hours, dates and a peer for each.')}
      </p>
      <form onSubmit={(e) => { e.preventDefault(); make(form.goal, form.hours, form.date) }}>
        <label>
          {t('Goal skill')}
          <select value={form.goal} onChange={set('goal')} required>
            {data.open.map((n) => <option key={n.id} value={n.id}>{n.name}</option>)}
          </select>
        </label>
        <label>
          {t('Hours a week')}
          <input type="number" min="1" max="80" step="0.5" value={form.hours} onChange={set('hours')} required />
        </label>
        <label>
          {t('Target date')}
          <input type="date" min={tomorrow()} value={form.date} onChange={set('date')} required />
        </label>
        <button disabled={busy}>{t(busy ? 'Writing your plan…' : existing ? 'Update plan' : 'Make my plan')}</button>
      </form>
      {error && <p className="error" role="alert">{t(error)}</p>}

      {data.plans.map((plan) => (
        <article key={plan.id}>
          <hr />
          <div className="row">
            <h2 className="grow">{data.names[plan.goal] ?? plan.goal}</h2>
            <button className="secondary" disabled={busy}
                    onClick={() => make(plan.goal, plan.hours_per_week, plan.target_date)}>
              {t('Regenerate')}
            </button>
          </div>
          <p>
            {t('{hours} h in total. At {pace} h a week you finish by {date}.',
              { hours: plan.total_hours, pace: plan.hours_per_week, date: day(plan.finish, locale) })}
          </p>
          {!plan.realistic && (
            <p className="warn">
              {plan.needed_hours_per_week
                ? t('Your target date {date} is unrealistic at this pace: you would need {hours} h a week.',
                  { date: day(plan.target_date, locale), hours: plan.needed_hours_per_week })
                : t('Your target date {date} has passed: choose a later one.', { date: day(plan.target_date, locale) })}
            </p>
          )}
          {plan.ai_failed && (
            <p className="muted">{t("Practice ideas couldn't be written just now. Add your own, or regenerate later.")}</p>
          )}
          <ol className="steps">
            {plan.steps.map((step) => (
              <Step key={step.skill} step={step} plan={plan} names={data.names} onSaved={put} />
            ))}
          </ol>
        </article>
      ))}
    </section>
  )
}
