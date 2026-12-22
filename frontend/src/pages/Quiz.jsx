import { useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { api } from '../api.js'

const TITLES = { placement: 'Placement quiz', practice: 'Practice quiz', pre: 'Pre-session quiz', post: 'Post-session quiz' }

export default function Quiz() {
  const { kind } = useParams()
  const [params] = useSearchParams()
  const skill = params.get('skill'), session = Number(params.get('session'))
  const [quiz, setQuiz] = useState(null)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const started = useRef(false)

  useEffect(() => {
    if (started.current) return // StrictMode runs effects twice; ask for one quiz
    started.current = true
    const body = kind === 'pre' || kind === 'post' ? { kind, session_id: session } : { kind, skill }
    api('/quizzes', { method: 'POST', body }).then(setQuiz).catch((err) => setError(err.message))
  }, [kind, skill, session])

  async function submit(e) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      const body = { answers: quiz.questions.map((_, i) => answers[i]) }
      setResult(await api(`/quizzes/${quiz.id}/answers`, { method: 'POST', body }))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const back = <p><Link to={session ? '/sessions' : '/skills'}>Back to {session ? 'sessions' : 'skill tree'}</Link></p>
  if (!quiz) return <div className="card">{error ? <><p className="error" role="alert">{error}</p>{back}</> : <p>Loading…</p>}</div>

  return (
    <form className="card" onSubmit={submit}>
      <h1>{TITLES[kind]}</h1>
      {quiz.questions.map((q, i) => {
        const review = result?.review?.find((r) => r.id === q.id)
        return (
          <fieldset key={q.id} disabled={!!result}>
            <legend>Question {i + 1} of {quiz.questions.length}</legend>
            <p className="prompt">{q.prompt}</p>
            {q.options.map((option, j) => (
              <label className="check option" key={j}>
                <input type="radio" name={`q${q.id}`} required checked={answers[i] === j}
                       onChange={() => setAnswers({ ...answers, [i]: j })} />
                {option}
                {review?.answer_index === j && <strong className="ok">✓ correct answer</strong>}
              </label>
            ))}
            {review && (
              <p className={review.correct ? 'ok' : 'error'}>
                {review.correct ? 'Right.' : 'Not quite.'} <span className="muted">{review.explanation}</span>
              </p>
            )}
          </fieldset>
        )
      })}
      {error && <p className="error" role="alert">{error}</p>}
      {result ? (
        <>
          <p role="status">
            You got <strong>{result.score} of {result.total}</strong>. Your mastery is {Math.round(result.mastery * 100)}%.
          </p>
          {back}
        </>
      ) : <button disabled={busy}>Submit answers</button>}
    </form>
  )
}
