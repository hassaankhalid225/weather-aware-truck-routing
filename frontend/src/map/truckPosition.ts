import type { LatLngTuple, Route } from '../lib/types'

export interface TrackPoint {
  t: number // ms timestamp
  p: LatLngTuple
}

/**
 * Time-stamped polyline for a route: every vertex of every risk segment gets a time,
 * interpolated by distance between the segment's two checkpoint ETAs.
 */
export function buildTrack(route: Route): TrackPoint[] {
  const cps = route.checkpoints
  const track: TrackPoint[] = []
  for (const seg of route.segments) {
    const t0 = Date.parse(cps[seg.from].eta)
    const t1 = Date.parse(cps[seg.to].eta)
    const cum = [0]
    for (let i = 1; i < seg.path.length; i++) {
      const [a, b] = [seg.path[i - 1], seg.path[i]]
      const dx = (b[1] - a[1]) * Math.cos((a[0] * Math.PI) / 180)
      cum.push(cum[i - 1] + Math.hypot(b[0] - a[0], dx))
    }
    const total = cum[cum.length - 1] || 1
    seg.path.forEach((p, i) => {
      if (i === 0 && track.length) return
      track.push({ t: t0 + ((t1 - t0) * cum[i]) / total, p })
    })
  }
  return track
}

export function positionAt(track: TrackPoint[], t: number): LatLngTuple | null {
  if (!track.length) return null
  if (t <= track[0].t) return track[0].p
  const last = track[track.length - 1]
  if (t >= last.t) return last.p
  let lo = 0
  let hi = track.length - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (track[mid].t <= t) lo = mid
    else hi = mid
  }
  const a = track[lo]
  const b = track[hi]
  const f = b.t === a.t ? 0 : (t - a.t) / (b.t - a.t)
  return [a.p[0] + (b.p[0] - a.p[0]) * f, a.p[1] + (b.p[1] - a.p[1]) * f]
}
