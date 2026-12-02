# Phase 7a — Dispatch & Driver View Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Publish an optimized plan with a driver per route, and let each driver run only their own route from a phone — start it, mark each stop delivered or failed — with server-validated transitions and history.

**Architecture:** Publishing points the plan at its latest completed job (immutable rows) and assigns drivers on its optimized routes. One service (`app/services/dispatch.py`) owns every dispatch transition (publish, unpublish, assign, start, stop status, return-to-pending) and writes delivery status history. A route-scoped access check resolves "own route" through `drivers.user_id`. The frontend adds a publish/progress section to the planner result and a mobile-first driver view reused by staff for any route.

**Tech Stack:** FastAPI, SQLAlchemy 2.1 async, Alembic; React 19, TanStack Query, React Router 8, MapLibre (lazy).

**Spec:** docs/superpowers/specs/2026-12-02-phase-7a-dispatch-and-driver-design.md

## Global Constraints

- A driver reaches only routes whose `driver_id` is their linked, non-deleted driver record; anything else → 404 (not 403).
- Transitions exactly as the spec; anything else → 409 `INVALID_TRANSITION` with `details.current`.
- Delivery status changes always write `delivery_status_history` (actor = the user who tapped).
- Only `kind='optimized'` routes of `published_job_id` are dispatched.
- Failure reasons: `customer_absent|address_issue|refused|damaged|other`; `other` requires a note (≤ 300 chars).
- `plan_date` between yesterday and today + 60 days in the workspace timezone.
- No GPS/ETA claims; tap times labeled as such; navigation via `https://www.google.com/maps/dir/?api=1&destination={lat},{lng}`.
- No new API keys or accounts.

## Review Focus

1. Two taps on "Delivered" (double tap / retry) → second returns 409, history has one row. *(Task 2 test `test_stop_status_twice_is_409_and_one_history_row`.)*
2. Driver unlinked or route reassigned after publish → their `me/routes` no longer shows it; route endpoints 404 for them. *(Task 2 test `test_reassigned_route_disappears_for_old_driver`.)*
3. Delivery edited after the job finished → publish refused `RESULTS_OUTDATED` with its reference. *(Task 1 test `test_publish_refuses_outdated_results`.)*
4. Last stop of the last route finished → route and plan `completed` in the same request. *(Task 2 test `test_last_stop_completes_route_and_plan`.)*
5. Driver role lands on a workspace → goes to My route; staff nav unchanged. *(Task 4 test `driver lands on My route and sees only it in the nav`.)*

---

### Task 1: Publish, unpublish, assign, driver linking (backend)

**Files:**
- Create: `backend/app/services/dispatch.py`, `backend/app/api/v1/dispatch.py`, `backend/migrations/versions/0005_dispatch.py`
- Modify: `backend/app/domain.py` (PlanStatus += `published|in_progress|completed`; `RouteStatus not_started|in_progress|completed`; `StopStatus pending|delivered|failed`; `FailureReason`), `backend/app/models/planning.py` (columns per spec Data), `backend/app/models/fleet.py` (`drivers.user_id` FK + partial unique), `backend/app/schemas/fleet.py` + `backend/app/services/fleet.py` (driver `user_id` validation), `backend/app/schemas/route_plans.py` (PlanOut `plan_date, published_at`; RouteOut `route_id, driver_id, driver_name, status, started_at, completed_at`; StopOut `stop_id, status, failure_reason, note, completed_at`), `backend/app/services/route_plans.py` (PLAN_PUBLISHED guard; results progress fields), `backend/app/services/optimization_jobs.py` (submit refuses published plans), `backend/app/services/deliveries.py` (`assigned` not cancellable; `return_to_pending`), `backend/app/api/v1/deliveries.py`, `backend/app/api/v1/router.py`
- Test: `backend/tests/api/test_dispatch_publish.py`

**Interfaces (Produces):**
- `dispatch.publish(db, ctx, settings, plan, data: PublishIn) -> RoutePlan`; `dispatch.unpublish(db, ctx, plan) -> RoutePlan`; `dispatch.assign(db, ctx, route_id: UUID, driver_id: UUID) -> OptimizedRoute`
- `dispatch.set_delivery_status(db, ctx, delivery, to: DeliveryStatus, reason: str | None) -> None` — the only writer of dispatch status changes (validates `ALLOWED[from]`).
- Endpoints: `POST /workspaces/{ws}/route-plans/{id}/publish` `PublishIn{plan_date: date, assignments: list[{vehicle_id, driver_id}]}`; `POST …/unpublish`; `POST /workspaces/{ws}/routes/{route_id}/assign {driver_id}`; `POST /workspaces/{ws}/deliveries/{id}/return-to-pending {reason}` (RESOURCES_WRITE; only from `failed`).

- [ ] **Step 1: Failing tests** (reuse `tests/api/test_optimization_jobs.py` helpers: seed, new_plan, optimize, run): `test_publish_assigns_drivers_and_deliveries` (statuses → `assigned`, history rows, plan `published`, PlanOut `plan_date`); `test_publish_needs_ready_fresh_plan` (draft → 409 `PLAN_NOT_READY`; stale → 409 `RESULTS_STALE`; active job → 409 `JOB_ACTIVE`); `test_publish_refuses_outdated_results`; `test_publish_requires_a_driver_per_route_and_no_double_booking` (422 `DRIVER_REQUIRED` / `DRIVER_TWICE`; unavailable driver 422); `test_plan_date_window` (422 outside yesterday..+60); `test_published_plan_refuses_patch_and_optimize_but_allows_rename`; `test_unpublish_only_before_any_start` (back to `ready`, deliveries `pending`); `test_assign_reassigns_driver`; `test_driver_link_requires_driver_member` (non-member/non-driver role 422, second link 409); `test_assigned_delivery_cannot_be_cancelled`; `test_return_failed_delivery_to_pending`; cross-tenant 404 for publish/assign.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement. Migration 0005 autogenerated then checked (constraints before FKs; round-trip upgrade/downgrade/upgrade + `alembic check`).
- [ ] **Step 4:** Tests + full backend suite PASS; ruff/mypy clean.
- [ ] **Step 5:** Commit `feat: publish plans to drivers, unpublish, reassign, driver accounts`.

### Task 2: Driver execution API

**Files:**
- Modify: `backend/app/services/dispatch.py`, `backend/app/api/v1/dispatch.py`, `backend/app/schemas/dispatch.py` (create)
- Test: `backend/tests/api/test_dispatch_driver.py`

**Interfaces (Produces):** `GET /workspaces/{ws}/me/routes?date=` → `list[DriverRouteOut]`; `GET /workspaces/{ws}/routes/{route_id}` → `DriverRouteOut`; `POST …/routes/{route_id}/start` → `DriverRouteOut`; `POST /workspaces/{ws}/route-stops/{stop_id}/status` `StopStatusIn{status: delivered|failed, reason?: FailureReason, note?: str}` → `DriverRouteOut`. `DriverRouteOut{route_id, plan_id, plan_name, plan_date, vehicle_name, driver_name, status, started_at, completed_at, distance_m, drive_s, service_s, geometry, geometry_source, depot{name,lat,lng}, stops: [{stop_id, seq, delivery_id, reference, customer_name, address, contact_phone, weight_kg, lat, lng, status, failure_reason, note, completed_at}]}`. Access: `ROUTES_OWN`; drivers only own (`route.driver_id → drivers.user_id == ctx.user.id`, driver not deleted) else 404.

- [ ] **Step 1: Failing tests** (a driver member via invitation + linked driver record, a published plan): `test_driver_sees_only_own_routes_for_the_date`; `test_driver_cannot_read_or_touch_another_route_404`; `test_driver_cannot_list_deliveries` (403 on `/deliveries`); `test_start_moves_deliveries_in_transit_and_plan_in_progress`; `test_stop_before_start_is_409`; `test_failed_needs_reason_and_other_needs_note` (422); `test_stop_status_twice_is_409_and_one_history_row`; `test_last_stop_completes_route_and_plan`; `test_reassigned_route_disappears_for_old_driver`; `test_dispatcher_can_act_on_any_route` (history actor = dispatcher); `test_results_show_progress` (planner results carry stop statuses).
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** PASS + full suite. **Step 5:** Commit `feat: driver route API with validated stop transitions`.

### Task 3: Planner publish + progress; driver account linking (frontend)

**Files:**
- Create: `frontend/src/features/planner/PublishPanel.tsx`, `frontend/src/features/planner/RouteProgress.tsx`
- Modify: `frontend/src/features/planner/{PlannerPage.tsx,ResultsPanel.tsx,api.ts}`, `frontend/src/features/fleet/*` (driver form: "Linked account" select of members with role `driver`; list shows linked email), `frontend/src/lib/api/types.ts` (regenerate `npm run gen:api`), `frontend/src/lib/labels.ts` (status + reason copy; `todayIn(tz)`)
- Test: `frontend/src/features/planner/publish.test.tsx`, extend fleet driver tests

Copy: failure reasons — customer_absent "Customer not available", address_issue "Address problem", refused "Refused", damaged "Damaged", other "Other". Plan banner: published "Published for {date}", in_progress "In progress", completed "Completed". Locked note: "Published plans can't be changed — unpublish first."

- [ ] **Step 1: Failing tests:** ready plan shows Publish with date = today (workspace tz) and a driver select per route pre-filled from the vehicle's driver; Publish posts `{plan_date, assignments}`; published plan shows banner, per-route driver + "n of m stops", stop chips, Unpublish (hidden once a route started), "Open route" links to `/w/:ws/routes/:routeId`, Optimize and selection controls disabled with the locked note; driver form links a member.
- [ ] **Step 2–4:** FAIL → implement → PASS; typecheck/lint/build clean. **Step 5:** Commit `feat(frontend): publish plans, route progress, driver accounts`.

### Task 4: Driver view and role-aware navigation (frontend)

**Files:**
- Create: `frontend/src/features/driver/{MyRoutePage.tsx,RoutePage.tsx,RouteView.tsx,StopCard.tsx,FailSheet.tsx,api.ts}`, `frontend/src/components/map/RouteStripMap.tsx` (lazy)
- Modify: `frontend/src/router.tsx` (`my-route`, `routes/:routeId`), `frontend/src/layouts/nav-items.ts*` (driver: only My route; staff: My route when linked), workspace index redirect (driver → `my-route`)
- Test: `frontend/src/features/driver/driver.test.tsx`

- [ ] **Step 1: Failing tests:** empty state "No route assigned for today"; route card with "Start route"; after start, each stop shows Navigate (Google Maps URL with lat,lng), Call (`tel:` only when a phone exists), Delivered, Failed; Failed opens reason choices and requires a note for Other; done stops show "Marked delivered 10:42" (workspace tz); a 409 shows its message and refetches; `driver lands on My route and sees only it in the nav`; targets ≥ 44 px (class `min-h-11`).
- [ ] **Step 2–4:** FAIL → implement → PASS; checks clean. **Step 5:** Commit `feat(frontend): mobile driver view`.

### Task 5: E2E, docs, review

- [ ] **Step 1:** Playwright `e2e/dispatch.spec.ts`: owner seeds depot/vehicle/driver/3 deliveries, invites a driver member (accept via a second context), links the driver, optimizes, publishes; driver (phone viewport) sees My route, starts, marks 2 delivered + 1 failed (Customer not available); owner's planner shows Completed and stop statuses; driver gets 404 for another workspace route URL; no console errors; no horizontal overflow on the phone.
- [ ] **Step 2:** README: Dispatch & driver view section; status line → Phase 7a. **Step 3:** Full suites (backend ruff/mypy/pytest; frontend typecheck/lint/vitest/build/playwright). **Step 4:** Fresh review (opus); fix Critical/Important RED→GREEN; ledger minors. **Step 5:** Commit; ask the user for 7a approval.
