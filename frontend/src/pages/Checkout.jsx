import { useEffect, useRef, useState } from 'react'
import { useT } from '../i18n.js'

// The payment portal, as a template: it looks like a real one, but every detail is a fixed sample that is never sent.
// For real payments, open the gateway's own checkout instead of these fields, so card details never touch this
// site, and add the credits only after the server has checked the gateway's signature.
const METHODS = {
  upi: ['UPI', [['UPI ID', 'demo@upi']]],
  card: ['Credit or debit card', [
    ['Card number', '4111 1111 1111 1111'], ['Name on card', 'Demo Student'], ['Expiry (MM/YY)', '12/30'], ['CVV', '123']]],
  bank: ['Net banking', [['Bank', 'Demo Bank']]],
}

export default function Checkout({ credits, price, busy, error, onPay, onCancel }) {
  const t = useT()
  const [method, setMethod] = useState('upi')
  const heading = useRef(null)
  useEffect(() => { heading.current.focus() }, [])
  const total = (credits * price).toLocaleString('en-IN')

  return (
    <section className="card">
      <h2 ref={heading} tabIndex={-1}>{t('Payment')}</h2>
      <p className="warn">{t('Demo payment: the details are samples and no money is taken.')}</p>
      <form className="checkout" onSubmit={onPay}>
        <div>
          <fieldset disabled={busy}>
            <legend>{t('Payment method')}</legend>
            {Object.entries(METHODS).map(([id, [name]]) => (
              <label key={id} className="check">
                <input type="radio" name="method" checked={method === id} onChange={() => setMethod(id)} />
                {t(name)}
              </label>
            ))}
          </fieldset>
          <div className="checkout-fields">
            {METHODS[method][1].map(([label, sample]) => (
              <label key={label}>{t(label)}<input readOnly value={sample} /></label>
            ))}
          </div>
        </div>
        <div className="checkout-order">
          <h3>{t('Order summary')}</h3>
          <dl>
            <dt>{t('Credits')}</dt><dd>{credits}</dd>
            <dt>{t('Price per credit')}</dt><dd>₹{price}</dd>
            <dt>{t('Total')}</dt><dd><strong>₹{total}</strong></dd>
          </dl>
          {error && <p className="error" role="alert">{t(error)}</p>}
          <button disabled={busy}>{busy ? t('Processing…') : t('Pay ₹{total}', { total })}</button>
          <button type="button" className="secondary" disabled={busy} onClick={onCancel}>{t('Cancel')}</button>
        </div>
      </form>
    </section>
  )
}
