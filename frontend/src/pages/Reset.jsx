import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useT } from '../i18n.js'

// Choose a new password with an emailed code.
export default function Reset() {
  const t = useT()
  const [form, setForm] = useState({ email: '', code: '', password: '' })
  const [step, setStep] = useState('email') // then 'code', then 'done'
  const [teacher, setTeacher] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (step === 'email') {
        await api('/auth/reset/code', { method: 'POST', body: { email: form.email } })
        setStep('code')
      } else {
        setTeacher((await api('/auth/reset', { method: 'POST', body: form })).teacher)
        setStep('done')
      }
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }
  const go = (next) => () => { setError(''); setStep(next) }

  if (step === 'done') {
    return (
      <section className="card narrow">
        <h1>{t('Password changed')}</h1>
        <p className="ok" role="status">{t('Your new password works now. Everywhere you were logged in, you are logged out.')}</p>
        <Link className="btn" to={teacher ? '/teacher/login' : '/login'}>{t('Log in')}</Link>
      </section>
    )
  }
  return (
    <form className="card narrow" onSubmit={submit}>
      <h1>{t('Reset your password')}</h1>
      <label>{t('Email')}<input type="email" value={form.email} onChange={set('email')} required autoComplete="email" /></label>
      {step === 'code' && (
        <>
          <p className="muted">{t('If that address has an account, a code is on its way. It works for 10 minutes.')}</p>
          <label>
            {t('Code')}
            <input value={form.code} onChange={set('code')} required maxLength={8} inputMode="numeric"
                   autoComplete="one-time-code" />
          </label>
          <label>
            {t('New password')}
            <input type="password" value={form.password} onChange={set('password')} required minLength={8} maxLength={128}
                   autoComplete="new-password" />
          </label>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
      <button disabled={busy}>{t(step === 'email' ? 'Send code' : 'Change password')}</button>
      <p className="muted">
        {step === 'email'
          ? <button type="button" className="link" onClick={go('code')}>{t('I already have a code')}</button>
          : <button type="button" className="link" onClick={go('email')}>{t('Send another code')}</button>}
      </p>
      <p className="muted"><Link to="/login">{t('Back to log in')}</Link></p>
    </form>
  )
}
