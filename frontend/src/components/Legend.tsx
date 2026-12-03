import { HEAT_LAYERS, LEVELS, LEVEL_LABEL } from '../lib/risk'
import type { HeatLayer, Thresholds } from '../lib/types'

function bandLabels(bounds: number[], unit: string, strictTop: boolean): string[] {
  const [m, h, s, n] = bounds
  const top = strictTop ? `> ${n}` : `≥ ${n}`
  return [`< ${m}`, `${m}–${h}`, `${h}–${s}`, `${s}–${n}`, top].map((x) => `${x} ${unit}`)
}

export default function Legend({ layer, thresholds }: { layer: HeatLayer; thresholds: Thresholds | null }) {
  const meta = HEAT_LAYERS.find((l) => l.key === layer)!
  let detail: string[] | null = null
  if (thresholds && layer === 'wind') detail = bandLabels(thresholds.wind_mph, 'mph', false)
  if (thresholds && layer === 'rain') detail = bandLabels(thresholds.rain_in_hr, 'in/hr', true)
  if (thresholds && layer === 'snow') detail = bandLabels(thresholds.snow_in_hr, 'in/hr', true)
  return (
    <aside className="legend" aria-label="Risk legend">
      <p className="legend__title">{layer === 'risk' ? 'Risk level' : layer === 'wind' ? 'Sustained wind' : `${meta.label} per hour`}</p>
      <ul>
        {LEVELS.map((l, i) => (
          <li key={l}>
            <span className={`dot lvl-${l}`} aria-hidden="true" />
            <span>{LEVEL_LABEL[l]}</span>
            {detail && <small>{detail[i]}</small>}
          </li>
        ))}
      </ul>
      {layer === 'risk' && thresholds && (
        <p className="legend__note">
          Includes load rules: &gt;{(thresholds.load_no_travel_lb / 1000).toFixed(0)}k lb in 45+ mph wind is No Travel
        </p>
      )}
    </aside>
  )
}
