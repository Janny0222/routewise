# Phase 6 — Optimization Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Press **Optimize** in the planner and get validated, capacity-respecting routes per vehicle from Google OR-Tools, computed in a background job, compared honestly with the dispatcher's own order, with an estimated cost and an Unassigned list.

**Architecture:** A pure solver library (`app/optimization/`, no DB/HTTP) does preflight → OR-Tools CVRP → independent validation, plus baseline and cost. A Postgres-backed job queue with one worker process (leases, heartbeat, cancel, restart recovery) runs matrix → solving → geometry → saving, writing all results in one transaction. The planner saves a route plan, submits a job, polls it, and draws per-vehicle routes with a Before ⇄ After comparison.

**Tech Stack:** OR-Tools 9.15 (`ortools>=9.15,<10`, cp312 wheels for Windows and Linux), FastAPI, SQLAlchemy 2 async + psycopg 3, Alembic, multiprocessing (spawn); React 19, TanStack Query, Zustand, MapLibre GL.

**Spec:** docs/superpowers/specs/2026-12-02-phase-6-optimization-design.md (with docs/phase-1/routewise-phase-1-architecture.md §C background jobs, §D optimization, §F data model).

## Global Constraints

- Never claim "optimal". UI label: "Optimized (best found in N s)".
- No result reaches the database or screen unless `validate()` passed; violation → job `failed`, `RESULT_VALIDATION_FAILED`.
- Every selected delivery ends either on exactly one route or in Unassigned with a reason code; never silent.
- Solver works in integers: meters, seconds, grams (kg × 1000, exact from Numeric(10,2)), centavos.
- Routes start and end at the plan's depot; return leg counts. Objective: total distance.
- Caps: `MAX_STOPS_PER_OPTIMIZATION=30`, `MAX_VEHICLES_PER_OPTIMIZATION=5`; time limit = `workspace_settings.solver_time_limit_s` (default 10) clamped to `SOLVER_MAX_TIME_LIMIT_S=30`; one active job per plan and one processing job globally.
- Priority penalty multipliers: low 1, normal 2, high 4, urgent 8 × `BASE_DROP_PENALTY` (> any possible total distance; ≤ 2^40 to stay far from int64 overflow). Null arcs between stops cost `NULL_ARC_COST` (> any real route, < base penalty).
- Straight-line geometry only when labeled `straight_line_estimate` and drawn dashed.
- Optimizing never changes a delivery's status (Phase 7).
- No new API keys or accounts.
- Comparison: zero/negative savings shown as such; differing served counts → "Not like-for-like: baseline serves N, optimized serves M".

## Review Focus

1. A delivery edited, cancelled or deleted between submit and the worker run → the worker re-loads and re-checks; that stop goes to Unassigned (`NO_LONGER_PLANNABLE`), job still completes. *(Task 3 test `test_delivery_cancelled_after_submit_is_unassigned`.)*
2. Same `Idempotency-Key` sent twice (double click, retry) → same job returned, one job row. *(Task 3 test `test_idempotent_submit`.)*
3. Worker killed mid-solve → lease expires → requeued once, then `failed/WORKER_LOST`; no partial routes. *(Task 3 tests `test_expired_lease_requeues_once`, `test_second_expiry_fails_worker_lost`.)*
4. Routing budget exhausted during geometry stage → routes saved with straight-line geometry labeled, not a failed job. *(Task 3 test `test_geometry_falls_back_labeled_when_budget_exhausted`.)*
5. User navigates away and back (or reloads) mid-job → `/planner/:planId` resumes polling the active job and shows results when done. *(Task 4 test `resumes an active job after reload`.)*

---

### Task 1: Solver core (Phase 2b)

**Files:**
- Create: `backend/app/optimization/{__init__,model,preflight,solver,validator,baseline,cost,benchmark}.py`
- Modify: `backend/pyproject.toml` (add `ortools>=9.15,<10`; mypy override `ortools.*` ignore_missing_imports)
- Test: `backend/tests/unit/test_optimization.py`

**Interfaces (Produces):**
- `model.py`: frozen dataclasses
  - `Stop(id: str, demand_g: int, service_s: int, priority: Literal["low","normal","high","urgent"])`
  - `Vehicle(id: str, capacity_g: int, max_stops: int | None)`
  - `Problem(stops: list[Stop], vehicles: list[Vehicle], distance_m: list[list[int | None]], duration_s: list[list[int | None]], allow_drops: bool, time_limit_s: int)` — matrix index 0 = depot, i+1 = `stops[i]`.
  - `Unassigned(stop_id: str, reason: str)`
  - `Route(vehicle_id: str, stop_ids: list[str], distance_m: int, drive_s: int, service_s: int, load_g: int)` (drive from matrix; service = sum of its stops)
  - `Solution(status: Literal["SOLVED","INFEASIBLE","NO_SOLUTION_FOUND","CANCELLED"], routes: list[Route], unassigned: list[Unassigned], objective: int | None, wall_ms: int)`
- `preflight.preflight(problem) -> tuple[Problem, list[Unassigned]]` — removes `UNREACHABLE` (null depot→stop or stop→depot) and `DEMAND_EXCEEDS_ANY_CAPACITY` stops, returns the reduced problem (matrix rows/cols removed).
- `solver.solve(problem, should_cancel: Callable[[], bool] = lambda: False) -> Solution` — runs preflight itself and merges its Unassigned; empty routes omitted; reasons for solver drops: `DROPPED_CAPACITY` if total remaining demand > fleet capacity else `DROPPED_BY_SOLVER`.
- `validator.validate(problem, solution) -> None` raises `ResultInvalid(str)`.
- `baseline.baseline(problem) -> Solution` — pick order, fill vehicles in order; overflow → `DOES_NOT_FIT`; unreachable → `UNREACHABLE`.
- `cost.route_cost(distance_m: int, drive_s: int, service_s: int, km_per_liter: Decimal, fuel_price_per_l: Decimal, maint_cost_per_km: Decimal, driver_hourly_cost: Decimal) -> RouteCost(fuel_ml: int, cost_centavos: int)` — half-up rounding.

- [ ] **Step 1: Write failing tests** (worked example matrix from spec §D, km→m ×1000, symmetric):
  - `test_tsp_worked_example`: 1 vehicle, ample capacity → one route visiting all 4, `distance_m == 20_000`; `baseline(...)` in pick order A,C,B,D → `32_000`.
  - `test_cvrp_worked_example`: 2 vehicles cap 8 kg, demands A4 B3 C5 D2 → routes as sets `{A,B}`,`{C,D}`, total `27_000`.
  - `test_drops_equal_priority_drop_c`: cap 6 kg each, `allow_drops=True` → unassigned `[("C","DROPPED_CAPACITY")]`, total `27_000`.
  - `test_drops_respect_priority`: same, C `high` → unassigned A, total `29_000`.
  - `test_infeasible_without_drops`: cap 6, `allow_drops=False` → status in `{"INFEASIBLE","NO_SOLUTION_FOUND"}`, no routes.
  - `test_max_stops_enforced`: 2 vehicles, `max_stops=2`, 4 light stops → no route > 2 stops.
  - `test_preflight_unreachable_and_too_heavy`: null row for one stop, another stop heavier than all vehicles → both Unassigned with those reasons, rest solved.
  - `test_null_arc_between_stops_avoided`: null between A→B only → solution never uses A→B; validator passes.
  - `test_validator_rejects_tampering`: overloaded route / duplicate stop / missing stop / wrong distance → `ResultInvalid` each.
  - `test_cancel_stops_search`: `should_cancel` returns True → status `CANCELLED` well within time limit.
  - `test_baseline_overflow_does_not_fit`: picks exceeding fleet → trailing ones `DOES_NOT_FIT`, no overload.
  - `test_route_cost`: 10 km, 1 h drive, 0 service, 10 km/L, ₱60/L, ₱2/km, ₱100/h → `fuel_ml == 1000`, `cost_centavos == 6000 + 2000 + 10000`.
- [ ] **Step 2:** `uv run pytest tests/unit/test_optimization.py` → FAIL (module missing).
- [ ] **Step 3:** `uv add "ortools>=9.15,<10"`; implement modules. Solver: `RoutingIndexManager(n, V, 0)`; transit callback distance (null → `NULL_ARC_COST`); `AddDimensionWithVehicleCapacity(demand, 0, caps, True, "Load")`; if any `max_stops`: "Count" dimension (transit 1 per stop node, capacity `max_stops or n`); drops: `AddDisjunction([idx], penalty)` only when `allow_drops`; params `PATH_CHEAPEST_ARC`, `GUIDED_LOCAL_SEARCH`, `time_limit.seconds`, single-threaded; cancel via `routing.AddAtSolutionCallback` + a search monitor that calls `solver().FinishCurrentSearch()` when `should_cancel()`; `solve_with_parameters`; map `routing.status()` to statuses.
- [ ] **Step 4:** Tests PASS; `uv run mypy app` clean.
- [ ] **Step 5:** `benchmark.py` CLI: `python -m app.optimization.benchmark --stops 30 --vehicles 5 --seed 7 --time-limit 10` — seeded Metro Manila points, `EstimateRouter`-style haversine matrix, prints `wall_ms`, objective, routes used. Run locally and in Docker: `docker compose run --rm --cpus 0.1 backend python -m app.optimization.benchmark ...`; record both in README "Optimization benchmark" (target ≤ 15 s wall).
- [ ] **Step 6:** Commit `feat: OR-Tools solver core with preflight, validator, baseline, cost, benchmark`.

### Task 2: Route plans, results schema and plan API

**Files:**
- Create: `backend/app/models/planning.py`, `backend/migrations/versions/0004_route_plans_and_jobs.py`, `backend/app/services/route_plans.py`, `backend/app/api/v1/route_plans.py`, `backend/app/schemas/route_plans.py`
- Modify: `backend/app/models/__init__.py`, `backend/app/api/v1/router.py`, `backend/app/domain.py` (enums `PlanStatus`, `JobStatus`, `JobStage`, `RouteKind`, `GeometrySource`)
- Test: `backend/tests/api/test_route_plans.py`; extend `test_tenant_isolation.py`

**Interfaces (Produces):** tables per spec "Data — migration 0004" with composite `(workspace_id, id)` FKs; partial unique `uq_jobs_one_active_per_plan` on `route_plan_id WHERE status IN ('queued','processing')`; unique `(workspace_id, idempotency_key)`; index `ix_jobs_queued (status, created_at) WHERE status='queued'`.
Endpoints (read: `RESOURCES_READ`; write: `PLANS_WRITE`):
- `POST /workspaces/{ws}/route-plans` `{name, warehouse_id, delivery_ids[], vehicle_ids[], allow_drops}` → 201 `PlanOut`
- `GET /workspaces/{ws}/route-plans` (newest first, 20) · `GET /…/{id}` · `PATCH /…/{id}` (same body, partial) — selection change sets `status=draft`; 409 `PLAN_BUSY` while a job is active.
- `GET /…/{id}/results` → `ResultsOut{job_id, stale, solver_status, time_limit_s, wall_ms, optimized: RouteSetOut, baseline: RouteSetOut, comparison: {distance_m: [baseline, optimized, delta], duration_s: […], cost_centavos: […], served: [b, o], like_for_like: bool}, unassigned: [{delivery_id, reference, reason_code, detail}]}`; 404 `NO_RESULTS` when no completed job. `RouteSetOut.routes[] = {vehicle_id, vehicle_name, distance_m, drive_s, service_s, load_kg, capacity_kg, fuel_l, cost, geometry, geometry_source, stops[{delivery_id, reference, seq, leg_distance_m, leg_duration_s, load_after_kg}]}`.
Validation reuses Phase 5 rules (`planner_routing.load_stops` checks) plus vehicles must be `available`, same workspace, ≤ caps.

- [ ] **Step 1: Failing tests:** create/get/list/patch happy path; foreign/cancelled/unlocated delivery → 404/422 like Phase 5; unavailable or foreign vehicle → 422/404; > 30 deliveries or > 5 vehicles → 422 `TOO_MANY_STOPS` / `TOO_MANY_VEHICLES`; viewer cannot create (403); results before any job → 404 `NO_RESULTS`; cross-tenant plan id → 404 (add to tenant isolation suite); migration round-trip (`alembic downgrade -1 && upgrade head` in the existing migration test pattern).
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement models, migration, service, routes.
- [ ] **Step 4:** Tests PASS; ruff/mypy clean.
- [ ] **Step 5:** Commit `feat: route plans, optimization result tables and plan API`.

### Task 3: Optimization jobs and worker

**Files:**
- Create: `backend/app/services/optimization_jobs.py` (submit, cancel, claim, recover, `run_one_job`), `backend/app/worker.py` (process entry + loop), `backend/app/api/v1/optimization.py`
- Modify: `backend/app/core/config.py` (`worker_enabled: bool = True`, `max_stops_per_optimization=30`, `max_vehicles_per_optimization=5`, `solver_max_time_limit_s=30`, `job_lease_s=60`, `job_heartbeat_s=10`, `job_poll_s=1.0`), `backend/app/main.py` (spawn/stop worker in lifespan when enabled), `tests/conftest.py` (`worker_enabled=False`), `.env.example`, `docker-compose.yml` if needed
- Test: `backend/tests/api/test_optimization_jobs.py`

**Interfaces:**
- Consumes: Task 1 `solve`, `validate`, `baseline`, `route_cost`; Task 2 models; Phase 5 `RoutingGateway.matrix/route`.
- Produces: `POST /workspaces/{ws}/route-plans/{id}/optimize` (header `Idempotency-Key`, required, ≤ 64 chars) → 202 `JobOut{id, status, stage, error_code, error_message, created_at, started_at, finished_at}`; `GET /workspaces/{ws}/optimization-jobs/{id}`; `POST /…/optimization-jobs/{id}/cancel` → 202. `async def run_one_job(sessionmaker, router, settings) -> UUID | None` (claims and fully processes at most one job; used by worker loop and tests). `async def recover_expired(db) -> None`.

Pipeline in `run_one_job`: claim (`FOR UPDATE SKIP LOCKED`, `attempts += 1`, lease) → re-load plan selections; drop no-longer-plannable deliveries to Unassigned `NO_LONGER_PLANNABLE` → stage `matrix` (`gateway.matrix`) → stage `solving` (`solve` run in a thread via `asyncio.to_thread` so heartbeats continue; `should_cancel` reads a flag refreshed by the heartbeat task) → `validate` both optimized and baseline → stage `geometry` (`gateway.route` per optimized route; on `AppError` 503 budget/quota/unavailable or estimate provider → straight segments, `straight_line_estimate`; baseline always straight + labeled) → stage `saving` (one transaction: routes, stops, unassigned, job `completed`, plan `ready`, `latest_job_id`). Failures: `INFEASIBLE`, `NO_SOLUTION_FOUND`, `RESULT_VALIDATION_FAILED`, routing errors → `failed` with message; plan back to `ready` if it has a previous completed job else `draft`. Cancel → `cancelled`, same plan rule.

- [ ] **Step 1: Failing tests** (use `FakeRoadRouter` from `tests/api/test_routing.py`, moved to `tests/fakes.py`; call `run_one_job` directly):
  - `test_optimize_end_to_end`: plan with 4 deliveries/2 vehicles → 202 queued → `run_one_job` → job `completed`, results: every delivery on exactly one route or unassigned, loads ≤ capacity, comparison present, `geometry_source == "road"`.
  - `test_idempotent_submit`; `test_second_active_job_conflicts` (409 `JOB_ACTIVE`); `test_missing_idempotency_key_400`.
  - `test_infeasible_fails_with_suggestion` (capacity too small, drops off) → `failed`, `INFEASIBLE`, message mentions "allow dropping deliveries or add a vehicle", no routes saved.
  - `test_drops_listed_as_unassigned` (drops on) → `DROPPED_CAPACITY` rows.
  - `test_cancel_queued` and `test_cancel_during_solve` → `cancelled`, nothing saved.
  - `test_delivery_cancelled_after_submit_is_unassigned`.
  - `test_expired_lease_requeues_once`; `test_second_expiry_fails_worker_lost`.
  - `test_geometry_falls_back_labeled_when_budget_exhausted`.
  - `test_validation_failure_fails_loudly` (monkeypatch `solve` to return an overloaded route) → `RESULT_VALIDATION_FAILED`.
  - `test_results_stale_after_selection_change`.
  - `test_job_of_other_workspace_404`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement services, worker (`multiprocessing.get_context("spawn").Process(target=worker.main, daemon=True)`; worker builds its own engine/router from settings; loop: `recover_expired`, `run_one_job`, sleep `job_poll_s` when idle; stops on parent shutdown event), API.
- [ ] **Step 4:** Tests PASS; full backend suite PASS; manual: `docker compose up` → submit via `/docs` → job completes with live ORS.
- [ ] **Step 5:** Commit `feat: background optimization jobs with leases, cancel and recovery`.

### Task 4: Planner optimize flow and results UI

**Files:**
- Create: `frontend/src/features/planner/{api.ts,OptimizeProgress.tsx,ResultsPanel.tsx,Comparison.tsx,UnassignedList.tsx}`
- Modify: `frontend/src/lib/api/types.ts` (`RoutePlan`, `OptimizationJob`, `PlanResults`), `frontend/src/features/planner/{PlannerPage.tsx,store.ts}`, `frontend/src/components/map/PlannerMap.tsx` (multi-route layers, per-vehicle colors, draw animation, baseline dashed grey), `frontend/src/router.tsx` (`planner/:planId?`), `frontend/src/lib/labels.ts` (reason-code copy)
- Test: `frontend/src/features/planner/optimize.test.tsx`

**Interfaces:** consumes Task 2/3 endpoints. Reason copy: `UNREACHABLE` "No road reaches this stop. Check its pin." · `DEMAND_EXCEEDS_ANY_CAPACITY` "Heavier than any selected vehicle can carry." · `DROPPED_CAPACITY` "Not enough vehicle capacity for every delivery." · `DROPPED_BY_SOLVER` "Left out to make the other routes possible." · `DOES_NOT_FIT` (baseline only) "Didn't fit in your pick order." · `NO_LONGER_PLANNABLE` "Changed or cancelled after you pressed Optimize."
Stage copy: queued "Waiting for the optimizer…", matrix "Getting road distances…", solving "Searching for better routes (up to N s)…", geometry "Drawing routes on roads…", saving "Saving results…". Vehicle colors: 5 distinct accessible hues defined once in `labels.ts` (teal first).

- [ ] **Step 1: Failing tests (MSW):** "Optimize" saves the plan, posts optimize with an `Idempotency-Key`, shows stage text, then results: label `Optimized (best found in 10 s)`, one card per vehicle with load vs capacity, Unassigned list with reason copy, comparison table with Baseline · Optimized · Δ; negative savings shown with a minus and no green; `like_for_like:false` shows the "Not like-for-like" note; Cancel button posts cancel and returns to the plan; failed `INFEASIBLE` shows the message and an "Allow dropping deliveries" toggle; `stale:true` shows "Selections changed since this result"; `resumes an active job after reload` (URL with planId + active job → polling resumes); straight-line geometry shows the estimate label.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Polling: TanStack Query `refetchInterval` 1500 ms ×1.5 backoff to 5 s while `queued|processing`. Map: one GeoJSON source of route features with `vehicle` property, `line-color` via match on vehicle index; draw animation by animating a `line-gradient` step on `line-progress` (source `lineMetrics: true`; MapLibre has no `line-trim-offset`) over 900 ms (instant with reduced motion); Before ⇄ After segmented control toggles baseline layer (grey dashed). Expose `data-routes` (count) and `data-view` (`optimized|baseline`) on the map container for E2E.
- [ ] **Step 4:** Tests PASS; typecheck, oxlint, build clean.
- [ ] **Step 5:** Commit `feat(frontend): optimize flow, per-vehicle routes, comparison and unassigned list`.

### Task 5: E2E, docs, review

- [ ] **Step 1:** Playwright `e2e/optimize.spec.ts`: seed depot, 2 vehicles (one small), 6 located deliveries via API → planner → select all → Optimize → results within 30 s: `data-routes ≥ 1`, every reference appears in exactly one card or Unassigned, comparison visible, toggle Before/After changes `data-view`; mobile viewport: results reachable, no horizontal overflow; no console errors. Works with `ROUTER=ors` or `estimate` (labels asserted per mode, as in planner.spec).
- [ ] **Step 2:** README: Optimization section (what it does, honesty rules, benchmark numbers, worker/env vars), status line → Phase 6. `.env.example` worker/solver vars.
- [ ] **Step 3:** Full suites: backend ruff/mypy/pytest; frontend typecheck/oxlint/vitest/build/playwright.
- [ ] **Step 4:** Fresh independent review of the branch (opus); fix Critical/Important RED→GREEN; record deferred minors in the ledger.
- [ ] **Step 5:** Commit; ask the user for Phase 6 approval.
