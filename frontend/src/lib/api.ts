import type { Heatmap, LatLngTuple, Place, TripInput, TripPlan } from './types'

export class ApiError extends Error {
  field?: string
  status?: number
  constructor(message: string, field?: string, status?: number) {
    super(message)
    this.field = field
    this.status = status
  }
}

async function call<T>(url: string, init: RequestInit = {}): Promise<T> {
  let resp: Response
  try {
    resp = await fetch(url, {
      ...init,
      headers: { 'Content-Type': 'application/json', ...(init.headers ?? {}) },
    })
  } catch (err) {
    if ((err as Error).name === 'AbortError') throw err
    throw new ApiError('Can’t reach the server. Check your connection and try again.')
  }
  const body = await resp.json().catch(() => null)
  if (!resp.ok) {
    const fields = body?.fields as Record<string, unknown> | undefined
    throw new ApiError(
      body?.error ?? `Request failed (${resp.status}).`,
      fields ? Object.keys(fields)[0] : undefined,
      resp.status,
    )
  }
  return body as T
}

export function searchPlaces(q: string, signal: AbortSignal): Promise<Place[]> {
  return call<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(q)}`, { signal }).then(
    (r) => r.results,
  )
}

export function planTrip(input: TripInput, signal?: AbortSignal): Promise<TripPlan> {
  return call<TripPlan>('/api/routes', { method: 'POST', body: JSON.stringify(input), signal })
}

export function fetchHeatmap(
  traces: LatLngTuple[][],
  departure: string,
  load_lb: number,
  signal?: AbortSignal,
): Promise<Heatmap> {
  return call<Heatmap>('/api/heatmap', {
    method: 'POST',
    body: JSON.stringify({ traces, departure, load_lb }),
    signal,
  })
}
