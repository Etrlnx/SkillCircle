import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api.js'
import { useT } from '../i18n.js'
import Safety from '../Safety.jsx'
import { Confirm } from './Sessions.jsx'

const TITLES = { placement: 'Placement quiz', teach: 'Teaching test', unified: 'Unified test', practice: 'Practice quiz', pre: 'Pre-session quiz', post: 'Post-session quiz' }
const MAX_STRIKES = 5
const KEEP_ALIVE = 5 * 60000

// Answers wait here until the quiz is submitted, so a login that runs out, a reload or a crash doesn't lose them.
// The server returns the same questions in the same order until then.
const draftKey = (quiz) => `quiz-${quiz.id}`

// iPhone has no element fullscreen; there, leaving the tab or window is still noticed. Some embedded browsers
// never answer the request, so the quiz waits a second at most.
const enterFullscreen = () => Promise.race([
  document.documentElement.requestFullscreen?.().catch(() => {}),
  new Promise((done) => setTimeout(done, 1000)),
])
const leaveFullscreen = () => { if (document.fullscreenElement) document.exitFullscreen().catch(() => {}) }

// After a post-quiz: rate the teacher while the rating can still count, and report a problem.
function AfterSession({ id }) {
  const t = useT()
  const [session, setSession] = useState(null)
  const [error, setError] = useState('')
  const load = useCallback(
    () => api('/sessions').then((all) => setSession(all.find((s) => s.id === id))).catch((err) => setError(err.message)),
    [id],
  )
  useEffect(() => { load() }, [load])

  if (error) return <p className="error" role="alert">{t(error)}</p>
  if (!session) return null
  return (
    <section className="card">
      {!session.settled && !session.learner_confirmed ? (
        <>
          <h2>{t('Rate your teacher')}</h2>
          <Confirm session={session} learner other={session.teacher} onDone={load} />
        </>
      ) : session.review && (
        <p>{t('Your rating')}: {'★'.repeat(session.review.rating)} {session.review.rating}/5</p>
      )}
      <p className="muted">{t('Something went wrong with this session?')}</p>
      <Safety userId={session.teacher_id} name={session.teacher} sessionId={session.id} onBlocked={load} />
    </section>
  )
}

export default function Quiz() {
  const t = useT()
  const { kind } = useParams()
  const [params] = useSearchParams()
  const skill = params.get('skill'), session = Number(params.get('session')), topics = params.get('topics')
  const [quiz, setQuiz] = useState(null)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  // Exam mode. quiz.exam: the server counts strikes (placement, or a session the teacher set); practice is
  // switched on and off here and counted here only.
  const [entered, setEntered] = useState(false) // "Start exam" clicked on this page
  const [practiceExam, setPracticeExam] = useState(false)
  const [strikes, setStrikes] = useState(0)
  const [warning, setWarning] = useState(false)
  const away = useRef(false) // one exit counts once: nothing more until the student returns
  const started = useRef(false)
  const lastPing = useRef(Date.now())
  const [now, setNow] = useState(Date.now())

  const closed = strikes >= MAX_STRIKES
  const running = !!quiz && !result && !closed && (quiz.exam ? entered : practiceExam)

  useEffect(() => {
    if (started.current) return // StrictMode runs effects twice; ask for one quiz
    started.current = true
    const body = kind === 'pre' || kind === 'post' ? { kind, session_id: session }
      : { kind, skill, subtopics: topics?.split(',') }
    api('/quizzes', { method: 'POST', body })
      .then((q) => {
        setStrikes(q.strikes)
        setAnswers(JSON.parse(localStorage.getItem(draftKey(q)) ?? '{}'))
        setNow(Date.now())
        // counted from the seconds the server gives, so a wrong device clock doesn't matter
        setQuiz(q.seconds_left == null ? q : { ...q, deadline: Date.now() + q.seconds_left * 1000 })
      })
      .catch((err) => setError(err.message))
  }, [kind, skill, session, topics])

  useEffect(() => leaveFullscreen, []) // going to another page

  useEffect(() => {
    if (!running) return
    const hidden = () => document.hidden && strike()
    const exited = () => !document.fullscreenElement && strike()
    document.addEventListener('visibilitychange', hidden)
    document.addEventListener('fullscreenchange', exited)
    addEventListener('blur', strike)
    return () => {
      // listeners go first, so leaving fullscreen here is not a strike
      document.removeEventListener('visibilitychange', hidden)
      document.removeEventListener('fullscreenchange', exited)
      removeEventListener('blur', strike)
      leaveFullscreen()
    }
  }, [running])

  // a post-quiz is timed: what is answered when the time runs out is sent as it is
  const left = quiz?.deadline ? Math.max(0, Math.ceil((quiz.deadline - now) / 1000)) : null
  const ticking = left !== null && !result && !closed
  useEffect(() => {
    if (!ticking) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [ticking])
  useEffect(() => {
    if (ticking && left === 0 && (!quiz.exam || quiz.started || entered)) send()
  }, [ticking, left === 0])

  const report = (event) => api(`/quizzes/${quiz.id}/exam`, { method: 'POST', body: { event } })

  // runs a server call with the buttons disabled and its error shown
  async function working(call) {
    setBusy(true)
    setError('')
    try {
      await call()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function strike() {
    if (away.current) return
    away.current = true
    setWarning(true)
    if (quiz.exam) working(async () => setStrikes((await report('leave')).strikes))
    else setStrikes((n) => n + 1)
  }

  // Fullscreen is only allowed straight from a click: working() runs up to its first await at once. It also
  // disables the button, as a second "start" would count as reopening the exam and cost a strike.
  const startExam = () => working(async () => {
    await enterFullscreen()
    const r = await report('start')
    setStrikes(r.strikes)
    if (r.void) leaveFullscreen()
    else setEntered(true)
  })

  const comeBack = () => working(async () => {
    await enterFullscreen()
    if (quiz.exam) {
      // reported again in case the first report was lost; the server counts one exit once
      const r = await report('leave')
      setStrikes(r.strikes)
      if (r.void) return
      await report('return')
    }
    away.current = false
    setWarning(false)
  })

  async function togglePractice() {
    away.current = false
    setWarning(false)
    setStrikes(0)
    if (!practiceExam) await enterFullscreen()
    setPracticeExam(!practiceExam)
  }

  function pick(i, j) {
    const next = { ...answers, [i]: j }
    setAnswers(next)
    localStorage.setItem(draftKey(quiz), JSON.stringify(next))
    // answering reaches the server only on submit, so tell it now and then that they are still here
    if (Date.now() - lastPing.current > KEEP_ALIVE) {
      lastPing.current = Date.now()
      api('/auth/me').catch(() => {})
    }
  }

  function submit(e) {
    e.preventDefault()
    send()
  }

  function send() {
    working(async () => {
      const body = { answers: quiz.questions.map((_, i) => answers[i] ?? null) }
      setResult(await api(`/quizzes/${quiz.id}/answers`, { method: 'POST', body }))
      localStorage.removeItem(draftKey(quiz))
    })
  }

  const back = <p><Link to={session ? '/sessions' : '/skills'}>{t(session ? 'Back to sessions' : 'Back to skill tree')}</Link></p>
  const problem = error && <p className="error" role="alert">{t(error)}</p>
  if (!quiz) return <div className="card">{error ? <>{problem}{back}</> : <p>{t('Loading…')}</p>}</div>

  const status = t('Exam mode on · {count}/5', { count: strikes })
  // on <body>, so it stays in the corner whatever the page does; styles.css keeps a strip free for it
  const dock = !result && !closed && (quiz.exam || kind === 'practice' || ticking) && createPortal(
    <div className="examdock">
      {ticking && (
        <p role="timer">{t('Time left: {time}', { time: `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}` })}</p>
      )}
      {quiz.exam && <p role="status">{status}</p>}
      {kind === 'practice' && (
          <button type="button" className={practiceExam ? undefined : 'secondary'} onClick={togglePractice}>
            {practiceExam ? status : t('Exam mode off')}
          </button>
        )}
    </div>,
    document.body,
  )

  let screen
  if (closed) {
    screen = (
      <div className="card">
        <h1>{t(TITLES[kind])}</h1>
        <p className="error" role="alert">
          {t(quiz.exam ? 'Attempt void: you reached 5 strikes, so nothing was graded and your mastery has not changed.'
            : 'Practice quiz closed: you reached 5 strikes. Your mastery has not changed.')}
        </p>
        {back}
      </div>
    )
  } else if (quiz.exam && !entered && !result) {
    screen = (
      <div className="card">
        <h1>{t(TITLES[kind])}</h1>
        <ul>
          <li>{t('This quiz runs in exam mode, in fullscreen where your browser supports it.')}</li>
          <li>{t('You get a strike each time you switch tab or window, or leave fullscreen.')}</li>
          <li>{t('Leaving this page and coming back also costs a strike.')}</li>
          <li>{t('On the 5th strike the attempt is void: nothing is graded and your mastery does not change.')}</li>
          <li>{t("Questions and options can't be copied.")}</li>
          {kind === 'teach' && <li>{t('Answer 8 of the 10 questions correctly to pass.')}</li>}
        </ul>
        {quiz.started && <p className="warn">{t('Strikes so far: {count} of 5.', { count: strikes })}</p>}
        {problem}
        <button type="button" disabled={busy} onClick={startExam}>{t('Start exam')}</button>
        {back}
      </div>
    )
  } else if (running && warning) {
    screen = (
      <div className="card" role="alertdialog" aria-labelledby="strike">
        <h1 id="strike">{t('Strike {count} of 5', { count: strikes })}</h1>
        <p className="warn">{t('You left the quiz. Strikes left: {left}.', { left: MAX_STRIKES - strikes })}</p>
        {problem}
        <button type="button" autoFocus disabled={busy} onClick={comeBack}>
          {t(document.fullscreenEnabled ? 'Return to fullscreen' : 'Return to quiz')}
        </button>
        {error && back}
      </div>
    )
  } else {
    screen = (
      <form className={running ? 'card exam' : 'card'} onSubmit={submit}>
        <h1>{t(TITLES[kind])}</h1>
        {!result && <p className="muted">{t('Quiz questions are in English. Your answers are kept on this device until you submit them.')}</p>}
        {quiz.questions.map((q, i) => {
          const review = result?.review?.find((r) => r.id === q.id)
          return (
            <fieldset key={q.id} disabled={!!result}>
              <legend>{t('Question {number} of {total}', { number: i + 1, total: quiz.questions.length })}</legend>
              <p className="prompt">{q.prompt}</p>
              {q.options.map((option, j) => (
                <label className="check option" key={j}>
                  <input type="radio" name={`q${q.id}`} required checked={answers[i] === j}
                         onChange={() => pick(i, j)} />
                  {option}
                  {review?.answer_index === j && <strong className="ok">{t('✓ correct answer')}</strong>}
                </label>
              ))}
              {review && (
                <p className={review.correct ? 'ok' : 'error'}>
                  {t(review.correct ? 'Right.' : 'Not quite.')} <span className="muted">{review.explanation}</span>
                </p>
              )}
            </fieldset>
          )
        })}
        {problem}
        {result ? (
          <>
            <p role="status">
              <strong>{t('You got {score} of {total}.', result)}</strong>{' '}
              {kind === 'teach'
                ? t(result.passed ? 'You passed: you can now list this skill to teach on your profile.'
                  : 'Not passed: you need 8 of 10.')
                : t('Your mastery is {percent}.', { percent: `${Math.round(result.mastery * 100)}%` })}
            </p>
            {back}
          </>
        ) : <button disabled={busy}>{t('Submit answers')}</button>}
      </form>
    )
  }

  return <>{screen}{kind === 'post' && result && <AfterSession id={session} />}{dock}</>
}
