import { createContext, useContext, useEffect, useState } from 'react'
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api } from './api.js'
import { LangContext, LANGUAGES, LOCALES, useT } from './i18n.js'
import Admin from './pages/Admin.jsx'
import AuthPage from './pages/AuthPage.jsx'
import Home from './pages/Home.jsx'
import Matches from './pages/Matches.jsx'
import Notifications from './pages/Notifications.jsx'
import Profile from './pages/Profile.jsx'
import Quiz from './pages/Quiz.jsx'
import Review from './pages/Review.jsx'
import Sessions from './pages/Sessions.jsx'
import SkillTree from './pages/SkillTree.jsx'
import StudyPlan from './pages/StudyPlan.jsx'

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

function Header({ lang, onLang, unread }) {
  const t = useT()
  const { user, setUser } = useAuth()
  const navigate = useNavigate()
  async function logout() {
    await api('/auth/logout', { method: 'POST' })
    setUser(null)
    navigate('/login')
  }
  return (
    <header className="header">
      <Link className="brand" to="/">SkillCircle</Link>
      {user && (
        <>
          <nav>
            <NavLink to="/skills">{t('Skill tree')}</NavLink>
            <NavLink to="/matches">{t('Matches')}</NavLink>
            <NavLink to="/plan">{t('Study plan')}</NavLink>
            <NavLink to="/sessions">{t('Sessions')}</NavLink>
            <NavLink to="/notifications">
              {t('Notifications')}{unread > 0 && <span className="badge">{unread}</span>}
            </NavLink>
            <NavLink to="/profile">{t('Profile')}</NavLink>
            {user.role === 'admin' && <NavLink to="/admin">{t('Admin')}</NavLink>}
          </nav>
          <span className="who">{user.name}{user.role === 'admin' && ` (${t('admin')})`}</span>
          <button className="link" onClick={logout}>{t('Log out')}</button>
        </>
      )}
      {user?.languages?.length > 0 && (
        <select className="lang" aria-label={t('Language')} value={lang} onChange={(e) => onLang(e.target.value)}>
          {Object.entries(LANGUAGES).filter(([code]) => user.languages.includes(code))
            .map(([code, name]) => <option key={code} value={code}>{name}</option>)}
        </select>
      )}
      <ThemeToggle />
    </header>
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
      <Header lang={lang} onLang={pickLang} unread={unread} />
      <main className="page">
        <Routes>
          <Route path="/" element={user ? <Navigate to="/skills" replace /> : <Home />} />
          <Route path="/login" element={user ? <Navigate to="/skills" replace /> : <AuthPage key="login" mode="login" />} />
          <Route path="/signup" element={user ? <Navigate to="/profile" replace /> : <AuthPage key="signup" mode="signup" />} />
          <Route path="/profile" element={<RequireAuth><Profile /></RequireAuth>} />
          <Route path="/skills" element={<RequireAuth><SkillTree /></RequireAuth>} />
          <Route path="/matches" element={<RequireAuth><Matches /></RequireAuth>} />
          <Route path="/plan" element={<RequireAuth><StudyPlan /></RequireAuth>} />
          <Route path="/sessions" element={<RequireAuth><Sessions /></RequireAuth>} />
          <Route path="/notifications" element={<RequireAuth><Notifications /></RequireAuth>} />
          <Route path="/admin" element={user?.role === 'admin' ? <Admin /> : <Navigate to="/skills" replace />} />
          <Route path="/quiz/:kind" element={<RequireAuth><Quiz key={location.key} /></RequireAuth>} />
          <Route path="/review" element={user?.role === 'admin' ? <Review /> : <Navigate to="/skills" replace />} />
          <Route path="*" element={<Navigate to={user ? '/skills' : '/'} replace />} />
        </Routes>
      </main>
      </LangContext.Provider>
    </AuthContext.Provider>
  )
}
