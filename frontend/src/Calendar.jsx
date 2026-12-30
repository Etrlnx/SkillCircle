import { useContext, useEffect, useState } from 'react'
import { api, CAMPUS_ZONE } from './api.js'
import { LangContext, LOCALES, useT } from './i18n.js'
import { DAYS } from './pages/Profile.jsx'

const KINDS = [['learned', 'Sessions learned'], ['taught', 'Sessions taught'], ['quizzes', 'Quizzes taken']]
const LEVELS = [0, 1, 2, 3] // shades: nothing, one thing, two, three or more

// One month of the user's own activity, darker on busier days. Dates are YYYY-MM-DD campus days, so they
// compare as text, and are read as UTC so that no browser's time zone can shift them.
export default function Calendar() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const today = new Date().toLocaleDateString('en-CA', { timeZone: CAMPUS_ZONE })
  const [days, setDays] = useState(null)
  const [error, setError] = useState('')
  const [month, setMonth] = useState(today.slice(0, 7))
  const [picked, setPicked] = useState(today)
  useEffect(() => { api('/activity').then(setDays).catch((err) => setError(err.message)) }, [])

  if (!days) return error ? <p className="error" role="alert">{t(error)}</p> : null

  const show = (day, options) => new Date(day).toLocaleDateString(locale, { timeZone: 'UTC', ...options })
  const summary = (day) => KINDS.filter(([kind]) => days[day]?.[kind])
    .map(([kind, label]) => `${t(label)}: ${days[day][kind]}`).join(' · ') || t('Nothing on this day.')

  const first = new Date(`${month}-01`)
  const [year, number] = month.split('-').map(Number)
  const dates = Array.from({ length: new Date(Date.UTC(year, number, 0)).getUTCDate() },
    (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)
  const oldest = Object.keys(days).sort()[0] ?? today
  const move = (by) => {
    const next = new Date(Date.UTC(year, number - 1 + by)).toISOString().slice(0, 7)
    setMonth(next)
    setPicked(next === today.slice(0, 7) ? today : `${next}-01`)
  }

  return (
    <section className="card calendar">
      <h2>{t('Activity')}</h2>
      <div className="calendar-head">
        <button type="button" className="secondary" disabled={month <= oldest.slice(0, 7)} onClick={() => move(-1)}
                aria-label={t('Previous month')} title={t('Previous month')}>‹</button>
        <strong aria-live="polite">{show(`${month}-01`, { month: 'long', year: 'numeric' })}</strong>
        <button type="button" className="secondary" disabled={month >= today.slice(0, 7)} onClick={() => move(1)}
                aria-label={t('Next month')} title={t('Next month')}>›</button>
      </div>
      <div className="calendar-grid">
        {DAYS.map((name) => <span key={name} className="muted" aria-hidden="true">{t(name)}</span>)}
        {dates.map((day, i) => {
          const { learned = 0, taught = 0, quizzes = 0 } = days[day] ?? {}
          return (
            <button type="button" key={day} disabled={day > today} aria-pressed={day === picked}
                    aria-current={day === today ? 'date' : undefined}
                    aria-label={`${show(day, { dateStyle: 'full' })}. ${summary(day)}`}
                    data-level={Math.min(LEVELS.length - 1, learned + taught + quizzes)}
                    style={i === 0 ? { gridColumnStart: ((first.getUTCDay() + 6) % 7) + 1 } : undefined}
                    onClick={() => setPicked(day)}>
              {i + 1}
            </button>
          )
        })}
      </div>
      <p className="calendar-key muted" aria-hidden="true">
        {t('Less')} {LEVELS.map((level) => <span key={level} data-level={level} />)} {t('More')}
      </p>
      <p role="status"><strong>{show(picked, { day: 'numeric', month: 'long' })}</strong> · {summary(picked)}</p>
      <p className="muted">
        {t('Active days this month: {count}', { count: dates.filter((day) => days[day]).length })}
      </p>
    </section>
  )
}
