import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useT } from '../i18n.js'
// the app's own skill list, so the page never advertises a skill that isn't there
import SKILLS from '../../../synthetic/skills.json'

// Shown to logged-out visitors only. The translations are in strings.js.
// The effects are CSS (see styles.css); every figure on the page is a rule the app really applies.

const ROTATING = ['Python', 'statistics', 'Git', 'SQL', 'machine learning']

const DOMAINS = [
  ['programming', 'Programming', '#087bff'],
  ['data_ml', 'Data & machine learning', '#00a878'],
  ['math', 'Mathematics', '#e8497a'],
  ['web', 'Web development', '#ff7a1a'],
  ['design', 'Design & media', '#9b5de5'],
  ['electronics', 'Electronics', '#c79a00'],
  ['hobby', 'Music, speaking & languages', '#00a6c8'],
]

const PROBLEMS = [
  ['Self-rated skills mislead.', 'Short quizzes measure what you actually know, and you teach only what you have proved.'],
  ['One-way teaching goes unrewarded.', 'Every hour you teach earns credits that pay for your own learning.'],
  ['Direct swaps rarely line up.', 'Three students can teach each other in a loop when two cannot.'],
]

const USES = [
  ['Map your skills', 'A prerequisite tree shows what you have mastered and what to learn before the next topic.', ['Skill tree', 'Goals', 'Zoom']],
  ['Prove what you know', 'Placement quizzes track your mastery. At 85% you can sit the teaching test for that skill.', ['Placement quiz', 'Teaching test', 'Exam mode']],
  ['Find the right peer', 'Matches fit your level, language and free hours, and show why each one was picked.', ['Languages', 'Free hours', 'Reasons shown']],
  ['Swap in circles', 'Swap with one person, or close a loop of three. Swap sessions cost no credits.', ['Two-way', 'Three-way', 'No credits']],
  ['Book and earn', 'Meet online or in person for one hour or more. Teaching earns credits, learning spends them.', ['Online', 'In person', 'Ratings']],
  ['Follow a study plan', 'Pick a goal and get the steps in order, sized to what you still have to learn, each with a peer.', ['Ordered steps', 'Activities', 'Peer per step']],
  ['Stay on track', 'If your mastery stops rising after the expected hours, you hear about it early and can ask for help.', ['Warnings', 'Appeals', 'Weekly streak']],
  ['Stay safe', 'Report or block anyone. Reports and disputed sessions are decided by an admin.', ['Report', 'Block', 'Admin review']],
]

const STEPS = [
  ['Create your account', 'Sign up with your email, then verify your college to get 3 free credits. Teachers have their own sign-up page.'],
  ['Fill in your profile', 'Add the languages you speak, the hours you are free, and the skills you want to learn or teach.'],
  ['Take a placement quiz', 'A short quiz sets your mastery for a skill, so matching starts from evidence.'],
  ['Get matched', 'Send a request to a peer, or accept an exchange circle that includes you.'],
  ['Meet and learn', 'Take the quiz before the session, learn, then take the quiz after it to update your mastery.'],
  ['Confirm and rate', 'Both people report what happened. When the reports match, credits move and the learner rates the session.'],
]

const FIGURES = [
  ['3', 'free credits once your college is verified'],
  ['1', 'credit for each hour you learn from a student'],
  ['0', 'credits for swap sessions, while neither side runs more than 4 hours ahead'],
  ['1.25×', 'the most a teacher can earn per credit, with top ratings'],
]

const ROLES = [
  ['Students', 'Learn and teach from one account.', [
    'Spend credits to learn and earn them back by teaching',
    'Swap skills directly or in a circle of three',
    'Track mastery, hours and your weekly streak',
  ], '/signup', 'Create a student account'],
  ['Teachers', 'A separate account for qualified teachers.', [
    'Show your qualification and institution to matched learners',
    'Pass the same quiz and teaching test for every skill you offer',
    'Charge in credits, and cash them out once your college is verified',
  ], '/teacher/signup', 'Create a teacher account'],
]

const QUESTIONS = [
  ['Do I have to pay to use it?', 'No. You learn with credits: you get 3 once your college is verified and earn more by teaching. Teacher accounts cost more credits, which you can earn the same way or buy in the shop.'],
  ['When can I teach a skill?', 'When your mastery reaches 85% and you pass a 10-question teaching test with at least 8 correct.'],
  ['What if nobody can swap with me?', 'Book one-way with credits, or wait for a circle of three, where each person teaches one and learns from another.'],
  ['Which languages can I use?', 'The site is available in English, Hindi and Tamil; quiz questions and skill names are in English. Matches and group sessions are only with people who share a language with you.'],
  ['Who sees my quiz results?', 'You and your session partners.'],
  ['What if I am not making progress?', 'You are warned once the expected hours are used up without progress. A third warning pauses that topic, and you can appeal with a help ticket.'],
]

function RotatingSkill() {
  const [i, setI] = useState(0)
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = setInterval(() => setI((n) => (n + 1) % ROTATING.length), 2200)
    return () => clearInterval(timer)
  }, [])
  return <strong key={i} className="rotating">{ROTATING[i]}</strong>
}

// the product's three-person exchange: each arrow points from a teacher to their learner
function ExchangeCircle() {
  const t = useT()
  return (
    <figure className="circle">
      <svg viewBox="20 10 280 270" role="img" aria-label={t('Yogesh teaches Adithi Python, Adithi teaches Sam SQL, and Sam teaches Yogesh Git.')}>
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
      <figcaption className="muted">{t('Everyone teaches one person and learns from another.')}</figcaption>
    </figure>
  )
}

// SpotlightCard: the glow follows the pointer
function spotlight(e) {
  const box = e.currentTarget.getBoundingClientRect()
  e.currentTarget.style.setProperty('--x', `${e.clientX - box.left}px`)
  e.currentTarget.style.setProperty('--y', `${e.clientY - box.top}px`)
}

// numbered section label and big two-tone heading
function Head({ no, label, first, second, children }) {
  const t = useT()
  return (
    <div className="section-head reveal">
      <p className="eyebrow"><b>{no}</b> {t(label)}</p>
      {first && <h2>{t(first)} <span>{t(second)}</span></h2>}
      {children && <p className="lead">{t(children)}</p>}
    </div>
  )
}

export default function Home() {
  const t = useT()
  const names = SKILLS.map((s) => s.name)
  return (
    <div className="home">
      <section className="hero">
        <div>
          <p className="eyebrow">{t('Peer-to-peer learning for college students')}</p>
          <h1>
            {t('Learn by teaching.').split(' ').map((word, i) => (
              <span key={word} style={{ '--i': i }}>{word} </span>
            ))}
          </h1>
          <p className="lead">
            {t("SkillCircle is a learning platform where every student is both a learner and a teacher. Teach what you know, and earn the credits to learn what you don't.")}
          </p>
          <p>{t('You could be teaching')} <RotatingSkill /></p>
          <div className="actions">
            <Link className="btn" to="/signup">{t('Create an account')}</Link>
            <Link className="btn secondary" to="/login">{t('Log in')}</Link>
          </div>
          <p>{t('Are you a teacher?')} <Link to="/teacher/signup">{t('Create a teacher account')}</Link> · <Link to="/teacher/login">{t('Teacher log in')}</Link></p>
          <ul className="ticks">
            <li>{t('3 free credits with college verification')}</li>
            <li>{t('Teach only what you have proved')}</li>
            <li>{t('English, Hindi and Tamil')}</li>
          </ul>
        </div>
        <div className="panel">
          <p className="panel-head"><span>{t('A three-person exchange')}</span><span>{t('Conceptual')}</span></p>
          <ExchangeCircle />
          <p className="sticker">{t('No credits change hands')}</p>
        </div>
      </section>

      {/* the list is written twice so the strip can loop; the copy is hidden from screen readers */}
      <div className="ticker">
        <ul aria-label={t('Skills on SkillCircle')}>
          {names.map((n) => <li key={n}>{n}</li>)}
          {names.map((n) => <li key={`again ${n}`} aria-hidden="true">{n}</li>)}
        </ul>
      </div>

      <dl className="stats">
        {[[SKILLS.length, 'skills in the prerequisite tree'], [DOMAINS.length, 'subject areas'], [3, 'interface languages'], [85, '% mastery needed to teach']].map(([n, label]) => (
          <div key={label} className="reveal"><dt>{t(label)}</dt><dd>{n}</dd></div>
        ))}
      </dl>

      <section id="idea">
        <Head no="01" label="The idea" first="You know something" second="a classmate wants to learn.">
          Finding the right person is the hard part. SkillCircle checks what each student knows, matches them, and keeps count so that giving and receiving stay fair.
        </Head>
        <ul className="problems">
          {PROBLEMS.map(([problem, answer]) => (
            <li key={problem} className="reveal"><h3>{t(problem)}</h3><p>{t(answer)}</p></li>
          ))}
        </ul>
      </section>

      <section id="features">
        <Head no="02" label="What you can do" first="One place to learn," second="teach and keep track." />
        <ol className="uses">
          {USES.map(([title, text, tags], i) => (
            <li key={title} className="spot reveal" onPointerMove={spotlight}>
              <span className="no">{String(i + 1).padStart(2, '0')}</span>
              <h3>{t(title)}</h3>
              <div>
                <p>{t(text)}</p>
                <ul className="tags">{tags.map((tag) => <li key={tag}>{t(tag)}</li>)}</ul>
              </div>
            </li>
          ))}
        </ol>
      </section>

      <section id="how" className="band dark">
        <Head no="03" label="How it works" first="From sign-up" second="to your first session.">
          Six steps. Open one to see what happens.
        </Head>
        <div className="how">
          {STEPS.map(([title, text], i) => (
            <details key={title} name="how" open={i === 0}>
              <summary><span className="no">{String(i + 1).padStart(2, '0')}</span> {t(title)}</summary>
              <p>{t(text)}</p>
            </details>
          ))}
        </div>
      </section>

      <section id="skills">
        <Head no="04" label="Skills" first="Pick what to learn," second="offer what you know.">
          Each skill lists what it builds on, so you always know the next step.
        </Head>
        <ul className="domains">
          {DOMAINS.map(([id, label, colour]) => {
            const list = SKILLS.filter((s) => s.domain === id)
            return (
              <li key={id} className="reveal" style={{ '--c': colour }}>
                <h3>{t(label)} <span>{list.length}</span></h3>
                <ul className="tags">{list.map((s) => <li key={s.id}>{s.name}</li>)}</ul>
              </li>
            )
          })}
        </ul>
      </section>

      <section id="credits" className="band pop">
        <Head no="05" label="Credits" />
        <dl className="figures">
          {FIGURES.map(([n, label]) => (
            <div key={label} className="reveal"><dt>{t(label)}</dt><dd>{n}</dd></div>
          ))}
        </dl>
      </section>

      <section id="roles">
        <Head no="06" label="Who it is for" first="Two kinds of account," second="one standard of proof." />
        <div className="roles">
          {ROLES.map(([title, text, points, to, action]) => (
            <article key={title} className="reveal">
              <h3>{t(title)}</h3>
              <p className="muted">{t(text)}</p>
              <ul className="ticks">{points.map((point) => <li key={point}>{t(point)}</li>)}</ul>
              <Link className="btn" to={to}>{t(action)}</Link>
            </article>
          ))}
        </div>
      </section>

      <section id="questions">
        <Head no="07" label="Questions" first="Good questions," second="straight answers." />
        <div className="faq">
          {QUESTIONS.map(([question, answer]) => (
            <details key={question}>
              <summary>{t(question)}</summary>
              <p>{t(answer)}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="band dark cta">
        <h2 className="reveal">{t('Start with what')} <span>{t('you know.')}</span></h2>
        <p className="lead">{t('Make an account, take one quiz and see who wants to learn from you.')}</p>
        <div className="actions center">
          <Link className="btn" to="/signup">{t('Create an account')}</Link>
          <Link className="btn secondary" to="/login">{t('Log in')}</Link>
        </div>
      </section>
    </div>
  )
}
