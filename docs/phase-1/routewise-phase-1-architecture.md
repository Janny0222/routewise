# RouteWise — Phase 1: Architecture & Planning

> **Smarter routes. Better deliveries.**
> Unified specification combining the RouteWise Master Prompt and the 2026 UI/UX Requirements.
> Status: **Draft for approval** · Prepared 2026-11-26 · No application code has been written.

Where the two source prompts conflicted on frontend/design, the UI/UX Requirements win (MapLibre GL JS replaces Leaflet, Motion/R3F added). All backend, database, optimization, security and business rules from the Master Prompt are unchanged.

Facts marked **[verified 2026-11-26]** were checked against provider documentation today. Facts marked **[verify]** could not be confirmed from an official page and must be re-checked in the phase that depends on them.

---

## Contents

- [A. Product Overview](#a-product-overview)
- [B. MVP Scope](#b-mvp-scope)
- [C. System Architecture](#c-system-architecture)
- [D. Optimization Strategy](#d-optimization-strategy)
- [E. Database Design](#e-database-design)
- [F. API Design](#f-api-design)
- [G. UI/UX Design](#g-uiux-design)
- [H. Free-Tier Feasibility](#h-free-tier-feasibility)
- [I. Development Roadmap](#i-development-roadmap)
- [J. Technical Risks](#j-technical-risks)
- [K. Final Recommendations & Decisions Needing Approval](#k-final-recommendations--decisions-needing-approval)
- [Sources](#sources)

---

## A. Product Overview

### Vision

RouteWise is a map-first workspace where a dispatcher at a small or mid-sized delivery business loads the day's orders, picks the vehicles that are available, and gets back a **real, solver-computed plan**: which vehicle takes which stop, in what order, how far, how long, and what it will roughly cost — with every number traceable to a road-network matrix and an OR-Tools solution, and every delivery that couldn't fit explained.

### Target users

| User | What they need from RouteWise |
|---|---|
| Dispatcher / ops lead (primary) | Turn 20–30 orders + 3–5 vehicles into routes in minutes, not an hour of spreadsheet work |
| Business owner | See distance/fuel/cost estimates and whether optimization actually helped |
| Driver | A phone-friendly ordered stop list with "navigate" buttons and status updates |
| Workspace admin | Members, roles, vehicles, API usage against the free budget |

Segments: local delivery businesses, grocery/e-commerce fulfillment teams, distributors, small fleet operators — initially in Metro Manila.

### Problems solved

1. **Manual sequencing is wasteful.** Humans group stops by gut feel; a VRP solver searches thousands of alternatives.
2. **Capacity mistakes.** Overloaded vans or half-empty trucks. Capacity becomes a hard constraint.
3. **Time windows are juggled mentally.** (Phase 7) Encoded as solver constraints with arrival estimates.
4. **No idea what a route costs.** Fuel, driver time and fixed costs estimated per route.
5. **"Why wasn't this delivered?"** Unassigned deliveries are listed with a reason, never silently dropped.

### Differentiation (portfolio and product)

- **Real optimization**, not a straight-line demo: OR-Tools routing solver on a road-network matrix, with the solver status, objective value and time limit shown in the UI.
- **Honesty built into the UI**: every metric is labeled *planned*, *estimated* or *actual*; savings are computed against a defined baseline and can be negative.
- **Map-first spatial UI** instead of a sidebar CRUD template: floating panels, 2D/3D map, animated route drawing.
- **Free-first engineering**: provider abstraction, caching, quotas and budgets as first-class features — itself a portfolio talking point.

### Real-world use cases

- A grocery with 1 store, 3 motorcycles + 1 van, 25 morning orders, weight capacity per vehicle.
- A distributor delivering to 20 sari-sari stores / mini-marts with 2 trucks and delivery windows (Phase 7).
- An e-commerce seller comparing "how we route today" (input order) vs the optimized plan.

---

## B. MVP Scope

### Essential (MVP)

| Area | MVP includes |
|---|---|
| Auth | Register, login, logout, forgot/reset password, `GET /me`, protected routes, refresh-token rotation, RBAC |
| Workspaces | Create, edit, switch, invite, roles, remove member, settings, strict tenant isolation |
| Warehouses | CRUD, geocode or pin on map, default depot, operating hours (stored; enforced in Phase 7) |
| Fleet | Vehicle CRUD, status, single capacity dimension (kg), fuel efficiency, max stops, driver assignment |
| Drivers | Profile, contact, assigned vehicle, availability |
| Deliveries | CRUD, cancel, CSV template + import + row-level validation, geocoding with confidence, manual pin, search/filter/sort, priority, status history |
| Map | MapLibre map, depot + numbered stop markers, road-geometry polylines per vehicle, fit bounds, layer toggles, 2D default with optional 3D buildings |
| Optimization | TSP (1 vehicle), multi-vehicle VRP, **CVRP** (capacity), distance objective, optional-drop penalties with reported reasons, time limit, async jobs |
| Route plans | Create, name, date, select depot/vehicles/deliveries, optimize, review, save draft, publish, duplicate, archive, history |
| Comparison | Input-order baseline vs optimized, same matrix and constraints |
| Costs | Fuel, driver, fixed and per-km costs in PHP (configurable) |
| Driver view | Mobile route view, start route, in transit / delivered / failed with reason, external navigation link |
| Analytics | Basic KPIs + charts from real records |
| Usage | Provider call tracking, daily budget, warnings, graceful exhaustion |
| Demo | MetroSwift Logistics seed, sample CSV, solver-generated results |

### Advanced (post-MVP, Phase 7+)

VRPTW time windows, driver working-hour limits, additional objectives (time, vehicles used, balance, cost), notifications, multi-depot, multiple capacity dimensions, pickup & delivery, email notifications, PostGIS spatial queries, deck.gl visualizations. **Explicitly out:** live GPS, live traffic, native apps, dynamic re-optimization, SMS, billing.

> **Note on the roadmap:** the Master Prompt lists time windows under Phase 7, and the MVP list does not include them. This plan follows that: VRPTW is the first post-MVP feature, and the solver is designed so adding the time dimension is additive, not a rewrite.

### Acceptance criteria (MVP)

1. A new user can register, create a workspace, add a depot, 3 vehicles and import 20 deliveries from the CSV template with zero manual DB work.
2. Rows with unresolvable or low-confidence addresses are flagged and **block optimization** until fixed or pinned.
3. "Optimize" returns within the configured time limit (default 15 s wall clock) for 30 stops / 5 vehicles on the deployed backend.
4. Every delivery in the plan is either assigned to exactly one vehicle or appears in an **Unassigned** list with a reason code.
5. No vehicle's assigned load exceeds its capacity (verified by an independent result validator, not just the solver).
6. Route lines on the map are road geometries from the routing provider; any fallback straight-line estimate is visually and textually labeled.
7. Comparison shows baseline vs optimized distance using the same matrix; negative or zero savings display as such.
8. A Driver-role user sees only their own published route and can move a stop through valid statuses only.
9. A user of workspace A receives `404` for any resource ID of workspace B (automated test per resource type).
10. External API usage is recorded per workspace per day; when the budget is hit, the UI shows a clear message and no further provider calls are made.

### Recommended demo limits (application-level, configurable)

| Setting | Default | Why |
|---|---|---|
| `MAX_STOPS_PER_OPTIMIZATION` | 30 | 31–32 locations → ≤ 1,024 matrix cells, well under the 3,500 cap; keeps solve under 15 s on 0.1 CPU |
| `MAX_VEHICLES_PER_OPTIMIZATION` | 5 | Keeps directions calls ≤ 5 per run |
| `MAX_ACTIVE_JOBS_PER_WORKSPACE` | 1 | One CPU-bound solve at a time |
| `MAX_ACTIVE_JOBS_GLOBAL` | 1 | Free instance has a fraction of a CPU |
| `SOLVER_TIME_LIMIT_SECONDS` | 10 | Wall-clock; tuned after Phase 6 benchmark |
| `DAILY_PROVIDER_BUDGET` (per provider/endpoint) | 50 % of provider daily quota, split per workspace | Leaves headroom; never hits provider hard limit |
| `GEOCODE_REQUESTS_PER_IMPORT` | 30 | One CSV import can't drain the budget |

These are **our** limits, not claims about provider allowances.

---

## C. System Architecture

### Overview diagram

```mermaid
flowchart LR
  subgraph Browser
    SPA["React 19 SPA<br/>Vite · Tailwind · shadcn/ui<br/>MapLibre GL · Motion · R3F (lazy)"]
  end

  subgraph Cloudflare["Cloudflare Pages (free)"]
    STATIC["Static assets"]
    PROXY["Pages Function<br/>/api/* → backend<br/>(same-origin cookies)"]
  end

  subgraph Render["Backend host (Render free, Docker)"]
    API["FastAPI app<br/>(uvicorn, async)"]
    WORKER["Solver worker process<br/>(spawned at startup, 1 slot)"]
    API -- "enqueue job row" --> DB
    WORKER -- "claim job<br/>FOR UPDATE SKIP LOCKED" --> DB
  end

  DB[("Neon Postgres<br/>(+PostGIS available)")]
  ORS["HeiGIT openrouteservice<br/>api.heigit.org<br/>matrix · directions · geocode"]
  NOM["Nominatim (fallback geocoder,<br/>≤1 req/s, cached)"]
  TILES["OpenFreeMap vector tiles<br/>(no key; building-3d layer)"]

  SPA --> STATIC
  SPA -- "fetch /api/v1/*" --> PROXY --> API
  SPA -- "tiles & style" --> TILES
  API -- "via provider abstraction" --> ORS
  API -. fallback .-> NOM
  WORKER -- "matrix / geometry<br/>(through same abstraction)" --> ORS
```

### Frontend architecture

- **Stack:** React 19, TypeScript (strict), Vite, Tailwind CSS v4, shadcn/ui (Radix primitives), Lucide, React Router, TanStack Query v5, Zustand, React Hook Form + Zod, Axios, MapLibre GL JS via `react-map-gl/maplibre`, Motion, Recharts, dnd-kit; Three.js + React Three Fiber + Drei **lazy-loaded only** for decorative 3D. Exact versions are pinned and compatibility-checked at the start of Phase 3.
- **Structure:** feature folders as in the Master Prompt (`features/route-planner`, `features/deliveries`, …). Each feature owns `api.ts` (typed calls), `queries.ts` (TanStack hooks), `components/`, `schemas.ts` (Zod).
- **State split:** server data lives only in TanStack Query. Zustand holds ephemeral UI state: panel open/collapsed, selected stop/vehicle, hovered route, map mode (2D/3D), planner draft selections before save.
- **Map layer:** one `MapCanvas` component owns the MapLibre instance; routes, stops and depots are GeoJSON sources + style layers (GPU-rendered), not React DOM markers — this keeps 30 stops × 5 routes smooth. Numbered stops use a `symbol` layer with generated SDF icons.
- **Code splitting:** route-level lazy routes; `three`, `@react-three/fiber`, `drei` and the 3D map mode load on demand; Recharts loads with Reports/Overview.
- **API types:** generated from FastAPI's OpenAPI schema (`openapi-typescript`) so frontend and backend stay in sync.
- **Testing:** Vitest + React Testing Library + MSW for units/components; Playwright for E2E.

### Backend architecture

```
backend/app/
  api/v1/            # FastAPI routers: thin — parse, authorize, call service, shape response
  core/              # settings (pydantic-settings), security, logging, errors, rate limiting
  models/            # SQLAlchemy 2 ORM models
  schemas/           # Pydantic v2 request/response models
  repositories/      # DB queries; every method takes workspace_id (tenant guard)
  services/          # business logic & transactions (route plans, deliveries, costs…)
  integrations/
    routing/         # RoutingProvider protocol + ORS implementation + fixture provider
    geocoding/       # GeocodingProvider protocol + ORS/Pelias + Nominatim + fixture
  optimization/      # PURE: no DB, no HTTP. Input dataclasses → OR-Tools → output dataclasses
    model.py         #   problem/solution dataclasses
    solver/          #   OR-Tools wiring, search params
    constraints/     #   capacity, (later) time windows, max stops, max duration
    objectives/      #   distance (MVP), time, cost, balance (later)
    validate.py      #   independent solution validator
  workers/           # job claim loop, lease/heartbeat, runs optimization in its own process
  main.py
```

**Layer rules:** routers never touch the ORM directly; services own transactions; `optimization/` imports nothing from `api`, `models` or `integrations` — it receives matrices and numbers and returns assignments. That makes it unit-testable with hand-made matrices and reusable (e.g. a CLI benchmark).

Cross-cutting: dependency injection via FastAPI `Depends` (`get_db`, `get_current_user`, `get_workspace_context(role=…)`), one error envelope, structured JSON logs (`structlog`) with request ID, workspace ID, never PII or tokens.

**DB driver:** SQLAlchemy 2 async with **psycopg 3** (works with Neon's pooled endpoint when prepared statements are disabled) — the worker uses the same models via a sync session.

### Database architecture

PostgreSQL on Neon. All tenant-owned tables carry `workspace_id`. Lat/lng stored as validated `double precision` with CHECK constraints in the MVP; PostGIS is available on Neon and is adopted only when a spatial query needs it (see E). Alembic owns all schema changes.

### Mapping architecture

- **Renderer:** MapLibre GL JS (WebGL, vector tiles, pitch/rotate, `fill-extrusion` buildings).
- **Tiles/style:** OpenFreeMap public instance — free, no API key, no registration **[verified 2026-11-26]**. Its *Liberty* style already contains a `building-3d` layer using `render_height` **[verified 2026-11-26]** — so 3D mode is a style toggle, not a new data source. Attribution "© OpenMapTiles © OpenStreetMap contributors" shown always.
- **Fallback style:** a configurable `MAP_STYLE_URL`; MapTiler free key can be dropped in later **with your approval** (keyed, quota-limited). A minimal self-made style JSON can serve as a last-resort fallback.
- **Route geometry:** from the routing provider's directions endpoint as encoded polyline/GeoJSON, stored per route.

### Routing provider abstraction

```python
class RoutingProvider(Protocol):
    name: str
    async def matrix(self, points: list[LatLng], profile: Profile) -> Matrix: ...      # meters & seconds, asymmetric
    async def route(self, waypoints: list[LatLng], profile: Profile) -> RouteGeometry: ...

class GeocodingProvider(Protocol):
    name: str
    async def geocode(self, query: str, country: str = "PH") -> list[GeocodeCandidate]: ...  # with confidence
    async def reverse(self, point: LatLng) -> GeocodeCandidate | None: ...
```

Implementations: `OrsRoutingProvider` (HeiGIT `api.heigit.org`), `OrsGeocodingProvider`, `NominatimGeocodingProvider` (throttled to ≤ 1 req/s globally, custom User-Agent), and `FixtureRoutingProvider` (precomputed demo matrices, used by tests and the labeled offline demo mode).

Every call goes through a `ProviderGateway` that applies: cache lookup → budget check → rate limiter → timeout (10 s) → retry (2 retries, exponential backoff + jitter, only on 429/5xx/timeouts) → response validation → usage record → cache write. Unreachable pairs (null in ORS matrix) become `None` and are handled by the solver (see D).

### Optimization engine architecture

```
OptimizationInput (depot, stops[demand, service_s, window?], vehicles[capacity, max_stops, cost/km], matrix_m, matrix_s, objective, limits)
        │
        ├─ preflight: sizes, coordinates, demand > largest capacity, unreachable stops  → early "unassignable" with reasons
        ▼
  OR-Tools RoutingIndexManager + RoutingModel
        │  transit callback (distance), capacity dimension, (later) time dimension
        │  disjunctions with drop penalties for optional stops
        ▼
  search: first solution PATH_CHEAPEST_ARC → local search GUIDED_LOCAL_SEARCH, time_limit
        ▼
  extract routes → independent validator (re-sum distances, loads, visits) → OptimizationResult
```

### Background processing architecture (free-tier aware)

Requirements: CPU-bound solver must not block the event loop; no paid always-on worker; survive restarts.

**Design: Postgres-backed job queue + one worker process inside the same container.**

1. `POST /route-plans/{id}/optimize` validates, then inserts an `optimization_jobs` row (`queued`) using an **idempotency key** (client-supplied header, unique per workspace) and a partial unique index allowing only one active job per route plan. Returns `202` + job ID.
2. At app startup (FastAPI lifespan) we spawn **one worker process** (`multiprocessing`, `spawn` context). It loops: `SELECT … WHERE status='queued' ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1`, sets `processing`, `lease_expires_at = now()+60s`, and heartbeats every 10 s.
3. The worker fetches/caches matrices, runs OR-Tools (in-process, `time_limit` set), validates, fetches geometries, persists results in one transaction, sets `completed`.
4. Frontend **polls** `GET /optimization-jobs/{id}` every 1.5 s (with backoff). Progress is coarse stages (`matrix`, `solving`, `geometry`, `saving`) — honest, since OR-Tools doesn't report % complete. SSE was considered; polling is simpler, proxies cleanly through Cloudflare, and the job is ≤ ~30 s.
5. **Cancellation:** sets `cancel_requested`; the worker checks between stages and, during solving, via an OR-Tools search monitor callback that stops the search; result is discarded and status becomes `cancelled`.
6. **Restart recovery:** if Render restarts or spins down mid-job, the lease expires. On next startup (or next claim), the worker requeues jobs with expired leases and `attempts < 2`; otherwise marks `failed` with `WORKER_LOST`. Because results are written in a single transaction at the end, a crashed job never leaves partial routes.
7. **Spin-down interaction:** Render free spins down after 15 min without inbound traffic; the frontend's polling during a job counts as traffic, so the instance stays awake while a user is watching a job.

Why not Celery/RQ + Redis: needs another always-on service and a Redis instance — extra cost/complexity for a 1-job-at-a-time demo. The queue table is swappable later.

### Deployment architecture

| Piece | Where | Notes |
|---|---|---|
| Frontend | Cloudflare Pages | Static SPA + a Pages Function proxying `/api/*` to the backend |
| Backend | Render free web service (Docker) | FastAPI + worker process in one container |
| DB | Neon free | Pooled connection string for API; direct string for Alembic |
| CI | GitHub Actions | lint, type-check, tests, build; migrations run on deploy |
| Local | Docker Compose | `postgis/postgis` image, backend, frontend dev server |

**Why the same-origin proxy matters:** `*.pages.dev` and `*.onrender.com` are different sites. Auth cookies set by the backend directly would be third-party cookies (`SameSite=None`), which Safari blocks by default and other browsers increasingly restrict. Proxying `/api/*` through a Pages Function makes the API same-origin, so cookies are first-party `SameSite=Lax; Secure; HttpOnly`, CORS is unnecessary in production, and the backend URL isn't exposed. Cost: Pages Functions use the Workers free request allowance **[verify current daily cap]**.

---

## D. Optimization Strategy

### The problem family

- **TSP (Traveling Salesperson Problem):** one vehicle, visit every stop once, return to start, minimize total distance. NP-hard: 20 stops already have 20!/2 ≈ 1.2 × 10¹⁸ possible tours — you cannot enumerate.
- **VRP (Vehicle Routing Problem):** several vehicles from a depot; decide *which vehicle visits which stops* **and** *in which order*. TSP is the 1-vehicle special case.
- **CVRP (Capacitated VRP):** VRP + each stop has a demand (kg) and each vehicle a capacity; the sum of demands on a route may not exceed the vehicle's capacity.
- **VRPTW (VRP with Time Windows):** each stop has `[earliest, latest]` arrival and a service duration; travel times matter, waiting is allowed, late arrival is not (hard windows).

### Recommended MVP model

**CVRP with heterogeneous vehicles, single depot, start = end = depot (configurable end), distance objective, optional drop penalties.** TSP is the same code with one vehicle. VRPTW is added in Phase 7 by adding a time dimension to the same model.

### Distance matrix strategy

- Locations = depot (+ separate end location if configured) + selected stops. 30 stops → 31–32 locations → ≤ 1,024 cells, **one** ORS matrix request (hosted cap 3,500 cells, e.g. 50×50 **[verified 2026-11-26]**). Matrix size grows as n²: 20 stops = 441 cells, 30 = 961, 50 = 2,601; past ~58 locations we'd need batching (split sources into blocks), which is out of MVP scope — requests above the limit are rejected with a clear message.
- Request both `distance` and `duration` metrics in the same call; profile `driving-car` (or `driving-hgv` for trucks, later).
- Matrices are **asymmetric** (one-way streets): we keep `d[i][j] ≠ d[j][i]`.
- **Cache per pair** `(profile, origin_hash, dest_hash) → meters, seconds, fetched_at` with a TTL (default 30 days) — reruns with the same stops cost zero provider calls; a new stop triggers one fresh full-matrix call whose cells are upserted. Caching is configurable per provider so it can be disabled if terms require **[verify ORS caching terms]**.
- Unreachable pairs (`null`): if a stop can't be reached from/to the depot, it is pre-flagged `UNREACHABLE` and excluded; isolated null pairs between stops get a prohibitive cost so the solver avoids that arc.
- Integers only: OR-Tools works on integers → meters and seconds as `int`.

### Constraint modeling (OR-Tools)

| Constraint | How |
|---|---|
| Every required stop visited exactly once | default routing model semantics (each node visited at most once) + no disjunction for required stops |
| Optional stops | `AddDisjunction([node], penalty)`; penalty scaled by priority (high priority ≫ low) |
| Capacity | `AddDimensionWithVehicleCapacity(demand_cb, 0, capacities, True, "Load")` |
| Max stops per vehicle | a "Count" dimension with transit 1 per stop and per-vehicle capacity = max stops |
| Vehicle availability | only `available` vehicles are passed in |
| Start/end | `RoutingIndexManager(n, vehicles, starts, ends)` — end can differ from start |
| Max route duration (Phase 7) | time dimension with per-vehicle span upper bound |
| Time windows (Phase 7) | time dimension: transit = travel_s[i][j] + service_s[i]; `CumulVar(i).SetRange(earliest, latest)`; slack = allowed waiting |
| Driver working hours (Phase 7) | vehicle start window + span limit from driver shift |

**Hard vs soft:** capacity, visit-once, start/end, windows (when enabled) are hard — the solver cannot violate them. If the problem is infeasible with all stops required, we **don't** relax silently: the dispatcher chooses "allow dropping deliveries" and gets an Unassigned list.

### Objective function

MVP: minimize **Σ arc distance (m)** over all vehicles, + Σ drop penalties for unvisited optional stops.

Later objectives use one explicit, unit-consistent cost model rather than mixing units:

| Objective | Arc cost | Extra terms |
|---|---|---|
| Distance | meters | — |
| Time | seconds (travel) | — |
| Vehicles used | distance | large `SetFixedCostOfVehicle` per used vehicle |
| Balance | distance | `SetGlobalSpanCostCoefficient` on distance or time dimension |
| Operating cost | **centavos** = m × (fuel ₱/L ÷ km/L ÷ 1000 + maint ₱/km ÷ 1000) + s × driver ₱/h ÷ 3600, ×100 | fixed vehicle cost via `SetFixedCostOfVehicle` |

Cost converts everything to one currency unit before it reaches the solver — that's the "normalization" requirement. Drop penalties are expressed in the same unit and set above the most expensive plausible detour so the solver only drops when constraints force it.

### Solver configuration

| Parameter | MVP default | Configurable |
|---|---|---|
| First solution | `PATH_CHEAPEST_ARC` | yes (`SAVINGS`, `PARALLEL_CHEAPEST_INSERTION`, …) |
| Local search | `GUIDED_LOCAL_SEARCH` | yes (`AUTOMATIC`, `SIMULATED_ANNEALING`, `TABU_SEARCH`) |
| Time limit | 10 s | per workspace within global max |
| Solution limit | none | — |
| Reproducibility | single-threaded routing solver + fixed input order + fixed parameters → repeatable for the same machine & time budget; time-limited search can still differ slightly across CPUs | logged with result |

**Feasible vs heuristic vs optimal — what we will and won't claim.**
- *Feasible:* satisfies all hard constraints.
- *Heuristic:* the best feasible solution found within the time limit by local search. This is what OR-Tools' routing library returns in practice.
- *Proven optimal:* proven no better solution exists (requires exact methods, e.g. MIP/CP-SAT with a closed gap). The routing solver **does not prove optimality** for non-trivial instances.
The UI will say "Optimized (best found in 10 s)" — never "optimal route".

### Infeasible-solution handling

1. **Preflight (before solving)** — produces reason codes without wasting solver time: `MISSING_COORDINATES`, `LOW_GEOCODE_CONFIDENCE`, `UNREACHABLE`, `DEMAND_EXCEEDS_ANY_CAPACITY`, `TOTAL_DEMAND_EXCEEDS_FLEET` (warning), `OUTSIDE_SERVICE_AREA`.
2. **Solve** with required stops. If no solution: status `INFEASIBLE` / `NO_SOLUTION_FOUND` → suggest enabling drops or adding a vehicle.
3. **Solve with drops** (user opt-in): unvisited nodes become Unassigned with `DROPPED_CAPACITY` (if fleet capacity exhausted) or `DROPPED_BY_SOLVER` (generic). Phase 7 adds `DROPPED_TIME_WINDOW` heuristics (e.g. window unreachable even by a direct depot trip).
4. **Validator** re-checks every result independently; if it finds a violation, the job fails loudly (`RESULT_VALIDATION_FAILED`) instead of showing a bad plan.

### Solver performance considerations

- 30 nodes / 5 vehicles is small for OR-Tools; first solutions are near-instant, local search improves until the time limit.
- On a 0.1-CPU instance, 10 s wall clock ≈ 1 s of CPU time — still usually enough for this size, but **this must be benchmarked in Phase 6** on the deployed host. If quality or latency is poor, options in order: lower stop limit, longer limit with progress messaging, alternate host (K).
- Memory: OR-Tools wheel ~23–30 MB on Linux **[verified 2026-11-26, 9.14 cp312 wheels]**; runtime memory for this size is small. Python + FastAPI + OR-Tools must fit within ~512 MB **[verify Render free RAM]**.

### Worked example (small test matrix)

Depot **0**, stops **A(1) B(2) C(3) D(4)**. Symmetric distances in km (real data would be asymmetric):

|   | 0 | A | B | C | D |
|---|---|---|---|---|---|
| **0** | 0 | 4 | 6 | 5 | 7 |
| **A** | 4 | 0 | 3 | 8 | 9 |
| **B** | 6 | 3 | 0 | 7 | 6 |
| **C** | 5 | 8 | 7 | 0 | 2 |
| **D** | 7 | 9 | 6 | 2 | 0 |

**1. TSP, one vehicle, input order A → C → B → D (baseline):**
0→A→C→B→D→0 = 4 + 8 + 7 + 6 + 7 = **32 km**

Best tour: 0→A→B→D→C→0 = 4 + 3 + 6 + 2 + 5 = **20 km** (checked by enumerating all 12 distinct tours; next best is 23 km).
Savings = (32 − 20) / 32 × 100 = **37.5 %**.

**2. CVRP, two vehicles, capacity 8 kg each, demands A=4, B=3, C=5, D=2 (total 14):**
Any three stops exceed 8 kg (smallest triple A+B+D = 9), so each vehicle takes exactly two stops. Feasible splits:

| Split | Loads | Route distances | Total |
|---|---|---|---|
| {A,B} + {C,D} | 7, 7 | 0-A-B-0 = 13, 0-C-D-0 = 14 | **27 km** ✅ |
| {A,D} + {B,C} | 6, 8 | 0-A-D-0 = 20, 0-B-C-0 = 18 | 38 km |
| {A,C} + {B,D} | 9 ✗ | — | infeasible |

The solver should return {A,B} / {C,D} = 27 km. Note the CVRP total (27) is *larger* than the TSP (20) — capacity forces two trips back to the depot. This is exactly the kind of result the UI must show truthfully.

**3. Drops:** with capacity 6 each (fleet 12 < demand 14), a required-stop solve is infeasible, and at least one stop must go. Single-drop options (pairs must weigh ≤ 6 kg):

| Dropped | Best remaining routes | Distance |
|---|---|---|
| C | {B,D} 0-B-D-0 = 19 + {A} 0-A-0 = 8 | **27 km** |
| A | {B,D} = 19 + {C} 0-C-0 = 10 | 29 km |
| B | {A,D} = 20 + {C} = 10 | 30 km |
| D | A, B, C can't fit in two 6 kg vehicles | infeasible |

With equal penalties the solver drops C (27 km). If C is high priority (larger penalty), it drops A instead (29 km). The dropped stop appears as Unassigned with `DROPPED_CAPACITY`.

These three cases become the first deterministic unit tests in Phase 6.

Illustrative OR-Tools core (for learning; final code arrives in Phase 6):

```python
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

manager = pywrapcp.RoutingIndexManager(len(dist), num_vehicles, depot)
routing = pywrapcp.RoutingModel(manager)

def dist_cb(i, j):
    return dist[manager.IndexToNode(i)][manager.IndexToNode(j)]
transit = routing.RegisterTransitCallback(dist_cb)
routing.SetArcCostEvaluatorOfAllVehicles(transit)

def demand_cb(i):
    return demand[manager.IndexToNode(i)]
d = routing.RegisterUnaryTransitCallback(demand_cb)
routing.AddDimensionWithVehicleCapacity(d, 0, capacities, True, "Load")

params = pywrapcp.DefaultRoutingSearchParameters()
params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
params.time_limit.seconds = 10
solution = routing.SolveWithParameters(params)
```

---

## E. Database Design

### Conventions

- PK: `uuid` (v7, time-ordered, generated in app) — non-guessable in URLs, index-friendly.
- All timestamps `timestamptz`, stored UTC; displayed in the workspace time zone (default `Asia/Manila`).
- Distances `integer` meters, durations `integer` seconds, money `numeric(12,2)` with a `currency` code on the workspace.
- Coordinates: `lat double precision CHECK (lat BETWEEN -90 AND 90)`, `lng … BETWEEN -180 AND 180`, plus `geocode_source`, `geocode_confidence`, `location_verified_at`.
- **Soft delete** (`deleted_at`) for warehouses, vehicles, drivers, deliveries (they're referenced by historical plans). **Hard delete** for caches, notifications, expired tokens. Workspaces: soft delete with 30-day purge.
- **Tenant isolation in the schema:** tenant tables have a composite unique key `(workspace_id, id)`, and child FKs reference `(workspace_id, parent_id)` → the DB itself rejects a route stop pointing at a delivery from another workspace.

### Tables

| Table | Key columns | Notes |
|---|---|---|
| `users` | id, email (citext unique), password_hash, full_name, email_verified_at, created_at | Argon2id hash |
| `refresh_tokens` | id, user_id, token_hash, family_id, expires_at, revoked_at, replaced_by | rotation + reuse detection |
| `password_reset_tokens` | id, user_id, token_hash, expires_at, used_at | single use, 30 min |
| `workspaces` | id, name, slug unique, timezone, currency, distance_unit, created_by, deleted_at | |
| `workspace_members` | workspace_id, user_id, role (enum), joined_at | PK (workspace_id, user_id) |
| `workspace_invitations` | id, workspace_id, email, role, token_hash, expires_at, accepted_at | |
| `workspace_settings` | workspace_id PK, fuel_price_per_l, driver_hourly_cost, maint_cost_per_km, solver_time_limit_s, allow_drops_default, daily_budget overrides | |
| `warehouses` | id, workspace_id, name, address, lat, lng, opens_at, closes_at, is_default | partial unique: one default per workspace |
| `vehicles` | id, workspace_id, name, code, plate_number, type, capacity_kg, capacity_m3?, fuel_type, km_per_liter, status, max_stops, max_route_minutes, shift_start, shift_end, driver_id? | unique (workspace_id, code) |
| `drivers` | id, workspace_id, user_id? (linked member with Driver role), name, phone, status, shift_start, shift_end | |
| `deliveries` | id, workspace_id, reference, customer_name, address, lat, lng, geocode_source, geocode_confidence, contact_phone, weight_kg, volume_m3?, priority, window_start?, window_end?, service_minutes, notes, status, deleted_at | unique (workspace_id, reference); CHECK window_start < window_end |
| `delivery_status_history` | id, workspace_id, delivery_id, from_status, to_status, reason, actor_user_id, created_at | append-only |
| `route_plans` | id, workspace_id, name, plan_date, warehouse_id, end_location?, objective, status, current_version_id, created_by | |
| `route_plan_versions` | id, workspace_id, route_plan_id, version_no, snapshot (jsonb: inputs), created_at, created_by | immutable; published versions never overwritten |
| `route_plan_deliveries` / `route_plan_vehicles` | selections per plan | |
| `optimization_jobs` | id, workspace_id, route_plan_id, version_id, idempotency_key, status, stage, attempts, lease_expires_at, cancel_requested, solver_params jsonb, solver_status, objective_value, wall_ms, error_code, error_detail, created_at, started_at, finished_at | partial unique (route_plan_id) WHERE status IN ('queued','processing'); unique (workspace_id, idempotency_key) |
| `optimized_routes` | id, workspace_id, job_id, vehicle_id, kind ('optimized'\|'baseline'), distance_m, drive_s, service_s, load_kg, fuel_l, cost_total, geometry (encoded polyline text), geometry_source ('road'\|'straight_line_fallback') | |
| `route_stops` | id, workspace_id, route_id, delivery_id, seq, eta, leg_distance_m, leg_duration_s, load_after_kg | unique (route_id, seq) |
| `unassigned_deliveries` | job_id, delivery_id, reason_code, detail | |
| `geocoding_cache` | provider, query_hash, normalized_query, lat, lng, confidence, raw (jsonb, trimmed), fetched_at, expires_at | global (not tenant data — query strings only) |
| `routing_pair_cache` | provider, profile, origin_key, dest_key, distance_m, duration_s, fetched_at | PK (provider, profile, origin_key, dest_key) — keys = coords rounded to 5 dp (~1 m) |
| `api_usage_daily` | workspace_id?, provider, endpoint, day, requests, elements, cache_hits, cache_misses, errors, rate_limited | upsert counters |
| `notifications` | id, workspace_id, user_id, type, payload jsonb, read_at, created_at | |
| `activity_logs` | id, workspace_id, actor_user_id, action, resource_type, resource_id, metadata jsonb (no PII), created_at | append-only |

### Mermaid ERD (core)

```mermaid
erDiagram
  USERS ||--o{ WORKSPACE_MEMBERS : "belongs"
  WORKSPACES ||--o{ WORKSPACE_MEMBERS : "has"
  WORKSPACES ||--|| WORKSPACE_SETTINGS : "configures"
  WORKSPACES ||--o{ WAREHOUSES : ""
  WORKSPACES ||--o{ VEHICLES : ""
  WORKSPACES ||--o{ DRIVERS : ""
  WORKSPACES ||--o{ DELIVERIES : ""
  WORKSPACES ||--o{ ROUTE_PLANS : ""
  USERS |o--o| DRIVERS : "driver login"
  DRIVERS |o--o{ VEHICLES : "assigned"
  DELIVERIES ||--o{ DELIVERY_STATUS_HISTORY : ""
  ROUTE_PLANS ||--o{ ROUTE_PLAN_VERSIONS : ""
  ROUTE_PLANS }o--|| WAREHOUSES : "depot"
  ROUTE_PLANS ||--o{ OPTIMIZATION_JOBS : ""
  OPTIMIZATION_JOBS ||--o{ OPTIMIZED_ROUTES : "produces"
  OPTIMIZATION_JOBS ||--o{ UNASSIGNED_DELIVERIES : "reports"
  OPTIMIZED_ROUTES }o--|| VEHICLES : ""
  OPTIMIZED_ROUTES ||--o{ ROUTE_STOPS : ""
  ROUTE_STOPS }o--|| DELIVERIES : ""
  WORKSPACES ||--o{ API_USAGE_DAILY : ""
  WORKSPACES ||--o{ NOTIFICATIONS : ""
  WORKSPACES ||--o{ ACTIVITY_LOGS : ""
```

### Indexes (beyond PK/unique)

- `deliveries (workspace_id, status, deleted_at)`, `(workspace_id, created_at desc)`, trigram on `customer_name`/`reference` for search (`pg_trgm`).
- `route_plans (workspace_id, plan_date desc)`.
- `optimization_jobs (status, created_at) WHERE status='queued'` — claim query.
- `route_stops (route_id, seq)`; `delivery_status_history (delivery_id, created_at)`.
- `activity_logs (workspace_id, created_at desc)`, `notifications (user_id, read_at)`.

### Geospatial data strategy

MVP needs no spatial *queries*: the solver uses the provider matrix, and the map renders GeoJSON built from lat/lng. A B-tree on lat/lng would be useless for "nearest" questions anyway. **PostGIS becomes justified** when we add: viewport queries for large delivery sets (`ST_MakeEnvelope` + GiST on a `geography(Point,4326)` column), service-area polygons (`ST_Covers`), nearest-depot assignment for multi-depot, or clustering. Neon supports PostGIS, and the local Compose image is `postgis/postgis`, so adding a generated `geography` column + GiST index later is a single migration.

### Time zones & time windows

Workspace `timezone` (IANA, default `Asia/Manila`). Delivery windows stored as absolute `timestamptz` (`window_start`, `window_end`) — no ambiguous "09:00" without a date. The solver receives seconds relative to the plan's start-of-day in the workspace tz.

---

## F. API Design

### Conventions

- Base: `/api/v1`. JSON. `snake_case` fields. UUIDs in paths.
- Tenant scope in path: `/api/v1/workspaces/{workspace_id}/…` for all tenant resources — explicit, cache-friendly, and the dependency `get_workspace_context(workspace_id, min_role)` enforces membership on every request. Non-members get **404** (no existence leak).
- Lists: `?page=&page_size=` (max 100), `?sort=`, filters; response `{ "items": [...], "page", "page_size", "total" }`.
- Errors: `{ "error": { "code": "VEHICLE_CAPACITY_INVALID", "message": "...", "details": {...}, "request_id": "..." } }` with proper HTTP status.
- Mutations accept `Idempotency-Key` where retries are likely (optimize, CSV import).
- CSRF: double-submit token — `csrf_token` cookie (readable) must equal `X-CSRF-Token` header on unsafe methods.
- OpenAPI/Swagger at `/docs` (disabled or protected in production).

### Roles & permissions

| Capability | Owner | Admin | Dispatcher | Driver | Viewer |
|---|---|---|---|---|---|
| Workspace settings, delete workspace | ✅ | settings only | — | — | — |
| Manage members & roles | ✅ | ✅ (not owner) | — | — | — |
| Warehouses / vehicles / drivers CRUD | ✅ | ✅ | ✅ | — | read |
| Deliveries CRUD, CSV import | ✅ | ✅ | ✅ | — | read |
| Create/optimize/publish route plans | ✅ | ✅ | ✅ | — | read |
| View own published route, update own stop status | ✅ | ✅ | ✅ | ✅ (own only) | — |
| Reports | ✅ | ✅ | ✅ | — | ✅ |
| API usage & limits | ✅ | ✅ | read | — | — |

Driver-role users can't list deliveries or addresses outside their assigned published routes.

### Endpoint inventory

Full per-endpoint request/response/error schemas are produced as Pydantic models in the phase that implements each module and published via OpenAPI; the inventory below fixes method, path, purpose and permission now.

**Auth** (public unless noted)
| Method | Path | Purpose | Notes / errors |
|---|---|---|---|
| POST | `/auth/register` | create account | 409 email taken, 422 weak password; rate-limited |
| POST | `/auth/login` | set access+refresh+csrf cookies | 401 generic "invalid credentials"; 429 |
| POST | `/auth/refresh` | rotate refresh token | 401; reuse ⇒ revoke family |
| POST | `/auth/logout` | revoke refresh, clear cookies | auth |
| POST | `/auth/forgot-password` | issue reset token (always 202) | no account enumeration |
| POST | `/auth/reset-password` | consume token, set password, revoke sessions | 400 invalid/expired |
| GET | `/auth/me` | current user + memberships | auth |

**Workspaces & members**
`GET/POST /workspaces` · `GET/PATCH/DELETE /workspaces/{ws}` · `GET/PATCH /workspaces/{ws}/settings` · `GET /workspaces/{ws}/members` · `PATCH/DELETE /workspaces/{ws}/members/{user_id}` · `POST /workspaces/{ws}/invitations` · `POST /invitations/{token}/accept`

**Warehouses / Vehicles / Drivers** — standard CRUD under `/workspaces/{ws}/warehouses|vehicles|drivers[/{id}]`; `POST …/warehouses/{id}/set-default`; `PATCH …/vehicles/{id}/status`.

**Deliveries**
| Method | Path | Purpose |
|---|---|---|
| GET/POST | `/workspaces/{ws}/deliveries` | list (filters: status, priority, date, geocode state, q) / create |
| GET/PATCH/DELETE | `/workspaces/{ws}/deliveries/{id}` | read / edit / soft-delete |
| POST | `/workspaces/{ws}/deliveries/{id}/cancel` | cancel |
| PATCH | `/workspaces/{ws}/deliveries/{id}/location` | manual pin (sets source=`manual`) |
| GET | `/workspaces/{ws}/deliveries/csv-template` | download template |
| POST | `/workspaces/{ws}/deliveries/import` | multipart CSV → validation report (dry-run) |
| POST | `/workspaces/{ws}/deliveries/import/{import_id}/commit` | commit valid rows |
| GET | `/workspaces/{ws}/deliveries/{id}/history` | status history |

**Geocoding**
`POST /workspaces/{ws}/geocode` (address → candidates with confidence) · `POST /workspaces/{ws}/reverse-geocode` — both budgeted and cached.

**Route plans & optimization**
| Method | Path | Purpose | Errors |
|---|---|---|---|
| GET/POST | `/workspaces/{ws}/route-plans` | list / create draft | |
| GET/PATCH | `/workspaces/{ws}/route-plans/{id}` | read / edit selections | 409 if published |
| POST | `/workspaces/{ws}/route-plans/{id}/optimize` | enqueue job → `202 {job_id}` | 409 job active, 422 preflight errors (list), 429 limit, 503 budget exhausted |
| GET | `/workspaces/{ws}/optimization-jobs/{job_id}` | status, stage, timings, error | |
| POST | `/workspaces/{ws}/optimization-jobs/{job_id}/cancel` | request cancel | 409 if finished |
| GET | `/workspaces/{ws}/route-plans/{id}/results` | routes, stops, unassigned, baseline, comparison | 404 none yet |
| POST | `/workspaces/{ws}/route-plans/{id}/publish` | freeze version, assign drivers, notify | 409 not ready |
| POST | `…/{id}/duplicate`, `…/{id}/archive` | | |
| GET | `…/{id}/versions` | history | |

(The Master Prompt's shorter `/api/v1/route-plans/...` paths map 1:1 onto these, with the workspace in the path.)

**Driver**
`GET /workspaces/{ws}/me/routes?date=` · `POST /workspaces/{ws}/routes/{route_id}/start|complete` · `POST /workspaces/{ws}/route-stops/{stop_id}/status` (`in_transit|delivered|failed` + reason) — transitions validated server-side.

**Reports / Notifications / Usage**
`GET /workspaces/{ws}/reports/{deliveries|fleet|optimization}?from=&to=` · `GET /workspaces/{ws}/notifications`, `POST …/{id}/read`, `POST …/read-all` · `GET /workspaces/{ws}/usage?from=&to=`.

**System**
`GET /healthz` (liveness) · `GET /readyz` (DB + worker heartbeat).

### Optimization job lifecycle

```mermaid
stateDiagram-v2
  [*] --> queued: POST optimize (idempotent)
  queued --> processing: worker claims (lease)
  queued --> cancelled: cancel
  processing --> completed: results validated & saved
  processing --> failed: error / validation failed / attempts exhausted
  processing --> cancelled: cancel_requested observed
  processing --> queued: lease expired (restart) & attempts < 2
  completed --> [*]
  failed --> [*]
  cancelled --> [*]
```

Route plan status moves in parallel: `draft → optimizing → ready → published → in_progress → completed` (or `cancelled`); editing a `ready` plan creates a new version and returns it to `draft`; a `published` plan is never edited in place — "Revise" creates a new draft version.

---

## G. UI/UX Design

### Visual identity — "Tideline"

An original direction for RouteWise: **routes as currents through a calm, deep-navy city.** The map is the ocean floor of the product; everything else floats above it. Teal is the "current" — it appears only where something moves or matters (active route, primary action, live metric). Navy gives weight and focus. Glass is reserved for panels that sit **over the map**, so users always perceive the map continuing beneath; pages without a map use solid surfaces (no glass for glass's sake).

Signature motifs:
- **Route ribbons**: route lines with a soft outer glow in light mode, a darker casing in dark mode; numbered stop "beads" along them.
- **Contour hairlines**: subtle topographic line pattern in empty states and the auth screen background (SVG, no assets).
- **Metric type**: all numbers in Geist Mono with tabular figures, so KPI counters don't jitter when they animate.
- **Isometric fleet**: small low-poly vehicles (motorcycle, van, truck) built from primitives in R3F, used in the Overview hero card and empty states only — never on the working map.

### Color system

| Token | Light | Dark | Use |
|---|---|---|---|
| `--primary` | `#0D9488` | `#14B8A6` | primary actions, active nav, selected route |
| `--primary-strong` | `#0F766E` | `#2DD4BF` | hover/pressed, focus ring |
| `--navy` | `#0F172A` | `#E2E8F0` | headings / inverse |
| `--accent` | `#06B6D4` | `#22D3EE` | highlights, progress |
| `--bg` | `#F8FAFC` | `#0B1220` | app background |
| `--surface` | `#FFFFFF` | `#111A2E` | cards, solid panels |
| `--glass` | `rgba(255,255,255,.72)` + blur 16px | `rgba(15,23,42,.66)` + blur 16px | map-overlay panels only |
| `--border` | `#E2E8F0` | `#1E293B` | |
| `--muted` | `#64748B` | `#94A3B8` | secondary text (≥ 4.5:1 on bg) |
| `--success` / `--warning` / `--error` | `#10B981` / `#F59E0B` / `#EF4444` | `#34D399` / `#FBBF24` / `#F87171` | status |

**Route palette (vehicle colors)** — chosen to stay distinguishable for common color-vision deficiencies and against both map themes, and **always paired** with a vehicle label chip (`V1`…`V5`), a vehicle-type icon, and a dash pattern for routes 4–5:

| Vehicle | Color | Line style |
|---|---|---|
| V1 | `#0D9488` teal | solid |
| V2 | `#7C3AED` violet | solid |
| V3 | `#EA580C` orange | solid |
| V4 | `#2563EB` blue | dashed 6-3 |
| V5 | `#DB2777` magenta | dotted 2-3 |

Final contrast and CVD simulation checks run in Phase 3.

### Typography

- **Plus Jakarta Sans** — UI and headings (variable, 400–800).
- **Geist Mono** — metrics, IDs, coordinates, times.
- Scale (rem): 0.75 / 0.8125 / 0.875 (body) / 1 / 1.125 / 1.25 / 1.5 / 2 / 2.5. Tight tracking (−0.02em) on ≥ 1.5rem headings. Both fonts self-hosted via `@fontsource` packages (no third-party font requests at runtime).

### Navigation architecture

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ ◆ RouteWise  [MetroSwift ▾]   Overview  Route Planner  Deliveries  Fleet  Reports │
│                                              [⌘K Search]  🔔  ☾  (JM ▾)         │
└───────────────────────────────────────────────────────────────────────────────┘
```

- Horizontal top bar, 56 px, solid on non-map pages; on Route Planner it becomes a glass bar floating over the map.
- Fleet contains tabs *Vehicles · Drivers · Warehouses*. Settings (workspace, members, costs, usage) lives under the avatar/workspace menu.
- Command palette (`⌘K` / `Ctrl K`): jump to pages, find a delivery by reference, "New route plan", "Import CSV", toggle theme.
- **Mobile:** top bar collapses to logo + workspace + avatar; a **bottom navigation** (Overview · Planner · Deliveries · Fleet · More) appears. Driver-role users get a dedicated driver shell (Today · Route · Profile).

### Route Planner (most important screen)

```
┌─────────────────────────── glass top nav ───────────────────────────────────┐
│ ┌─ Plan panel (glass, 360px) ─┐                               ┌ Layers ┐   │
│ │ Plan: Thu 27 Nov · Draft    │                               │ 2D|3D  │   │
│ │ Depot  [MetroSwift Pasig ▾] │          M  A  P              │ ☐ bldg │   │
│ │ ── Deliveries (20) ──────── │      (full-bleed canvas)      │ ☐ stops│   │
│ │ ☑ MS-1001 SM Megamall  8kg  │                               └────────┘   │
│ │ ☑ MS-1002 …            ⚠ pin│        ① ② ③  route ribbons             │
│ │ ── Vehicles ─────────────── │                                  [⤢ fit]  │
│ │ [V1 Van 600kg ▣ 72%]        │                                            │
│ │ [V2 Moto 40kg  ▣ 95%]       │                                            │
│ │ ── Settings ─────────────── │                                            │
│ │ Objective: Distance ▾       │                                            │
│ │ Time limit 10s · Allow drops│                                            │
│ │ [ Optimize routes ▶ ]       │                                            │
│ └─────────────────────────────┘                                            │
│ ┌──── Route summary dock (glass, collapsible) ──────────────────────────────┐│
│ │ V1 ● 38.2 km · 2h14 · 7 stops · ₱612 │ V2 ● … │ V3 ● … │ Unassigned (1) ▸ ││
│ │ ▸ expand → stop timeline: ① 08:12 SM Megamall · ② 08:40 … (dnd reorder)   ││
│ └───────────────────────────────────────────────────────────────────────────┘│
│                                      [ Before ⇄ After ]  Δ −23.4% distance │
└─────────────────────────────────────────────────────────────────────────────┘
```

Interactions:
- Panels collapse to edge tabs (`[` / `]` keys); map gets full canvas.
- Hover a delivery in the list → its marker pulses; click marker → panel scrolls to it.
- **Optimize** → progress pill with stages (*Fetching road distances → Solving (best found so far…) → Drawing routes → Saving*) and a Cancel button.
- On completion: camera `fitBounds` with easing; routes **draw on** in sequence (V1 → V5, ~900 ms each, staggered); summary dock springs up; KPI counters tick.
- **Before ⇄ After**: segmented control swaps baseline (input-order, grey dashed) and optimized routes; metrics panel shows both + delta, including negative deltas.
- Stop timeline supports dnd-kit manual reordering → marks plan "Manually adjusted", recomputes distance from the cached matrix, and flags any capacity violation. (Phase 6 stretch; MVP shows read-only timeline.)
- 3D mode: pitch 55°, bearing −20°, `building-3d` extrusions fade in; toggle animates camera. Disabled automatically on low-end devices (no WebGL2 / `deviceMemory < 4` / reduced motion → no camera animation).

### Overview (bento)

```
┌──────────── Today ────────────┬─ Active vehicles ─┬─ Deliveries today ─┐
│  isometric fleet hero (R3F,   │   3 / 4           │   20  ▸ 14 planned │
│  lazy; static SVG fallback)   │   ▮▮▮▯            │   ring chart       │
│  "Good morning, Jan"          ├───────────────────┼────────────────────┤
│  [New plan] [Import CSV]      │ Est. distance     │ Est. fuel savings  │
├────────────── Mini-map (routes of today's published plans) ─┤ 142.6 km  │ ₱ 1,284 *est.*     │
│                                                              ├───────────┴────────────────────┤
│                                                              │ Completion rate 82% (actual)    │
├─────────── Recent route plans (table) ───────────────────────┴─────────────────────────────────┤
```

Cards: staggered entrance (40 ms), subtle 3D tilt on hover (max 4°, disabled for reduced motion/touch), numbers in Geist Mono, every metric carries a tiny `planned / est. / actual` tag.

### Deliveries interface

Split view: dense table (TanStack Table) left, mini-map right (collapsible). Filter chips (status, priority, geocode issues), search, bulk select, row actions. **Import CSV** opens a full-screen sheet: drop zone → validation report (✅ valid / ⚠ low-confidence geocode / ✖ error per row with column) → fix inline or pin on map → commit. Rows with geocoding issues stay visibly blocked from optimization.

### Fleet interface

Card grid of vehicles: isometric icon (SVG), name/code, plate, capacity bar, km/L, status badge, assigned driver avatar. Drawer form for create/edit. Tabs for Drivers (list + availability) and Warehouses (list + map pin picker).

### Route comparison interface

Two-column metric table (Baseline · Optimized · Δ) with explanation line *"Baseline = deliveries in import order, filled into vehicles in order, same road matrix."* Bar chart per vehicle, toggle overlay on map. If Δ ≤ 0 it's shown in neutral/red with a note — no spin.

### Mobile driver interface

```
┌──────────────────────┐
│ Today · V2 Van       │
│ 7 stops · 38 km est. │
│ [ Start route ]      │
├──── map (40%) ───────┤
│  ①──②──③ ribbon      │
├── bottom sheet ──────┤
│ ① 08:12 SM Megamall  │
│   Lobby B · 8 kg     │
│   [Navigate] [Call]  │
│   [Delivered] [Failed]│
│ ② 08:40 …            │
└──────────────────────┘
```

Swipeable bottom sheet (snap 30/60/95 %), large touch targets (≥ 44 px), "Navigate" opens `geo:`/Google Maps/Waze URL with coordinates. Failed → reason picker (customer absent, address issue, refused, damaged, other + note). Timestamps recorded server-side. No GPS claims.

### Motion system

| Token | Value | Use |
|---|---|---|
| `fast` | 120 ms ease-out | hovers, toggles |
| `base` | 220 ms `cubic-bezier(.2,.8,.2,1)` | panels, menus |
| `spring-panel` | stiffness 380, damping 34 | floating panels, bottom sheets |
| `route-draw` | 900 ms per route, 150 ms stagger | post-optimization |
| `camera` | 1,200 ms `flyTo` | fit-to-route |
`prefers-reduced-motion`: all of the above become instant/opacity-only; 3D tilt, route draw and camera fly disabled.

### Responsive behavior

| Breakpoint | Behavior |
|---|---|
| ≥ 1280 desktop | full-bleed map; plan panel left, layers right, summary dock bottom |
| 768–1279 tablet | panels become collapsible drawers; dock becomes a single row with scroll-snap; 44 px targets |
| < 768 mobile | full-screen map; bottom nav; plan/summary become swipeable bottom sheets; simplified controls (no dnd reorder; reorder via up/down) |
No horizontal overflow at any width; tables become stacked cards under 640 px.

### Accessibility

WCAG 2.2 AA target: contrast-checked tokens, visible focus rings (`--primary-strong`, 2 px offset), full keyboard path through the planner (list ↔ map selection mirrored), map has an equivalent list view so screen-reader users never depend on the canvas, `aria-live` for optimization progress, form errors linked via `aria-describedby`.

### Library decisions (from the UI/UX extension)

| Library | Decision | Reason |
|---|---|---|
| MapLibre GL JS | **Use** (primary map) | vector tiles, pitch/rotate, extrusions, free |
| Motion | **Use** | panels, bottom sheets, page transitions, counters |
| Three.js + R3F + Drei | **Use, lazy, decorative only** | Overview hero + empty states; never blocks first paint; static SVG fallback |
| deck.gl | **Defer** | MapLibre native layers handle ≤ 5 routes × 30 stops; deck.gl adds a large bundle. Revisit for analytics heatmaps / animated trips |
| Lottie React | **Skip in MVP** | Motion + SVG cover our micro-interactions; avoids runtime + JSON assets |
| Recharts | **Use** (lazy with Reports/Overview) | |
| dnd-kit | **Use** (timeline reorder, Phase 6 stretch) | |

### High-fidelity reference

A rendered, interactive HTML design prototype is in [`docs/phase-1/design-prototype.html`](design-prototype.html) — Route Planner (live MapLibre + OpenFreeMap, 2D/3D toggle), Overview bento, and mobile Driver view, in light and dark. Its routes and numbers are **illustrative placeholders labeled as such**, not solver output.

---

## H. Free-Tier Feasibility

### Routing provider — HeiGIT openrouteservice

| Item | Finding |
|---|---|
| Endpoint | **`api.heigit.org`**. `api.openrouteservice.org` was deprecated 2026-04-28, cut to 10 % quota 2026-08-27 and scheduled for shutdown 2026-09-28 **[verified forum announcement]** — we must use the new host. |
| Matrix per request | 3,500 origin×destination cells (e.g. 50×50) **[verified]** |
| Directions | 50 waypoints per route **[verified]** — our max 30 stops + 2 depot points fits in one call per vehicle |
| Daily quotas (Standard, free) | Directions ≈ 2,000/day (40/min), Matrix ≈ 500/day (40/min) **[verify — from plans page snapshot]**; geocoding quota **[verify on dashboard]** |
| Hosted optimization (VROOM) | 3 vehicles / 50 routes **[verified]** — not used; spec requires OR-Tools, and OR-Tools allows 5 vehicles locally |
| Key | free signup; kept on backend only |

**Per optimization run (worst case, cold cache):** 1 matrix + ≤ 5 directions = 6 requests. With 500 matrix/day and a 50 % budget, ≈ 250 fresh optimizations/day across all users — and reruns of the same stop set hit the pair cache (0 calls). Comfortable for a portfolio demo.

### Geocoding

| Provider | Terms (key points) | Role |
|---|---|---|
| ORS/Pelias (same key) | quota per plan **[verify]** | primary |
| Nominatim (OSMF public) | absolute max 1 req/s for the whole app; bulk discouraged; caching expected; identifying User-Agent required **[verified]** | fallback, single-address only, throttled |

Philippine address quality in OSM is uneven (barangay-level addresses, malls are fine, residential streets weak). So: show top candidates with confidence, require confirmation or a map pin below a threshold, and never auto-accept a city-centroid match for a street address.

### Map tiles

OpenFreeMap public instance: no keys, no registration, no stated view limits **[verified]**; provided as-is and may change. 3D buildings available through its Liberty style **[verified]**. Required attribution displayed. Fallback: configurable style URL (MapTiler free key or self-hosted Protomaps PMTiles on Cloudflare R2/Pages — decision later, only with approval). We will **not** use `tile.openstreetmap.org` raster tiles (OSMF tile usage policy discourages app use).

### Database — Neon Free

100 CU-hours/month per project, 1 GB storage per project, scale-to-zero after 5 min idle, PostGIS available **[verified, Neon FAQ updated 2026-11-03]**. Our data is tiny (demo ≈ a few MB; caches capped by TTL). Cold start of the compute adds ~hundreds of ms to the first query after idle **[verify]**. Use the pooled endpoint for the app; keep pool size small (5).

### Backend — Render Free

| Constraint | Impact | Mitigation |
|---|---|---|
| Spins down after 15 min idle; wake ≤ ~1 min **[verified]** | first visitor waits | "Waking the demo server…" screen that pings `/healthz`; frontend works on cached demo data meanwhile |
| May restart any time; ephemeral FS **[verified]** | jobs interrupted | DB-backed leases + requeue (C) |
| 750 instance-hours/month **[verified]** | fine for one service | |
| ~512 MB RAM, ~0.1 CPU **[verify — third-party source]** | solver throughput, memory | stop limit 30, 1 global job, benchmark in Phase 6 |

**Alternative if benchmarks fail** (needs your approval): Hugging Face Spaces (Docker, free CPU tier with considerably more CPU/RAM, sleeps when idle) **[verify current limits]**, or Koyeb free. Google Cloud Run's free tier requires a billing account — excluded by the free-first rule.

### Frontend — Cloudflare Pages

Free static hosting; Pages Functions for the `/api` proxy count against the Workers free request allowance **[verify current cap]**. Ample for a demo.

### Expected demo limitations (to document in README)

- First request after idle can take up to ~1 minute (backend wake).
- Max 30 stops / 5 vehicles / 10 s solve; one optimization at a time globally — a second user sees "queued".
- Routes reflect OSM road data, **no live traffic**; ETAs are estimates.
- Geocoding in the Philippines may need manual pins.
- Daily provider budget can be exhausted by heavy use; the app says so and offers the cached demo scenario.

### Potential operating costs

| Item | Expected cost |
|---|---|
| All hosting/DB/routing/tiles at demo scale | ₱0 |
| Custom domain (optional) | ~₱600–900/yr |
| If moving off free tiers (Render starter, Neon Launch) | paid — only with your approval |
No paid service is added automatically; no automatic fallback to paid providers.

---

## I. Development Roadmap

| Phase | Tasks | Depends on | Deliverables | Acceptance / test checkpoint |
|---|---|---|---|---|
| **1 Architecture** | this document + prototype | — | spec, prototype | your approval |
| **2 Backend foundation** | repo + monorepo layout, Docker Compose (PostGIS), FastAPI skeleton, settings, logging, error envelope, SQLAlchemy+Alembic, users/auth (argon2id, JWT access cookie, rotating refresh), CSRF, rate limits, workspaces/members/roles, tenant guard, OpenAPI, GitHub Actions (ruff, mypy, pytest) | 1 | running API in Compose | auth + RBAC + cross-tenant 404 tests green; `/docs` loads |
| **2b Solver core** *(proposed, see K)* | `optimization/` package: dataclasses, CVRP, drops, validator, worked-example tests, benchmark CLI | 1 | pure library | worked-example cases pass; benchmark numbers recorded |
| **3 Frontend foundation** | Vite+React+TS, Tailwind v4, shadcn/ui, tokens from G, fonts, top nav, theme toggle, auth pages, route guards, API client + generated types, Overview shell with empty states | 2 | deployed-to-preview SPA | Vitest + Playwright smoke: register→login→empty Overview |
| **4 Fleet & deliveries** | warehouses, vehicles, drivers, deliveries CRUD; CSV template/import/validation; geocoding providers + cache + budget; pin placement | 2, 3 | full data management | import of sample CSV: valid/invalid rows reported correctly; provider calls mocked in tests |
| **5 Map & routing** | MapLibre canvas, markers, layers, 2D/3D, routing abstraction (ORS + fixture), matrix pair cache, geometry fetch, planner layout | 4 | planner shell with real map | matrix cache test; route geometry rendered from fixture |
| **6 Optimization engine** | job table + worker + leases; wire solver; results persistence; baseline; comparison; route draw animation; cost estimator (MVP formulas) | 2b, 5 | end-to-end optimize | MVP acceptance criteria 3–7; benchmark on Render |
| **7 Advanced logistics** | VRPTW, working hours, extra objectives, driver mobile view + execution, notifications, reports, usage dashboard | 6 | | VRPTW tests; status transition tests; analytics match DB |
| **8 Hardening & launch** | E2E suite, security review, performance budget, deploy (Pages+Render+Neon), seed MetroSwift, README, ERD/arch diagrams, benchmarks, screenshots | all | public demo + portfolio repo | full E2E flow green against staging |

> The Master Prompt lists driver view and fuel estimator in Phase 7 but includes them in the MVP list. This plan delivers the **cost estimator in Phase 6** and the **driver view early in Phase 7**, so the MVP is complete before advanced constraints (VRPTW) start.

---

## J. Technical Risks

| Risk | Likelihood / impact | Mitigation |
|---|---|---|
| Inaccurate geocoding (PH addresses) | High / High | confidence threshold, candidate picker, manual pin, never silent substitution, `location_verified` flag blocks optimization |
| Unreachable destinations (islands, private roads) | Medium / Medium | null-pair detection, preflight `UNREACHABLE`, reported as unassigned |
| Infeasible problems | Medium / Medium | preflight checks, opt-in drops with reason codes, actionable suggestions |
| Solver performance on 0.1 CPU | Medium / High | stop/vehicle caps, time limit, Phase 2b benchmark early, alternate host option |
| API quota exhaustion | Medium / Medium | pair cache, per-workspace budget, 50 % headroom, fixture demo mode clearly labeled |
| Incorrect distance matrices (wrong order, swapped lat/lng) | Medium / High | provider adapters own coordinate order (ORS = `[lng,lat]`); validator re-sums route distance from matrix; fixture tests with known values |
| Background job failures / restarts | High on free tier / Medium | leases, heartbeats, requeue once, atomic result write, idempotency keys |
| Hosting cold starts | Certain / Low-Medium | wake screen, health ping, cached demo snapshot shown immediately |
| Cross-workspace data leakage | Low / Critical | path-scoped workspace dependency, repositories require `workspace_id`, composite FKs, automated cross-tenant tests for every resource, Postgres RLS as later defense-in-depth |
| Incorrect cost estimates | Medium / Medium | explicit units in schema and UI, formula unit tests, "estimate" labels everywhere |
| No live traffic | Certain / Medium | labeled ETAs, configurable speed buffer (e.g. +15 %) in Phase 7, never claim real-time |
| Third-party cookie blocking | High without proxy / High | same-origin `/api` proxy via Pages Function |
| Free provider terms change (OpenFreeMap, ORS) | Medium / Medium | provider abstraction, configurable style URL, fixture mode |
| Scope creep from 3D/animation | Medium / Medium | 3D lazy + decorative only; performance budget (initial JS ≤ ~250 KB gz excluding map) |

---

## K. Final Recommendations & Decisions Needing Approval

### Recommended MVP architecture (summary)

React 19 + Vite SPA on Cloudflare Pages with a same-origin `/api` proxy → FastAPI on Render free (one container: API + one solver worker process) → Neon Postgres. Postgres-backed job queue with leases. HeiGIT openrouteservice for matrix/directions/geocoding behind a provider gateway with caching and budgets; Nominatim as throttled geocoding fallback; OpenFreeMap tiles in MapLibre. OR-Tools CVRP with distance objective and opt-in drops, independently validated.

### Simplifications to reduce cost/complexity

- No Redis/Celery; no WebSockets (polling).
- No PostGIS columns until a spatial query needs them.
- No deck.gl or Lottie in MVP.
- Single capacity dimension (kg).
- Email for password reset uses a console/log "mail" provider in dev and demo (see decision 5).

### Decisions requiring your approval

1. **Backend host:** start on **Render free** as specified; if the Phase 2b/6 benchmark misses the 15 s target, move to an alternative free host (e.g. Hugging Face Spaces Docker). *Recommendation: approve Render with that fallback rule.*
2. **Same-origin API proxy** through a Cloudflare Pages Function (fixes third-party cookie blocking). *Recommend: yes.*
3. **Geocoding:** ORS/Pelias primary, Nominatim fallback at ≤ 1 req/s, manual pin as final authority. *Recommend: yes.*
4. **Tiles:** OpenFreeMap (no key) with a configurable style URL; no paid/keyed tiles unless you approve later. *Recommend: yes.*
5. **Password-reset email:** dev/demo logs the reset link (no email service). Real delivery later via a free-tier transactional email provider — needs your approval when we get there. *Recommend: console provider for MVP.*
6. **Demo model:** "Try the demo" creates a private **sandbox copy** of the MetroSwift workspace per visitor (auto-purged after 7 days), instead of one shared demo login that anyone can vandalize. *Recommend: sandbox copies.*
7. **Phase order:** add **Phase 2b — solver core as a pure library** right after the backend foundation, so the riskiest piece (OR-Tools + performance on free hosting) is proven early. *Recommend: yes.*
8. **Library scope:** defer deck.gl, skip Lottie in MVP; Three.js/R3F only for lazy decorative 3D. *Recommend: yes.*
9. **Tenant-scoped URLs** `/api/v1/workspaces/{ws}/…` instead of the shorter paths in the Master Prompt. *Recommend: yes — explicit authorization boundary.*
10. **Git & repo:** this folder isn't a git repository yet. I'll `git init` with a `main` branch at the start of Phase 2 and you push it to your GitHub. *Recommend: yes.*
11. **Local Python:** this machine has no Python installed (Node 24 and Docker 29 are present). Options: install Python 3.12+ and `uv` locally, or run the backend only inside Docker Compose. *Recommend: install Python 3.12 + uv (faster tests and editor support), with Docker Compose for Postgres.*

---

## Sources

- openrouteservice hosted API restrictions — https://openrouteservice.org/restrictions/
- openrouteservice plans — https://openrouteservice.org/plans/
- Deprecation of `api.openrouteservice.org` in favor of `api.heigit.org` — https://ask.openrouteservice.org/t/reducing-the-quota-of-deprecated-api-api-openrouteservice-org/8013
- Render free tier — https://render.com/docs/free · https://render.com/docs/faq
- Neon free plan limits — https://neon.com/faqs/free-plan-limits-and-quotas · https://neon.com/pricing
- OpenFreeMap — https://openfreemap.org · https://github.com/hyperknot/openfreemap · style checked: https://tiles.openfreemap.org/styles/liberty
- OR-Tools on PyPI — https://pypi.org/project/ortools/ · release notes https://developers.google.com/optimization/support/release_notes
- Nominatim usage policy — https://operations.osmfoundation.org/policies/nominatim/
