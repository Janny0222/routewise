import { useMutation } from '@tanstack/react-query'
import { MapPin, Search } from 'lucide-react'
import { lazy, Suspense, useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { api } from '@/lib/api/client'
import { errorMessage } from '@/lib/api/errors'
import type { GeocodeCandidate, GeocodeResult, GeoSource } from '@/lib/api/types'
import { precisionLabels } from '@/lib/labels'
import { cn } from '@/lib/utils'
import type { LatLng } from './MapCanvas'

const MapCanvas = lazy(() => import('./MapCanvas').then((m) => ({ default: m.MapCanvas })))

export type PickedLocation = LatLng & { label: string | null; source: GeoSource }

type LocationPickerProps = {
  workspaceId: string
  value: PickedLocation | null
  onChange: (value: PickedLocation) => void
  /** Pre-fills the search box (usually the address being located). */
  initialQuery?: string
  /** Candidates already returned by the server (e.g. from "locate"). */
  initialCandidates?: GeocodeCandidate[]
  canSearch?: boolean
}

/**
 * Choose a location by search or by hand. A person always makes the final call:
 * picking a result or clicking the map both mark the location as verified.
 */
export function LocationPicker({
  workspaceId,
  value,
  onChange,
  initialQuery = '',
  initialCandidates = [],
  canSearch = true,
}: LocationPickerProps) {
  const [query, setQuery] = useState(initialQuery)
  const search = useMutation({
    mutationFn: async (q: string) =>
      (await api.post<GeocodeResult>(`/workspaces/${workspaceId}/geocode`, { query: q })).data,
  })
  const candidates = search.data?.candidates ?? initialCandidates

  const runSearch = () => {
    if (query.trim().length >= 3) search.mutate(query.trim())
  }

  return (
    <div className="grid gap-3">
      {canSearch && (
        <div className="grid gap-1.5">
          <Label htmlFor="location-search">Search for the place</Label>
          <div className="flex gap-2">
            <Input
              id="location-search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  runSearch()
                }
              }}
              placeholder="Building, street, barangay, city"
              className="h-10"
            />
            <Button type="button" variant="outline" className="h-10" onClick={runSearch} disabled={search.isPending}>
              <Search aria-hidden="true" />
              {search.isPending ? 'Searching…' : 'Search'}
            </Button>
          </div>
          {search.isError && <p className="text-destructive text-sm">{errorMessage(search.error)}</p>}
        </div>
      )}

      {candidates.length > 0 && (
        <ul aria-label="Search results" className="grid gap-1.5">
          {candidates.map((c) => {
            const selected = value?.lat === c.lat && value?.lng === c.lng
            return (
              <li key={`${c.lat},${c.lng},${c.label}`}>
                <button
                  type="button"
                  aria-pressed={selected}
                  onClick={() =>
                    onChange({ lat: c.lat, lng: c.lng, label: c.label, source: c.provider as GeoSource })
                  }
                  className={cn(
                    'hover:bg-muted flex w-full items-start gap-2 rounded-lg border p-2.5 text-left text-sm',
                    selected && 'border-brand bg-accent',
                  )}
                >
                  <MapPin aria-hidden="true" className="text-muted-foreground mt-0.5 size-4 shrink-0" />
                  <span className="flex-1">{c.label}</span>
                  <Badge variant={c.precision === 'city' || c.precision === 'area' ? 'outline' : 'secondary'}>
                    {precisionLabels[c.precision]}
                  </Badge>
                </button>
              </li>
            )
          })}
        </ul>
      )}
      {search.isSuccess && candidates.length === 0 && (
        <p className="text-muted-foreground text-sm">No matches. Click the map to place the pin.</p>
      )}

      <Suspense fallback={<Skeleton className="h-64 w-full rounded-lg" />}>
        <MapCanvas
          value={value}
          onPick={(p) => onChange({ ...p, label: null, source: 'manual' })}
          className="h-64 w-full overflow-hidden rounded-lg border"
        />
      </Suspense>
      <CoordinateEntry onPlace={(p) => onChange({ ...p, label: null, source: 'manual' })} />
      <p className="text-muted-foreground text-sm" aria-live="polite">
        {value ? (
          <>
            Pin at <span className="tabular">{value.lat.toFixed(5)}, {value.lng.toFixed(5)}</span>
            {value.label ? ` (${value.label})` : ' (placed by hand)'}
          </>
        ) : (
          'No location yet. Search above, or click the map.'
        )}
      </p>
    </div>
  )
}

/**
 * The map needs a pointer. This is the equivalent for keyboard and screen-reader
 * users (and for anyone who already has coordinates, e.g. from Google Maps).
 */
function CoordinateEntry({ onPlace }: { onPlace: (point: LatLng) => void }) {
  const [open, setOpen] = useState(false)
  const [lat, setLat] = useState('')
  const [lng, setLng] = useState('')
  const [error, setError] = useState<string | null>(null)

  if (!open) {
    return (
      <Button type="button" variant="link" className="h-auto justify-start p-0" onClick={() => setOpen(true)}>
        Enter coordinates instead
      </Button>
    )
  }

  const place = () => {
    const la = Number(lat)
    const ln = Number(lng)
    if (lat.trim() === '' || !Number.isFinite(la) || la < -90 || la > 90) {
      setError('Latitude must be between -90 and 90.')
      return
    }
    if (lng.trim() === '' || !Number.isFinite(ln) || ln < -180 || ln > 180) {
      setError('Longitude must be between -180 and 180.')
      return
    }
    setError(null)
    onPlace({ lat: la, lng: ln })
  }

  return (
    <fieldset className="grid gap-2 rounded-lg border p-3">
      <legend className="px-1 text-sm font-medium">Coordinates</legend>
      <div className="grid grid-cols-[1fr_1fr_auto] items-end gap-2">
        <div className="grid gap-1">
          <Label htmlFor="coord-lat">Latitude</Label>
          <Input id="coord-lat" inputMode="decimal" placeholder="14.5866" value={lat} onChange={(e) => setLat(e.target.value)} />
        </div>
        <div className="grid gap-1">
          <Label htmlFor="coord-lng">Longitude</Label>
          <Input id="coord-lng" inputMode="decimal" placeholder="121.0614" value={lng} onChange={(e) => setLng(e.target.value)} />
        </div>
        <Button type="button" variant="outline" onClick={place}>
          Place pin
        </Button>
      </div>
      {error && <p className="text-destructive text-sm">{error}</p>}
    </fieldset>
  )
}
