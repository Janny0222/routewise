# Phase 7c — Reports, API Usage & In-app Notifications Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reports from real records, a provider usage dashboard with budgets, and in-app notifications for dispatch and optimization events.

**Architecture:**
- A `notifications` table is written inside each event's own transaction through `services/notifications.notify`.
- Read-only aggregate services back the reports and usage endpoints: `services/reports.py`, and `services/usage.py` extended.
- Frontend:
  - a lazy Reports page using Recharts;
  - a Settings → Usage tab;
  - a polling notification bell in the top bar;
  - an Overview KPI strip.

**Tech Stack:** FastAPI, SQLAlchemy 2.1 async, Alembic; React 19, TanStack Query, Recharts (new, MIT).

**Spec:** docs/superpowers/specs/2026-12-02-phase-7c-insights-and-notifications-design.md

## Global Constraints

- No new API keys or accounts. Recharts is the only new dependency, and it is lazy-loaded with the Reports route.
- Reports:
  - `from`/`to` are dates in the workspace time zone, inclusive, at most 92 days. Otherwise 422 `RANGE_INVALID`.
  - The default is the last 7 days ending today.
- Usage uses the same range rules in UTC days.
- Deliveries and fleet reports count only dispatched plans (`published|in_progress|completed`), their `published_job_id`, and the `optimized` kind, by `plan_date`.
- Savings count only like-for-like runs (baseline served == optimized served). Negative values are shown unclipped.
- Copy:
  - "planned" on every fleet figure;
  - "recorded by drivers" on the delivery figures;
  - "on time by the driver's tap" on on-time figures;
  - "Days are UTC — provider quotas reset at midnight UTC." on usage.
- Usage status: `ok` < 80% ≤ `warning` < 100% ≤ `exhausted`, using the tighter of the workspace and global shares.
- Notifications:
  - written in the event's transaction;
  - never to the acting user, never for cancelled jobs;
  - list = latest 50 plus `unread_count`;
  - another user's id → 404.
- The bell polls every 60 s, only while the tab is visible.

## Review Focus

1. Reports leak across workspaces (two workspaces with data → each sees only its own). *(Task 2 `test_reports_are_workspace_scoped`.)*
2. A notification for a rolled-back event: a publish that fails validation creates none. *(Task 1 `test_failed_publish_creates_no_notification`.)*
3. A user marks another user's notification read → 404, and the other user's stays unread. *(Task 1 `test_cannot_read_someone_elses_notification`.)*
4. An empty range or a new workspace → zeros/nulls, no division errors; charts show empty states. *(Task 2 `test_empty_workspace_reports_zeroes`; Task 4 `shows empty states with no data`.)*
5. A plan date at a time-zone edge: a plan dated `to` in Asia/Manila is included and `to + 1` is excluded. *(Task 2 `test_range_is_inclusive_by_plan_date`.)*

---

### Task 1: Notifications backend

**Files:**
- Create:
  - `backend/migrations/versions/0007_notifications.py`
  - `backend/app/models/notification.py` (export in `app/models/__init__.py`)
  - `backend/app/services/notifications.py`
  - `backend/app/schemas/notifications.py`
  - `backend/app/api/v1/notifications.py` (register in `router.py`)
- Modify:
  - `backend/app/services/dispatch.py` (publish, unpublish, assign, set_stop_status)
  - `backend/app/services/optimization_jobs.py` (`_finish`)
- Test: `backend/tests/api/test_notifications.py`

**Interfaces (Produces):**
- `NotificationType` StrEnum in `app/domain.py`: `route_assigned`, `route_unassigned`, `optimization_completed`, `optimization_failed`, `stop_failed`, `route_completed`.
- `notify(db, workspace_id: UUID, user_ids: Iterable[UUID | None], type: NotificationType, payload: dict[str, Any], actor_id: UUID | None = None) -> None`. It adds rows without committing, and skips `None` ids and `actor_id`.
- `NotificationOut {id, type, payload, read_at, created_at}`.
- `NotificationListOut {items: list[NotificationOut], unread_count: int}`.
- Endpoints:
  - `GET /workspaces/{ws}/notifications?unread=false`
  - `POST …/{id}/read` → `NotificationOut`
  - `POST …/read-all` → `{updated: int}`
  - All use a membership dependency that any role passes.
- Payload keys are exactly as in the spec's event table. `plan_date` is an ISO date string.

- [ ] **Step 1: Write the failing tests.** Use `dispatch_helpers`.
  - `test_publish_notifies_linked_drivers`: the driver gets one `route_assigned` with plan_name, vehicle_name, stops; the publishing owner gets none.
  - `test_reassign_notifies_new_and_old_driver`.
  - `test_unpublish_notifies_drivers`.
  - `test_failed_stop_and_route_completed_notify_publisher`: fail one stop → `stop_failed` with reference and reason; deliver the rest → one `route_completed` with delivered/failed counts.
  - `test_job_completed_and_failed_notify_creator`: drive a job to completion and one to a failure (e.g. `NO_VEHICLES` / an infeasible fixture) through `run_one_job`.
  - `test_cancelled_job_does_not_notify`.
  - `test_failed_publish_creates_no_notification`: a 409 publish leaves zero rows.
  - `test_list_is_own_latest_50_with_unread_count`: 55 rows → 50 items, newest first, `unread_count` 55.
  - `test_read_and_read_all`.
  - `test_cannot_read_someone_elses_notification`: 404, and the other user's stays unread.
  - `test_notifications_are_workspace_scoped`.
- [ ] **Step 2:** Run `uv run pytest -q -o addopts="" tests/api/test_notifications.py`. Expected: FAIL (404s / import errors).
- [ ] **Step 3: Implement.**
  - Migration 0007 creates table `notifications`:
    - `id uuid pk`
    - `workspace_id` FK, cascade
    - `user_id` FK users, cascade
    - `type varchar(40)` with a CHECK listing the types
    - `payload jsonb not null`
    - `read_at timestamptz null`
    - `created_at timestamptz default now()`
    - indexes `ix_notifications_user_ws_read (user_id, workspace_id, read_at)` and `ix_notifications_user_ws_created (user_id, workspace_id, created_at desc)`
  - Hooks:
    - publish: one call per route, for the linked user of that route's driver.
    - assign: new driver → assigned, old driver → unassigned. Skip when the driver is unchanged.
    - unpublish: read the drivers before clearing them.
    - set_stop_status: a failed stop → `stop_failed`; route completed → `route_completed`. The recipient is `plan.published_by` and the actor is `ctx.user.id`.
    - `_finish`: `COMPLETED` → completed, `FAILED` → failed, to `job.created_by`. Plan name and counts are read in the same session.
  - `notify` never commits or flushes.
  - Read old drivers before `assign`/`unpublish` overwrite them; a reassign to the same driver sends nothing.
  - Nothing is written on the lease-lost path.
- [ ] **Step 4:** Run the new tests, then the full suite. Expected: PASS. Then run `uv run ruff check . && uv run mypy app`.
- [ ] **Step 5: Commit** `feat: in-app notifications for dispatch and optimization events`.

### Task 2: Reports and usage API

**Files:**
- Create:
  - `backend/app/services/reports.py`
  - `backend/app/schemas/reports.py`
  - `backend/app/api/v1/reports.py` (reports + usage routes; register)
- Modify:
  - `backend/app/services/usage.py` (`summary`)
  - `backend/app/services/optimization_jobs.py` (the worker records `solver_params["objective"]` = the objective it solved with)
- Test: `backend/tests/api/test_reports.py`, `backend/tests/api/test_usage.py`

**Interfaces (Produces):**
- `parse_range(from_: date | None, to: date | None, today: date) -> tuple[date, date]`. Raises 422 `RANGE_INVALID`.
- `DeliveriesReport`:
  - `{from_, to, totals: {stops, delivered, failed, pending}, completion_rate: float | None, on_time: {with_window, on_time}, by_day: [{day, delivered, failed, pending}], failure_reasons: [{reason, count}]}`
  - Serialized with alias `from`.
- `FleetReport`:
  - `{from_, to, vehicles: [VehicleRow], totals: VehicleRow-without-name}`
  - `VehicleRow {vehicle_id, name, routes, completed_routes, stops, planned_distance_m, planned_duration_s, avg_load_pct: float | None, estimated_cost_centavos}`
- `OptimizationReport`:
  - `{from_, to, runs: {total, completed, failed, cancelled}, avg_solve_ms: int | None, failure_codes, savings: {compared_runs, skipped_runs, distance_m, duration_s, cost_centavos}, unassigned_reasons, objectives: [{objective, count}]}`
  - `objective` is the plan's objective string or `not_recorded`.
- `UsageOut`:
  - `{from_, to, days: [{day, provider, endpoint, requests, cache_hits, errors, rate_limited}], today: [{provider, endpoint, workspace_used, workspace_budget, global_used, global_budget, status}]}`
  - The budgeted pairs are `("ors"|current geocode provider, "geocode")`, `(router, "matrix")` and `(router, "directions")`. Use the provider/endpoint names `usage.record` is already called with.
- Endpoints:
  - `GET /workspaces/{ws}/reports/deliveries|fleet|optimization?from=&to=` — `reports.read`
  - `GET /workspaces/{ws}/usage?from=&to=` — `usage.read`

- [ ] **Step 1: Write the failing tests.**
  - `test_deliveries_report_counts_recorded_outcomes`: publish, start, deliver 1 (inside its window), fail 1 (`customer_absent`), leave 1. Expect totals 3/1/1/1, `completion_rate` 1/3, on_time `{1,1}`, failure_reasons `[{customer_absent,1}]`, and `by_day` with 7 entries.
  - `test_unpublished_plans_are_not_counted`.
  - `test_fleet_report_sums_planned_figures`: equals the sums over the published routes' distance/drive+service/cost.
  - `test_optimization_report_runs_and_like_for_like_savings`: savings equal baseline − optimized from the results endpoint's comparison; a run with different served counts lands in `skipped_runs`.
  - `test_objective_used_is_recorded` (changing the objective while queued → the job records the one it solved with).
  - `test_range_is_inclusive_by_plan_date`.
  - `test_range_invalid_422`: 93 days, reversed.
  - `test_empty_workspace_reports_zeroes`.
  - `test_reports_are_workspace_scoped`.
  - `test_driver_cannot_read_reports_403`, `test_viewer_can_read_reports`.
  - Usage:
    - `test_usage_days_and_today_status`: seed `api_usage_daily` rows; 80% of the workspace budget → `warning`, 100% → `exhausted`, other workspace's rows not in `days`.
    - `test_viewer_cannot_read_usage_403`.
- [ ] **Step 2:** Run the two test files. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Aggregate SQL with `func.count().filter(...)` and `group_by`.
  - `by_day` gets zero-filled days in Python over the bounded range.
  - On time = `RouteStop.completed_at <= Delivery.window_end`, or `window_end IS NULL` with `window_start` set.
  - Vehicle and delivery joins include soft-deleted rows.
  - Load share = `load_g / (capacity_kg*1000)`.
  - Optimization runs are bucketed with zoneinfo `[lo, hi)` UTC bounds.
  - Served = the `route_stops` count per `(job_id, kind)`.
  - Usage rows are built from the configured providers' `.name` and endpoint constants; global use includes rows with a null workspace.
  - Savings come from per-job sums of `OptimizedRoute` by kind, joined with served counts (stops per kind).
- [ ] **Step 4:** Run the tests, then the full suite, then ruff and mypy. Expected: PASS.
- [ ] **Step 5:** Regenerate the frontend types (`npm run gen:api` with the gen-only JWT secret). Commit `feat: reports and API usage endpoints`.

### Task 3: Notification bell and Usage tab (frontend)

**Files:**
- Create:
  - `frontend/src/features/notifications/{api.ts,NotificationBell.tsx,copy.ts}`
  - `frontend/src/features/settings/UsageTab.tsx`
- Modify:
  - `frontend/src/layouts/TopNav.tsx` (bell before ThemeToggle)
  - `frontend/src/features/settings/SettingsPage.tsx` (the Usage tab shows when `canReadUsage(role)`)
  - `frontend/src/router.tsx` (`settings/usage`)
  - `frontend/src/lib/permissions.ts` (`canReadUsage`, `canReadReports`)
- Test: `frontend/src/features/notifications/notifications.test.tsx`; extend `settings.test.tsx`.

**Interfaces:**
- `notificationText(n): { title: string; body: string; to: string }`. Exact copy:
  - `route_assigned`: "New route: {vehicle_name}" / "{plan_name} · {stops} stops · {formatPlanDate(plan_date)}" → `my-route`
  - `route_unassigned`: "Route removed: {vehicle_name}" / "{plan_name} is no longer assigned to you." → `my-route`
  - `optimization_completed`: "Optimization finished" / "{plan_name}: {routes} routes, {unassigned} unassigned." → `planner/{plan_id}`
  - `optimization_failed`: "Optimization failed" / "{plan_name}: {errorLabel(error_code)}" → `planner/{plan_id}`
  - `stop_failed`: "Delivery failed: {reference}" / "{plan_name} · {failureReasonLabel(reason)}" → `planner/{plan_id}`
  - `route_completed`: "Route completed: {vehicle_name}" / "{plan_name} · {delivered} delivered, {failed} failed" → `planner/{plan_id}`

- [ ] **Step 1: Write the failing tests** (MSW).
  - The bell shows the unread count `3`, and "9+" for 12.
  - The list renders the copy above.
  - Clicking an item posts `/read` and navigates.
  - "Mark all read" posts `read-all` and the badge disappears.
  - Empty state "You're all caught up."
  - A driver sees the bell.
  - The Usage tab:
    - Meters show "80 of 100 today" with the warning text "Close to today's limit." and the exhausted text "Today's limit is used up — new requests fall back or wait until midnight UTC.";
    - the UTC note;
    - the tab is hidden for a viewer.
- [ ] **Step 2:** Run `npx vitest run src/features/notifications src/features/settings`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Notifications query: `refetchInterval: 60_000`, `refetchIntervalInBackground: false`.
  - The bell is a `DropdownMenu`, `aria-label="Notifications, {n} unread"`.
  - Relative time via `Intl.RelativeTimeFormat`.
- [ ] **Step 4:** Run the tests and `npm run typecheck && npm run lint`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): notification bell and API usage tab`.

### Task 4: Reports page and Overview strip (frontend)

Load the `dataviz` skill before any chart code.

**Files:**
- Create: `frontend/src/features/reports/{ReportsPage.tsx,api.ts,DeliveriesSection.tsx,FleetSection.tsx,OptimizationSection.tsx,RangePicker.tsx}`
- Modify:
  - `frontend/src/router.tsx` (lazy `reports`, replacing `comingSoon`)
  - `frontend/src/features/dashboard/OverviewPage.tsx` (the "Last 7 days" strip for `canReadReports`; fix the stale copy; link the "Plan your first route" step to `planner`; update the "Coming soon" assertion in `overview.test.tsx`)
  - `frontend/package.json` (`recharts`)
- Test: `frontend/src/features/reports/reports.test.tsx`; extend `overview.test.tsx`.

**Copy:**
- Section captions:
  - "Delivery outcomes as recorded by drivers."
  - "Planned figures from published routes — not measured driving."
  - "Optimization runs started in this period."
- Savings line: "Saved {km} km and {money} vs. the simple baseline across {n} comparable runs."
  - Negative values read "{km} km more than the baseline".
  - When `skipped_runs > 0`, add "{k} runs not comparable (different stops served)."
- On time: "{on_time} of {with_window} on time by the driver's tap".
- Range presets "Last 7 days", "Last 30 days", "Last 90 days", "Custom".

- [ ] **Step 1: Write the failing tests.**
  - Fetches with the default 7-day range in the workspace time zone.
  - Shows the KPI values and captions.
  - The savings sentence, both positive and negative.
  - `shows empty states with no data`: "No published routes in this period."
  - A preset change refetches with the new `from`.
  - The custom range rejects > 92 days with "Pick up to 92 days."
  - The Overview strip is shown for a dispatcher and hidden for a driver.
  - The Overview no longer contains "arrives in the next update".
- [ ] **Step 2:** Run vitest. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Charts:
    - stacked bar by day;
    - horizontal bars for failure and unassigned reasons;
    - fleet as a table.
  - Charts follow the dataviz skill (theme tokens, light/dark, accessible labels, a table fallback for chart data).
- [ ] **Step 4:** Run the tests, then typecheck, lint and build. Check that the Reports chunk is separate from the main bundle. Expected: PASS.
- [ ] **Step 5: Commit** `feat(frontend): reports page and overview KPIs`.

### Task 5: E2E, docs, review

- [ ] **Step 1:** Write the Playwright test `e2e/insights.spec.ts`:
  - The owner optimizes and publishes to a linked driver.
  - The driver's bell shows 1 unread "New route".
  - The driver fails one stop and delivers the rest.
  - The owner's bell shows "Delivery failed" and "Route completed".
  - The Reports page shows 1 failed, and delivered = the rest, and a savings line or the not-comparable line.
  - Settings → Usage renders today's meters.
  - No console errors.
- [ ] **Step 2:** Update the README: the status line (Phase 7c), sections "Reports & usage" and "Notifications", and the test counts.
- [ ] **Step 3:** Run the full suites: backend, frontend unit, E2E (rebuild the backend container).
- [ ] **Step 4:** Fresh opus review, then fixes RED→GREEN.
- [ ] **Step 5:** Commit, then ask for 7c approval, then deploy (user-approved order).
