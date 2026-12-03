import L from 'leaflet'
import { LEVEL_RGB, layerBounds, levelFor } from '../lib/risk'
import type { HeatLayer, Heatmap } from '../lib/types'

/** Opacity per risk level; Low stays faint so the basemap still reads. */
const LEVEL_ALPHA = [0.16, 0.55, 0.66, 0.76, 0.84]
// Each grid cell is drawn ~1 canvas pixel wide and the canvas is stretched with CSS.
// The browser's bilinear upscaling turns those few pixels into a smooth field, so no
// per-frame blur is needed and each frame paints only a few thousand pixels.
const PX_PER_CELL = 1.25

type RGBA = [number, number, number, number]

function colorFor(layer: HeatLayer, value: number | null, data: Heatmap): RGBA {
  if (value === null) return [0, 0, 0, 0]
  if (layer === 'risk') {
    const [r, g, b] = LEVEL_RGB[value]
    return [r, g, b, LEVEL_ALPHA[value]]
  }
  const { bounds, strictTop } = layerBounds(layer, data.thresholds)
  const level = levelFor(value, bounds, strictTop)
  const [r, g, b] = LEVEL_RGB[level]
  // Inside the Low band, fade in as the value approaches the Moderate threshold.
  const alpha = level === 0 ? 0.05 + 0.35 * Math.min(1, value / bounds[0]) : LEVEL_ALPHA[level]
  return [r, g, b, alpha]
}

/**
 * Canvas overlay that paints the corridor grid for a fractional hour.
 * Projection work happens only when the view changes; a time change only recolors.
 */
export class HeatCanvasLayer extends L.Layer {
  private canvas = document.createElement('canvas')
  private data: Heatmap | null = null
  private layerKey: HeatLayer = 'risk'
  private time = 0
  private projected: { x: number; y: number }[] = []
  private cellPx = { w: 0, h: 0 }
  private frame = 0
  private scale = 3

  onAdd(map: L.Map) {
    const pane = map.getPane('heat') ?? map.createPane('heat')
    pane.style.zIndex = '390'
    pane.style.pointerEvents = 'none'
    this.canvas.className = 'heat-canvas'
    pane.appendChild(this.canvas)
    map.on('moveend zoomend resize viewreset', this.reset, this)
    map.on('zoomstart', this.hide, this)
    this.reset()
    return this
  }

  onRemove(map: L.Map) {
    cancelAnimationFrame(this.frame)
    map.off('moveend zoomend resize viewreset', this.reset, this)
    map.off('zoomstart', this.hide, this)
    this.canvas.remove()
    return this
  }

  setData(data: Heatmap | null, layer: HeatLayer) {
    this.data = data
    this.layerKey = layer
    this.reset()
  }

  setTime(hours: number) {
    this.time = hours
    this.schedule()
  }

  private hide() {
    this.canvas.style.visibility = 'hidden'
  }

  private reset() {
    const map = this._map
    if (!map) return
    const size = map.getSize()
    L.DomUtil.setPosition(this.canvas, map.containerPointToLayerPoint([0, 0]))
    this.canvas.style.visibility = 'visible'
    if (this.data) {
      const { points, lat_step, lon_step } = this.data
      this.projected = points.map(([lat, lon]) => map.latLngToContainerPoint([lat, lon]))
      const [lat0, lon0] = points[0] ?? [0, 0]
      const a = map.latLngToContainerPoint([lat0, lon0])
      const b = map.latLngToContainerPoint([lat0 + lat_step, lon0 + lon_step])
      this.cellPx = { w: Math.abs(b.x - a.x), h: Math.abs(b.y - a.y) }
    }
    const cell = Math.min(this.cellPx.w, this.cellPx.h) || 3 * PX_PER_CELL
    this.scale = Math.max(1, Math.min(40, cell / PX_PER_CELL))
    this.canvas.width = Math.ceil(size.x / this.scale) + 1
    this.canvas.height = Math.ceil(size.y / this.scale) + 1
    this.canvas.style.width = `${this.canvas.width * this.scale}px`
    this.canvas.style.height = `${this.canvas.height * this.scale}px`
    this.schedule()
  }

  private schedule() {
    cancelAnimationFrame(this.frame)
    this.frame = requestAnimationFrame(() => this.draw())
  }

  private draw() {
    const ctx = this.canvas.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height)
    const data = this.data
    if (!data || !this.projected.length) return

    const frames = data.frames[this.layerKey]
    const last = frames.length - 1
    const t = Math.max(0, Math.min(last, this.time))
    const h0 = Math.floor(t)
    const h1 = Math.min(last, h0 + 1)
    const f = t - h0

    const k = this.scale
    const w = this.cellPx.w / k
    const h = this.cellPx.h / k
    for (let i = 0; i < this.projected.length; i++) {
      const a = colorFor(this.layerKey, frames[h0][i], data)
      const b = colorFor(this.layerKey, frames[h1][i], data)
      const alpha = a[3] * (1 - f) + b[3] * f
      if (alpha <= 0.01) continue
      // Blend colours weighted by their opacity so fading in from "no data" keeps its hue.
      const wa = a[3] * (1 - f)
      const wb = b[3] * f
      const r = (a[0] * wa + b[0] * wb) / (wa + wb)
      const g = (a[1] * wa + b[1] * wb) / (wa + wb)
      const bl = (a[2] * wa + b[2] * wb) / (wa + wb)
      ctx.fillStyle = `rgba(${r | 0},${g | 0},${bl | 0},${alpha.toFixed(3)})`
      const p = this.projected[i]
      ctx.fillRect(p.x / k - w / 2, p.y / k - h / 2, w, h)
    }
  }
}
