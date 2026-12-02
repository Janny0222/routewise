import 'maplibre-gl/dist/maplibre-gl.css'
import {
  AttributionControl,
  LngLatBounds,
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from 'maplibre-gl'
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import type { FeatureCollection } from 'geojson'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { useResolvedTheme } from '@/hooks/use-theme'

setWorkerUrl(workerUrl)

const STYLE = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
}
const BRAND = '#0d9488'

export type PlannerStop = {
  id: string
  lng: number
  lat: number
  label: string
  /** 1-based position in the previewed route, when there is one. */
  seq: number | null
  selected: boolean
  /** Vehicle color when the stop is on an optimized route. */
  color?: string
}

export type PlannerResults = {
  view: 'optimized' | 'baseline'
  routes: { coordinates: number[][]; color: string; estimated: boolean }[]
  baseline: { coordinates: number[][] }[]
}

type PlannerMapProps = {
  depot: { lng: number; lat: number; name: string } | null
  stops: PlannerStop[]
  route: { coordinates: number[][]; estimated: boolean } | null
  /** Optimization result: one colored line per vehicle, plus the baseline. */
  results?: PlannerResults | null
  mode3d: boolean
  onToggleStop: (id: string) => void
  /** Change to re-fit the camera to everything on the map (also changes with each new result). */
  fitKey: number | string
}

const reducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

function stopsGeoJSON(stops: PlannerStop[]): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: stops.map((s) => ({
      type: 'Feature',
      properties: {
        id: s.id,
        label: s.label,
        seq: s.seq === null ? '' : String(s.seq),
        selected: s.selected,
        color: s.color ?? '',
      },
      geometry: { type: 'Point', coordinates: [s.lng, s.lat] },
    })),
  }
}

function lineGeoJSON(route: PlannerMapProps['route']): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: route
      ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: route.coordinates } }]
      : [],
  }
}

/** Each route cut to `progress` (0–1) of its points: the draw-on animation. */
function resultsGeoJSON(results: PlannerResults | null | undefined, progress: number): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: (results?.routes ?? []).map((r) => ({
      type: 'Feature',
      properties: { color: r.color, estimated: r.estimated },
      geometry: {
        type: 'LineString',
        coordinates: r.coordinates.slice(0, Math.max(2, Math.ceil(r.coordinates.length * progress))),
      },
    })),
  }
}

function baselineGeoJSON(results: PlannerResults | null | undefined): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: (results?.baseline ?? []).map((r) => ({
      type: 'Feature',
      properties: {},
      geometry: { type: 'LineString', coordinates: r.coordinates },
    })),
  }
}

function pointGeoJSON(depot: PlannerMapProps['depot']): FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: depot
      ? [{ type: 'Feature', properties: { name: depot.name }, geometry: { type: 'Point', coordinates: [depot.lng, depot.lat] } }]
      : [],
  }
}

/**
 * The planner canvas. Everything is drawn as GeoJSON sources + style layers on the GPU
 * (not one DOM marker per stop), so dozens of stops and a route stay smooth. Layers are
 * re-added whenever the base style reloads (theme switch), so nothing disappears.
 */
export function PlannerMap({ depot, stops, route, results, mode3d, onToggleStop, fitKey }: PlannerMapProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const theme = useResolvedTheme()
  // Handlers registered once at mount read everything (theme included) from here, so a
  // style reload after a theme switch draws our layers in the *new* theme's colours.
  const latest = useRef({ depot, stops, route, results, mode3d, theme })
  const drawProgress = useRef(1)
  const onToggle = useRef(onToggleStop)
  const styleTheme = useRef(theme)

  useLayoutEffect(() => {
    latest.current = { depot, stops, route, results, mode3d, theme }
    onToggle.current = onToggleStop
  })

  // Create the map once.
  useEffect(() => {
    if (!container.current) return
    const instance = new MapLibreMap({
      container: container.current,
      style: STYLE[theme],
      center: [121.0244, 14.5995],
      zoom: 11,
      attributionControl: false,
    })
    // Attribution is required by the tile licenses, so it must never sit under a panel:
    // bottom-right beside the desktop side panel, top-left above the phone bottom sheet.
    const wide = window.matchMedia('(min-width: 1024px)').matches
    instance.addControl(new AttributionControl({ compact: true }), wide ? 'bottom-right' : 'top-left')
    instance.addControl(new NavigationControl({ visualizePitch: true }), 'bottom-right')
    instance.on('style.load', () => {
      addLayers(instance)
      sync(instance)
    })
    instance.on('pitchend', () => {
      if (container.current) container.current.dataset.pitch = String(Math.round(instance.getPitch()))
    })
    instance.on('click', 'rw-stops', (e: MapLayerMouseEvent) => {
      const id = e.features?.[0]?.properties?.id
      if (typeof id === 'string') onToggle.current(id)
    })
    instance.on('mouseenter', 'rw-stops', () => (instance.getCanvas().style.cursor = 'pointer'))
    instance.on('mouseleave', 'rw-stops', () => (instance.getCanvas().style.cursor = ''))
    map.current = instance
    return () => {
      instance.remove()
      map.current = null
    }
    // Theme changes swap the style below instead of rebuilding the map.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    // Skip the style the map was just created with (no redundant reload on mount).
    if (styleTheme.current === theme) return
    styleTheme.current = theme
    map.current?.setStyle(STYLE[theme])
  }, [theme])

  function addLayers(instance: MapLibreMap) {
    const { depot: d, stops: s, route: r, mode3d: m3, theme: t } = latest.current
    const dark = t === 'dark'
    if (container.current) container.current.dataset.drawnTheme = t
    instance.addSource('rw-route', { type: 'geojson', data: lineGeoJSON(r) })
    instance.addSource('rw-stops', { type: 'geojson', data: stopsGeoJSON(s) })
    instance.addSource('rw-depot', { type: 'geojson', data: pointGeoJSON(d) })
    instance.addSource('rw-results', { type: 'geojson', data: resultsGeoJSON(latest.current.results, drawProgress.current) })
    instance.addSource('rw-baseline', { type: 'geojson', data: baselineGeoJSON(latest.current.results) })
    if (instance.getSource('openmaptiles')) {
      instance.addLayer({
        id: 'rw-buildings',
        type: 'fill-extrusion',
        source: 'openmaptiles',
        'source-layer': 'building',
        minzoom: 13,
        layout: { visibility: m3 ? 'visible' : 'none' },
        paint: {
          'fill-extrusion-color': dark ? '#1e2a44' : '#dbe4ee',
          'fill-extrusion-height': ['coalesce', ['get', 'render_height'], 6],
          'fill-extrusion-base': ['coalesce', ['get', 'render_min_height'], 0],
          'fill-extrusion-opacity': 0.85,
        },
      })
    }
    instance.addLayer({
      id: 'rw-route-casing',
      type: 'line',
      source: 'rw-route',
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: { 'line-color': dark ? '#0b1220' : '#ffffff', 'line-width': 9, 'line-opacity': 0.9 },
    })
    instance.addLayer({
      id: 'rw-route',
      type: 'line',
      source: 'rw-route',
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: {
        'line-color': BRAND,
        'line-width': 4.5,
        // Estimates are dashed: a straight line must never look like a road.
        'line-dasharray': r?.estimated ? [1.5, 1.5] : [1, 0],
      },
    })
    // Optimization result: baseline (grey, dashed) or one colored line per vehicle.
    instance.addLayer({
      id: 'rw-baseline',
      type: 'line',
      source: 'rw-baseline',
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: { 'line-color': '#64748b', 'line-width': 3.5, 'line-dasharray': [2, 1.5], 'line-opacity': 0.9 },
    })
    instance.addLayer({
      id: 'rw-results-casing',
      type: 'line',
      source: 'rw-results',
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: { 'line-color': dark ? '#0b1220' : '#ffffff', 'line-width': 8, 'line-opacity': 0.9 },
    })
    instance.addLayer({
      id: 'rw-results',
      type: 'line',
      source: 'rw-results',
      filter: ['!', ['get', 'estimated']],
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      paint: { 'line-color': ['get', 'color'], 'line-width': 4.5 },
    })
    instance.addLayer({
      id: 'rw-results-estimated',
      type: 'line',
      source: 'rw-results',
      filter: ['get', 'estimated'],
      layout: { 'line-join': 'round', 'line-cap': 'round' },
      // Estimates are dashed: a straight line must never look like a road.
      paint: { 'line-color': ['get', 'color'], 'line-width': 4.5, 'line-dasharray': [1.5, 1.5] },
    })
    instance.addLayer({
      id: 'rw-stops',
      type: 'circle',
      source: 'rw-stops',
      paint: {
        'circle-radius': ['case', ['get', 'selected'], 10, 6],
        'circle-color': [
          'case',
          ['!=', ['get', 'color'], ''],
          ['get', 'color'],
          ['get', 'selected'],
          BRAND,
          '#94a3b8',
        ],
        'circle-stroke-color': dark ? '#0b1220' : '#ffffff',
        'circle-stroke-width': 2.5,
      },
    })
    instance.addLayer({
      id: 'rw-stop-numbers',
      type: 'symbol',
      source: 'rw-stops',
      layout: {
        'text-field': ['get', 'seq'],
        'text-font': ['Noto Sans Bold'],
        'text-size': 11,
        'text-allow-overlap': true,
      },
      paint: { 'text-color': '#ffffff' },
    })
    instance.addLayer({
      id: 'rw-depot',
      type: 'circle',
      source: 'rw-depot',
      paint: {
        'circle-radius': 11,
        'circle-color': dark ? '#e2e8f0' : '#0f172a',
        'circle-stroke-color': '#06b6d4',
        'circle-stroke-width': 3,
      },
    })
  }

  /**
   * Push the latest data into the map. Runs after every style load and on every data
   * change. Deliberately not gated on isStyleLoaded(): that is false while tiles are
   * still loading, which silently dropped updates (the route never appeared).
   */
  function sync(instance: MapLibreMap) {
    const { depot: d, stops: s, route: r, results: res } = latest.current
    const stopsSource = instance.getSource('rw-stops') as GeoJSONSource | undefined
    if (!stopsSource) return
    stopsSource.setData(stopsGeoJSON(s))
    ;(instance.getSource('rw-depot') as GeoJSONSource).setData(pointGeoJSON(d))
    ;(instance.getSource('rw-route') as GeoJSONSource).setData(lineGeoJSON(r))
    instance.setPaintProperty('rw-route', 'line-dasharray', r?.estimated ? [1.5, 1.5] : [1, 0])
    ;(instance.getSource('rw-results') as GeoJSONSource).setData(resultsGeoJSON(res, drawProgress.current))
    ;(instance.getSource('rw-baseline') as GeoJSONSource).setData(baselineGeoJSON(res))
    const baselineView = res?.view === 'baseline'
    for (const id of ['rw-results-casing', 'rw-results', 'rw-results-estimated']) {
      instance.setLayoutProperty(id, 'visibility', baselineView ? 'none' : 'visible')
    }
    instance.setLayoutProperty('rw-baseline', 'visibility', baselineView ? 'visible' : 'none')
    // Record what was drawn, for tests and debugging (a canvas can't be inspected).
    if (container.current) {
      container.current.dataset.routePoints = String(r?.coordinates.length ?? 0)
      container.current.dataset.numberedStops = String(s.filter((p) => p.seq !== null).length)
      container.current.dataset.routes = String(res?.routes.length ?? 0)
      container.current.dataset.view = res ? res.view : 'none'
    }
  }

  useEffect(() => {
    if (map.current) sync(map.current)
    // sync reads the latest props from a ref.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stops, depot, route, results?.view])

  // Draw new result routes on over ~0.9 s (instantly with reduced motion).
  const routesKey = results?.routes.map((r) => r.coordinates.length).join(',') ?? ''
  useEffect(() => {
    if (!routesKey || reducedMotion()) {
      drawProgress.current = 1
      if (map.current) sync(map.current)
      return
    }
    let frame = 0
    const start = performance.now()
    const step = (now: number) => {
      drawProgress.current = Math.min(1, (now - start) / 900)
      if (map.current) sync(map.current)
      if (drawProgress.current < 1) frame = requestAnimationFrame(step)
    }
    drawProgress.current = 0
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [routesKey])

  // 2D / 3D.
  useEffect(() => {
    const instance = map.current
    if (!instance) return
    if (instance.getLayer('rw-buildings')) {
      instance.setLayoutProperty('rw-buildings', 'visibility', mode3d ? 'visible' : 'none')
    }
    instance.easeTo({ pitch: mode3d ? 55 : 0, bearing: mode3d ? -20 : 0, duration: reducedMotion() ? 0 : 900 })
  }, [mode3d])

  // Fit to everything on request.
  useEffect(() => {
    const instance = map.current
    const { depot: d, stops: s, route: r, results: res, mode3d: m3 } = latest.current
    if (!instance) return
    const bounds = new LngLatBounds()
    res?.routes.forEach((line) => line.coordinates.forEach((c) => bounds.extend([c[0], c[1]])))
    if (d) bounds.extend([d.lng, d.lat])
    s.forEach((p) => bounds.extend([p.lng, p.lat]))
    r?.coordinates.forEach((c) => bounds.extend([c[0], c[1]]))
    if (bounds.isEmpty()) return
    instance.fitBounds(bounds, {
      padding: 80,
      maxZoom: 15,
      // Keep the 3D tilt; fitBounds would otherwise flatten the view.
      pitch: m3 ? 55 : 0,
      bearing: m3 ? -20 : 0,
      duration: reducedMotion() ? 0 : 1000,
    })
  }, [fitKey])

  return (
    <div
      ref={container}
      role="application"
      aria-label="Route planner map. The list of deliveries in the side panel has the same information."
      // On phones the attribution sits top-left; drop it below the page's 2D/3D bar.
      className="h-full w-full max-lg:[&_.maplibregl-ctrl-top-left]:mt-14"
    />
  )
}
