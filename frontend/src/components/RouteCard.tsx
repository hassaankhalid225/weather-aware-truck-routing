import { memo, useMemo } from 'react'
import { fmtDuration, fmtMiles, fmtNum, fmtTime } from '../lib/format'
import { LEVELS, LEVEL_LABEL } from '../lib/risk'
import type { LevelKey, Route } from '../lib/types'

function Shield({ letter }: { letter: string }) {
  return (
    <svg className="shield" viewBox="0 0 40 42" aria-hidden="true">
      <path d="M20 2c5 2.6 10.5 3.3 17 2.4C36.8 20 32 32 20 40 8 32 3.2 20 3 4.4 9.5 5.3 15 4.6 20 2z" />
      <text x="20" y="27" textAnchor="middle">{letter}</text>
    </svg>
  )
}

/** Route drawn as one strip, each stretch coloured by its risk level. */
function RiskStrip({ route }: { route: Route }) {
  const runs = useMemo(() => {
    const out: { level: LevelKey; miles: number }[] = []
    for (const s of route.segments) {
      const last = out[out.length - 1]
      if (last && last.level === s.level) last.miles += s.miles
      else out.push({ level: s.level, miles: s.miles })
    }
    return out
  }, [route])
  const total = route.distance_miles || 1
  const summary = LEVELS.filter((l) => route.miles_by_level[l] > 0)
    .map((l) => `${LEVEL_LABEL[l]} ${fmtMiles(route.miles_by_level[l])}`)
    .join(', ')
  return (
    <div className="strip" role="img" aria-label={`Risk along the route: ${summary}`}>
      <div className="strip__bar">
        {runs.map((r, i) => (
          <span key={i} className={`strip__run lvl-${r.level}`} style={{ flexGrow: r.miles / total }} />
        ))}
      </div>
      <div className="strip__ends">
        <span>0</span>
        <span>{fmtMiles(route.distance_miles)}</span>
      </div>
    </div>
  )
}

interface Props {
  route: Route
  selected: boolean
  reason: string | null
  onSelect: (id: string) => void
}

function RouteCard({ route, selected, reason, onSelect }: Props) {
  const via = route.via.length ? route.via.slice(0, 2).join(', ') : 'Local roads'
  const levels = LEVELS.filter((l) => route.miles_by_level[l] > 0)
  return (
    <button
      type="button"
      className={`card ${selected ? 'is-selected' : ''} ${route.recommended ? 'is-recommended' : ''}`}
      aria-pressed={selected}
      onClick={() => onSelect(route.id)}
    >
      {route.recommended && <span className="card__tab">Recommended</span>}
      <span className="card__sign">
        <Shield letter={route.id} />
        <span className="card__title">
          <span className="card__route">Route {route.id}</span>
          <span className="card__via">via {via}</span>
        </span>
        <span className="card__rank" aria-label={`Ranked ${route.rank} of 3`}>#{route.rank}</span>
      </span>

      <span className="card__body">
        <span className="stats">
          <span className="stat"><span className="stat__k">Distance</span><span className="stat__v">{fmtMiles(route.distance_miles)}</span></span>
          <span className="stat"><span className="stat__k">Drive time</span><span className="stat__v">{fmtDuration(route.duration_seconds)}</span></span>
          <span className="stat"><span className="stat__k">Avg risk</span><span className="stat__v">{fmtNum(route.average_risk, 2)}<small> / 4</small></span></span>
        </span>
        <RiskStrip route={route} />
        <span className="levels">
          {levels.map((l) => (
            <span key={l} className="levels__item">
              <span className={`dot lvl-${l}`} aria-hidden="true" />
              {LEVEL_LABEL[l]} <b>{fmtMiles(route.miles_by_level[l])}</b>
            </span>
          ))}
        </span>
        <span className="card__eta">Arrives {fmtTime(route.arrival)}</span>
        {route.provider === 'osrm' && (
          <span className="card__note">Car-router geometry, times scaled to truck speed</span>
        )}
        {reason && <span className="card__reason">{reason}</span>}
      </span>
    </button>
  )
}

export default memo(RouteCard)
