export type LevelKey = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel'
export type LatLngTuple = [number, number]

export interface Place {
  label: string
  lat: number
  lon: number
}

export interface Weather {
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
}

export interface Checkpoint {
  index: number
  mile: number
  lat: number
  lon: number
  eta: string
  forecast_time: string | null
  weather: Weather | null
  level: LevelKey
  levels: { wind: LevelKey; rain: LevelKey; snow: LevelKey } | null
  reasons: string[]
}

export interface Segment {
  from: number
  to: number
  level: LevelKey
  miles: number
  path: LatLngTuple[]
}

export interface Route {
  id: string
  provider: 'valhalla' | 'osrm'
  via: string[]
  distance_miles: number
  duration_seconds: number
  arrival: string
  rank: number
  recommended: boolean
  miles_by_level: Record<LevelKey, number>
  average_risk: number
  worst_level: LevelKey
  checkpoints: Checkpoint[]
  segments: Segment[]
  trace: LatLngTuple[]
}

export interface Thresholds {
  wind_mph: number[]
  rain_in_hr: number[]
  snow_in_hr: number[]
  load_no_travel_lb: number
  load_severe_lb: number
  levels: LevelKey[]
}

export interface TripPlan {
  request: {
    origin: LatLngTuple
    destination: LatLngTuple
    departure: string
    load_lb: number
    interval_miles: number
  }
  routes: Route[]
  recommendation: { route_id: string; reason: string; order: string[] }
  warnings: string[]
  thresholds: Thresholds
}

export type HeatLayer = 'risk' | 'wind' | 'rain' | 'snow'

export interface Heatmap {
  start: string
  hours: number
  cell_miles: number
  lat_step: number
  lon_step: number
  points: LatLngTuple[]
  frames: Record<HeatLayer | 'gust', (number | null)[][]>
  thresholds: Thresholds
}

export interface TripInput {
  origin: Place | { query: string }
  destination: Place | { query: string }
  departure: string
  load_lb: number
  interval_miles: 10 | 25 | 50
}
