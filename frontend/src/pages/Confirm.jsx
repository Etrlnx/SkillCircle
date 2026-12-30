import { useState } from 'react'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { useT } from '../i18n.js'

// A new account's only page until the code sent to its email is entered.
export default function Confirm() {
  const t = useT()
  const { user, setUser } = useAuth()
  const [code, setCode] = useState('')
  const [message, setMessage] = useState({})

  const run = (work) => async (e) => {
    e.preventDefault()
    setMessage({})
    try {
      await work()
    } catch (err) {
      setMessage({ error: err.message })
    }
  }
  const confirm = run(async () => setUser(await api('/auth/confirm', { method: 'POST', body: { code } })))
  const resend = run(async () => {
    await api('/auth/confirm/resend', { method: 'POST' })
    setMessage({ ok: 'A new code is on its way.' })
  })
  const logout = run(async () => {
    await api('/auth/logout', { method: 'POST' })
    location.assign('/')
  })

  return (
    <form className="card narrow" onSubmit={confirm}>
      <h1>{t('Confirm your email')}</h1>
      <p>{t('Enter the 8-digit code we sent to {email}. It works for 10 minutes.', { email: user.email })}</p>
      <label>
        {t('Code')}
        <input value={code} onChange={(e) => setCode(e.target.value)} required maxLength={8} inputMode="numeric"
               autoComplete="one-time-code" />
      </label>
      {message.error && <p className="error" role="alert">{t(message.error)}</p>}
      {message.ok && <p className="ok" role="status">{t(message.ok)}</p>}
      <button>{t('Confirm')}</button>
      <p className="muted">
        {t('No email? Check your spam folder.')}{' '}
        <button type="button" className="link" onClick={resend}>{t('Send another code')}</button>
      </p>
      <p className="muted">{t('Wrong address? Log out and sign up again.')} <button type="button" className="link" onClick={logout}>{t('Log out')}</button></p>
    </form>
  )
}
