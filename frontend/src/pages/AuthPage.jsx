import { useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'
import { useT } from '../i18n.js'

const ABOUT = {
  student: ['Teach what you know. Learn what you don\'t.', [
    '3 free credits once you verify your college', 'A skill tree that shows what to learn next', 'Matches by level, language and free hours',
    'Swap directly or in a circle of three', 'English, Hindi and Tamil',
  ]],
  teacher: ['Bring what you teach to students who need it.', [
    'Pass a quiz and a teaching test for each skill', 'Learners see your qualification and institution',
    'Set the hours you are free', 'Earn credits for each session and cash them out once verified',
  ]],
}

// Login and sign-up share one form; sign-up adds name and consent. Teachers have their own pair of pages.
export default function AuthPage({ mode, teacher = false }) {
  const t = useT()
  const signup = mode === 'signup'
  const base = teacher ? '/teacher' : ''
  const { setUser } = useAuth()
  const navigate = useNavigate()
  const { state } = useLocation() // {from}: the page that asked for a login
  const [form, setForm] = useState({ name: '', email: '', password: '', consent: false, qualification: '', institution: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [shown, setShown] = useState(false)
  const reveal = t(shown ? 'Hide password' : 'Show password')
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value })

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = signup ? { ...form, teacher } : { email: form.email, password: form.password, teacher }
      setUser(await api(`/auth/${mode}`, { method: 'POST', body }))
      navigate(signup ? '/profile' : state?.from ?? (teacher ? '/dashboard' : '/skills'))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const [headline, points] = ABOUT[teacher ? 'teacher' : 'student']

  return (
    <div className="auth">
      <aside className="auth-side">
        <p className="eyebrow">{t(teacher ? 'For teachers' : 'For students')}</p>
        <h2>{t(headline)}</h2>
        <ul className="ticks">{points.map((point) => <li key={point}>{t(point)}</li>)}</ul>
      </aside>
    <form className="card narrow stagger" onSubmit={submit}>
      <h1>{t(teacher ? (signup ? 'Create a teacher account' : 'Teacher log in') : signup ? 'Create your account' : 'Log in')}</h1>
      {signup && (
        <label>{t('Name')}<input value={form.name} onChange={set('name')} required autoComplete="name" /></label>
      )}
      {teacher && signup && (
        <>
          <label>{t('Qualification')}<input value={form.qualification} onChange={set('qualification')} required maxLength={100} placeholder={t('e.g. M.Tech, PhD')} /></label>
          <label>{t('College or institution')}<input value={form.institution} onChange={set('institution')} maxLength={100} autoComplete="organization" /></label>
          <p className="muted">{t('Teacher details are not verified yet. To teach a skill you pass its quiz and then its teaching test.')}</p>
        </>
      )}
      <label>{t('Email')}<input type="email" value={form.email} onChange={set('email')} required autoComplete="email" /></label>
      {/* the eye sits outside the label, so the field is still called just "Password" */}
      <div className="password">
        <label>
          {t('Password')}
          <input type={shown ? 'text' : 'password'} value={form.password} onChange={set('password')} required
                 minLength={signup ? 8 : undefined} autoComplete={signup ? 'new-password' : 'current-password'}
                 autoCapitalize="off" spellCheck={false} />
        </label>
        <button type="button" onClick={() => setShown(!shown)} aria-label={reveal} title={reveal}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
            <circle cx="12" cy="12" r="3" />
            {!shown && <path d="M4 4l16 16" />} {/* the icon shows the state: crossed while hidden */}
          </svg>
        </button>
      </div>
      {signup && (
        <label className="check">
          <input type="checkbox" checked={form.consent} onChange={set('consent')} required />
          {t(teacher ? 'I agree that my quiz results and progress are stored and shown only to me and my session partners, and my qualification and institution to people I am matched with.'
            : 'I agree that my quiz results and progress are stored and shown only to me and my session partners.')}
        </label>
      )}
      {signup && <p className="muted"><Link to="/privacy">{t('What we store and who sees it')}</Link></p>}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button disabled={busy}>{t(signup ? 'Sign up' : 'Log in')}</button>
      {!signup && <p className="muted"><Link to="/reset">{t('Forgot your password?')}</Link></p>}
      <p className="muted">
        {signup ? <>{t('Already have an account?')} <Link to={`${base}/login`}>{t('Log in')}</Link></>
                : <>{t('New here?')} <Link to={`${base}/signup`}>{t('Create an account')}</Link></>}
      </p>
      <p className="muted">
        {teacher ? <>{t('Not a teacher?')} <Link to={`/${mode}`} state={state}>{t('Student page')}</Link></>
                 : <>{t('Are you a teacher?')} <Link to={`/teacher/${mode}`} state={state}>{t('Teacher page')}</Link></>}
      </p>
    </form>
    </div>
  )
}
