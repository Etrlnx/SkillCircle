import { useEffect, useRef, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'
import { api } from './api.js'
import { useAuth } from './App.jsx'
import { LANGUAGES, useT } from './i18n.js'

// outline icons on a 24x24 grid, one path each
const ICONS = {
  dashboard: 'M3 3h8v8H3zM13 3h8v5h-8zM13 12h8v9h-8zM3 15h8v6H3z',
  skills: 'M9 3h6v5H9zM3 16h6v5H3zM15 16h6v5h-6zM12 8v4M6 16v-4h12v4',
  matches: 'M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a7 7 0 0 1 14 0M16 3.5a4 4 0 0 1 0 7.5M18 15a7 7 0 0 1 4 6',
  plan: 'M10 6h11M10 12h11M10 18h11M3 6l1.5 1.5L7 5M3 12l1.5 1.5L7 11M3 18l1.5 1.5L7 17',
  sessions: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4',
  shop: 'M5 8h14l-1 13H6zM9 8V6a3 3 0 0 1 6 0v2',
  notifications: 'M6 16v-5a6 6 0 0 1 12 0v5l2 2H4zM10 21h4',
  profile: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .8-1 1.7M12 17h.01',
  admin: 'M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z',
  logout: 'M10 4H4v16h6M16 8l4 4-4 4M20 12H9',
  panel: 'M3 4h18v16H3zM9 4v16',
}

export const LINKS = [
  ['/dashboard', 'Dashboard', 'dashboard'],
  ['/skills', 'Skill tree', 'skills'],
  ['/matches', 'Matches', 'matches'],
  ['/plan', 'Study plan', 'plan'],
  ['/sessions', 'Sessions', 'sessions'],
  ['/shop', 'Shop', 'shop'],
  ['/notifications', 'Notifications', 'notifications'],
  ['/profile', 'Profile', 'profile'],
  ['/help', 'Help', 'help'],
]

function Icon({ name }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={ICONS[name]} />
    </svg>
  )
}

const onPhone = () => matchMedia('(max-width: 600px)').matches

// The header when logged in: names when open, icons only when shrunk.
export default function Sidebar({ lang, onLang, unread }) {
  const t = useT()
  const { user } = useAuth()
  // the choice is remembered; until then phones start shrunk
  const [open, setOpen] = useState(() => (localStorage.sidebar ? localStorage.sidebar === 'open' : !onPhone()))
  const toggle = () => {
    localStorage.sidebar = open ? 'closed' : 'open'
    setOpen(!open)
  }
  // the panel stops at the footer's top edge: it gets shorter as the footer scrolls in
  const ref = useRef(null)
  useEffect(() => {
    const footer = document.querySelector('.footer')
    const fit = () => { ref.current.style.maxHeight = `${Math.max(0, Math.min(innerHeight, footer.getBoundingClientRect().top))}px` }
    const resized = new ResizeObserver(fit)
    resized.observe(document.body)
    addEventListener('scroll', fit, { passive: true })
    addEventListener('resize', fit)
    return () => {
      resized.disconnect()
      removeEventListener('scroll', fit)
      removeEventListener('resize', fit)
    }
  }, [])
  async function logout() {
    await api('/auth/logout', { method: 'POST' })
    // a full load: with a route change the signed-in page's own redirect to /login wins
    location.assign(user.teacher ? '/teacher/login' : '/login')
  }
  const links = user.role === 'admin' ? [...LINKS, ['/admin', 'Admin', 'admin']] : LINKS
  const label = t(open ? 'Shrink sidebar' : 'Expand sidebar')
  return (
    <header ref={ref} className={open ? 'sidebar' : 'sidebar collapsed'}>
      <div className="sidebar-top">
        {open && <Link className="brand" to="/">SkillCircle</Link>}
        <button type="button" className="side-item" onClick={toggle} aria-expanded={open} aria-label={label} title={label}>
          <Icon name="panel" />
        </button>
      </div>
      <nav>
        {links.map(([to, name, icon]) => (
          // on a phone the open sidebar covers the page, so picking a tab shrinks it again
          <NavLink key={to} to={to} className={({ isActive }) => (isActive ? 'side-item active' : 'side-item')}
                   title={open ? undefined : t(name)} onClick={() => onPhone() && setOpen(false)}>
            <Icon name={icon} />
            <span className="side-label">{t(name)}</span>
            {to === '/notifications' && unread > 0 && <span className="badge">{unread}</span>}
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-foot">
        <span className="who">{user.name}{user.role === 'admin' && ` (${t('admin')})`}{user.teacher && ` (${t('teacher')})`}</span>
        {user.languages?.length > 0 && (
          <select aria-label={t('Language')} value={lang} onChange={(e) => onLang(e.target.value)}>
            {Object.entries(LANGUAGES).filter(([code]) => user.languages.includes(code))
              .map(([code, name]) => <option key={code} value={code}>{name}</option>)}
          </select>
        )}
        <button type="button" className="side-item" onClick={logout} title={open ? undefined : t('Log out')}>
          <Icon name="logout" />
          <span className="side-label">{t('Log out')}</span>
        </button>
      </div>
    </header>
  )
}
