# Phase 4 — Fleet & Delivery Management Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dispatchers can manage depots, drivers, vehicles and deliveries in a workspace, import deliveries from CSV, and get every delivery onto the map with a verified location (geocoded, picked from candidates, or pinned by hand) — the inputs Phase 5–6 routing needs.

**Architecture:** New tenant tables behind the existing `require(Permission)` guard, one service module per resource, soft delete for referenced data. Geocoding goes through a provider abstraction and a `GeocodingGateway` (normalize → cache → daily budget → throttle → timeout/retry → usage record). Nominatim is the live provider for now (no key needed); a fixture provider backs tests and offline demos. CSV import is two calls: preview (validate only) and import (create valid rows). Locating addresses is per delivery, driven by the UI one at a time so it respects Nominatim's 1 request/second and shows honest progress. The map pin picker is a lazy-loaded MapLibre component using OpenFreeMap tiles.

**Tech Stack:** existing backend (FastAPI, SQLAlchemy 2.1, Alembic, httpx) and frontend (React 19, TanStack Query, RHF + Zod, shadcn). New: `maplibre-gl` 6 (lazy chunk), shadcn `sheet` and `table`.

**Spec:** docs/phase-1/routewise-phase-1-architecture.md — §B (MVP: deliveries, CSV, geocoding, pin), §C (provider abstraction, gateway), §E (tables, coordinates, soft delete, time zones), §F (endpoints, roles), §G (Fleet and Deliveries interfaces), §H (Nominatim policy), §J (geocoding risks).

## Global Constraints

- Every new table has `workspace_id`; every query filters by it; non-members get 404 (existing guard). Reads need `resources.read`, writes `resources.write`.
- Coordinates: `lat` −90..90, `lng` −180..180 (DB CHECK + schema). Never substitute a coordinate silently: a delivery is `verified` only if the geocoder was confident (house/street level) or a person picked/pinned it.
- Soft delete (`deleted_at`) for warehouses, drivers, vehicles, deliveries. Lists exclude deleted rows.
- Delivery time windows are absolute `timestamptz`; CSV/UI input without an offset is interpreted in the workspace time zone. `window_start < window_end`.
- Nominatim: ≤ 1 request/second for the whole app, identifying User-Agent without personal data, results cached 30 days, configurable daily budget; budget exhausted → 503 `GEOCODING_BUDGET_EXHAUSTED`, never a paid fallback.
- CSV: UTF-8 (BOM allowed), ≤ 1 MB, ≤ 500 rows, header names fixed by the template.
- Frontend honesty rule continues: Planner and Reports stay "coming soon"; counts shown only from real data.

## Review Focus

1. Same delivery reference imported twice (in one file or against existing rows) → row-level error, nothing duplicated. Tests in Task 5.
2. Geocoder returns only a city-level match for a street address → `needs_review`, coordinates not applied. Test in Task 4.
3. A vehicle assigned a driver from another workspace (crafted ID) → 422/404, never linked. Test in Task 2.
4. Deleting a driver that a vehicle uses → vehicle's driver is cleared, not a dangling reference. Test in Task 2.
5. Daily geocoding budget reached mid-way through "Locate addresses" → clear message, already-located rows keep their results, nothing else is called. Tests in Task 4 and Task 7.

---

### Task 1: Models and migration 0002

**Files:** `backend/app/models/fleet.py`, `backend/app/models/delivery.py`, `backend/app/models/geo.py`, `backend/app/models/__init__.py`, `backend/migrations/versions/0002_fleet_and_deliveries.py`, `backend/app/domain.py` (shared enums).

**Interfaces (enums in `app/domain.py`, stored as checked strings):**
`VehicleType = motorcycle|van|truck|custom`, `VehicleStatus = available|assigned|unavailable|maintenance`, `FuelType = gasoline|diesel|electric|other`, `DriverStatus = available|unavailable`, `DeliveryStatus = pending|planned|assigned|in_transit|delivered|failed|cancelled`, `Priority = low|normal|high|urgent`, `LocationStatus = pending|verified|needs_review|failed`, `GeoSource = manual|csv|nominatim|fixture`.

Tables per spec §E: `warehouses`, `drivers`, `vehicles` (driver FK composite `(workspace_id, driver_id)` → `drivers(workspace_id, id)`), `deliveries`, `delivery_status_history`, `geocoding_cache` (PK provider+query_hash, results jsonb, expires_at), `api_usage_daily` (unique `(workspace_id, provider, endpoint, day)` NULLS NOT DISTINCT). Partial uniques: one default warehouse per workspace; vehicle `code` and delivery `reference` unique per workspace among non-deleted rows.

- [ ] Write models; autogenerate 0002; hand-review; round-trip upgrade/downgrade/`alembic check`; existing suite green.

### Task 2: Warehouses, drivers, vehicles API

**Files:** `app/schemas/fleet.py`, `app/services/fleet.py`, `app/api/v1/fleet.py`; tests `tests/api/test_fleet.py`.

Endpoints under `/workspaces/{ws}`: `warehouses`, `drivers`, `vehicles` — `GET` list (non-deleted, ordered by name), `POST`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}` (soft); `POST /warehouses/{id}/set-default`. First warehouse becomes default automatically; deleting the default promotes none (UI asks to pick). Vehicle `driver_id` must be a non-deleted driver of the same workspace (422 `DRIVER_NOT_FOUND`); deleting a driver clears it from vehicles. Codes unique per workspace (409 `VEHICLE_CODE_TAKEN`). Activity log for create/update/delete.

- [ ] Tests: CRUD happy paths; viewer read-only (403 on write); driver from another workspace → 422 (**RF3**); delete driver clears vehicle.driver_id (**RF4**); duplicate code 409; set-default switches; warehouse coordinates out of range 422; cross-tenant 404.

### Task 3: Deliveries API

**Files:** `app/schemas/delivery.py`, `app/services/deliveries.py`, `app/api/v1/deliveries.py`; tests `tests/api/test_deliveries.py`.

Endpoints: `GET /deliveries` (filters `status`, `priority`, `location_status`, `q` over reference/customer/address; sort `-created_at` default, `reference`, `priority`; paging), `POST`, `GET /{id}`, `PATCH /{id}` (only `pending`/`planned`), `DELETE /{id}` (soft, only `pending`), `POST /{id}/cancel` (history row), `PUT /{id}/location` `{lat,lng,source:"manual"|"candidate",label?}` → `verified`, `GET /{id}/history`, `GET /deliveries/summary` (counts by status and location_status). Address edits reset location to `pending` unless coordinates are sent with them. Windows: naive datetimes are rejected by the API (frontend sends offsets); window_end > window_start; weight ≥ 0.

- [ ] Tests: create/list/filter/search/paging; duplicate reference 409; editing address resets location; cancel writes history; delete non-pending 409; window order 422; summary counts; cross-tenant 404.

### Task 4: Geocoding

**Files:** `app/integrations/geocoding/{base,nominatim,fixture}.py`, `app/integrations/geocoding/fixtures/metro_manila.json`, `app/services/geocoding.py` (gateway + usage), config fields, `app/api/v1/geocoding.py`; tests `tests/unit/test_geocoding_gateway.py`, `tests/api/test_geocoding.py`.

**Interfaces:** `GeocodeCandidate(label, lat, lng, confidence: float, precision: "address"|"street"|"area"|"city", provider)`; `GeocodingProvider.search(query: str, country: str, limit: int) -> list[GeocodeCandidate]`; `GeocodingGateway.search(workspace_id, query) -> GeocodeResult(candidates, cached: bool)`. Settings: `geocoder` (`nominatim`|`fixture`, default `fixture` in test, `nominatim` otherwise), `nominatim_url`, `nominatim_user_agent` (`RouteWise/0.1 (portfolio demo)`), `geocode_daily_budget` (default 500, app-wide), `geocode_cache_days` (30). `CONFIDENT = precision in {address, street} and confidence >= 0.8`.

Endpoints: `POST /workspaces/{ws}/geocode {query}` → candidates; `POST /deliveries/{id}/locate` → applies the top candidate when CONFIDENT (`verified`, source provider), otherwise `needs_review` with candidates returned, `failed` when none. Rate limit 60/min per workspace.

- [ ] Tests (fixture/fake provider, no network): cache hit skips provider; budget exhausted → 503 and no provider call (**RF5**); provider timeout → 503 `GEOCODING_UNAVAILABLE`; usage counters increment; city-only match → `needs_review`, lat/lng unchanged (**RF2**); confident match → `verified`; Nominatim throttle spaces calls ≥ 1 s (fake clock); Nominatim rank → precision mapping.

### Task 5: CSV template, preview, import

**Files:** `app/services/csv_import.py`, routes in `app/api/v1/deliveries.py`; tests `tests/api/test_csv_import.py`.

Columns: `reference, customer_name, address, latitude, longitude, contact_phone, weight_kg, volume_m3, priority, window_start, window_end, service_minutes, notes`. Endpoints: `GET /deliveries/csv-template` (text/csv with two example rows), `POST /deliveries/import/preview` (multipart) → `{rows:[{row, values, errors:{field:msg}}], valid, invalid}`, `POST /deliveries/import` (multipart) → creates valid rows (rows with lat+lng → `verified`, source `csv`; else `pending`), returns `{created, skipped, rows}`. All-or-nothing per row, not per file.

- [ ] Tests: template headers; valid file creates rows; duplicate reference within file and against DB flagged (**RF1**); bad numbers/priority/window → field errors; lat without lng → error; > 500 rows → 413-ish 422 `CSV_TOO_LARGE`; BOM and blank lines tolerated; non-UTF-8 → 422; naive window times interpreted in workspace tz.

### Task 6: Frontend — Fleet

**Files:** `features/fleet/*` (api, queries, schemas, VehiclesTab, DriversTab, WarehousesTab, forms in a Sheet), router entries `/w/:id/fleet/{vehicles,drivers,warehouses}`, shadcn `sheet`, `table`.

- [ ] Vehicles: card grid (type icon, name/code, plate, capacity, km/L, status, driver), create/edit sheet, delete confirm. Drivers: table + sheet. Warehouses: list with address and location state, default badge, "Set as default", location via LocationPicker (Task 7). Read-only for viewers. Empty states with a clear first action.
- [ ] Tests: create vehicle sends correct payload; driver select lists workspace drivers; viewer sees no create buttons; delete confirm.

### Task 7: Frontend — Deliveries, LocationPicker, CSV import

**Files:** `features/deliveries/*`, `components/map/LocationPicker.tsx` (lazy MapLibre), `features/deliveries/import/*`.

- [ ] Deliveries page: summary chips (real counts), filters (status, location), search, sortable table (cards under 640px), row actions (edit, set location, cancel, delete), create/edit sheet with time window inputs in workspace tz.
- [ ] LocationPicker: search box (geocode endpoint) with candidates and precision labels, MapLibre map (OpenFreeMap, attribution), click/drag to pin, "Use this location".
- [ ] Import: dialog — download template → upload → preview table with per-cell errors → "Import N deliveries" → "Locate addresses" runs `/locate` one by one with progress, stops cleanly on budget/unavailable (**RF5**), then a "Needs review" list to pick candidates or pin.
- [ ] Overview setup steps 2–4 become real links. Tests: import preview shows errors; locate progress stops on 503 with message; needs-review candidate choice calls PUT location; table filters set query params.

### Task 8: E2E, CI, docs, review

- [ ] Playwright: add vehicle → import sample CSV (with lat/lng rows so no live geocoding) → deliveries listed with verified locations; pin one by map click. Backend CI unchanged (new tests run); README updates (geocoding config, Nominatim policy). Final fresh review; fix Critical/Important RED→GREEN.
