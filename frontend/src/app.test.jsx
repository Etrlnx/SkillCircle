import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { api } from './api.js'
import App from './App.jsx'
import Calendar from './Calendar.jsx'
import { STRINGS } from './i18n.js'
import { clock, daysOf, slotsOf } from './pages/Profile.jsx'
import Quiz from './pages/Quiz.jsx'
import { atNight, fits, freeTimes, slotKey } from './pages/Sessions.jsx'
import StudyPlan from './pages/StudyPlan.jsx'

// {path: [status, body, headers]}: what the server answers; anything else is a 401, as when logged out
let answers
beforeEach(() => {
  answers = {}
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  vi.stubGlobal('fetch', vi.fn(async (url) => {
    const [status, body, headers] = answers[url.replace('/api', '')] ?? [401, { error: 'please log in' }]
    return new Response(JSON.stringify(body), { status, headers })
  }))
})
afterEach(() => {
  cleanup()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

const open = (path) => render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>)

test('api throws the server\'s message and announces a lost login and a change', async () => {
  const heard = []
  const listen = (e) => heard.push(e.type)
  addEventListener('logged-out', listen)
  addEventListener('changed', listen)
  await expect(api('/credits')).rejects.toMatchObject({ message: 'please log in', status: 401 })
  await expect(api('/auth/login', { method: 'POST', body: {} })).rejects.toThrow('please log in') // a wrong password
  expect(heard).toEqual(['logged-out'])
  answers['/sessions'] = [200, []]
  await api('/sessions')
  await api('/sessions', { method: 'POST', body: {} })
  expect(heard).toEqual(['logged-out', 'changed'])
  removeEventListener('logged-out', listen)
  removeEventListener('changed', listen)
})

test('a visitor to a private page gets the login form, which shows why a login failed', async () => {
  answers['/auth/login'] = [401, { error: 'wrong email or password' }]
  open('/sessions')
  await screen.findByRole('heading', { name: 'Log in' })
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.in' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'secret' } })
  fireEvent.submit(screen.getByLabelText('Email').closest('form'))
  expect((await screen.findByRole('alert')).textContent).toBe('wrong email or password')
  const [, sent] = fetch.mock.calls.find(([url]) => url === '/api/auth/login')
  expect(JSON.parse(sent.body)).toEqual({ email: 'a@b.in', password: 'secret', teacher: false })
})

test.each(['/', '/signup', '/teacher/signup', '/reset', '/privacy'])('%s renders for a visitor', async (path) => {
  open(path)
  await waitFor(() => expect(screen.getAllByRole('heading').length).toBeGreaterThan(0))
})

test('the calendar uses campus days: 20:00 UTC on the 14th is already the 15th', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-01-14T20:00:00Z') })
  answers['/activity'] = [200, { '2026-01-02': { learned: 1, taught: 1, quizzes: 0 } }]
  render(<Calendar />)
  await screen.findByText('January 2026')
  expect(screen.getByText('15').getAttribute('aria-current')).toBe('date')
  expect(screen.getByText('16').disabled).toBe(true)
  expect(screen.getByText('2').dataset.level).toBe('2')
  expect(screen.getByText('1').style.gridColumnStart).toBe('4') // 1 January 2026 is a Thursday
})

test('an outdated study plan is shown at once, then replaced by its rewrite', async () => {
  const plan = (hours, outdated) => ({ id: 1, goal: 'sql', hours_per_week: 6, target_date: '2026-03-01', total_hours: hours,
    finish: '2026-02-01', realistic: true, ai_failed: false, steps: [], outdated })
  answers['/study-plans'] = [200, [plan(10, true)]]
  let finish // the model takes its time
  const written = new Promise((resolve) => { finish = resolve })
  const server = fetch
  vi.stubGlobal('fetch', vi.fn(async (url, sent) => {
    if (url !== '/api/study-plans/refresh') return server(url, sent)
    await written
    return new Response(JSON.stringify([plan(12, false)]))
  }))
  answers['/skill-tree'] = [200, { nodes: [{ id: 'sql', name: 'SQL', mastered: false, goal: true }] }]
  render(<StudyPlan />)
  await screen.findByText(/^10 h in total/)
  finish()
  await screen.findByText(/^12 h in total/)
  const refreshes = fetch.mock.calls.filter(([url]) => url === '/api/study-plans/refresh')
  expect(refreshes.map(([, sent]) => sent.method)).toEqual(['POST'])
})

test('booking slots follow the campus clock', () => {
  // Monday 5 January 2026: 10:00 IST is 04:30 UTC. 01:00 on Tuesday still belongs to Monday.
  const ten = new Date('2026-01-05T04:30:00Z')
  expect(slotKey(ten)).toBe('0-10')
  expect(slotKey(new Date('2026-01-05T19:30:00Z'))).toBe('0-1')
  // 10:30 for an hour runs into 11:00, so both half hours must be free
  const halfPast = new Date('2026-01-05T05:00:00Z')
  expect(fits(new Set(['0-10.5']), halfPast, 0.5)).toBe(true)
  expect(fits(new Set(['0-10', '0-10.5']), halfPast, 1)).toBe(false)
  expect(fits(new Set(['0-10.5', '0-11']), halfPast, 1)).toBe(true)
  // 19:00 for one hour ends at 20:00, when meeting in person stops
  const seven = new Date('2026-01-05T13:30:00Z')
  expect([atNight(seven, 1), atNight(seven, 1.5)]).toEqual([false, true])
})

test('free times are kept as hours, and overlapping ones are joined', () => {
  expect([0, 9.5, 12, 23.5, 28].map(clock)).toEqual(['12:00 AM', '9:30 AM', '12:00 PM', '11:30 PM', '4:00 AM'])
  const monday = (...ranges) => [ranges, [], [], [], [], [], []]
  expect(slotsOf(monday([9.5, 10.5]))).toEqual([[0, 9.5]])
  // a duplicate, an overlap and a time over midnight
  const saved = slotsOf(monday([9, 10], [9, 10], [9.5, 11], [23.5, 25]))
  expect(saved).toEqual([[0, 9], [0, 9.5], [0, 10], [0, 23.5], [0, 0]])
  expect(daysOf(saved)).toEqual(monday([9, 11], [23.5, 25]))
})

test('free times are the ones still to come', () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-01-05T04:45:00Z') }) // Monday 10:15 IST
  const found = freeTimes(new Set(['0-10', '0-10.5']))
  expect(found.flatMap((x) => x.times.map((at) => at.toISOString()))).toEqual([
    '2026-01-05T05:00:00.000Z', '2026-01-12T04:30:00.000Z', '2026-01-12T05:00:00.000Z']) // 10:00 today has passed
})

test('every translation keeps the placeholders of its English text', () => {
  const names = (text) => (text.match(/\{\w+\}/g) ?? []).sort()
  for (const [english, translations] of Object.entries(STRINGS)) {
    expect(translations, english).toHaveLength(2)
    for (const text of translations) expect(names(text), english).toEqual(names(english))
  }
})

test('a visitor can read the site in Hindi, and an error with a value in it too', async () => {
  answers['/auth/login'] = [403, { error: 'this account is suspended: spam' }]
  open('/login')
  fireEvent.change(await screen.findByLabelText('Language'), { target: { value: 'hindi' } })
  fireEvent.submit((await screen.findByLabelText('ईमेल')).closest('form'))
  expect((await screen.findByRole('alert')).textContent).toBe('यह खाता निलंबित है: spam')
  localStorage.clear()
})

test('quiz answers survive a login that runs out, and logging in returns to the quiz', async () => {
  const quiz = { id: 7, kind: 'practice', skill: 'sql', exam: false, started: false, strikes: 0,
    questions: [{ id: 1, prompt: 'One?', options: ['a', 'b'] }, { id: 2, prompt: 'Two?', options: ['c', 'd'] }] }
  const me = { id: 1, email: 'a@b.in', name: 'A', role: 'student', email_confirmed: true, languages: ['english'] }
  Object.assign(answers, { '/auth/me': [200, me], '/auth/login': [200, me], '/quizzes': [201, quiz],
    '/dashboard': [200, {}], '/notifications': [200, { unread: 0, items: [] }], '/credits': [200, { balance: 3, committed: 0 }] })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  open('/quiz/practice?skill=sql')
  fireEvent.click(await screen.findByLabelText('b'))
  fireEvent.click(screen.getByLabelText('c'))
  fireEvent.click(screen.getByRole('button', { name: 'Submit answers' })) // the server answers 401
  await screen.findByRole('heading', { name: 'Log in' })
  fireEvent.submit(screen.getByLabelText('Email').closest('form'))
  expect((await screen.findByLabelText('b')).checked).toBe(true)
  expect(screen.getByLabelText('c').checked).toBe(true)
  answers['/quizzes/7/answers'] = [200, { score: 2, total: 2, mastery: 0.5 }]
  fireEvent.click(screen.getByRole('button', { name: 'Submit answers' }))
  await screen.findByText('You got 2 of 2.')
  expect(localStorage.getItem('quiz-7')).toBe(null)
})

test('matches point to group seats only where a teacher has a price', async () => {
  const teacher = (id, price) => ({ teacher_id: id, name: `T${id}`, account: null, price, score: 50, reasons: [], mutual: [], streak: 0 })
  const goal = (skill, x) => ({ skill, blocked: null, teachers: [x] })
  Object.assign(answers, {
    '/auth/me': [200, { id: 1, email: 'a@b.in', name: 'A', role: 'student', email_confirmed: true, languages: ['english'] }],
    '/matches': [200, [goal('sql', teacher(2, null)), goal('git', teacher(3, { per_hour: 10, discount: 0 }))]],
    '/match-requests': [200, []], '/cycles': [200, []], '/skills': [200, []], '/dashboard': [200, {}],
    '/notifications': [200, { unread: 0, items: [] }], '/credits': [200, { balance: 3, committed: 0 }] })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  open('/matches')
  await screen.findByText('T3')
  expect(screen.getAllByRole('link', { name: 'Group sessions' })).toHaveLength(1)
})

test('credits are added only after the demo payment page, which sends no payment details', async () => {
  const shop = { balance: 3, free: 3, buy_rupees: 30, redeem_rupees: 15, test_mode: true, payouts: [] }
  Object.assign(answers, {
    '/auth/me': [200, { id: 1, email: 'a@b.in', name: 'A', role: 'student', email_confirmed: true, languages: ['english'] }],
    '/shop': [200, shop], '/shop/buy': [403, { error: "buying credits isn't open yet" }], '/dashboard': [200, {}],
    '/notifications': [200, { unread: 0, items: [] }], '/credits': [200, { balance: 3, committed: 0 }] })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  const bought = () => fetch.mock.calls.filter(([url]) => url === '/api/shop/buy')
  open('/shop')
  fireEvent.click(await screen.findByRole('button', { name: /^10 credits.*₹270.*10% off$/ }))
  fireEvent.click(screen.getByLabelText('Credit or debit card'))
  expect(screen.getByLabelText('Card number').readOnly).toBe(true)
  expect(bought()).toHaveLength(0)
  fireEvent.click(screen.getByRole('button', { name: 'Pay ₹270' }))
  await screen.findByRole('alert') // refused: still on the payment page
  answers['/shop/buy'] = [200, { ...shop, balance: 13, free: 13 }]
  fireEvent.click(screen.getByRole('button', { name: 'Pay ₹270' }))
  await screen.findByText('Payment complete: 10 credits added.')
  expect(JSON.parse(bought()[1][1].body)).toEqual({ credits: 10 })

  // without test mode both pages are only a show: nothing reaches the server
  cleanup()
  answers['/shop'] = [200, { ...shop, test_mode: false }]
  open('/shop')
  expect((await screen.findAllByText('10% off'))).toHaveLength(3) // 3, 10 and 30 to buy; never 1 credit or a cash-out
  fireEvent.click(await screen.findByRole('button', { name: /^30 credits.*₹810.*10% off$/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Pay ₹810' }))
  await screen.findByText(/^Demo complete/)
  expect(screen.queryByText('Cash out')).toBe(null) // students can't cash out, so they aren't offered it

  cleanup()
  answers['/shop'] = [200, { ...shop, test_mode: false, teacher: true }]
  open('/shop')
  fireEvent.click(await screen.findByRole('button', { name: '30 credits ₹450' }))
  expect(screen.queryByLabelText('Credit or debit card')).toBe(null)
  fireEvent.click(screen.getByRole('button', { name: 'Cash out ₹450' }))
  await screen.findByText(/^Demo complete/)
  expect(fetch.mock.calls.filter(([, sent]) => sent?.method === 'POST')).toHaveLength(2) // the two purchases above
})

test('a post-quiz sends what is answered when its time runs out', async () => {
  answers['/quizzes'] = [201, { id: 7, kind: 'post', exam: false, strikes: 0, seconds_left: 0,
    questions: [{ id: 1, prompt: 'Which?', options: ['a', 'b'] }] }]
  render(
    <MemoryRouter initialEntries={['/quiz/post?session=3']}>
      <Routes><Route path="/quiz/:kind" element={<Quiz />} /></Routes>
    </MemoryRouter>,
  )
  await waitFor(() => expect(fetch.mock.calls.some(([url]) => url === '/api/quizzes/7/answers')).toBe(true))
  const [, sent] = fetch.mock.calls.find(([url]) => url === '/api/quizzes/7/answers')
  expect(JSON.parse(sent.body)).toEqual({ answers: [null] })
})

test('joining asks for a missing meeting link first, then shows Joined, above the booking form', async () => {
  const at = (minutes) => new Date(Date.now() + minutes * 60000).toISOString()
  const session = { id: 5, learner_id: 1, teacher_id: 2, learner: 'A', teacher: 'Ben', skill: 'sql', status: 'scheduled',
    mode: 'online', location: '', hours: 1, starts_at: at(-10), began_at: at(-10), quiz_opens_at: at(40), ends_at: at(50),
    learner_joined: false, teacher_joined: false }
  Object.assign(answers, {
    '/auth/me': [200, { id: 1, email: 'a@b.in', name: 'A', role: 'student', email_confirmed: true, languages: ['english'] }],
    '/sessions': [200, [session]], '/skills': [200, [{ id: 'sql', name: 'SQL' }]], '/teaching-scores': [200, { topics: [] }],
    '/booking-options': [200, { options: [], max_hours: 4 }], '/groups': [200, { groups: [], host_skills: [], min_seats: 3 }],
    '/dashboard': [200, {}], '/notifications': [200, { unread: 0, items: [] }], '/credits': [200, { balance: 3, committed: 0 }] })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  vi.stubGlobal('open', vi.fn())
  const joins = () => fetch.mock.calls.filter(([url]) => url === '/api/sessions/5/join')
  open('/sessions')
  const button = await screen.findByRole('button', { name: 'Join session' })
  const booking = screen.getByRole('heading', { name: 'Book a session' })
  expect(button.compareDocumentPosition(booking) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()

  fireEvent.click(button)
  expect((await screen.findByRole('alert')).textContent).toBe('Add a meeting link first, then join.')
  expect(document.activeElement).toBe(screen.getByLabelText('Meeting link'))
  expect(joins()).toHaveLength(0)

  const linked = { ...session, location: 'https://meet.example/x' }
  answers['/sessions/5/location'] = [200, linked]
  answers['/sessions'] = [200, [linked]]
  fireEvent.change(screen.getByLabelText('Meeting link'), { target: { value: linked.location } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  await screen.findByRole('link', { name: linked.location })
  expect(screen.queryByRole('alert')).toBe(null)
  answers['/sessions/5/join'] = [200, {}]
  answers['/sessions'] = [200, [{ ...linked, learner_joined: true }]]
  fireEvent.click(screen.getByRole('button', { name: 'Join session' }))
  await screen.findByText(/Joined/)
  expect(window.open).toHaveBeenCalledWith(linked.location, '_blank', 'noopener,noreferrer')
  expect(screen.queryByRole('button', { name: 'Join session' })).toBe(null)
})

test('an open Sessions page follows the server: its clock, and a session the other person ended', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  const at = (minutes) => new Date(Date.now() + (minutes + 10) * 60000) // this device is 10 minutes slow
  const session = { id: 5, learner_id: 1, teacher_id: 2, learner: 'A', teacher: 'Ben', skill: 'sql', status: 'scheduled',
    mode: 'online', location: 'x', hours: 1, starts_at: at(-20), began_at: at(-20), quiz_opens_at: at(30), ends_at: at(40),
    learner_joined: true, teacher_joined: true, end_asked_by: 1 }
  const serve = (changes) => { answers['/sessions'] = [200, [{ ...session, ...changes }], { Date: at(0).toUTCString() }] }
  Object.assign(answers, {
    '/auth/me': [200, { id: 1, email: 'a@b.in', name: 'A', role: 'student', email_confirmed: true, languages: ['english'] }],
    '/skills': [200, [{ id: 'sql', name: 'SQL' }]], '/teaching-scores': [200, { topics: [] }],
    '/booking-options': [200, { options: [], max_hours: 4 }], '/groups': [200, { groups: [], host_skills: [], min_seats: 3 }],
    '/dashboard': [200, {}], '/notifications': [200, { unread: 0, items: [] }], '/credits': [200, { balance: 3, committed: 0 }] })
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} })
  const asked = () => fetch.mock.calls.filter(([url]) => url === '/api/sessions').length
  serve({})
  open('/sessions')
  await screen.findByText('Waiting for Ben to end it too.')
  expect(screen.queryByRole('link', { name: 'Post-quiz' })).toBe(null)

  answers['/sessions'] = [500, { error: 'busy' }] // a refresh that fails changes nothing
  await vi.advanceTimersByTimeAsync(15000)
  screen.getByText('Waiting for Ben to end it too.')

  serve({ quiz_opens_at: at(-1), ends_at: at(9) }) // Ben ended it; nobody touches this page
  await vi.advanceTimersByTimeAsync(15000)
  await screen.findByRole('link', { name: 'Post-quiz' })

  serve({ quiz_opens_at: at(-2), ends_at: at(-1) }) // over: it stops asking, so an idle login can run out
  await vi.advanceTimersByTimeAsync(15000)
  await screen.findByText('What happened?')
  const before = asked()
  await vi.advanceTimersByTimeAsync(60000)
  expect(asked()).toBe(before)
})
