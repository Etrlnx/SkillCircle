// The campus clock: free slots are hours of this zone, so session times are shown in it.
export const CAMPUS_ZONE = 'Asia/Kolkata'

// Sessions and quizzes open and close by the server's clock. Every answer states it (to the second), so a device
// whose own clock is wrong still shows the right buttons.
let ahead = 0
export const serverNow = () => new Date(Date.now() + ahead)

// Calls the Flask API. Every error response is JSON with an "error" message, which is thrown.
export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(`/api${path}`, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
  })
  const at = Date.parse(res.headers.get('Date'))
  if (at) ahead = at - Date.now()
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('logged-out'))
    const error = new Error(data.error || `Request failed (${res.status})`)
    error.status = res.status
    throw error
  }
  // the header's credit balance reads this: bookings, purchases and confirmations all move it
  if (method !== 'GET' && !path.startsWith('/auth/')) window.dispatchEvent(new Event('changed'))
  return data
}
