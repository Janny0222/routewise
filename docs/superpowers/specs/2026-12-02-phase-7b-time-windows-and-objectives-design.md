# Phase 7b — Time windows, working hours, objectives: design

Status: approved 2026-12-02 in chat. Context: `docs/phase-1/routewise-phase-1-architecture.md` §D (constraint table: time windows, working hours, max route duration; objective table), and the Phase 6/7a designs this builds on.

## Intent

Make optimized routes respect *when* things can happen — delivery time windows, depot hours, vehicle/driver shifts, maximum route length — and let the dispatcher choose what "best" means (distance, time, fewest vehicles, balanced, cost). Show planned arrival times honestly.

## Goals

- Plans carry a `plan_date` from creation (default today in the workspace tz); changing it or the objective is a selection change (stale results, re-optimize).
- VRPTW in the solver: hard windows, waiting allowed, service time counted, route start/end bounded by depot hours and the vehicle's working hours, `max_route_minutes` as a span limit.
- Objectives: `distance` (default), `time`, `vehicles`, `balance`, `cost`.
- Planned arrival per stop and planned start/end per route, in results and the driver view, labeled "planned (no live traffic)".
- Preflight and drop reasons for time: `WINDOW_NOT_ON_PLAN_DATE`, `WINDOW_UNREACHABLE`, `DROPPED_TIME_WINDOW`.
- Independent validator checks times too; baseline obeys the same time rules.
- Benchmark re-run with windows at 0.1 CPU (target ≤ 15 s for 30 stops / 5 vehicles).

## Non-goals

Soft windows with lateness penalties, live traffic, breaks within a shift, multi-day routes, per-driver shifts at solve time beyond the vehicle's default driver, pickup-and-delivery.

## Anti-goals

- A planned arrival presented as a live ETA, or any implied tracking.
- Silently arriving late: a window is never violated in a saved result; a stop that can't be served on time is Unassigned with a reason.
- Mixing units in the objective (cost uses one currency unit end to end).

## Constraints

- No new API keys or accounts.
- Integers in the solver: seconds since 00:00 of the plan date in the workspace tz.
- Same caps and time limit as Phase 6.

## Approaches

1. **OR-Tools time dimension (chosen).** Transit = travel seconds + service seconds of the from-node; slack = waiting allowed (up to the day); CumulVar ranges from windows; vehicle start/end ranges from hours; span upper bound from `max_route_minutes`. The routing library's standard VRPTW.
2. Post-hoc scheduling of distance-optimal routes. Can't guarantee windows; rejected.
3. CP-SAT model from scratch. More work, no gain at this size.

## Design

### Time model (`app/optimization/`)

- `Stop` gains `window: tuple[int, int] | None` (seconds); `Vehicle` gains `start_s`, `end_s` (working hours on the plan date) and `max_route_s: int | None`; `Problem` gains `objective` and `cost` per vehicle (`centavos_per_km`, `centavos_per_hour`) for the cost objective.
- Day bounds: route may start no earlier than `max(depot opens_at, vehicle shift_start, default driver shift_start)` and must end by `min(depot closes_at, vehicle shift_end, default driver shift_end)`; missing values default to 08:00 start and 20:00 end.
- Windows: a delivery window entirely outside the plan date → `WINDOW_NOT_ON_PLAN_DATE`; a window crossing midnight is clipped to the day. A stop whose window can't be met even by a direct trip from depot at the earliest start (arrival > window end, or can't return before end) → `WINDOW_UNREACHABLE` (preflight).
- Drops (when allowed): solver-dropped stops get `DROPPED_TIME_WINDOW` if their window is narrower than the whole day and the stop would fit capacity-wise; else the Phase 6 reasons.
- Objectives: `distance` → arc = meters; `time` → arc = seconds; `vehicles` → distance arcs + fixed cost per used vehicle larger than any route; `balance` → distance arcs + global span cost on the time dimension; `cost` → per-vehicle arc = meters × fuel+maintenance centavos/m + seconds × driver centavos/s (scaled ×1000 to stay integer). Drop penalties scale above the objective's largest possible total.
- `Route` gains `start_s`, `end_s`, `arrivals_s: list[int]`; built from the solution's time cumuls; `validate` re-derives arrival times from the matrix (earliest feasible schedule) and checks windows, day bounds and span; `baseline` places a stop in the first vehicle where the earliest-feasible schedule still meets every window and bound.

### Data (migration 0006)

- `route_plans.objective` (enum, default `distance`); `plan_date` now set at creation.
- `route_stops.planned_arrival timestamptz`; `optimized_routes.planned_start`, `planned_end`.
- Job fingerprint includes window start/end.

### API

- `PlanIn/PlanPatch` gain `plan_date` (default today in workspace tz; same yesterday..+60 window as publish) and `objective`. Changing either bumps `selection_version`.
- `PublishIn.plan_date` becomes optional; if sent it must equal the plan's date (409 `PLAN_DATE_CHANGED` → "change the date and optimize again").
- Results routes gain `planned_start`, `planned_end`; stops gain `planned_arrival`, and `window_start/window_end` for display; driver route stops gain `planned_arrival`, `window_start`, `window_end`.

### Frontend

- Planner: "Date" and "Optimize for" (Distance / Time / Fewest vehicles / Balanced / Cost) in the panel; both part of the plan.
- Results: per route "08:00 – 11:42 planned"; per stop chip tooltip-free text "09:12"; a line "Times are planned from road travel times — no live traffic."; new reason copy.
- Driver view: each stop shows "Planned 09:12" and its window ("Window 09:00–11:00") when present.

## Decisions settled during review (builder's calls, flagged for the user)

- **Impossible vs. infeasible.** `WINDOW_NOT_ON_PLAN_DATE` and `WINDOW_UNREACHABLE` are found in preflight and always listed as Unassigned, like Phase 6's `UNREACHABLE` — they can't be served by any plan. Windows that are each possible but can't all be met together are the solver's job: with drops off the job fails `INFEASIBLE`/`NO_SOLUTION_FOUND` with the "allow dropping deliveries or add a vehicle" hint; with drops on they become `DROPPED_TIME_WINDOW` (window narrower than the vehicle's working day) or the Phase 6 reasons.
- **No clamp to "now".** Plans for today are scheduled from the working day's start even if that has passed — dispatchers often plan the morning ahead, and results must not depend on the minute you press Optimize. Times are labeled "planned".
- **Windows.** A one-sided window is open on the missing side; no window = the whole working day.
- **Span.** `max_route_minutes` counts from leaving the depot to returning, waiting included. The solver maximizes each route's start and minimizes its end after the objective, so routes don't leave early just to wait.
- **What makes a result stale.** `plan_date` and `objective` are selections (bump `selection_version`). The publish fingerprint adds each delivery's window. Later edits to depot hours, shifts, `max_route_minutes` or cost rates don't mark results stale in 7b (the validator still checked them at solve time).
- **Existing data.** `plan_date` stays nullable in the DB; migration backfills null dates from `created_at` (date in Asia/Manila); the API always sets it for new plans. Old results have no planned times; the UI hides time displays when they're null.
- **Cost objective** uses the vehicle's `km_per_liter` and the workspace's fuel price, maintenance per km and driver per hour (all already stored; zeros make cost degrade to time/distance, which is honest).

## Left to the builder

- Exact span-cost coefficient for `balance` and the fixed vehicle cost for `vehicles` (must dominate distance differences without overflowing int64).
- Whether `time` objective counts waiting (recommended: no — travel time only, so waiting isn't rewarded).
