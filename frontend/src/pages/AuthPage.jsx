import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { useT } from '../i18n.js'

// Login and sign-up share one form; sign-up adds name and consent.
export default function AuthPage({ mode }) {
  const t = useT()
  const signup = mode === 'signup'
  const { setUser } = useAuth()
  const navigate = useNavigate()
  const [form, setForm] = useState({ name: '', email: '', password: '', consent: false })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = signup ? form : { email: form.email, password: form.password }
      setUser(await api(`/auth/${mode}`, { method: 'POST', body }))
      navigate(signup ? '/profile' : '/skills')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card narrow stagger" onSubmit={submit}>
      <h1>{t(signup ? 'Create your account' : 'Log in')}</h1>
      {signup && (
        <label>{t('Name')}<input value={form.name} onChange={set('name')} required autoComplete="name" /></label>
      )}
      <label>{t('Email')}<input type="email" value={form.email} onChange={set('email')} required autoComplete="email" /></label>
      <label>
        {t('Password')}
        <input type="password" value={form.password} onChange={set('password')} required minLength={signup ? 8 : undefined}
               autoComplete={signup ? 'new-password' : 'current-password'} />
      </label>
      {signup && (
        <label className="check">
          <input type="checkbox" checked={form.consent} onChange={set('consent')} required />
          {t('I agree that my quiz results and progress are stored and shown only to me and my session partners.')}
        </label>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button disabled={busy}>{t(signup ? 'Sign up' : 'Log in')}</button>
      <p className="muted">
        {signup ? <>{t('Already have an account?')} <Link to="/login">{t('Log in')}</Link></>
                : <>{t('New here?')} <Link to="/signup">{t('Create an account')}</Link></>}
      </p>
    </form>
  )
}
