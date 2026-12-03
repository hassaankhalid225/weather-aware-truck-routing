const timeFmt = new Intl.DateTimeFormat(undefined, {
  weekday: 'short',
  hour: 'numeric',
  minute: '2-digit',
  timeZoneName: 'short',
})
const shortFmt = new Intl.DateTimeFormat(undefined, { weekday: 'short', hour: 'numeric' })

export const fmtTime = (iso: string | Date) => timeFmt.format(new Date(iso))
export const fmtShortTime = (d: Date) => shortFmt.format(d)

export function fmtDuration(seconds: number): string {
  const mins = Math.round(seconds / 60)
  const h = Math.floor(mins / 60)
  const m = mins % 60
  return h ? `${h} h ${String(m).padStart(2, '0')} m` : `${m} min`
}

export const fmtMiles = (mi: number) =>
  `${mi.toLocaleString(undefined, { maximumFractionDigits: mi < 10 ? 1 : 0 })} mi`

export const fmtNum = (n: number, digits = 0) =>
  n.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })

/** Value for <input type="datetime-local"> in the browser's zone, rounded up to the hour. */
export function nextHourLocal(offsetHours = 1): string {
  const d = new Date()
  d.setMinutes(0, 0, 0)
  d.setHours(d.getHours() + offsetHours)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
}

export const localInputToIso = (value: string) => new Date(value).toISOString()
