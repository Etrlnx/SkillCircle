import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'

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

export default function SkillTree() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState(null)

  useEffect(() => {
    api('/skill-tree').then((d) => {
      setData(d)
      setSelected(d.nodes.find((n) => n.goal)?.id ?? null)
    }).catch((err) => setError(err.message))
  }, [])

  const view = useMemo(() => data && { ...layout(data.nodes), byId: Object.fromEntries(data.nodes.map((n) => [n.id, n])) }, [data])

  if (error) return <p className="error">{error}</p>
  if (!data) return <p>Loading…</p>

  const { pos, width, height, byId } = view
  const node = selected && byId[selected]
  const onPath = new Set(node ? node.path : [])
  const noMastery = data.nodes.every((n) => n.mastery === 0)

  return (
    <div className="tree-page">
      <section className="card tree-card">
        <h1>Skill tree</h1>
        <p className="muted">
          Prerequisites are on the left. Click a skill to see what you need first.
          {noMastery && ' Mastery comes from quizzes: pick a skill and take its placement quiz.'}
        </p>
        <div className="legend">
          <span className="swatch mastered" /> Mastered ({pct(data.mastered_threshold)}+)
          <span className="swatch progress" /> In progress
          <span className="swatch none" /> Not started
          <span className="swatch goal" /> Your goal
        </div>
        <div className="tree-scroll">
          <svg width={width} height={height} role="group" aria-label="Skill tree">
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
                   aria-label={`${n.name}, mastery ${pct(n.mastery)}`}
                   onClick={() => setSelected(n.id)}
                   onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setSelected(n.id) } }}>
                  <rect width={W} height={H} rx={6} />
                  <text x={10} y={17}>{n.name}</text>
                  <text x={10} y={32} className="sub">{pct(n.mastery)}{n.offered ? ' · teaching' : ''}</text>
                </g>
              )
            })}
          </svg>
        </div>
      </section>

      <aside className="card detail" aria-live="polite">
        {node ? (
          <>
            <h2>{node.name}</h2>
            <p className="muted">{node.domain} · difficulty {node.difficulty}</p>
            <dl>
              <dt>Your mastery</dt><dd>{pct(node.mastery)}{node.mastered && ' (mastered)'}</dd>
              <dt>Readiness</dt><dd>{pct(node.readiness)} <span className="muted">(your weakest prerequisite)</span></dd>
            </dl>
            <p className="row">
              <Link to={`/quiz/placement?skill=${node.id}`}>Placement quiz</Link>
              <Link to={`/quiz/practice?skill=${node.id}`}>Practice</Link>
            </p>
            <h3>Prerequisites not mastered yet</h3>
            {node.missing.length ? (
              <ul>{node.missing.map((id) => <li key={id}>{byId[id].name} ({pct(byId[id].mastery)})</li>)}</ul>
            ) : <p className="muted">None. You're ready for this skill.</p>}
            <h3>Learning path</h3>
            {node.path.length ? (
              <ol>{node.path.map((id) => <li key={id}>{byId[id].name}</li>)}</ol>
            ) : <p className="muted">Nothing left: you've mastered it.</p>}
          </>
        ) : <p className="muted">Select a skill.</p>}
      </aside>
    </div>
  )
}
