import { useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, CAMPUS_ZONE } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'

// In-app notifications (M10). Opening the page marks them read.
const KINDS = {
  request: ['{name} wants to learn {skill} from you', '/matches'],
  request_accepted: ['{name} accepted your request for {skill}. You can book a session.', '/sessions'],
  request_declined: ['{name} declined your request for {skill}', '/matches'],
  request_cancelled: ['{name} cancelled the request for {skill}', '/matches'],
  cycle_invite: ['Swap proposed: you would teach {name} {skill}. Answer within 48 hours.', '/matches'],
  cycle_ended: ['Your swap with {name} has ended', '/matches'],
  session_off: ['Your {skill} session with {name} of {time} was cancelled', '/sessions'],
  booked: ['{name} booked a {skill} session with you: {time}', '/sessions'],
  session_cancelled: ['{name} cancelled the {skill} session of {time}', '/sessions'],
  location: ['{name} changed the meeting link or place of your {skill} session of {time}', '/sessions'],
  confirm: ['{name} has confirmed the {skill} session of {time}. Now confirm it yourself.', '/sessions'],
  reminder: ['Reminder: your {skill} session with {name} starts {time}', '/sessions'],
  reminder_confirm: ['Say what happened in your {skill} session with {name} of {time}', '/sessions'],
  warning: ['Warning: your {skill} session with {name} of {time} did not show enough progress. The third warning blocks the topic.', '/sessions'],
  topic_blocked: ['{skill} is now blocked for you after three warnings. You can appeal with a help ticket from the session of {time}.', '/sessions'],
  ticket_new: ['{name} opened a help ticket', '/admin'],
  ticket_reply: ['An admin replied to your help ticket', '/help'],
  refunded: ['An admin refunded the credits for the {skill} session of {time}', '/sessions'],
  rated: ['{name} rated your {skill} session of {time}', '/sessions'],
  group_off: ['The group {skill} session of {time} was cancelled: not enough students joined', '/sessions'],
  payout_asked: ['{name} asked to cash out credits', '/admin'],
  payout_paid: ['Your cash-out was marked as paid', '/shop'],
  payout_rejected: ['Your cash-out was rejected and the credits are back', '/shop'],
}

export default function Notifications() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    Promise.all([api('/notifications'), api('/skills')])
      .then(([inbox, skills]) => {
        setData((old) => old ?? { items: inbox.items, names: Object.fromEntries(skills.map((s) => [s.id, s.name])) })
        if (inbox.unread) return api('/notifications/read', { method: 'POST' })
      })
      .catch((err) => setError(err.message))
  }, [])

  if (error) return <p className="error">{t(error)}</p>
  if (!data) return <p>{t('Loading…')}</p>

  const time = (iso) => iso && new Date(iso).toLocaleString(locale, { timeZone: CAMPUS_ZONE, dateStyle: 'medium', timeStyle: 'short' })

  return (
    <section className="card">
      {data.items.length === 0 && <p className="muted">{t('Nothing yet.')}</p>}
      <ul className="list">
        {data.items.map((n) => {
          const [text, to] = KINDS[n.kind]
          return (
            <li key={n.id} className={n.read ? 'note' : 'note unread'}>
              <Link to={to}>{t(text, { name: n.name, skill: data.names[n.skill] ?? n.skill, time: time(n.starts_at) })}</Link>
              <br />
              <span className="muted">{time(n.at)}{!n.read && ` · ${t('new')}`}</span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
