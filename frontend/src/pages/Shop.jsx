import { useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'
import Checkout from './Checkout.jsx'

// The credit shop: buying (test mode only, nothing is paid) and cashing out for verified teachers.
const STATUS = { pending: 'Waiting for an admin', paid: 'Paid', rejected: 'Rejected: the credits are back' }

export default function Shop() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [buying, setBuying] = useState('10')
  const [step, setStep] = useState('') // '', 'pay' (the payment portal is open) or 'paid'
  const [cashing, setCashing] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/shop').then(setData).catch((err) => setError(err.message)) }, [])

  async function send(e, path, credits) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      setData(await api(path, { method: 'POST', body: { credits: Number(credits) } }))
      setCashing('')
      setStep(path === '/shop/buy' ? 'paid' : '')
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  if (!data) return error ? <p className="error" role="alert">{t(error)}</p> : <p>{t('Loading…')}</p>

  if (step === 'pay') {
    return (
      <Checkout credits={Number(buying)} price={data.buy_rupees} busy={busy} error={error}
        onPay={(e) => send(e, '/shop/buy', buying)} onCancel={() => { setError(''); setStep('') }} />
    )
  }

  return (
    <section className="card">
      <p className="muted">{t('Your credits: {balance}. Free to spend: {free}.', { balance: data.balance, free: data.free })}</p>
      {data.starter_due && (
        <p className="warn">{t('Verify your college to get your 3 starter credits.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}

      {step === 'paid' && <p className="ok" role="status">{t('Payment complete: {credits} credits added.', { credits: Number(buying) })}</p>}

      <h2>{t('Buy credits')}</h2>
      <p>{t('1 credit costs ₹{rupees}.', { rupees: data.buy_rupees })}</p>
      {data.test_mode ? (
        <form onSubmit={(e) => { e.preventDefault(); setError(''); setStep('pay') }}>
          <p className="warn">{t('Test mode: no money is taken.')}</p>
          <label>
            {t('Credits')}
            <input type="number" min="1" max="1000" step="1" required value={buying} onChange={(e) => { setBuying(e.target.value); setStep('') }} />
          </label>
          <button disabled={busy}>{t('Buy for ₹{total}', { total: Number(buying) * data.buy_rupees })}</button>
        </form>
      ) : <p className="muted">{t("buying credits isn't open yet")}</p>}

      <h2>{t('Cash out')}</h2>
      {!data.teacher && <p className="muted">{t('only verified teacher accounts can cash out credits')}</p>}
      {data.teacher && !data.can_redeem && (
        <p className="muted">{t('Verify your college to cash out.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {data.can_redeem && (
        <>
          <p>{t('You can cash out {credits} credits. Each pays ₹{rupees}.', { credits: data.redeemable, rupees: data.redeem_rupees })}</p>
          <p className="muted">{t('Only credits earned by teaching count. An admin sends the money and writes to your email.')}</p>
          {data.on_hold > 0 && (
            <p className="muted">{t('On hold: {credits}. Earnings can be cashed out after {days} days.', { credits: data.on_hold, days: data.hold_days })}</p>
          )}
          {data.redeemable > 0 && (
            <form onSubmit={(e) => send(e, '/shop/redeem', cashing)}>
              <label>
                {t('Credits')}
                <input type="number" min="1" max={data.redeemable} step="1" required value={cashing} onChange={(e) => setCashing(e.target.value)} />
              </label>
              <button disabled={busy}>{t('Ask for ₹{total}', { total: Number(cashing) * data.redeem_rupees })}</button>
            </form>
          )}
        </>
      )}
      {data.payouts.length > 0 && (
        <ul className="list">
          {data.payouts.map((p) => (
            <li key={p.id} className="row">
              <span>{new Date(p.at).toLocaleDateString(locale)} · {t('{credits} credits for ₹{rupees}', p)}</span>
              <span className="muted">{t(STATUS[p.status])}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
