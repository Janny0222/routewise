# Phase 6 — Optimization engine: design

Status: approved 2026-12-02 (the user approved the approach in chat; this records it).
Source of truth for the bigger picture: `docs/phase-1/routewise-phase-1-architecture.md` §C (background jobs), §D (optimization strategy), §F (data model), §I (roadmap).

## Intent

A dispatcher picks a depot, deliveries and vehicles, presses **Optimize**, and gets
routes per vehicle that respect capacity, with an honest comparison against their
own order and an estimated cost. This is the core of RouteWise as a portfolio piece:
real optimization (Google OR-Tools), never faked, never called "optimal".

## Goals

- Solver core as a pure library (the skipped Phase 2b): CVRP, opt-in drops,
  preflight reasons, independent validator, worked-example tests, benchmark CLI.
- Background job pipeline: Postgres queue, one worker process, leases, cancel,
  restart recovery, idempotent submit.
- Persisted results: routes per vehicle with road geometry, stops in order,
  unassigned deliveries with reasons, baseline routes, cost estimate.
- Planner UI: save a plan, optimize with honest progress, cancel, see colored
  routes per vehicle (drawn with an animation), Before ⇄ After comparison,
  Unassigned list, cost.
- MVP acceptance criteria 3–7 (architecture doc §A).

## Non-goals (later phases)

- Time windows, working hours, other objectives (Phase 7).
- Plan versions, publish/revise, driver view, delivery status changes from plans
  (Phase 7). **Optimizing does not change any delivery's status in Phase 6.**
- Benchmark on Render (not deployed until Phase 8) — see Constraints.
- Matrix batching above the stop cap.

## Anti-goals

- Claiming "optimal", or showing a result the validator hasn't checked.
- Silently dropping a delivery, or silently relaxing a constraint.
- A straight-line estimate that looks like a road.
- Savings that hide a worse result: zero or negative savings are shown as such.

## Constraints

- No new API keys or accounts: OR-Tools is a pip package; distances and geometry go
  through the existing routing gateway (ORS key already set; estimate provider
  stays available and labeled).
- Free tier: one solve at a time globally; caps `MAX_STOPS_PER_OPTIMIZATION=30`,
  `MAX_VEHICLES_PER_OPTIMIZATION=5`; time limit from `workspace_settings.solver_time_limit_s`
  (default 10 s, global max 30 s).
- Benchmark target: 30 stops / 5 vehicles returns within 15 s wall clock. Measured
  now in Docker limited to `--cpus=0.1` (stand-in for Render free); repeated on
  Render in Phase 8.
- Integers only in the solver: meters, seconds, grams.

## Approaches considered

1. **Solver core first, then jobs, then UI (chosen).** Proves the riskiest piece
   (OR-Tools speed on a tiny CPU) before anything depends on it; each layer is
   testable alone.
2. Solve inline in the request (no job queue). Simpler, but a 10–15 s CPU-bound
   call blocks the server and dies on a free-tier restart; contradicts §C.
3. Celery/RQ + Redis. Needs another always-on paid-ish service; rejected in §C.

Plan versioning (`route_plan_versions`) is deferred: Phase 6 has one plan with its
selections, and each optimize run is its own job with its own results. Versions
matter when plans get published to drivers (Phase 7).

## Design

### Solver core — `backend/app/optimization/` (no DB, no HTTP)

- `model.py` — dataclasses: `Stop(id, demand_g, priority)`, `Vehicle(id, capacity_g,
  max_stops)`, `Problem(depot index 0, stops, vehicles, distance_m, duration_s,
  allow_drops, time_limit_s)`, `Solution(routes[vehicle_id → stop ids in order],
  unassigned[(stop_id, reason)], status, objective, wall_ms)`.
- `preflight.py` — reasons before solving: `UNREACHABLE` (null to/from depot),
  `DEMAND_EXCEEDS_ANY_CAPACITY`; warning `TOTAL_DEMAND_EXCEEDS_FLEET`.
- `solver.py` — OR-Tools `RoutingModel`: distance arc cost; capacity dimension
  (grams); "Count" dimension for `max_stops`; null arcs between stops get a
  prohibitive cost; drops via `AddDisjunction` with priority-scaled penalties (only
  when `allow_drops`); `PATH_CHEAPEST_ARC` + `GUIDED_LOCAL_SEARCH`, time limit; a
  cancel callback checked by a search monitor. Status: `SOLVED`, `INFEASIBLE`,
  `NO_SOLUTION_FOUND`, `CANCELLED`. Dropped stops → `DROPPED_CAPACITY` when fleet
  capacity is exhausted, else `DROPPED_BY_SOLVER`.
- `validator.py` — independent re-check: each stop exactly once across routes or
  unassigned; load ≤ capacity; stops ≤ max_stops; no null arc used; distance
  re-summed from the matrix equals the reported value. Violation → raise.
- `baseline.py` — "deliveries in the order you picked them, filled into vehicles in
  order (next vehicle when capacity or max stops would be exceeded), same matrix".
- `cost.py` — per route: `fuel_l = km / km_per_liter`; `cost = fuel_l × fuel price +
  km × maintenance + hours × driver hourly`, where hours = drive + service time.
  Labeled estimate. Money in centavos (int).
- `benchmark.py` — `python -m app.optimization.benchmark --stops 30 --vehicles 5`:
  synthetic Metro Manila points (seeded), straight-line matrix, prints wall time and
  objective; run inside Docker with `--cpus=0.1`; numbers recorded in README.
- Tests: all three §D worked-example cases, exactly as in the architecture doc:
  (1) TSP, one vehicle: input order 32 km → 20 km (37.5 %); (2) CVRP, two 8 kg
  vehicles: {A,B}+{C,D} = 27 km (larger than the TSP — shown truthfully); (3) drops,
  two 6 kg vehicles: drops C (27 km), or A (29 km) when C is high priority, reason
  `DROPPED_CAPACITY`. Plus max stops, infeasible without drops, unreachable
  preflight, validator catches tampered results, cancel.

### Data — migration 0004

- `route_plans` (id, workspace_id, name, warehouse_id, allow_drops, status
  `draft|optimizing|ready|failed`, latest_job_id, created_by, timestamps).
- `route_plan_deliveries` (plan_id, delivery_id, seq — pick order = baseline order),
  `route_plan_vehicles` (plan_id, vehicle_id, seq).
- `optimization_jobs` (§F columns, minus version_id): status
  `queued|processing|completed|failed|cancelled`, stage
  `matrix|solving|geometry|saving`, attempts, lease_expires_at, cancel_requested,
  solver_params jsonb, solver_status, objective_value, wall_ms, error_code,
  error_detail; partial unique one active job per plan; unique (workspace_id,
  idempotency_key).
- `optimized_routes` (job_id, vehicle_id, kind `optimized|baseline`, distance_m,
  drive_s, service_s, load_g, fuel_ml, cost_centavos, geometry jsonb LineString,
  geometry_source `road|straight_line_estimate`).
- `route_stops` (route_id, delivery_id, seq, leg_distance_m, leg_duration_s,
  load_after_g), `unassigned_deliveries` (job_id, delivery_id, reason_code, detail).
- All tenant tables carry workspace_id with composite FKs, as in earlier phases.

### Jobs — worker process

- `POST /workspaces/{ws}/route-plans/{id}/optimize` (header `Idempotency-Key`) →
  validates plan (located, plannable, caps) → inserts `queued` job → 202 + job.
  Same key returns the same job; a second active job for the plan → 409.
- FastAPI lifespan spawns **one worker process** (`multiprocessing` spawn) when
  `WORKER_ENABLED=true` (off in tests; tests drive `run_one_job()` directly).
- Claim: `FOR UPDATE SKIP LOCKED`, lease 60 s, heartbeat 10 s. Stages:
  `matrix` (gateway, cache) → `solving` (OR-Tools in the worker process) →
  `geometry` (one directions call per route via the gateway; estimate provider or
  budget exhaustion → straight-line geometry labeled `straight_line_estimate`) →
  `saving` (single transaction: routes, stops, unassigned, baseline, cost; plan
  `ready`).
- Cancel: `POST /optimization-jobs/{id}/cancel` sets `cancel_requested`; worker
  checks between stages and in the search monitor → `cancelled`, nothing saved.
- Recovery: on startup and each claim, expired leases with attempts < 2 → requeue;
  else `failed` / `WORKER_LOST`.
- `GET /optimization-jobs/{id}` for polling; `GET /route-plans/{id}/results`.

### Frontend

- Planner keeps today's selection flow; "Optimize" saves the plan (create/update)
  then submits a job with a fresh idempotency key; URL becomes `/planner/:planId`
  so a reload restores the plan and its results.
- Progress card: stage text (honest, no fake percentage), elapsed time, Cancel;
  polls every 1.5 s with backoff.
- Results: one color per vehicle; routes drawn with a line-draw animation (instant
  under reduced motion); per-vehicle cards (stops, km, time, load vs capacity,
  cost); Unassigned list with plain-language reasons; Before ⇄ After toggle
  (baseline grey dashed) with a Baseline · Optimized · Δ table and the line
  "Baseline = your pick order, filled into vehicles in order, same road data."
  Label: "Optimized (best found in N s)". Estimate/road labels as in Phase 5.

## Decisions settled during review

Answered from the architecture doc:
- Routes start and end at the depot; the return leg counts in distance. Objective
  is pure distance (no fixed vehicle cost, no balancing) — other objectives are Phase 7.
- Stops unreachable from/to the depot and stops heavier than every vehicle are
  excluded in preflight and listed as Unassigned (`UNREACHABLE`,
  `DEMAND_EXCEEDS_ANY_CAPACITY`) whether or not drops are allowed: they are
  impossible, not a relaxed constraint, and they are never silent.
- Straight-line geometry (estimate provider or directions budget exhausted) is
  allowed only when labeled and dashed, as in Phase 5.

Builder's calls (Claude's, flagged for the user to check):
- **Units:** weight is stored as kg with 2 decimals, so grams (×1000) are exact.
  Priority penalties: low 1×, normal 2×, high 4×, urgent 8× a base penalty that
  exceeds any possible route distance.
- **Infeasible / no solution:** the job ends `failed` with `error_code`
  `INFEASIBLE` or `NO_SOLUTION_FOUND` and a suggestion ("allow dropping deliveries
  or add a vehicle"); nothing is saved.
- **Plan state:** `GET /results` returns the latest *completed* job. Cancel or
  failure leaves the plan `ready` if it has earlier results, else `draft`.
  Changing a plan's selections puts it back to `draft`, and earlier results come
  back with `stale: true` and a visible "Selections changed since this result"
  note until re-optimized.
- **Baseline overflow:** picks that don't fit any remaining vehicle are
  unassigned in the baseline (`DOES_NOT_FIT`), never overloaded. The comparison
  table shows "deliveries served" for both sides; when the counts differ, Δ
  distance is shown with the note "Not like-for-like: baseline serves N,
  optimized serves M" instead of a bare savings figure.

## Left to the builder

- Exact penalty scaling for priorities and the null-arc cost (must not overflow
  int64 and must exceed any real detour).
- Whether geometry for baseline routes is fetched (recommended: no — baseline is
  drawn from straight segments between its stops and labeled as a comparison
  sketch, to save directions budget; its numbers come from the same matrix).
- Worker process wiring details on Windows dev (spawn) vs Linux container.
