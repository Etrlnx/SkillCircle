import { useContext, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { LangContext, LOCALES, useT } from '../i18n.js'
import Checkout from './Checkout.jsx'

// The credit shop: buying (test mode only, nothing is paid) and cashing out for verified teachers.
const STATUS = { pending: 'Waiting for an admin', paid: 'Paid', rejected: 'Rejected: the credits are back' }

// What the buttons offer. Buying more than 1 credit is 10% off; cashing out always pays the full rate.
// Before real payments, move the discount to core/credits.py: the server must set the price.
const PACKS = [1, 3, 10, 30]
const DISCOUNT = 10 // %

function Packs({ label, rupees, discount = 0, most = Infinity, onPick }) {
  const t = useT()
  return (
    <div className="packs" role="group" aria-label={label}>
      {PACKS.map((credits) => {
        const off = credits > 1 ? discount : 0
        const full = credits * rupees
        const total = full * (100 - off) / 100
        return (
          <button key={credits} type="button" className="secondary" disabled={credits > most} onClick={() => onPick({ credits, full, total, off })}>
            <strong>{credits === 1 ? t('1 credit') : t('{count} credits', { count: credits })}</strong>{' '}
            <span>{off > 0 && <><s>₹{full}</s>{' '}</>}₹{total}</span>{' '}
            {off > 0 && <span className="badge">{t('{percent}% off', { percent: off })}</span>}
          </button>
        )
      })}
    </div>
  )
}

export default function Shop() {
  const t = useT()
  const locale = LOCALES[useContext(LangContext)]
  const [data, setData] = useState(null)
  const [order, setOrder] = useState(null) // what the payment page is open for
  const [done, setDone] = useState('')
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
      setOrder(null)
      setDone(path === '/shop/buy' ? t('Payment complete: {credits} credits added.', { credits }) : '')
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }

  if (!data) return error ? <p className="error" role="alert">{t(error)}</p> : <p>{t('Loading…')}</p>

  const demo = order && (order.cashOut || !data.test_mode) // nothing is sent to the server
  function pay(e) {
    if (!demo) return send(e, '/shop/buy', order.credits)
    e.preventDefault()
    setOrder(null)
    setDone(t('Demo complete: no money moved and your credits did not change.'))
  }
  function pick(next) {
    setError('')
    setDone('')
    setOrder(next)
  }

  if (order) return <Checkout order={order} demo={demo} busy={busy} error={error} onPay={pay} onCancel={() => pick(null)} />

  return (
    <section className="card">
      <p className="muted">{t('Your credits: {balance}. Free to spend: {free}.', { balance: data.balance, free: data.free })}</p>
      {data.starter_due && (
        <p className="warn">{t('Verify your college to get your 3 starter credits.')} <Link to="/profile">{t('Profile')}</Link></p>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}

      {done && <p className="ok" role="status">{done}</p>}

      <h2>{t('Buy credits')}</h2>
      <p>{t('1 credit costs ₹{rupees}.', { rupees: data.buy_rupees })}</p>
      <p className={data.test_mode ? 'warn' : 'muted'}>
        {data.test_mode ? t('Test mode: no money is taken.') : <>{t("buying credits isn't open yet")}. {t('The buttons open a demo.')}</>}
      </p>
      <Packs label={t('Buy credits')} rupees={data.buy_rupees} discount={DISCOUNT} onPick={pick} />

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
              <Packs label={t('Cash out')} rupees={data.redeem_rupees} most={data.redeemable} onPick={({ credits }) => setCashing(String(credits))} />
              <label>
                {t('Credits')}
                <input type="number" min="1" max={data.redeemable} step="1" required value={cashing} onChange={(e) => setCashing(e.target.value)} />
              </label>
              <button disabled={busy}>{t('Ask for ₹{total}', { total: Number(cashing) * data.redeem_rupees })}</button>
            </form>
          )}
        </>
      )}
      {!data.redeemable && (
        <>
          <p className="muted">{t('The buttons open a demo.')}</p>
          <Packs label={t('Cash out')} rupees={data.redeem_rupees} onPick={(x) => pick({ ...x, cashOut: true })} />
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
