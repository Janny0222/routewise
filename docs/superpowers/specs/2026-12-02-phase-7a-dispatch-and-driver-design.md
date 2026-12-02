# Phase 7a — Dispatch & driver view: design

Status: approved 2026-12-02 in chat. Context: `docs/phase-1/routewise-phase-1-architecture.md` §A (acceptance #8), §C/§F (driver endpoints, permissions, statuses), §G (mobile driver interface sketch). Builds on Phase 6 (`2026-12-02-phase-6-optimization-design.md`).

## Intent

Close the MVP loop: a dispatcher publishes an optimized plan and assigns a driver to each route; each driver sees only their own route on a phone and records what happened at each stop. Statuses move only through valid transitions, with history.

## Goals

- Publish a `ready`, non-stale plan for a date with a driver per route; deliveries on routes become `assigned`; the plan is then frozen.
- Unpublish while no route has started (replaces "Revise"/versions for now).
- Link a Driver record to a workspace member with the Driver role.
- Driver view `/w/:ws/my-route`: today's routes, Start route, stops with Navigate/Call, Delivered / Failed with reason.
- Dispatchers see live stop progress in the planner and may record a stop for a driver.
- Server-validated transitions with history; acceptance #8: a driver sees only their own published routes and moves stops through valid statuses only.

## Non-goals

Proof-of-delivery photos/signatures, live GPS or ETAs from location, notifications (7c), time windows and shifts in the solver (7b), plan version history, duplicate/archive.

## Anti-goals

- A driver reaching any delivery, address or route that isn't on their own published route (404, as for other tenants).
- A status jump that skips a step or reverses a final state.
- Claiming locations or arrival times we don't measure ("no GPS claims"): times shown are timestamps of taps, labeled as such.

## Constraints

- No new API keys or accounts. Navigation uses public Google Maps URLs (`https://www.google.com/maps/dir/?api=1&destination=lat,lng`), no SDK.
- Driver role permissions: only `ROUTES_OWN`; owner/admin/dispatcher also have it and may act on any route of the workspace.
- Published results are the plan's latest completed job (immutable rows) — no copy.

## Approaches

1. **Publish freezes the latest completed job; Unpublish while untouched (chosen).** Job result rows are already immutable, so "frozen version" = a pointer. Simple, honest.
2. Full `route_plan_versions` with snapshots and Revise. More machinery than a portfolio MVP needs before anyone edits published plans; deferred.
3. Copy routes into separate "dispatch" tables. Duplicates data; no gain.

## Design

### Data (migration 0005)

- `route_plans`: add `plan_date date NULL`, `published_job_id uuid NULL` (composite same-workspace FK to `optimization_jobs`), `published_at`, `published_by`. `PlanStatus` adds `published`, `in_progress`, `completed`.
- `optimized_routes`: add `driver_id NULL` (same-workspace FK to drivers), `status` (`not_started|in_progress|completed`, default `not_started`), `started_at`, `completed_at`. Only `kind='optimized'` routes of the published job are dispatched.
- `route_stops`: add `status` (`pending|delivered|failed`, default `pending`), `failure_reason` (`customer_absent|address_issue|refused|damaged|other`), `note varchar(300)`, `completed_at`, `completed_by`.
- `drivers.user_id`: becomes a real FK to users with a partial unique `(workspace_id, user_id) WHERE user_id IS NOT NULL AND deleted_at IS NULL`.

### Transitions (server-side, one place: `app/services/dispatch.py`)

- Publish (plan `ready`, results not stale, every optimized route has an available, active driver, no driver on two routes): plan → `published`; deliveries on routes `pending|planned → assigned`; history reason "Published in plan <name>". Unassigned deliveries untouched.
- Unpublish (plan `published`, every route `not_started`): plan → `ready`; deliveries `assigned → pending`; route drivers cleared.
- Start route (route `not_started`, plan `published|in_progress`): route → `in_progress`; its pending stops' deliveries `assigned → in_transit`; plan → `in_progress`.
- Stop status (route `in_progress`, stop `pending`): `delivered` or `failed` (+ reason required, note optional, `other` requires a note); delivery `in_transit → delivered|failed`. When every stop is done → route `completed`; when every route of the plan is completed → plan `completed`.
- Anything else → 409 `INVALID_TRANSITION` with the current state. Final states are final in 7a (no undo).
- Plans in `published|in_progress|completed` refuse PATCH and optimize (409 `PLAN_PUBLISHED`).

### API

- `POST /workspaces/{ws}/route-plans/{id}/publish` `{plan_date, assignments: [{vehicle_id, driver_id}]}` (PLANS_WRITE) → PlanOut.
- `POST …/route-plans/{id}/unpublish` (PLANS_WRITE).
- `GET /workspaces/{ws}/me/routes?date=YYYY-MM-DD` (ROUTES_OWN): the caller's routes (via `drivers.user_id`) for that date in published/in_progress/completed plans; staff get their own too if linked. Each route: vehicle, plan name/date, status, distance/time, geometry + source, depot, stops in order (reference, customer, address, contact phone, weight, lat/lng, status, reason, note, completed_at).
- `GET /workspaces/{ws}/routes/{route_id}` (ROUTES_OWN; drivers only their own → 404 otherwise).
- `POST /workspaces/{ws}/routes/{route_id}/start` (ROUTES_OWN, own route for drivers).
- `POST /workspaces/{ws}/route-stops/{stop_id}/status` `{status: delivered|failed, reason?, note?}` (ROUTES_OWN, own route for drivers).
- Driver linking: `DriverIn/Update/Out` gain `user_id` (must be a member of the workspace with role `driver`; 422 otherwise; 409 if already linked).
- `ResultsOut` routes gain `route_id, driver_id, driver_name, status, started_at, completed_at` and stops gain `stop_id, status, failure_reason, note, completed_at` so the planner shows progress. `PlanOut` gains `plan_date, published_at`.

### Frontend

- Planner result panel, plan `ready`: "Publish" section — date (default today, workspace tz), a driver select per route (pre-filled from the vehicle's default driver), Publish. Published/in-progress: a status banner, per-route driver + progress (n of m stops), per-stop status chips; Unpublish button while nothing started; selection controls and Optimize disabled with "Published plans can't be changed — unpublish first."
- Fleet → Drivers: "Linked account" select (members with the Driver role) in the driver form; list shows the linked email.
- Driver app `/w/:ws/my-route` (mobile-first, works on desktop): date header, one card per route (vehicle, n stops, est. km/time labeled planned), "Start route", map strip with the route, stop list in order; each stop: number, customer, address, weight, Navigate (Google Maps link), Call (tel: link, only if a phone exists), Delivered / Failed (reason sheet, note); done stops show their status and tap time ("Marked delivered 10:42"). Large targets (≥ 44 px). Empty state when nothing is assigned today.
- Navigation: the driver role sees only "My route" (and the workspace switcher/account menu); staff see "My route" only if they are linked to a driver. Driver role landing page = My route.

## Decisions settled during review (builder's calls, flagged for the user)

- **Publish re-checks the world.** Refused (409) if a job is active (`JOB_ACTIVE`), if results are stale, or if any delivery on an optimized route was deleted, is no longer `pending|planned`, or was updated after the job finished (`RESULTS_OUTDATED`, listing references: "Optimize again"). Only `kind='optimized'` routes are dispatched or need drivers; baseline routes are ignored everywhere in 7a.
- **Dispatched deliveries are protected.** `assigned`/`in_transit` deliveries can't be edited (already the rule) or cancelled (remove `assigned` from cancellable): unpublish first, or record the stop as failed.
- **Failed is final for the stop, not for the delivery.** A failed delivery can be returned to `pending` by staff ("Return to pending", history reason required) so it can be planned again. Delivered is final.
- **Staff act through the same endpoints and UI.** Owners/admins/dispatchers can open any route in the driver view (`/w/:ws/routes/:routeId`, linked from the planner) and start it or record stops; history and activity record who tapped.
- **Reassign.** Staff can change a route's driver while the route isn't completed (`POST /routes/{id}/assign {driver_id}`), e.g. if a driver is unavailable or unlinked after publish. A driver sees a route only while its `driver_id` points at their linked, active driver record.
- **Dates.** "Today" is computed in the workspace timezone by the client and passed as `date`; `plan_date` must be between yesterday and 60 days ahead (workspace tz); tap times display in workspace tz.
- **Renaming** a published plan is allowed; any selection/depot/drops change or optimize returns 409 `PLAN_PUBLISHED`.

## Left to the builder

- Exact copy and layout details within the sketch; whether the map strip is lazy-loaded (it should be).
- Whether `me/routes` also returns the next upcoming date when today is empty (nice-to-have; not required).
