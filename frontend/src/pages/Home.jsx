import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'

// Shown to logged-out visitors only, who always get English: so no translations here.
// The effects are CSS versions of React Bits' BlurText, RotatingText and SpotlightCard (see styles.css).

const SKILLS = ['Python', 'statistics', 'Git', 'SQL', 'machine learning']

const USES = [
  ['Map your skills', 'A prerequisite tree shows what you have mastered and what to learn before the next topic.'],
  ['Prove what you know', 'Short quizzes track your mastery. Score high enough and you can teach that skill.'],
  ['Find the right peer', 'Matches fit your level, language and free time, and show why each one was picked.'],
  ['Swap in circles', 'When a direct swap does not line up, three students can teach each other in a loop.'],
  ['Book and earn', 'Meet online or in person. Teaching earns credits, and learning spends them.'],
  ['Follow a study plan', 'Pick a goal and get the steps in order, each with a peer who can teach it.'],
]

const STEPS = [
  ['Take a quiz', 'Choose what you can teach and want to learn, then take a short placement quiz.'],
  ['Get matched', 'Send a request to a peer, or accept an exchange circle.'],
  ['Teach and learn', 'Quizzes before and after each session update your mastery.'],
]

function RotatingSkill() {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = setInterval(() => setI((n) => (n + 1) % SKILLS.length), 2200)
    return () => clearInterval(timer)
  }, [])
  return <strong key={i} className="rotating">{SKILLS[i]}</strong>
}

// the product's three-person exchange: each arrow points from a teacher to their learner
function ExchangeCircle() {
  return (
    <figure className="circle">
      <svg viewBox="20 10 280 270" role="img" aria-label="Yogesh teaches Adithi Python, Adithi teaches Sam SQL, and Sam teaches Yogesh Git.">
        <defs>
          <marker id="tip" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0 0L10 5L0 10z" />
          </marker>
        </defs>
        {['M197.6 56.6A110 110 0 0 1 268.3 179.1', 'M230.7 244.3A110 110 0 0 1 89.3 244.3', 'M51.7 179.1A110 110 0 0 1 122.4 56.6']
          .map((d) => <path key={d} className="flow" d={d} markerEnd="url(#tip)" />)}
        {[[160, 50, 'Yogesh', 'Python'], [255, 215, 'Adithi', 'SQL'], [65, 215, 'Sam', 'Git']].map(([x, y, name, skill]) => (
          <g key={name} className="peer">
            <circle cx={x} cy={y} r="35" />
            <text x={x} y={y - 2}>{name}</text>
            <text x={x} y={y + 14} className="sub">{skill}</text>
          </g>
        ))}
      </svg>
      <figcaption className="muted">Everyone teaches one person and learns from another, and no credits change hands.</figcaption>
    </figure>
  )
}

// SpotlightCard: the glow follows the pointer
function spotlight(e) {
  const box = e.currentTarget.getBoundingClientRect()
  e.currentTarget.style.setProperty('--x', `${e.clientX - box.left}px`)
  e.currentTarget.style.setProperty('--y', `${e.clientY - box.top}px`)
}

export default function Home() {
  return (
    <div className="home">
      <section className="hero">
        <div>
          <h1>
            {['Learn', 'by', 'teaching.'].map((word, i) => (
              <span key={word} style={{ '--i': i }}>{word} </span>
            ))}
          </h1>
          <p className="lead">
            SkillCircle is a peer-to-peer learning platform where every student is both a learner and a teacher.
            Teach what you know, and earn the credits to learn what you don't.
          </p>
          <p>You could be teaching <RotatingSkill /></p>
          <div className="actions">
            <Link className="btn" to="/signup">Create an account</Link>
            <Link className="btn secondary" to="/login">Log in</Link>
          </div>
          <p className="muted">You start with 3 free credits. Available in English, Hindi and Tamil.</p>
        </div>
        <ExchangeCircle />
      </section>

      <section>
        <h2>What you can do with it</h2>
        <ul className="uses">
          {USES.map(([title, text]) => (
            <li key={title} className="reveal">
              <div className="spot" onPointerMove={spotlight}>
                <h3>{title}</h3>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2>How it works</h2>
        <ol className="how">
          {STEPS.map(([title, text]) => (
            <li key={title} className="reveal">
              <h3>{title}</h3>
              <p className="muted">{text}</p>
            </li>
          ))}
        </ol>
        <div className="actions center reveal">
          <Link className="btn" to="/signup">Create an account</Link>
        </div>
      </section>
    </div>
  )
}
