import { createContext, useContext, useEffect, useState } from 'react'
import { Navigate, NavLink, Route, Routes, useNavigate } from 'react-router-dom'
import { api } from './api.js'
import AuthPage from './pages/AuthPage.jsx'
import Profile from './pages/Profile.jsx'
import SkillTree from './pages/SkillTree.jsx'

const AuthContext = createContext(null)
export const useAuth = () => useContext(AuthContext)

function RequireAuth({ children }) {
  return useAuth().user ? children : <Navigate to="/login" replace />
}

function Header() {
  const { user, setUser } = useAuth()
  const navigate = useNavigate()
  async function logout() {
    await api('/auth/logout', { method: 'POST' })
    setUser(null)
    navigate('/login')
  }
  return (
    <header className="header">
      <span className="brand">SkillCircle</span>
      {user && (
        <>
          <nav>
            <NavLink to="/skills">Skill tree</NavLink>
            <NavLink to="/profile">Profile</NavLink>
          </nav>
          <span className="who">{user.name}{user.role === 'admin' && ' (admin)'}</span>
          <button className="link" onClick={logout}>Log out</button>
        </>
      )}
    </header>
  )
}

export default function App() {
  const [user, setUser] = useState(undefined) // undefined = still checking, null = logged out

  useEffect(() => {
    api('/auth/me').then(setUser).catch(() => setUser(null))
  }, [])

  if (user === undefined) return <p className="page">Loading…</p>

  return (
    <AuthContext.Provider value={{ user, setUser }}>
      <Header />
      <main className="page">
        <Routes>
          <Route path="/login" element={user ? <Navigate to="/skills" replace /> : <AuthPage mode="login" />} />
          <Route path="/signup" element={user ? <Navigate to="/profile" replace /> : <AuthPage mode="signup" />} />
          <Route path="/profile" element={<RequireAuth><Profile /></RequireAuth>} />
          <Route path="/skills" element={<RequireAuth><SkillTree /></RequireAuth>} />
          <Route path="*" element={<Navigate to={user ? '/skills' : '/login'} replace />} />
        </Routes>
      </main>
    </AuthContext.Provider>
  )
}
