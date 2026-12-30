import { useEffect, useState } from 'react'
import { api } from './api.js'
import { useT } from './i18n.js'

// Phone photos are far over the request limit: redraw at most 1400px wide or tall as a JPEG, as base64.
async function shrink(file) {
  const image = await createImageBitmap(file)
  const scale = Math.min(1, 1400 / Math.max(image.width, image.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(image.width * scale)
  canvas.height = Math.round(image.height * scale)
  canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', 0.8).split(',')[1]
}

// Anyone shows they belong to a college: a code emailed there, or failing that the ID card for an admin. It brings
// the starter credits, and a teacher needs it to cash out.
export default function Verify() {
  const t = useT()
  const [state, setState] = useState(null)
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [code, setCode] = useState('')
  const [number, setNumber] = useState('')
  const [file, setFile] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { api('/verification').then(setState).catch((err) => setError(err.message)) }, [])

  const run = (work) => async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      await work()
    } catch (err) {
      setError(err.message)
    }
    setBusy(false)
  }
  const sendCode = run(async () => {
    await api('/verification/email', { method: 'POST', body: { email } })
    setSent(true)
  })
  const enterCode = run(async () => setState(await api('/verification/code', { method: 'POST', body: { code } })))
  const upload = run(async () => {
    const image = await shrink(file).catch(() => { throw new Error('upload a JPEG or PNG photo of the card') })
    setState(await api('/verification/id-card', { method: 'POST', body: { id_number: number, image } }))
  })

  if (!state) return error ? <p className="error" role="alert">{t(error)}</p> : null

  return (
    <section className="card">
      <h2>{t('College verification')}</h2>
      {state.verified ? <p className="ok">{t('Your college membership is verified.')}</p> : (
        <>
          {state.starter_due && <p className="muted">{t('Verifying your college adds your 3 starter credits.')}</p>}
          {state.email_domains.length > 0 && (
            <>
              <form onSubmit={sendCode}>
                <label>
                  {t('College email')}
                  <input type="email" value={email} required onChange={(e) => setEmail(e.target.value)}
                         placeholder={`@${state.email_domains[0]}`} />
                </label>
                <button disabled={busy}>{t('Send code')}</button>
              </form>
              {sent && (
                <form onSubmit={enterCode}>
                  <p className="muted">{t('A code was sent. It works for 10 minutes.')}</p>
                  <label>
                    {t('Code')}
                    <input value={code} required maxLength={6} inputMode="numeric" autoComplete="one-time-code"
                           onChange={(e) => setCode(e.target.value)} />
                  </label>
                  <button disabled={busy}>{t('Verify')}</button>
                </form>
              )}
              <h3>{t('No college email?')}</h3>
            </>
          )}
          {state.pending && <p className="muted">{t('Your ID card is waiting for an admin. Sending again replaces it.')}</p>}
          <form onSubmit={upload}>
            <label>
              {t('ID number on the card')}
              <input value={number} required maxLength={50} onChange={(e) => setNumber(e.target.value)} />
            </label>
            <label>
              {t('Photo of your college ID card')}
              <input type="file" accept="image/jpeg,image/png" required onChange={(e) => setFile(e.target.files[0])} />
            </label>
            <p className="muted">{t('Only admins see the photo, and it is deleted once they decide. The ID number is kept.')}</p>
            <button disabled={busy}>{t('Send for review')}</button>
          </form>
        </>
      )}
      {error && <p className="error" role="alert">{t(error)}</p>}
    </section>
  )
}
