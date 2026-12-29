import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App.jsx'
import './styles.css'

if (localStorage.theme) document.documentElement.dataset.theme = localStorage.theme

// Tints the accent and background by the local clock (styles.css). In development,
// ?daypart=morning|noon|evening|night shows one period without waiting for it.
const preview = import.meta.env.DEV && new URLSearchParams(location.search).get('daypart')
function tint() {
  const h = new Date().getHours()
  document.documentElement.dataset.daypart =
    preview || (h < 5 || h >= 20 ? 'night' : h < 11 ? 'morning' : h < 17 ? 'noon' : 'evening')
}
tint()
setInterval(tint, 60_000)

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </StrictMode>,
)
