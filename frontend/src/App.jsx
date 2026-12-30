import { createContext, useContext, useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api.js'
import { LangContext, LANGUAGES, LOCALES, useT } from './i18n.js'
import Admin from './pages/Admin.jsx'
import AuthPage from './pages/AuthPage.jsx'
import Confirm from './pages/Confirm.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Help from './pages/Help.jsx'
import Home from './pages/Home.jsx'
import Matches from './pages/Matches.jsx'
import Notifications from './pages/Notifications.jsx'
import PageHead from './PageHead.jsx'
import Privacy from './pages/Privacy.jsx'
import Profile from './pages/Profile.jsx'
import Quiz from './pages/Quiz.jsx'
import Reset from './pages/Reset.jsx'
import Review from './pages/Review.jsx'
import Sessions from './pages/Sessions.jsx'
import Shop from './pages/Shop.jsx'
import SkillTree from './pages/SkillTree.jsx'
import StudyPlan from './pages/StudyPlan.jsx'
import Sidebar, { LINKS } from './Sidebar.jsx'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

function RequireAuth({ children }) {
  const here = useLocation()
  // the login page brings them back here, so a login that ran out doesn't lose their place
  return useAuth().user ? children : <Navigate to="/login" state={{ from: here.pathname + here.search }} replace />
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
function Header({ lang, onLang }) {
  const t = useT()
  const home = useLocation().pathname === '/'
  return (
    <header className="header">
      <Link className="brand" to="/">SkillCircle</Link>
      {home && (
        <nav aria-label={t('On this page')}>
          {ANCHORS.map(([id, name]) => <a key={id} href={`#${id}`}>{t(name)}</a>)}
        </nav>
      )}
      {!useAuth().user && (
        <>
          <Link className="header-login" to="/login">{t('Log in')}</Link>
          <Link className="btn header-join" to="/signup">{t('Create account')}</Link>
        </>
      )}
      <select aria-label={t('Language')} value={lang} onChange={(e) => onLang(e.target.value)}>
        {Object.entries(LANGUAGES).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </select>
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
    if (user?.email_confirmed) api('/dashboard').then((me) => setTeacher(me.teacher)).catch(() => {})
  }, [user?.id, key])
  const shown = ['/skills', teacher ? '/sessions' : '/matches', '/profile']
  const links = user
    ? LINKS.filter(([to]) => user.email_confirmed && shown.includes(to))
    : [['/', 'Home'], ['/signup', 'Sign up'], ['/login', 'Log in'], ['/teacher/signup', 'Teacher sign up'], ['/teacher/login', 'Teacher log in']]
  return (
    <footer className="footer">
      <div>
        <Link className="brand" to="/">SkillCircle</Link>
        <p>{t('Learn by teaching. Peer-to-peer learning for college students.')}</p>
      </div>
      <nav aria-label={t('Footer')}>
        {[...links, ['/privacy', 'Privacy']].map(([to, name]) => <Link key={to} to={to}>{t(name)}</Link>)}
      </nav>
      <p className="copyright">© {new Date().getFullYear()} SkillCircle. {t('All rights reserved.')}</p>
    </footer>
  )
}

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = still checking, null = logged out
  const location = useLocation()
  const from = location.state?.from // where RequireAuth turned them away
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
    if (user?.email_confirmed && !reading) api('/notifications').then((inbox) => setUnread(inbox.unread)).catch(() => {})
    else setUnread(0)
  }, [user?.id, user?.email_confirmed, location.key, reading])

  // The site can be shown in any language ticked on the profile, or in all of them when logged out or none is ticked.
  const [picked, setPicked] = useState(() => localStorage.lang)
  const spoken = user?.languages?.length ? user.languages : Object.keys(LANGUAGES)
  const lang = [picked, 'english', spoken[0]].find((l) => spoken.includes(l)) ?? 'english'
  const pickLang = (next) => setPicked((localStorage.lang = next))
  useEffect(() => { document.documentElement.lang = LOCALES[lang] }, [lang])

  if (user === undefined) return <p className="page">Loading…</p>
  const member = user?.email_confirmed // until then the only page is the one asking for the code

  return (
    <AuthContext.Provider value={{ user, setUser }}>
      <LangContext.Provider value={lang}>
      {member ? <><CreditsBox /><ThemeToggle /></> : <Header lang={lang} onLang={pickLang} />}
      <div className="shell">
      {member && <Sidebar lang={lang} onLang={pickLang} unread={unread} />}
      <main className="page">
        {member && <PageHead />}
        {user && !member && location.pathname !== '/privacy' ? <Confirm /> : <Routes>
          <Route path="/privacy" element={<Privacy />} />
          <Route path="/reset" element={user ? <Navigate to="/profile" replace /> : <Reset />} />
          <Route path="/" element={user ? <Navigate to="/dashboard" replace /> : <Home />} />
          <Route path="/login" element={user ? <Navigate to={from ?? '/dashboard'} replace /> : <AuthPage key="login" mode="login" />} />
          <Route path="/signup" element={user ? <Navigate to="/profile" replace /> : <AuthPage key="signup" mode="signup" />} />
          <Route path="/teacher/login" element={user ? <Navigate to={from ?? '/dashboard'} replace /> : <AuthPage key="teacher-login" mode="login" teacher />} />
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
          <Route path="*" element={<Navigate to={user ? '/dashboard' : '/'} replace />} />
        </Routes>}
      </main>
      </div>
      <Footer />
      </LangContext.Provider>
    </AuthContext.Provider>
  )
}
