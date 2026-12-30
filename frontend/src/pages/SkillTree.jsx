import { useEffect, useMemo, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { useT } from '../i18n.js'

const W = 160, H = 40, GAP_X = 70, GAP_Y = 12, PAD = 10

const pct = (x) => `${Math.round(x * 100)}%`

function state(node) {
  if (node.mastered) return 'mastered'
  if (node.mastery > 0) return 'progress'
  return 'none'
}

// Columns by depth (prerequisites on the left). The first column is sorted by domain; later columns
// sit each skill near the average height of its prerequisites, which keeps edges short and uncrossed.
function layout(nodes) {
  const columns = {}
  for (const n of nodes) (columns[n.depth] ||= []).push(n)
  const pos = {}
  const byName = (a, b) => a.domain.localeCompare(b.domain) || a.name.localeCompare(b.name)
  const centre = (n) => n.prereqs.reduce((sum, p) => sum + pos[p].y, 0) / n.prereqs.length
  for (const depth of Object.keys(columns).map(Number).sort((a, b) => a - b)) {
    const col = columns[depth]
    col.sort(depth === 0 ? byName : (a, b) => centre(a) - centre(b) || byName(a, b))
    let next = PAD // lowest free y in this column
    for (const n of col) {
      const y = depth === 0 ? next : Math.max(next, centre(n))
      pos[n.id] = { x: PAD + depth * (W + GAP_X), y }
      next = y + H + GAP_Y
    }
  }
  const depths = Object.keys(columns).length
  const bottom = Math.max(...Object.values(pos).map((p) => p.y))
  return { pos, width: 2 * PAD + depths * W + (depths - 1) * GAP_X, height: bottom + H + PAD }
}

// Tick what you've learned and take one test over all of it: more and deeper topics, more questions.
function Subtopics({ node }) {
  const t = useT()
  const [chosen, setChosen] = useState([])
  const flip = (id) => setChosen(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id])
  const count = node.subtopics.filter((s) => chosen.includes(s.id)).reduce((n, s) => n + s.depth + 1, 0)
  return (
    <fieldset>
      <legend>{t("Topics you've learned")}</legend>
      {node.subtopics.map((s) => (
        <label className="check option" key={s.id}>
          <input type="checkbox" checked={chosen.includes(s.id)} onChange={() => flip(s.id)} />
          {s.name}
        </label>
      ))}
      {count > 0 && (
        <Link to={`/quiz/unified?skill=${node.id}&topics=${chosen.join(',')}`}>
          {t('Unified test ({count} questions)', { count })}
        </Link>
      )}
    </fieldset>
  )
}

export default function SkillTree() {
  const t = useT()
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)
  const [zoom, setZoom] = useState(1)
  const boxRef = useRef(null)
  const detailRef = useRef(null)

  // Where the details sit under the tree (styles.css), picking a skill goes to them.
  function pick(id) {
    flushSync(() => setSelected(id))
    if (matchMedia('(max-width: 900px)').matches) {
      detailRef.current.focus({ preventScroll: true })
      detailRef.current.scrollIntoView()
    }
  }

  // Scales the tree only, keeping the point (x, y) of its box (default: the middle) where it is.
  function zoomBy(factor, x, y) {
    const box = boxRef.current
    x ??= box.clientWidth / 2
    y ??= box.clientHeight / 2
    const { scrollLeft, scrollTop } = box
    const from = Number(box.dataset.zoom)
    const to = Math.min(2.5, Math.max(0.4, from * factor))
    flushSync(() => setZoom(to))
    box.scrollLeft = ((scrollLeft + x) * to) / from - x
    box.scrollTop = ((scrollTop + y) * to) / from - y
  }

  // A trackpad pinch arrives as a wheel event with ctrlKey, the same as Ctrl + mouse wheel. It has to
  // be a non-passive listener, or the browser zooms the whole page instead.
  useEffect(() => {
    const box = boxRef.current
    if (!box) return
    const onWheel = (e) => {
      if (!e.ctrlKey && !e.metaKey) return // plain scrolling still pans
      e.preventDefault()
      const edge = box.getBoundingClientRect()
      const delta = Math.max(-25, Math.min(25, e.deltaY)) // one mouse notch is ~100, a pinch step a few
      zoomBy(Math.exp(-delta / 100), e.clientX - edge.left, e.clientY - edge.top)
    }
    box.addEventListener('wheel', onWheel, { passive: false })
    return () => box.removeEventListener('wheel', onWheel)
  }, [data])

  useEffect(() => {
    api('/skill-tree').then((d) => {
      setData(d)
      setSelected(d.nodes.find((n) => n.goal)?.id ?? null)
    }).catch((err) => setError(err.message))
  }, [])

  const view = useMemo(() => data && { ...layout(data.nodes), byId: Object.fromEntries(data.nodes.map((n) => [n.id, n])) }, [data])

  if (error) return <p className="error">{t(error)}</p>
  if (!data) return <p>{t('Loading…')}</p>

  const { pos, width, height, byId } = view
  const node = selected && byId[selected]
  const onPath = new Set(node ? node.path : [])
  const noMastery = data.nodes.every((n) => n.mastery === 0)

  return (
    <div className="tree-page">
      <section className="card tree-card">
        <p className="muted">
          {t('Prerequisites are on the left. Click a skill to see what you need first.')}
          {noMastery && ` ${t('Mastery comes from quizzes: pick a skill and take its placement quiz.')}`}
          {` ${t('Pinch or Ctrl + scroll over the tree to zoom. Click the tree to move around with the arrow keys.')}`}
        </p>
        <div className="legend">
          <span><span className="swatch mastered" /> {t('Mastered ({percent}+)', { percent: pct(data.mastered_threshold) })}</span>
          <span><span className="swatch progress" /> {t('In progress')}</span>
          <span><span className="swatch none" /> {t('Not started')}</span>
          <span><span className="swatch goal" /> {t('Your goal')}</span>
        </div>
        <div className="zoom">
          <button type="button" className="secondary" onClick={() => zoomBy(1 / 1.2)} aria-label={t('Zoom out')} title={t('Zoom out')}>−</button>
          <button type="button" className="secondary" onClick={() => zoomBy(1 / zoom)} title={t('Reset zoom')}>{pct(zoom)}</button>
          <button type="button" className="secondary" onClick={() => zoomBy(1.2)} aria-label={t('Zoom in')} title={t('Zoom in')}>+</button>
        </div>
        {/* the box keeps its full-size height, so zooming never moves the rest of the page */}
        <div className="tree-scroll" tabIndex={0} role="region" aria-label={t('Skill tree')} ref={boxRef} data-zoom={zoom} style={{ height: height + 18 }}>
          <svg width={width * zoom} height={height * zoom} viewBox={`0 0 ${width} ${height}`} role="group" aria-label={t('Skill tree')}>
            {data.nodes.flatMap((n) => n.prereqs.map((p) => {
              const a = pos[p], b = pos[n.id]
              const x1 = a.x + W, y1 = a.y + H / 2, x2 = b.x, y2 = b.y + H / 2, mid = (x1 + x2) / 2
              const lit = node && onPath.has(n.id) && onPath.has(p)
              return <path key={`${p}-${n.id}`} className={lit ? 'edge lit' : 'edge'}
                           d={`M${x1},${y1} C${mid},${y1} ${mid},${y2} ${x2},${y2}`} />
            }))}
            {data.nodes.map((n) => {
              const { x, y } = pos[n.id]
              const classes = ['node', state(n), n.goal && 'goal', n.id === selected && 'selected', onPath.has(n.id) && 'onpath']
              return (
                <g key={n.id} className={classes.filter(Boolean).join(' ')} transform={`translate(${x},${y})`}
                   tabIndex={0} role="button" aria-pressed={n.id === selected}
                   aria-label={t('{name}, mastery {percent}', { name: n.name, percent: pct(n.mastery) })}
                   onClick={() => pick(n.id)}
                   onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pick(n.id) } }}>
                  <rect width={W} height={H} rx={6} />
                  <text x={10} y={17}>{n.name}</text>
                  <text x={10} y={32} className="sub">{pct(n.mastery)}{n.offered ? ` · ${t('teaching')}` : ''}</text>
                </g>
              )
            })}
          </svg>
        </div>
      </section>

      <aside className="card detail" aria-live="polite" ref={detailRef} tabIndex={-1}>
        {node ? (
          <>
            <button type="button" className="secondary to-tree" onClick={() => boxRef.current.scrollIntoView({ block: 'center' })}>
              ↑ {t('Back to the tree')}
            </button>
            <h2>{node.name}</h2>
            <p className="muted">{node.domain} · {t('difficulty {level}', { level: node.difficulty })}</p>
            <dl>
              <dt>{t('Your mastery')}</dt><dd>{pct(node.mastery)}{node.mastered && ` ${t('(mastered)')}`}</dd>
              <dt>{t('Readiness')}</dt><dd>{pct(node.readiness)} <span className="muted">{t('(your weakest prerequisite)')}</span></dd>
            </dl>
            <p className="row">
              <Link to={`/quiz/placement?skill=${node.id}`}>{t('Placement quiz')}</Link>
              <Link to={`/quiz/practice?skill=${node.id}`}>{t('Practice')}</Link>
              {node.mastered && <Link to={`/quiz/teach?skill=${node.id}`}>{t('Teaching test')}</Link>}
              {node.subtopics.length > 0 && <Subtopics key={node.id} node={node} />}
            </p>
            <h3>{t('Prerequisites not mastered yet')}</h3>
            {node.missing.length ? (
              <ul>{node.missing.map((id) => <li key={id}>{byId[id].name} ({pct(byId[id].mastery)})</li>)}</ul>
            ) : <p className="muted">{t("None. You're ready for this skill.")}</p>}
            <h3>{t('Learning path')}</h3>
            {node.path.length ? (
              <ol>{node.path.map((id) => <li key={id}>{byId[id].name}</li>)}</ol>
            ) : <p className="muted">{t("Nothing left: you've mastered it.")}</p>}
          </>
        ) : <p className="muted">{t('Select a skill.')}</p>}
      </aside>
    </div>
  )
}
