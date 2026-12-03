import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { Clock } from '../lib/clock'
import { fmtShortTime } from '../lib/format'
import { HEAT_LAYERS } from '../lib/risk'
import type { HeatLayer } from '../lib/types'

const MAX_H = 48
const HOURS_PER_SECOND = 6 // 48 h plays in 8 s

interface Props {
  status: 'idle' | 'loading' | 'ready' | 'error'
  error: string | null
  onRetry: () => void
  layer: HeatLayer
  onLayer: (l: HeatLayer) => void
  clock: Clock
  start: string | null // ISO, hour 0
  arrivalHours: number | null
}

const prefersReducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches

export default function HeatmapControls(props: Props) {
  const { status, error, onRetry, layer, onLayer, clock, start, arrivalHours } = props
  const t = useSyncExternalStore(clock.subscribe, clock.get)
  const [playRequested, setPlaying] = useState(false)
  const raf = useRef(0)
  const ready = status === 'ready'
  const playing = playRequested && ready

  useEffect(() => {
    if (!playing) return
    if (prefersReducedMotion()) {
      // Step whole hours instead of a continuous sweep.
      const id = window.setInterval(() => {
        const next = Math.floor(clock.get()) + 1
        clock.set(next > MAX_H ? 0 : next)
      }, 700)
      return () => window.clearInterval(id)
    }
    let last = performance.now()
    const tick = (now: number) => {
      const dt = (now - last) / 1000
      last = now
      const next = clock.get() + dt * HOURS_PER_SECOND
      clock.set(next > MAX_H ? 0 : next)
      raf.current = requestAnimationFrame(tick)
    }
    raf.current = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf.current)
  }, [playing, clock])

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    const step = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1, PageUp: 6, PageDown: -6 }[e.key]
    if (step !== undefined) {
      e.preventDefault()
      clock.set(Math.max(0, Math.min(MAX_H, Math.round(clock.get()) + step)))
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault()
      clock.set(e.key === 'Home' ? 0 : MAX_H)
    }
  }

  const when = start ? new Date(Date.parse(start) + t * 3_600_000) : null
  const label = when ? `+${Math.floor(t)} h · ${fmtShortTime(when)}` : `+${Math.floor(t)} h`

  return (
    <section className="heatbar" aria-label="Weather forecast along the corridor">
      <div className="heatbar__top">
        <div className="heatbar__layers" role="radiogroup" aria-label="Heatmap layer">
          {HEAT_LAYERS.map((l) => (
            <label key={l.key} className="pill">
              <input type="radio" name="heat-layer" value={l.key} checked={layer === l.key}
                onChange={() => onLayer(l.key)} />
              <span>{l.label}</span>
            </label>
          ))}
        </div>
        <output className="heatbar__time" aria-live="off">{label}</output>
      </div>

      <div className="heatbar__track">
        <button type="button" className="play" onClick={() => setPlaying(!playing)} disabled={!ready}
          aria-label={playing ? 'Pause forecast animation' : 'Play forecast animation'}>
          {playing ? (
            <svg viewBox="0 0 20 20" aria-hidden="true"><rect x="4" y="3" width="4" height="14" rx="1" /><rect x="12" y="3" width="4" height="14" rx="1" /></svg>
          ) : (
            <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M5 3.5v13l11-6.5z" /></svg>
          )}
        </button>
        <div className="slider">
          <input type="range" min={0} max={MAX_H} step="any" value={t} disabled={!ready}
            aria-label="Hours after departure" aria-valuetext={label}
            onChange={(e) => clock.set(Number(e.target.value))} onKeyDown={onKeyDown}
            onPointerDown={() => setPlaying(false)} />
          <div className="slider__ticks" aria-hidden="true">
            {[0, 6, 12, 18, 24, 30, 36, 42, 48].map((h) => (
              <span key={h} style={{ left: `${(h / MAX_H) * 100}%` }}>{h}</span>
            ))}
            {arrivalHours !== null && arrivalHours <= MAX_H && (
              <span className="slider__arrive" style={{ left: `${(arrivalHours / MAX_H) * 100}%` }}>arrive</span>
            )}
          </div>
        </div>
      </div>

      {status === 'loading' && <p className="heatbar__msg"><span className="spin spin--dark" aria-hidden="true" /> Loading the 48-hour forecast grid…</p>}
      {status === 'error' && (
        <p className="heatbar__msg heatbar__msg--err">
          {error} <button type="button" className="linkbtn" onClick={onRetry}>Retry</button>
        </p>
      )}
      {status === 'idle' && <p className="heatbar__msg">Plan a trip to load the forecast heatmap.</p>}
    </section>
  )
}
