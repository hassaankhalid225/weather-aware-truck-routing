/**
 * Tiny external store for the heatmap time (hours after departure, fractional).
 * The slider, the canvas layer and the truck marker subscribe directly, so playing the
 * animation never re-renders the map or the route list.
 */
type Listener = (t: number) => void

export function createClock(initial = 0) {
  let value = initial
  const listeners = new Set<Listener>()
  return {
    get: () => value,
    set(t: number) {
      if (t === value) return
      value = t
      listeners.forEach((l) => l(t))
    },
    subscribe(l: Listener) {
      listeners.add(l)
      return () => listeners.delete(l)
    },
  }
}

export type Clock = ReturnType<typeof createClock>
