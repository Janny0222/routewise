# RouteWise

**Smarter routes. Better deliveries.** A multi-tenant fleet and route-optimization SaaS:
dispatchers plan the day's deliveries, Google OR-Tools assigns and orders the stops around
capacities and time windows, and drivers run their route from a phone.

**[Live demo: try it in one click, no sign-up](https://routewise-6ot.pages.dev/demo)**:
you get a private copy of *MetroSwift*, a sample Metro Manila delivery company with a week
of history. The free backend sleeps when idle, so the first visit can take about a minute to
wake it; the page tells you what it's doing.

| Planner | Reports |
|---|---|
| ![Route planner with optimized road routes](docs/screenshots/planner-light.png) | ![Reports with sample history labelled](docs/screenshots/reports-light.png) |
| **Overview** | **Driver's phone** |
| ![Overview dashboard](docs/screenshots/overview-dark.png) | ![Driver route on a phone](docs/screenshots/driver-phone-light.png) |

## What's real, and what isn't

| Real | Estimated or sample |
|---|---|
| Routes are solved by **Google OR-Tools** (capacitated vehicle routing with time windows) and re-checked by an independent validator; results say "best found in N s", never "optimal" | **Costs** come from workspace settings (fuel price, maintenance, driver pay) and each vehicle's km/L |
| Distances, times and route lines come from **openrouteservice** road data; when that isn't available the app says "Straight-line estimate" and draws dashed lines | **Arrival times** are planned from road travel times; there's no live traffic and no GPS |
| Delivered/failed outcomes are **what drivers recorded** in the app | In the demo, **delivery outcomes were generated**: the past week's, and the first two stops of today's morning run. Reports, plans and driver routes that count them say "Includes sample history", and the demo banner says MetroSwift is a sample company. The demo's routes were optimized by OR-Tools |

No generative AI is involved in routing.

## At a glance

- **Stack:** FastAPI, SQLAlchemy 2 (async), PostgreSQL, Alembic, OR-Tools · React 19,
  TypeScript, Vite, TanStack Query, React Router, Tailwind + shadcn/ui, MapLibre.
- **Architecture:** a same-origin Cloudflare Pages proxy, the API and a Postgres-queue
  worker on Render, Neon Postgres. Diagrams in [docs/architecture.md](docs/architecture.md),
  security controls in [docs/security.md](docs/security.md).
- **Tests:** 369 backend tests, 179 frontend unit/component tests, 12 Playwright end-to-end
  runs against the real stack, all in CI.
- **Frontend budget:** initial JavaScript 202.5 KB gzipped (CI fails above 250 KB).
- **Solver:** 30 stops / 5 vehicles in 10 s on 0.1 CPU, 65% shorter than the pick-order
  baseline on a seeded problem with straight-line distances ([benchmark](#optimization-benchmark)).
- **Demo cost:** one sandbox is about 210 KB of rows, so 100 live sandboxes stay far under
  Neon's free 0.5 GB. Sandboxes expire after 7 days.
- **Free tier, zero cost:** Cloudflare Pages, Render free, Neon free, OpenFreeMap tiles,
  Nominatim and openrouteservice's free plan. See [docs/deploy.md](docs/deploy.md).

## What works today

- Cookie-based auth: register, login, logout, `/me`, forgot/reset password
  - Short-lived JWT access cookie (HttpOnly), rotating refresh token stored hashed, reuse detection that revokes the whole session family
  - Double-submit CSRF protection, Argon2id password hashing, login/register/reset rate limits
  - Password reset ends every existing session immediately
- Workspaces with settings (fuel price, driver cost, solver time limit), soft delete
- Members, invitations and five roles (owner, admin, dispatcher, driver, viewer) with a permission matrix
- Strict tenant isolation: non-members get `404` for anything in another workspace
- Activity log for workspace and membership changes
- One error envelope everywhere: `{"error": {"code", "message", "details", "request_id"}}`
- Route optimization: saved route plans, background jobs with live progress and Cancel, per-vehicle road routes, an Unassigned list with reasons, Before ⇄ After comparison and estimated costs
- Reports (deliveries, fleet, optimization), provider usage against daily budgets, and in-app notifications
- Free-tier deployment: Cloudflare Pages (with a same-origin `/api` proxy Function), Render and Neon — see [docs/deploy.md](docs/deploy.md)
- One-click demo: a private MetroSwift sandbox per visitor (owner and driver views), cloned from a template the worker builds with the real optimizer

## Run it locally

Prerequisites: [uv](https://docs.astral.sh/uv/) and Docker.

```bash
# 1. Start Postgres (host port 55432, so it won't clash with a local Postgres)
docker compose up -d db

# 2. Backend
cd backend
cp ../.env.example .env          # then set JWT_SECRET to a long random string
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

Open http://localhost:8000/docs for Swagger.

> **Windows:** psycopg's async driver can't use Windows' default event loop. Add `--loop asyncio:SelectorEventLoop` to the uvicorn command, otherwise `/readyz` reports the database as down.

Or run everything in containers:

```bash
docker compose up --build
```

## Frontend

React 19 + TypeScript + Vite, Tailwind CSS v4 with shadcn/ui, TanStack Query, React Router. The dev server proxies `/api` to the backend on `:8000`, so the browser only talks to `localhost:5173` and auth cookies stay first-party (production does the same through a Cloudflare Pages Function).

```bash
docker compose up -d     # Postgres + API
cd frontend
npm install
npm run dev              # http://localhost:5173
```

| Command | What it does |
|---|---|
| `npm test` | Unit and component tests (Vitest + Testing Library + MSW) |
| `npm run e2e` | End-to-end smoke tests in Chromium against the running API (`npx playwright install chromium` once) |
| `npm run typecheck` / `npm run lint` | TypeScript and oxlint |
| `npm run gen:api` | Regenerate API types from the backend's OpenAPI schema (CI fails if they're stale) |

What works in the UI today: sign up, sign in, forgot/reset password, onboarding, workspace switching (top bar and `Ctrl/⌘ K`), light/dark mode, workspace and cost settings, members and roles, invitations with shareable links, **Fleet** (vehicles, drivers, depots pinned on a live map) and **Deliveries** (search, filters, CSV import with row-by-row checks, address lookup and map pins),, a map-first **Route Planner** (optimize, compare, publish), the driver's **My route**, **Reports** and Settings → **Usage**.

## Address lookup (geocoding)

RouteWise looks up delivery addresses with [Nominatim](https://nominatim.org/) (OpenStreetMap), free and without an API key, and follows its [usage policy](https://operations.osmfoundation.org/policies/nominatim/): at most one request per second for the whole app, an identifying User-Agent, and a 30-day cache. Lookups also have a configurable daily budget (`GEOCODE_DAILY_BUDGET`, default 500). When it runs out, the app says so and you can still pin locations on the map; it never switches to a paid service.

A result is applied automatically only when it is precise (an address or street). City- or neighborhood-level matches are marked **Needs review** so a person picks the right result or pins the map. Philippine addresses are often only partly mapped in OpenStreetMap, so expect some pins.

Set `GEOCODER=fixture` to use a small offline list of Metro Manila landmarks instead (used by the tests).

## Road routing

The Route Planner checks that every stop is reachable by road and previews a route in the order you pick, on a MapLibre map. Distances come from **openrouteservice** (HeiGIT), which needs a free personal API key:

1. Sign up at https://account.heigit.org and copy your key.
2. In `backend/.env`: `ROUTER=ors` and `ORS_API_KEY=<your key>`. The key stays on the server.

Without a key the app uses a **straight-line estimate** (distance × 1.3 at 30 km/h) and says so everywhere: estimate routes are dashed on the map and labeled "Straight-line estimate, not road data".

Road matrices are cached per origin–destination pair for 30 days, so re-checking the same stops costs nothing; daily budgets (app-wide and per workspace) keep usage well inside the free plan. Planner limits: up to 30 stops per check, 50 points per preview.

## Route optimization

Pick a depot, deliveries (the order you pick them is the **baseline**) and vehicles, then press **Optimize**:

1. The plan is saved and a job is queued (`POST /route-plans/{id}/optimize` with an `Idempotency-Key`, so a double click or retry never runs twice).
2. A separate **worker process** (started by the API; `WORKER_ENABLED=true`) claims it from a Postgres queue with a lease, fetches the road distance matrix, solves with OR-Tools (capacitated vehicle routing, guided local search, the workspace's time limit), re-checks the result with an independent validator, fetches road geometry per route and saves everything in one transaction.
3. The planner polls the job and shows its real stage (no fake percentage), with Cancel. A reload resumes it (`/planner/:planId`).

What you get, and the rules it follows:

- **"Optimized (best found in N s)"** — never "optimal": the routing solver returns the best routes found within the time limit.
- Every delivery is on exactly one route or in **Unassigned** with a reason (no road reaches it, heavier than any vehicle, not enough capacity, changed after you pressed Optimize). Leaving deliveries out is opt-in ("Allow leaving deliveries out if they don't fit"); without it an over-full plan fails with a clear suggestion instead of silently dropping anything.
- No vehicle exceeds its capacity or stop limit — checked by the validator, not only the solver. A result that fails the check is discarded, loudly.
- **Comparison** uses the same road data: baseline = your pick order filled into vehicles in order. A worse result is shown as worse; if the two sides serve different numbers of deliveries, it says "Not like-for-like".
- Costs are estimates from the workspace settings (fuel price, maintenance per km, driver per hour) and each vehicle's km/L.
- Road geometry comes from openrouteservice; if the provider is the straight-line estimator or the directions budget is used up, routes are dashed and labeled as estimates.
- A server restart mid-job: the lease expires, the job is retried once, then marked failed (`WORKER_LOST`); partial results are never saved.

Limits (configurable): 30 deliveries and 5 vehicles per plan, solver time limit from workspace settings (max 30 s), one job per plan at a time.

## Time windows, working hours & objectives

- **Plan date and objective.** Each plan has a date (default today, in the workspace's time zone) and an objective: *Shortest distance*, *Fastest time*, *Fewest vehicles*, *Balanced workload* or *Lowest cost* (fuel, maintenance and driver time in one currency). Changing either means optimizing again; publishing uses the plan's date.
- **Hard time windows.** A delivery's window (e.g. 09:00–11:00) is never missed in a saved result; a vehicle that arrives early waits. One-sided windows are open on the other side.
- **Working day.** A route leaves no earlier than the latest of depot opening, the vehicle's shift start and its default driver's shift start, and is back by the earliest of their ends (08:00–20:00 when unknown). A vehicle's *max route minutes* limits departure-to-return, waiting included. Routes leave as late as they can without extra waiting.
- **Honest reasons.** A window on another day → "Its delivery window is on another day."; a window no vehicle can reach even directly → "Can't reach it within its delivery window."; windows that can't all fit together fail the run (or, with drops allowed, list "Its delivery window couldn't fit with the others.").
- **Planned times.** Results and the driver view show planned departure, return and arrival per stop ("Planned 09:12", "Window 09:00–11:00"), from road travel times — no live traffic.

## Dispatch & driver view

1. **Link drivers to accounts.** Invite each driver as a member with the **Driver** role (Settings → Members), then in Fleet → Drivers pick their account under "Linked account".
2. **Publish.** After optimizing, choose a date (yesterday to 60 days ahead) and a driver for each route, then **Publish**. Deliveries on routes become *assigned*; the plan is frozen (rename only). **Unpublish** is possible until a route starts. Publishing is refused if the plan changed or any delivery changed after optimizing ("Optimize again").
3. **Drive.** A driver opens the app and lands on **My route** (today, in the workspace's time zone): Start route, then for each stop Navigate (Google Maps), Call, and **Delivered** or **Failed** with a reason (customer not available, address problem, refused, damaged, other + note). Times shown are when the stop was tapped — there is no GPS tracking.
4. **Watch.** The planner shows each route's driver and progress; dispatchers can open any route and record a stop for a driver, or reassign a route that hasn't finished. A failed delivery can be returned to *pending* to plan it again.

Every status change is validated on the server (`assigned → in_transit → delivered | failed`) and written to the delivery's history with who made it. Drivers get `404` for any route that isn't theirs and can't list deliveries.

## Reports & usage

- **Reports** (all roles except drivers) cover a date range of up to 92 days, by plan date in the workspace's time zone. Only published plans count as operations.
  - *Deliveries* — delivered, failed and not-yet-recorded stops, completion rate, failure reasons and a stops-per-day chart, **as recorded by drivers**. "On time" compares the driver's tap with the delivery window; there is no GPS.
  - *Fleet* — routes, stops, distance, time, average load and estimated cost per vehicle, all **planned** from published routes, never presented as measured driving.
  - *Optimization* — runs started in the period, failures and why, average solve time, unassigned reasons, objectives used, and savings against the simple pick-order baseline. Savings count only runs where both served the same stops; negative results are shown as they are.
- **Usage** (Settings → Usage; owner, admin, dispatcher) shows today's provider calls against the per-workspace and app-wide daily budgets (a warning from 80%, "used up" at 100%) and the last 7 days of requests, cache hits, errors and rate-limits. Days are UTC because the counters and provider quotas reset at midnight UTC.

## Notifications

An in-app bell in the top bar (every role, phone included) shows the unread count and the latest 50 notifications; it refreshes every 60 seconds while the tab is visible. Opening one marks it read and goes to the route or plan.

| Event | Who is told |
|---|---|
| Plan published, route reassigned to you | the driver (linked account) |
| Route taken away (reassigned or unpublished) | the driver |
| Optimization finished or failed | whoever pressed Optimize |
| A delivery failed, a route completed | whoever published the plan |

Notifications are written in the same transaction as the event, so a refused action never leaves one behind; you're never told about a dispatch action you took yourself, and cancelled runs send nothing. Email notifications are not part of this phase — they need an email-provider account.

## Optimization benchmark

The solver (`backend/app/optimization/`, Google OR-Tools 9.15: capacitated vehicle routing, guided local search) returns the best routes it finds within the time limit — never claimed optimal — and every result is re-checked by an independent validator. Reproduce:

```bash
docker run --rm --cpus 0.1 routewise-backend python -m app.optimization.benchmark --stops 30 --vehicles 5 --time-limit 10
```

Seeded Metro Manila problem (seed 7), straight-line matrix, measured 2026-12-02:

| Host | Wall time | Optimized | Pick-order baseline | Validated |
|---|---|---|---|---|
| Docker, 0.1 CPU (stand-in for Render free) | 10.1 s | 141.4 km | 403.1 km | yes |
| Docker, 1 CPU | 10.0 s | 136.4 km | 403.1 km | yes |
| Docker, 0.1 CPU, with 2–4 h delivery windows (`--windows`) | 10.2 s | 168.6 km | 379.8 km | yes |

Target: ≤ 15 s for 30 stops / 5 vehicles. Peak memory 48 MB; importing OR-Tools takes ~4 s at 0.1 CPU, paid once when the worker starts. Render's free instance has 0.1 CPU, which the first row stands in for.

## Tests and checks

```bash
cd backend
uv run pytest          # needs the compose db running (uses the routewise_test database)
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

Tests run each case inside a transaction that is rolled back, against a schema built by the real Alembic migrations.

## Project layout

```
backend/
  app/
    api/          # FastAPI routers (thin) and shared dependencies (auth, tenant guard)
    core/         # config, security, cookies, CSRF, errors, logging, rate limiting
    db/           # SQLAlchemy base and session
    models/       # ORM models
    repositories/ # queries
    schemas/      # Pydantic request/response models
    services/     # business logic and transactions
    optimization/ # OR-Tools model, validator, benchmark
    demo/         # MetroSwift template, sandbox clone and purge
  migrations/     # Alembic
  tests/
frontend/
  src/features/   # one folder per area (planner, driver, reports, demo, ...)
  functions/api/  # Cloudflare Pages Function: the same-origin /api proxy
  e2e/            # Playwright, incl. the one-click demo
docs/
  architecture.md # diagrams: system, optimization job, demo, tables
  security.md     # threat model, controls, review findings
  deploy.md       # free-tier setup
  phase-1/        # architecture spec and design prototype
```

## Free-tier notes

Designed for zero-cost hosting (Cloudflare Pages, Render free, Neon free); step-by-step setup is in [docs/deploy.md](docs/deploy.md). For Neon, paste the **direct** connection string as Neon shows it — `postgresql://` is upgraded to the psycopg driver automatically. (If you use the pooled endpoint instead, also set `DB_DISABLE_PREPARED=true`.) Email is not sent in the MVP: in development, reset and invitation links print to the console.
