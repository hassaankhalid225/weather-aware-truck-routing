import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { memo, useEffect, useMemo, useRef } from 'react'
import { CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from 'react-leaflet'
import type { Clock } from '../lib/clock'
import { fmtNum, fmtTime } from '../lib/format'
import { LEVEL_COLOR, LEVEL_LABEL } from '../lib/risk'
import type { HeatLayer, Heatmap, LatLngTuple, Route, TripPlan } from '../lib/types'
import { HeatCanvasLayer } from './HeatCanvasLayer'
import { buildTrack, positionAt } from './truckPosition'

const US_CENTER: LatLngTuple = [39.5, -96]
const renderer = L.canvas({ padding: 0.4, tolerance: 6 })

const endpointIcon = (kind: 'start' | 'end') =>
  L.divIcon({
    className: `endpoint endpoint--${kind}`,
    html: `<span>${kind === 'start' ? 'A' : 'B'}</span>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  })
const START_ICON = endpointIcon('start')
const END_ICON = endpointIcon('end')
const TRUCK_ICON = L.divIcon({
  className: 'truck-marker',
  html: '<span aria-hidden="true"></span>',
  iconSize: [22, 22],
  iconAnchor: [11, 11],
})

function FitToPlan({ plan }: { plan: TripPlan | null }) {
  const map = useMap()
  useEffect(() => {
    if (!plan) return
    const bounds = L.latLngBounds(plan.routes.flatMap((r) => r.trace))
    if (!bounds.isValid()) return
    const narrow = map.getSize().x < 700
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    // Keep the route clear of the legend (top-left) and the forecast bar (bottom).
    map.flyToBounds(bounds, {
      paddingTopLeft: narrow ? [24, 40] : [230, 40],
      paddingBottomRight: narrow ? [24, 170] : [60, 150],
      duration: reduce ? 0 : 0.8,
      animate: !reduce,
    })
  }, [plan, map])
  return null
}

function HeatBridge({ data, layer, clock }: { data: Heatmap | null; layer: HeatLayer; clock: Clock }) {
  const map = useMap()
  const ref = useRef<HeatCanvasLayer | null>(null)
  useEffect(() => {
    const heat = new HeatCanvasLayer()
    heat.addTo(map)
    ref.current = heat
    heat.setTime(clock.get())
    const unsubscribe = clock.subscribe((t) => heat.setTime(t))
    return () => {
      unsubscribe()
      heat.remove()
    }
  }, [map, clock])
  useEffect(() => {
    ref.current?.setData(data, layer)
  }, [data, layer])
  return null
}

function TruckMarker({ route, departure, clock }: { route: Route; departure: string; clock: Clock }) {
  const map = useMap()
  const track = useMemo(() => buildTrack(route), [route])
  useEffect(() => {
    const start = Date.parse(departure)
    const at = (h: number) => positionAt(track, start + h * 3_600_000)
    const marker = L.marker(at(clock.get()) ?? [0, 0], {
      icon: TRUCK_ICON,
      interactive: false,
      keyboard: false,
      zIndexOffset: 1000,
    }).addTo(map)
    const unsubscribe = clock.subscribe((h) => {
      const p = at(h)
      if (p) marker.setLatLng(p)
    })
    return () => {
      unsubscribe()
      marker.remove()
    }
  }, [map, track, departure, clock])
  return null
}

const OtherRoute = memo(function OtherRoute({ route, onSelect }: { route: Route; onSelect: (id: string) => void }) {
  const positions = useMemo(() => route.segments.map((s) => s.path), [route])
  return (
    <Polyline
      positions={positions}
      renderer={renderer}
      pathOptions={{ color: '#5b6b66', weight: 5, opacity: 0.55, dashArray: '1 9', lineCap: 'round' }}
      eventHandlers={{ click: () => onSelect(route.id) }}
    />
  )
})

const SelectedRoute = memo(function SelectedRoute({ route }: { route: Route }) {
  const casing = useMemo(() => route.segments.map((s) => s.path), [route])
  return (
    <>
      <Polyline positions={casing} renderer={renderer} interactive={false}
        pathOptions={{ color: '#13201c', weight: 9, opacity: 0.85, lineJoin: 'round' }} />
      {route.segments.map((s) => (
        <Polyline key={`${route.id}-${s.from}`} positions={s.path} renderer={renderer} interactive={false}
          pathOptions={{ color: LEVEL_COLOR[s.level], weight: 5, opacity: 1, lineJoin: 'round' }} />
      ))}
    </>
  )
})

export interface FocusRequest {
  routeId: string
  index: number
  nonce: number
}

const Checkpoints = memo(function Checkpoints({ route, focus }: { route: Route; focus: FocusRequest | null }) {
  const map = useMap()
  const refs = useRef(new Map<number, L.CircleMarker>())
  useEffect(() => {
    if (!focus || focus.routeId !== route.id) return
    const marker = refs.current.get(focus.index)
    if (!marker) return
    map.setView(marker.getLatLng(), Math.max(map.getZoom(), 8))
    marker.openPopup()
  }, [focus, route.id, map])
  return (
    <>
      {route.checkpoints.map((cp) => (
        <CircleMarker
          key={`${route.id}-${cp.index}`}
          ref={(m) => {
            if (m) refs.current.set(cp.index, m)
            else refs.current.delete(cp.index)
          }}
          center={[cp.lat, cp.lon]}
          radius={cp.level === 'low' ? 4.5 : 6.5}
          renderer={renderer}
          pathOptions={{ color: '#13201c', weight: 1.5, fillColor: LEVEL_COLOR[cp.level], fillOpacity: 1 }}
        >
          <Popup className="cp-popup" maxWidth={280}>
            <div className="cp">
              <div className="cp__head">
                <span className="cp__title">Mile {fmtNum(cp.mile)}</span>
                <span className={`chip chip--${cp.level}`}>{LEVEL_LABEL[cp.level]}</span>
              </div>
              <p className="cp__eta">Arrive {fmtTime(cp.eta)}</p>
              {cp.weather ? (
                <dl className="cp__wx">
                  <dt>Wind</dt><dd>{fmtNum(cp.weather.wind_mph)} mph <small>gusts {fmtNum(cp.weather.gust_mph)}</small></dd>
                  <dt>Rain</dt><dd>{fmtNum(cp.weather.rain_in_hr, 2)} in/hr</dd>
                  <dt>Snow</dt><dd>{fmtNum(cp.weather.snow_in_hr, 2)} in/hr</dd>
                </dl>
              ) : (
                <p className="cp__eta">No forecast for this hour.</p>
              )}
              <ul className="cp__reasons">
                {cp.reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>
              {cp.forecast_time && <p className="cp__src">Forecast hour {fmtTime(cp.forecast_time)}</p>}
            </div>
          </Popup>
        </CircleMarker>
      ))}
    </>
  )
})

interface Props {
  plan: TripPlan | null
  selectedId: string | null
  onSelect: (id: string) => void
  heat: Heatmap | null
  heatLayer: HeatLayer
  clock: Clock
  focus: FocusRequest | null
}

export default function MapView({ plan, selectedId, onSelect, heat, heatLayer, clock, focus }: Props) {
  const selected = plan?.routes.find((r) => r.id === selectedId) ?? null
  const others = plan?.routes.filter((r) => r.id !== selectedId) ?? []
  return (
    <MapContainer center={US_CENTER} zoom={4} minZoom={3} maxZoom={16} zoomSnap={0.25} zoomDelta={0.5} preferCanvas zoomControl={false}
      className="map" attributionControl>
      <TileLayer
        url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
        attribution='Basemap &copy; <a href="https://www.esri.com/">Esri</a>, HERE, Garmin, &copy; OpenStreetMap contributors · Weather: <a href="https://open-meteo.com/">Open-Meteo</a> · Routing: <a href="https://valhalla.github.io/valhalla/">Valhalla</a>/OSM'
        maxZoom={16}
      />
      <LabelPane />
      <TileLayer
        url="https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Reference/MapServer/tile/{z}/{y}/{x}"
        pane="labels"
        maxZoom={16}
      />
      <ZoomControl />
      <HeatBridge data={heat} layer={heatLayer} clock={clock} />
      {others.map((r) => <OtherRoute key={r.id} route={r} onSelect={onSelect} />)}
      {selected && <SelectedRoute route={selected} />}
      {selected && <Checkpoints route={selected} focus={focus} />}
      {selected && plan && <TruckMarker route={selected} departure={plan.request.departure} clock={clock} />}
      {plan && <Marker position={plan.request.origin} icon={START_ICON} title="Origin" />}
      {plan && <Marker position={plan.request.destination} icon={END_ICON} title="Destination" />}
      <FitToPlan plan={plan} />
    </MapContainer>
  )
}

/** Place names sit above the heatmap (z 390) but below the routes (z 400). */
function LabelPane() {
  const map = useMap()
  if (!map.getPane('labels')) {
    const pane = map.createPane('labels')
    pane.style.zIndex = '395'
    pane.style.pointerEvents = 'none'
  }
  return null
}

function ZoomControl() {
  const map = useMap()
  useEffect(() => {
    const control = L.control.zoom({ position: 'topright' }).addTo(map)
    return () => {
      control.remove()
    }
  }, [map])
  return null
}
