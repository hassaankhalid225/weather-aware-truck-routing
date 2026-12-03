import type { HeatLayer, LevelKey, Thresholds } from './types'

export const LEVELS: LevelKey[] = ['low', 'moderate', 'high', 'severe', 'no_travel']

export const LEVEL_LABEL: Record<LevelKey, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No Travel',
}

/** Kept in sync with the CSS custom properties --risk-* in index.css. */
export const LEVEL_COLOR: Record<LevelKey, string> = {
  low: '#3f9d6b',
  moderate: '#e9c43b',
  high: '#ef8a2c',
  severe: '#d2333f',
  no_travel: '#6b2a8c',
}

export const LEVEL_RGB: [number, number, number][] = LEVELS.map((k) => {
  const hex = LEVEL_COLOR[k].slice(1)
  return [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16)) as [number, number, number]
})

export const levelIndex = (k: LevelKey) => LEVELS.indexOf(k)

/** Same banding as the backend: lower bound inclusive; rain/snow top band is strict ">". */
export function levelFor(value: number, bounds: number[], strictTop: boolean): number {
  const [m, h, s, n] = bounds
  if (value > n || (!strictTop && value === n)) return 4
  if (value >= s) return 3
  if (value >= h) return 2
  if (value >= m) return 1
  return 0
}

export function layerBounds(layer: Exclude<HeatLayer, 'risk'>, t: Thresholds) {
  if (layer === 'wind') return { bounds: t.wind_mph, strictTop: false }
  if (layer === 'rain') return { bounds: t.rain_in_hr, strictTop: true }
  return { bounds: t.snow_in_hr, strictTop: true }
}

export const HEAT_LAYERS: { key: HeatLayer; label: string; unit: string }[] = [
  { key: 'risk', label: 'Overall risk', unit: '' },
  { key: 'wind', label: 'Wind', unit: 'mph' },
  { key: 'rain', label: 'Rain', unit: 'in/hr' },
  { key: 'snow', label: 'Snow', unit: 'in/hr' },
]
