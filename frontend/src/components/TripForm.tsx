import type { FormEvent } from 'react'
import { nextHourLocal } from '../lib/format'
import { SAMPLE_TRIPS } from '../lib/samples'
import PlaceInput, { type PlaceValue } from './PlaceInput'

export interface FormState {
  origin: PlaceValue
  destination: PlaceValue
  departure: string // datetime-local value
  load: string
  interval: 10 | 25 | 50
}

interface Props {
  value: FormState
  onChange: (v: FormState) => void
  onSubmit: () => void
  onSample: (i: number) => void
  busy: boolean
  fieldError: { field?: string; message: string } | null
}

export default function TripForm({ value, onChange, onSubmit, onSample, busy, fieldError }: Props) {
  const set = <K extends keyof FormState>(k: K, v: FormState[K]) => onChange({ ...value, [k]: v })
  const errFor = (f: string) => (fieldError?.field === f ? fieldError.message : undefined)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    onSubmit()
  }
  return (
    <form className="trip" onSubmit={submit} noValidate aria-busy={busy}>
      <PlaceInput marker="A" label="From" placeholder="City, address or terminal"
        value={value.origin} onChange={(v) => set('origin', v)} error={errFor('origin')} />
      <PlaceInput marker="B" label="To" placeholder="City, address or terminal"
        value={value.destination} onChange={(v) => set('destination', v)} error={errFor('destination')} />

      <div className="trip__row">
        <div className={`field ${errFor('departure') ? 'field--error' : ''}`}>
          <label htmlFor="departure" className="field__label">Departure</label>
          <input id="departure" type="datetime-local" required value={value.departure}
            min={nextHourLocal(-1)} max={nextHourLocal(72)}
            onChange={(e) => set('departure', e.target.value)} aria-invalid={!!errFor('departure')} />
          {errFor('departure') && <p className="field__error">{errFor('departure')}</p>}
        </div>
        <div className={`field ${errFor('load_lb') ? 'field--error' : ''}`}>
          <label htmlFor="load" className="field__label">Load weight</label>
          <div className="suffix">
            <input id="load" type="number" inputMode="numeric" min={1} max={80000} step={500} required
              value={value.load} onChange={(e) => set('load', e.target.value)} aria-invalid={!!errFor('load_lb')} />
            <span aria-hidden="true">lb</span>
          </div>
          {errFor('load_lb') && <p className="field__error">{errFor('load_lb')}</p>}
        </div>
      </div>

      <fieldset className="field seg">
        <legend className="field__label">Check weather every</legend>
        <div className="seg__opts">
          {([10, 25, 50] as const).map((n) => (
            <label key={n} className="seg__opt">
              <input type="radio" name="interval" value={n} checked={value.interval === n}
                onChange={() => set('interval', n)} />
              <span>{n} mi</span>
            </label>
          ))}
        </div>
      </fieldset>

      <button type="submit" className="btn-go" disabled={busy}>
        {busy ? <><span className="spin" aria-hidden="true" /> Checking routes…</> : 'Check routes'}
      </button>

      <div className="samples">
        <p className="samples__label">Or try a sample trip</p>
        <div className="samples__list">
          {SAMPLE_TRIPS.map((s, i) => (
            <button key={s.label} type="button" className="sample" onClick={() => onSample(i)} disabled={busy}>
              <span className="sample__name">{s.label}</span>
              <span className="sample__note">{s.note}</span>
            </button>
          ))}
        </div>
      </div>
    </form>
  )
}
