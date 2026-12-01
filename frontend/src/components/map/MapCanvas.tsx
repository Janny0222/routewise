import 'maplibre-gl/dist/maplibre-gl.css'
import {
  Map as MapLibreMap,
  Marker,
  NavigationControl,
  setWorkerUrl,
  type MapMouseEvent,
} from 'maplibre-gl'
// MapLibre 6 loads its worker relative to its own module, which breaks once Vite
// bundles it. Point it at the worker file explicitly (works in dev and in builds).
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import { useEffect, useLayoutEffect, useRef } from 'react'
import { useResolvedTheme } from '@/hooks/use-theme'

setWorkerUrl(workerUrl)

export type LatLng = { lat: number; lng: number }

// OpenFreeMap: free vector tiles, no key (spec §H). Attribution is added by the style.
const STYLE = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
}
const METRO_MANILA: LatLng = { lat: 14.5995, lng: 121.0244 }

type MapCanvasProps = {
  value: LatLng | null
  onPick: (point: LatLng) => void
  className?: string
}

/**
 * A map with one draggable pin. Click anywhere or drag the pin to choose a point.
 * Lives in its own module so MapLibre (~250 KB) loads only when a map is shown.
 */
export function MapCanvas({ value, onPick, className }: MapCanvasProps) {
  const container = useRef<HTMLDivElement>(null)
  const map = useRef<MapLibreMap | null>(null)
  const marker = useRef<Marker | null>(null)
  const onPickRef = useRef(onPick)
  useLayoutEffect(() => {
    onPickRef.current = onPick
  }, [onPick])
  const theme = useResolvedTheme()

  useEffect(() => {
    if (!container.current) return
    const start = value ?? METRO_MANILA
    const instance = new MapLibreMap({
      container: container.current,
      style: STYLE[theme],
      center: [start.lng, start.lat],
      zoom: value ? 16 : 11,
      attributionControl: { compact: true },
    })
    instance.addControl(new NavigationControl({ showCompass: false }), 'top-right')
    instance.on('click', (e: MapMouseEvent) => onPickRef.current({ lat: e.lngLat.lat, lng: e.lngLat.lng }))
    map.current = instance
    return () => {
      instance.remove()
      map.current = null
      marker.current = null
    }
    // Recreate only when the theme changes; position updates are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [theme])

  useEffect(() => {
    const instance = map.current
    if (!instance) return
    if (!value) {
      marker.current?.remove()
      marker.current = null
      return
    }
    if (!marker.current) {
      marker.current = new Marker({ color: '#0d9488', draggable: true })
        .setLngLat([value.lng, value.lat])
        .addTo(instance)
      marker.current.on('dragend', () => {
        const p = marker.current?.getLngLat()
        if (p) onPickRef.current({ lat: p.lat, lng: p.lng })
      })
    } else {
      marker.current.setLngLat([value.lng, value.lat])
    }
    instance.easeTo({ center: [value.lng, value.lat], zoom: Math.max(instance.getZoom(), 15) })
  }, [value])

  return (
    <div
      ref={container}
      role="application"
      aria-label="Map. Click to place the pin, or drag the pin to adjust it."
      className={className}
    />
  )
}
