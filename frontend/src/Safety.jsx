import { useState } from 'react'
import { api } from './api.js'
import { useT } from './i18n.js'

// what a help ticket can be about; the server sets the priority from it
export const CATEGORIES = {
  safety: 'Safety or harassment',
  credits: 'Lost credits or money',
  teaching: 'Session problem: no-show or poor teaching',
  lost_teacher: 'Lost my teacher',
  account: 'Account or verification',
  appeal: 'Appeal a blocked topic',
  bug: 'Site bug',
  other: 'Question or something else',
}
const ABOUT_A_PERSON = ['teaching', 'safety', 'credits', 'other']

// Report and block one person (M10). Used wherever another student's name is shown.
export default function Safety({ userId, name, sessionId, teaching, onBlocked }) {
  const t = useT()
  const [reason, setReason] = useState(null) // null: the report form is closed
  const [message, setMessage] = useState({})
  const [category, setCategory] = useState(ABOUT_A_PERSON[0])
  const [advise, setAdvise] = useState(false) // the teacher recommends blocking the learner's topic

  async function send(path, body, done) {
    setMessage({})
    try {
      await api(path, { method: 'POST', body })
      done()
    } catch (err) {
      setMessage({ error: err.message })
    }
  }

  function report(e) {
    e.preventDefault()
    send('/reports', { user_id: userId, category, reason, session_id: sessionId, block_advised: advise }, () => {
      setReason(null)
      setMessage({ ok: 'Ticket sent to the admins. Their reply appears under Help.' })
    })
  }

  function block() {
    const question = 'Block {name}? You will not be matched or booked together, and open requests and upcoming sessions between you end.'
    if (window.confirm(t(question, { name }))) send('/blocks', { user_id: userId }, onBlocked)
  }

  return (
    <span className="safety">
      <button type="button" className="link" aria-label={t('Report {name}', { name })}
              onClick={() => setReason(reason === null ? '' : null)}>
        {t('Report')}
      </button>
      <button type="button" className="link" aria-label={t('Block {name}', { name })} onClick={block}>
        {t('Block')}
      </button>
      {reason !== null && (
        <form onSubmit={report}>
          <label>
            {t('What is it about?')}
            <select value={category} onChange={(e) => setCategory(e.target.value)}>
              {ABOUT_A_PERSON.map((c) => <option key={c} value={c}>{t(CATEGORIES[c])}</option>)}
            </select>
          </label>
          <label>
            {t('What happened with {name}?', { name })}
            <textarea rows={3} maxLength={1000} required value={reason} onChange={(e) => setReason(e.target.value)} />
          </label>
          {teaching && (
            <label className="check">
              <input type="checkbox" checked={advise} onChange={(e) => setAdvise(e.target.checked)} />
              <span>{t('Recommend blocking this topic for them')}</span>
            </label>
          )}
          <button>{t('Send report')}</button>
        </form>
      )}
      {message.ok && <span className="ok" role="status">{t(message.ok)}</span>}
      {message.error && <span className="error" role="alert">{t(message.error)}</span>}
    </span>
  )
}
