# Phase 7b — Time Windows, Working Hours & Objectives Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Optimized routes respect delivery time windows, depot hours, working hours and maximum route length; the dispatcher picks the objective; planned arrival times are shown honestly.

**Architecture:** The pure solver gains a time model (seconds since 00:00 of the plan date) and an objective; the job pipeline translates plan date, windows, depot hours and shifts into that model and stores planned times; the planner gains date + objective controls and time displays; the driver view shows planned arrival and windows.

**Tech Stack:** OR-Tools 9.15 routing (time dimension), FastAPI, SQLAlchemy, Alembic; React 19.

**Spec:** docs/superpowers/specs/2026-12-02-phase-7b-time-windows-and-objectives-design.md

## Global Constraints

- Windows are hard; waiting allowed; no saved result ever arrives late (validator re-checks).
- Times = integer seconds since 00:00 of the plan date in the workspace timezone; no "now" clamp.
- Default working day 08:00–20:00 when depot/vehicle/driver hours are missing.
- Objectives exactly: `distance` (default) | `time` | `vehicles` | `balance` | `cost`.
- New reason codes: `WINDOW_NOT_ON_PLAN_DATE`, `WINDOW_UNREACHABLE` (preflight, always listed), `DROPPED_TIME_WINDOW` (solver, drops on).
- UI copy: "planned" on every time; footnote "Times are planned from road travel times — no live traffic."
- Benchmark: 30 stops / 5 vehicles with windows ≤ 15 s at 0.1 CPU.
- No new API keys or accounts.

## Review Focus

1. A stop with a window earlier than the working day start (e.g. 06:00–07:00) → `WINDOW_UNREACHABLE`, rest solved. *(Task 1 `test_window_before_day_start_is_unreachable`.)*
2. Two stops with the same tight window and one vehicle, drops off → job fails `INFEASIBLE`/`NO_SOLUTION_FOUND` with the hint; drops on → one `DROPPED_TIME_WINDOW`. *(Task 1 `test_conflicting_windows`; Task 2 `test_conflicting_windows_fail_with_hint`.)*
3. Delivery window on another date than the plan → `WINDOW_NOT_ON_PLAN_DATE`. *(Task 2 `test_window_on_another_date_is_listed`.)*
4. Changing plan date or objective after optimizing → results stale; publishing with a different date → 409 `PLAN_DATE_CHANGED`. *(Task 2 `test_date_or_objective_change_makes_results_stale`, `test_publish_with_other_date_409`.)*
5. Old plans (no planned times) still render without errors. *(Task 3 test `hides planned times when a result has none`.)*

---

### Task 1: Solver time model and objectives

**Files:** Modify `backend/app/optimization/{model,preflight,solver,validator,baseline,benchmark}.py`; Test `backend/tests/unit/test_optimization_time.py`

**Interfaces (Produces):**
- `Stop.window: tuple[int, int] | None = None`
- `Vehicle.start_s: int = 8*3600`, `Vehicle.end_s: int = 20*3600`, `Vehicle.max_route_s: int | None = None`, `Vehicle.centavos_per_m_milli: int = 0`, `Vehicle.centavos_per_s_milli: int = 0` (cost rates ×1000)
- `Problem.objective: Literal["distance","time","vehicles","balance","cost"] = "distance"`
- `Route.start_s: int`, `Route.end_s: int`, `Route.arrivals_s: list[int]` (one per stop)
- `model.schedule(problem, vehicle, stop_ids) -> tuple[int, list[int], int] | None` — earliest feasible schedule (start, arrivals, end) leaving as late as possible without extra waiting; `None` if any window/bound/span fails. Used by `build_route`, `validate`, `baseline`.
- Reasons: `WINDOW_UNREACHABLE` (preflight), `DROPPED_TIME_WINDOW`.

- [ ] **Step 1: Failing tests:** `test_route_respects_windows` (worked-example matrix in seconds; windows force order C before A) → stop order and every `arrivals_s` within its window; `test_waiting_is_allowed` (early arrival waits until window start); `test_window_before_day_start_is_unreachable`; `test_conflicting_windows` (drops off → `INFEASIBLE|NO_SOLUTION_FOUND`; drops on → exactly one `DROPPED_TIME_WINDOW`); `test_max_route_span` (two vehicles, span forces a split); `test_shift_end_bounds_route`; `test_objective_time_vs_distance` (asymmetric matrix where shortest ≠ fastest → different orders); `test_objective_vehicles_uses_fewer_vehicles`; `test_objective_balance_spreads_work` (max route duration lower than with distance); `test_objective_cost_prefers_cheaper_vehicle`; `test_validator_rejects_late_arrival`; `test_baseline_respects_windows` (pick order would be late → next vehicle or `DOES_NOT_FIT`); worked examples from Phase 6 still pass unchanged (no windows, default day).
- [ ] **Step 2:** FAIL. **Step 3:** Implement: time callback = travel + service of from-node; `AddDimension(cb, slack=day, capacity=24h, fix_start_cumul_to_zero=False, "Time")`; window → `CumulVar(index).SetRange`; vehicle start/end ranges; `SetSpanUpperBoundForVehicle`; `AddVariableMaximizedByFinalizer(start)` / `AddVariableMinimizedByFinalizer(end)`; objective: arc evaluator per mode (`cost` per vehicle via `SetArcCostEvaluatorOfVehicle`), `vehicles` → `SetFixedCostOfAllVehicles(bound)`, `balance` → `time.SetGlobalSpanCostCoefficient(100)`; drop penalty = objective bound × priority weight. **Step 4:** PASS + Phase 6 tests. **Step 5:** benchmark `--windows` flag (seeded 2–4 h windows), run at 0.1 CPU in Docker, record in README. Commit `feat: time windows, working hours and objectives in the solver`.

### Task 2: Plans, jobs and outputs with time

**Files:** Create `backend/migrations/versions/0006_time_windows.py`; Modify `backend/app/domain.py` (`Objective`), `backend/app/models/planning.py`, `backend/app/schemas/{route_plans,dispatch}.py`, `backend/app/services/{route_plans,optimization_jobs,dispatch}.py`, `backend/app/services/timing.py` (create: `day_bounds(depot, vehicle, driver) -> tuple[int,int]`, `window_seconds(start, end, plan_date, tz) -> tuple[int,int] | Literal["OFF_DATE"] | None`, `at(plan_date, tz, seconds) -> datetime`); Test `backend/tests/api/test_time_windows.py`, `backend/tests/unit/test_timing.py`

- PlanIn/PlanPatch: `plan_date: date | None` (default today in ws tz; yesterday..+60 else 422 `PLAN_DATE_OUT_OF_RANGE`), `objective: Objective = distance`; both bump `selection_version` on change. PlanOut adds `objective`.
- Pipeline: builds Stop windows / Vehicle bounds (vehicle shift ∩ default driver shift ∩ depot hours), span, cost rates from workspace settings + vehicle km/L; `WINDOW_NOT_ON_PLAN_DATE` added to unassigned (both kinds); saves `planned_start/planned_end` and `route_stops.planned_arrival`; fingerprint adds window start/end.
- Publish: `plan_date` optional; differs → 409 `PLAN_DATE_CHANGED`.
- Outputs: results route `planned_start/planned_end`, stop `planned_arrival/window_start/window_end`; driver stop same.
- Migration: columns + objective CHECK; backfill `plan_date = (created_at AT TIME ZONE 'Asia/Manila')::date` where null.

- [ ] **Step 1: Failing tests:** timing unit tests (day bounds intersection/defaults; window in/off date/one-sided/crossing midnight); API: `test_plan_defaults_today_and_distance`; `test_windows_are_respected_end_to_end` (planned arrivals within windows, stored as timestamps on plan date); `test_window_on_another_date_is_listed`; `test_conflicting_windows_fail_with_hint`; `test_date_or_objective_change_makes_results_stale`; `test_publish_with_other_date_409`; `test_driver_route_has_planned_arrival_and_window`; migration round-trip (manual, as before).
- [ ] **Step 2–4:** FAIL → implement → PASS + full suite. **Step 5:** Commit `feat: plan dates, objectives and planned times through jobs, results and driver API`.

### Task 3: Planner and driver UI

**Files:** Modify `frontend/src/features/planner/{PlannerPage,ResultsPanel,RouteProgress,store,api}.tsx/.ts`, `frontend/src/features/driver/StopCard.tsx`, `frontend/src/lib/labels.ts` (objective labels, new reasons, `formatClock(iso, tz)`); regenerate types. Test: extend `optimize.test.tsx`, `driver.test.tsx`.

Copy: objective options "Shortest distance", "Fastest time", "Fewest vehicles", "Balanced workload", "Lowest cost"; reasons — WINDOW_NOT_ON_PLAN_DATE "Its delivery window is on another day.", WINDOW_UNREACHABLE "Can’t reach it within its delivery window.", DROPPED_TIME_WINDOW "Its delivery window couldn’t fit with the others."; route line "08:00 – 11:42 planned"; stop chip suffix " · 09:12"; driver "Planned 09:12", "Window 09:00–11:00".

- [ ] **Step 1: Failing tests:** Optimize posts `plan_date` (today) and `objective`; changing either after a result shows the stale note; result shows route planned span and the no-live-traffic footnote; new reason copy; driver stop shows "Planned 09:12" and "Window 09:00–11:00"; `hides planned times when a result has none`.
- [ ] **Step 2–4:** FAIL → implement → PASS; typecheck/lint/build. **Step 5:** Commit `feat(frontend): plan date, objective and planned times`.

### Task 4: E2E, docs, review

- [ ] **Step 1:** Playwright `e2e/time-windows.spec.ts`: deliveries with windows (one early, one late, one impossible at 05:00–06:00) → optimize (objective Fastest time) → the impossible one listed "Can’t reach it within its delivery window.", the others show planned times inside their windows; publish; driver sees "Planned" times. **Step 2:** README (time windows & objectives, benchmark with windows), status line. **Step 3:** full suites. **Step 4:** fresh review (opus), fixes RED→GREEN. **Step 5:** Commit; ask for 7b approval.
