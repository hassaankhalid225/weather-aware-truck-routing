import { useEffect, useId, useRef, useState } from 'react'
import { searchPlaces } from '../lib/api'
import type { Place } from '../lib/types'

export interface PlaceValue {
  text: string
  place: Place | null
}

interface Props {
  label: string
  value: PlaceValue
  onChange: (v: PlaceValue) => void
  placeholder: string
  error?: string
  marker: 'A' | 'B'
}

const DEBOUNCE_MS = 280

export default function PlaceInput({ label, value, onChange, placeholder, error, marker }: Props) {
  const id = useId()
  const listId = `${id}-list`
  const [results, setResults] = useState<Place[]>([])
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(-1)
  const [searching, setSearching] = useState(false)
  const typed = useRef(false)

  useEffect(() => {
    const q = value.text.trim()
    if (!typed.current || value.place || q.length < 2) {
      setResults([])
      return
    }
    const ctrl = new AbortController()
    const timer = window.setTimeout(() => {
      setSearching(true)
      searchPlaces(q, ctrl.signal)
        .then((r) => {
          setResults(r)
          setActive(r.length ? 0 : -1)
          setOpen(true)
        })
        .catch(() => setResults([]))
        .finally(() => setSearching(false))
    }, DEBOUNCE_MS)
    return () => {
      ctrl.abort()
      window.clearTimeout(timer)
    }
  }, [value.text, value.place])

  const choose = (p: Place) => {
    typed.current = false
    onChange({ text: p.label, place: p })
    setOpen(false)
    setResults([])
  }

  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open || !results.length) return
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      setActive((a) => (a + 1) % results.length)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      setActive((a) => (a - 1 + results.length) % results.length)
    } else if (e.key === 'Enter' && active >= 0) {
      e.preventDefault()
      choose(results[active])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  const showList = open && results.length > 0
  return (
    <div className={`field place ${error ? 'field--error' : ''}`}>
      <label htmlFor={id} className="field__label">
        <span className="place__marker" aria-hidden="true">{marker}</span>
        {label}
      </label>
      <div className="place__box">
        <input
          id={id}
          type="text"
          role="combobox"
          aria-expanded={showList}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={showList && active >= 0 ? `${listId}-${active}` : undefined}
          aria-invalid={!!error}
          aria-describedby={error ? `${id}-err` : undefined}
          autoComplete="off"
          spellCheck={false}
          placeholder={placeholder}
          value={value.text}
          onChange={(e) => {
            typed.current = true
            onChange({ text: e.target.value, place: null })
          }}
          onKeyDown={onKeyDown}
          onFocus={() => results.length && setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 120)}
        />
        {searching && <span className="place__spin" aria-hidden="true" />}
        {value.place && <span className="place__ok" title="Location confirmed" aria-label="Location confirmed" />}
      </div>
      {showList && (
        <ul id={listId} role="listbox" className="place__list">
          {results.map((r, i) => (
            <li
              key={`${r.label}-${r.lat}`}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? 'is-active' : ''}
              onMouseDown={(e) => {
                e.preventDefault()
                choose(r)
              }}
              onMouseEnter={() => setActive(i)}
            >
              {r.label}
            </li>
          ))}
        </ul>
      )}
      {error && <p id={`${id}-err`} className="field__error">{error}</p>}
    </div>
  )
}
