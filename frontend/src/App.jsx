import { createContext, useContext, useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api.js'
import { LangContext, LOCALES, useT } from './i18n.js'
import Admin from './pages/Admin.jsx'
import AuthPage from './pages/AuthPage.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Help from './pages/Help.jsx'
import Home from './pages/Home.jsx'
import Matches from './pages/Matches.jsx'
import Notifications from './pages/Notifications.jsx'
import PageHead from './PageHead.jsx'
import Profile from './pages/Profile.jsx'
import Quiz from './pages/Quiz.jsx'
import Review from './pages/Review.jsx'
import Sessions from './pages/Sessions.jsx'
import Shop from './pages/Shop.jsx'
import SkillTree from './pages/SkillTree.jsx'
import StudyPlan from './pages/StudyPlan.jsx'
import Sidebar, { LINKS } from './Sidebar.jsx'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

function RequireAuth({ children }) {
  return useAuth().user ? children : <Navigate to="/login" replace />
}

// Rounded-square light/dark switch. The choice is remembered; until then the system setting wins.
function ThemeToggle() {
  const t = useT()
  const [theme, setTheme] = useState(
    () => localStorage.theme ?? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'),
  )
  const dark = theme === 'dark'
  function toggle() {
    const next = dark ? 'light' : 'dark'
    const apply = () => {
      localStorage.theme = document.documentElement.dataset.theme = next
      setTheme(next)
    }
    // crossfades the whole page; browsers without View Transitions just switch
    if (document.startViewTransition) document.startViewTransition(apply)
    else apply()
  }
  const label = t(dark ? 'Switch to light mode' : 'Switch to dark mode')
  return (
    <button type="button" className="theme-toggle" onClick={toggle} aria-label={label} title={label}>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        {dark ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </>
        ) : <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />}
      </svg>
    </button>
  )
}

// Beside the theme toggle: the balance, and the way to the shop. Read again on each page and after every change.
function CreditsBox() {
  const t = useT()
  const { key } = useLocation()
  const [credits, setCredits] = useState(null)
  useEffect(() => {
    const load = () => api('/credits').then(setCredits).catch(() => {})
    load()
    addEventListener('changed', load)
    return () => removeEventListener('changed', load)
  }, [key])
  if (!credits) return null
  const round = (n) => Number(n.toFixed(2))
  const balance = round(credits.balance)
  const free = round(credits.balance - credits.committed)
  return (
    <Link className="credits-box" to="/shop" title={t('Your credits: {balance}. Free to spend: {free}.', { balance, free })}>
      {t('{count} credits', { count: balance })}
    </Link>
  )
}

// home page sections the visitor header jumps to
const ANCHORS = [['features', 'What you can do'], ['how', 'How it works'], ['skills', 'Skills'], ['questions', 'Questions']]

// The top bar for visitors; logged-in users get the Sidebar instead.
function Header() {
  const home = useLocation().pathname === '/'
  return (
    <header className="header">
      <Link className="brand" to="/">SkillCircle</Link>
      {home && (
        <nav aria-label="On this page">
          {ANCHORS.map(([id, name]) => <a key={id} href={`#${id}`}>{name}</a>)}
        </nav>
      )}
      <Link className="header-login" to="/login">Log in</Link>
      <Link className="btn header-join" to="/signup">Create account</Link>
      <ThemeToggle />
    </header>
  )
}

// Company-style footer: a few of the navigation panel's places, then who owns the site.
function Footer() {
  const t = useT()
  const { user } = useAuth()
  const { key } = useLocation()
  // anyone who offers or has taught a skill gets Sessions, everyone else gets Matches
  const [teacher, setTeacher] = useState(false)
  useEffect(() => {
    if (user) api('/dashboard').then((me) => setTeacher(me.teacher)).catch(() => {})
  }, [user?.id, key])
  const shown = ['/skills', teacher ? '/sessions' : '/matches', '/profile']
  const links = user
    ? LINKS.filter(([to]) => shown.includes(to))
    : [['/', 'Home'], ['/signup', 'Sign up'], ['/login', 'Log in'], ['/teacher/signup', 'Teacher sign up'], ['/teacher/login', 'Teacher log in']]
  return (
    <footer className="footer">
      <div>
        <Link className="brand" to="/">SkillCircle</Link>
        <p>{t('Learn by teaching. Peer-to-peer learning for college students.')}</p>
      </div>
      <nav aria-label={t('Footer')}>
        {links.map(([to, name]) => <Link key={to} to={to}>{t(name)}</Link>)}
      </nav>
      <p className="copyright">© {new Date().getFullYear()} SkillCircle. {t('All rights reserved.')}</p>
    </footer>
  )
}

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = still checking, null = logged out
  const location = useLocation()
  const [unread, setUnread] = useState(0)
  const reading = location.pathname === '/notifications'

  useEffect(() => {
    api('/auth/me').then(setUser).catch(() => setUser(null))
  }, [])

  // api.js fires this when the login has run out while the page was open
  useEffect(() => {
    const expired = () => setUser(null)
    addEventListener('logged-out', expired)
    return () => removeEventListener('logged-out', expired)
  }, [])

  // checked on every page change, which is also when due reminders get written
  useEffect(() => {
    if (user && !reading) api('/notifications').then((inbox) => setUnread(inbox.unread)).catch(() => {})
    else setUnread(0)
  }, [user?.id, location.key, reading])

  // The site can be shown in any language ticked on the profile; English when logged out.
  const [picked, setPicked] = useState(() => localStorage.lang)
  const spoken = user?.languages ?? []
  const lang = [picked, 'english', spoken[0]].find((l) => spoken.includes(l)) ?? 'english'
  const pickLang = (next) => setPicked((localStorage.lang = next))
  useEffect(() => { document.documentElement.lang = LOCALES[lang] }, [lang])

  if (user === undefined) return <p className="page">Loading…</p>

  return (
    <AuthContext.Provider value={{ user, setUser }}>
      <LangContext.Provider value={lang}>
      {user ? <><CreditsBox /><ThemeToggle /></> : <Header />}
      <div className="shell">
      {user && <Sidebar lang={lang} onLang={pickLang} unread={unread} />}
      <main className="page">
        {user && <PageHead />}
        <Routes>
          <Route path="/" element={user ? <Navigate to="/skills" replace /> : <Home />} />
          <Route path="/login" element={user ? <Navigate to="/skills" replace /> : <AuthPage key="login" mode="login" />} />
          <Route path="/signup" element={user ? <Navigate to="/profile" replace /> : <AuthPage key="signup" mode="signup" />} />
          <Route path="/teacher/login" element={user ? <Navigate to="/dashboard" replace /> : <AuthPage key="teacher-login" mode="login" teacher />} />
          <Route path="/teacher/signup" element={user ? <Navigate to="/profile" replace /> : <AuthPage key="teacher-signup" mode="signup" teacher />} />
          <Route path="/dashboard" element={<RequireAuth><Dashboard /></RequireAuth>} />
          <Route path="/profile" element={<RequireAuth><Profile /></RequireAuth>} />
          <Route path="/skills" element={<RequireAuth><SkillTree /></RequireAuth>} />
          <Route path="/matches" element={<RequireAuth><Matches /></RequireAuth>} />
          <Route path="/plan" element={<RequireAuth><StudyPlan /></RequireAuth>} />
          <Route path="/sessions" element={<RequireAuth><Sessions /></RequireAuth>} />
          <Route path="/shop" element={<RequireAuth><Shop /></RequireAuth>} />
          <Route path="/notifications" element={<RequireAuth><Notifications /></RequireAuth>} />
          <Route path="/help" element={<RequireAuth><Help /></RequireAuth>} />
          <Route path="/admin" element={user?.role === 'admin' ? <Admin /> : <Navigate to="/skills" replace />} />
          <Route path="/quiz/:kind" element={<RequireAuth><Quiz key={location.key} /></RequireAuth>} />
          <Route path="/review" element={user?.role === 'admin' ? <Review /> : <Navigate to="/skills" replace />} />
          <Route path="*" element={<Navigate to={user ? '/skills' : '/'} replace />} />
        </Routes>
      </main>
      </div>
      <Footer />
      </LangContext.Provider>
    </AuthContext.Provider>
  )
}
