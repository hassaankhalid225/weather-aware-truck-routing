import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import HeatmapControls from './components/HeatmapControls'
import Legend from './components/Legend'
import RouteCard from './components/RouteCard'
import TripForm, { type FormState } from './components/TripForm'
import { SAMPLE_TRIPS } from './lib/samples'
import { ApiError, fetchHeatmap, planTrip } from './lib/api'
import { createClock } from './lib/clock'
import { localInputToIso, nextHourLocal } from './lib/format'
import type { HeatLayer, Heatmap, TripInput, TripPlan } from './lib/types'
import MapView, { type FocusRequest } from './map/MapView'
import CheckpointLog from './components/CheckpointLog'

type Status = 'idle' | 'loading' | 'ready' | 'error'

const initialForm: FormState = {
  origin: { text: '', place: null },
  destination: { text: '', place: null },
  departure: nextHourLocal(1),
  load: '35000',
  interval: 25,
}

function toInput(form: FormState): TripInput | { error: string; field: string } {
  const place = (v: FormState['origin']) => v.place ?? { query: v.text.trim() }
  if (!form.origin.text.trim()) return { error: 'Enter where the trip starts.', field: 'origin' }
  if (!form.destination.text.trim()) return { error: 'Enter where the trip ends.', field: 'destination' }
  if (!form.departure) return { error: 'Pick a departure time.', field: 'departure' }
  const load = Number(form.load)
  if (!Number.isFinite(load) || load <= 0) return { error: 'Load weight must be more than 0 lb.', field: 'load_lb' }
  return {
    origin: place(form.origin),
    destination: place(form.destination),
    departure: localInputToIso(form.departure),
    load_lb: load,
    interval_miles: form.interval,
  }
}

export default function App() {
  const [form, setForm] = useState<FormState>(initialForm)
  const [plan, setPlan] = useState<TripPlan | null>(null)
  const [status, setStatus] = useState<Status>('idle')
  const [error, setError] = useState<{ message: string; field?: string } | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [heat, setHeat] = useState<Heatmap | null>(null)
  const [heatStatus, setHeatStatus] = useState<Status>('idle')
  const [heatError, setHeatError] = useState<string | null>(null)
  const [heatLayer, setHeatLayer] = useState<HeatLayer>('risk')
  const [focus, setFocus] = useState<FocusRequest | null>(null)
  const clock = useMemo(() => createClock(0), [])
  const planCtrl = useRef<AbortController | null>(null)
  const heatCtrl = useRef<AbortController | null>(null)
  const resultsRef = useRef<HTMLDivElement>(null)

  const loadHeatmap = useCallback((p: TripPlan) => {
    heatCtrl.current?.abort()
    const ctrl = new AbortController()
    heatCtrl.current = ctrl
    setHeat(null)
    setHeatStatus('loading')
    setHeatError(null)
    const request = () =>
      fetchHeatmap(p.routes.map((r) => r.trace), p.request.departure, p.request.load_lb, ctrl.signal)
    // Free weather APIs occasionally rate-limit for a few seconds: retry a gateway error once.
    const retryOnce = (e: Error) =>
      e instanceof ApiError && e.status === 502
        ? new Promise<void>((resolve) => window.setTimeout(resolve, 4000)).then(() => {
            if (ctrl.signal.aborted) throw new DOMException('aborted', 'AbortError')
            return request()
          })
        : Promise.reject(e)
    request()
      .catch(retryOnce)
      .then((h) => {
        setHeat(h)
        setHeatStatus('ready')
      })
      .catch((e: Error) => {
        if (e.name === 'AbortError') return
        setHeatStatus('error')
        setHeatError(e.message)
      })
  }, [])

  const run = useCallback(
    (f: FormState) => {
      const input = toInput(f)
      if ('error' in input) {
        setError({ message: input.error, field: input.field })
        return
      }
      planCtrl.current?.abort()
      heatCtrl.current?.abort()
      const ctrl = new AbortController()
      planCtrl.current = ctrl
      setStatus('loading')
      setError(null)
      planTrip(input, ctrl.signal)
        .then((p) => {
          setPlan(p)
          setSelectedId(p.recommendation.route_id)
          setStatus('ready')
          clock.set(0)
          loadHeatmap(p)
          requestAnimationFrame(() => resultsRef.current?.focus({ preventScroll: true }))
        })
        .catch((e: Error) => {
          if (e.name === 'AbortError') return
          setStatus('error')
          setError({ message: e.message, field: e instanceof ApiError ? e.field : undefined })
        })
    },
    [clock, loadHeatmap],
  )

  const onSample = (i: number) => {
    const s = SAMPLE_TRIPS[i]
    const next: FormState = {
      ...form,
      origin: { text: s.origin.label, place: s.origin },
      destination: { text: s.destination.label, place: s.destination },
      departure: nextHourLocal(1),
    }
    setForm(next)
    run(next)
  }

  useEffect(() => () => {
    planCtrl.current?.abort()
    heatCtrl.current?.abort()
  }, [])

  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null
  const arrivalHours = selected && plan
    ? (Date.parse(selected.arrival) - Date.parse(heat?.start ?? plan.request.departure)) / 3_600_000
    : null
  const ordered = plan ? [...plan.routes].sort((a, b) => a.rank - b.rank) : []
  const fieldError = error?.field ? { field: error.field, message: error.message } : null

  return (
    <div className="app">
      <header className="masthead">
        <div className="masthead__sign">
          <span className="masthead__eyebrow">Pre-trip check</span>
          <h1>Weather Route Check</h1>
        </div>
        <p className="masthead__sub">
          Three truck routes, scored on the forecast for the hour you reach each checkpoint.
        </p>
      </header>

      <main className="layout">
        <aside className="panel" aria-label="Trip and routes">
          <TripForm value={form} onChange={setForm} onSubmit={() => run(form)} onSample={onSample}
            busy={status === 'loading'} fieldError={fieldError} />

          {error && !error.field && (
            <div className="alert" role="alert">
              <strong>Couldn’t plan this trip.</strong> {error.message}
            </div>
          )}

          <div className="results" ref={resultsRef} tabIndex={-1} aria-live="polite" aria-busy={status === 'loading'}>
            {status === 'loading' && (
              <div className="skeletons" aria-label="Loading routes">
                {[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}
              </div>
            )}
            {status !== 'loading' && plan && (
              <>
                <div className="results__head">
                  <h2>Routes</h2>
                  <p>Ranked by No Travel, then Severe and High miles, then average risk, then time.</p>
                </div>
                {plan.warnings.map((w) => <p key={w} className="warn">{w}</p>)}
                <div className="cards">
                  {ordered.map((r) => (
                    <RouteCard key={r.id} route={r} selected={r.id === selectedId}
                      reason={r.recommended ? plan.recommendation.reason : null} onSelect={setSelectedId} />
                  ))}
                </div>
                {selected && (
                  <CheckpointLog route={selected}
                    onFocus={(index) => setFocus({ routeId: selected.id, index, nonce: Date.now() })} />
                )}
              </>
            )}
            {status === 'idle' && !plan && (
              <p className="empty">
                Enter a trip or pick a sample above. You’ll get three routes with checkpoint
                weather, a risk score for each, and the one to drive.
              </p>
            )}
          </div>
        </aside>

        <section className="stage" aria-label="Map">
          <MapView plan={status === 'loading' ? null : plan} selectedId={selectedId} onSelect={setSelectedId}
            heat={heat} heatLayer={heatLayer} clock={clock} focus={focus} />
          <Legend layer={heatLayer} thresholds={plan?.thresholds ?? null} />
          <HeatmapControls status={plan ? heatStatus : 'idle'} error={heatError}
            onRetry={() => plan && loadHeatmap(plan)} layer={heatLayer} onLayer={setHeatLayer}
            clock={clock} start={heat?.start ?? null} arrivalHours={arrivalHours} />
          {status === 'loading' && (
            <div className="stage__loading" role="status">
              <span className="spin spin--dark" aria-hidden="true" /> Routing and pulling forecasts…
            </div>
          )}
        </section>
      </main>
    </div>
  )
}
