# Phase 7c — Reports, API usage, in-app notifications: design

Status: approved 2026-12-02 in chat. Context: `docs/phase-1/routewise-phase-1-architecture.md` (analytics "basic KPIs + charts from real records"; usage "provider call tracking, daily budget, warnings, graceful exhaustion"; `notifications` table and endpoints; permissions table), and the Phase 6/7a/7b designs this reads from.

## Intent

Let people see how operations went (deliveries, fleet, optimization), how much of the free provider quotas the workspace is using, and get told inside the app when something needs them, without inventing any number the system didn't record.

## Goals

- **Reports page** (replaces "Coming soon") with a date range and three sections: deliveries, fleet and optimization. Every figure comes from stored records and is labeled *planned* or *recorded*.
- **Usage tab** in Settings: daily provider calls, cache hits, errors and rate-limits for the workspace, plus today's use against the workspace and global budgets, with a warning at 80% and a clear "exhausted" state.
- **In-app notifications:** a `notifications` table, list/read/read-all endpoints, and a bell with an unread count in the top bar. The bell polls every 60 s while the tab is visible.
- **Overview:** a "Last 7 days" KPI strip for roles that can read reports. Also drop the stale "route planning arrives in the next update" copy and the "Coming soon" setup step.

## Non-goals

- Email, push or SMS notifications. A real email provider needs an account the user creates, so this waits until it's asked for.
- Websockets or server-sent events.
- CSV or PDF export.
- Custom report builders.
- Notification preferences.
- Actual driven distance or fuel. There is no GPS or telematics.

## Anti-goals

- A planned figure presented as actual. Examples: "km driven" or "fuel used" when we only have planned km and estimated fuel.
- Savings claimed from comparisons that aren't like-for-like, i.e. the baseline served a different number of stops.
- Notifications that leak across workspaces or users.
- A notification that exists although its event was rolled back.

## Constraints

- No new API keys or accounts.
- Recharts (MIT) is the only new dependency. It is lazy-loaded with the Reports route.
- Report ranges are capped at 92 days.
- Report queries are aggregate SQL, never per-row Python loops over unbounded sets.

## Design

### Reports (`GET /workspaces/{ws}/reports/{deliveries|fleet|optimization}?from=&to=`)

**Access and range rules (all three reports):**
- Permission: `reports.read`, which covers owner, admin, dispatcher and viewer.
- `from` and `to` are dates in the workspace's time zone. The default is the last 7 days, ending today.
- The range is inclusive and at most 92 days. A longer or reversed range returns 422 `RANGE_INVALID`.

**Scope (deliveries and fleet):** the routes of *dispatched* plans whose `plan_date` falls in the range. A dispatched plan is published, in progress or completed. Each plan's routes come from `published_job_id`, and only the optimized kind counts. Plans that were only optimized and never published are not operations and are left out.

**Deliveries** (*recorded* = as tapped by the driver):
- `totals`: stops, delivered, failed, not yet recorded.
- `completion_rate` = delivered / stops, or null when there are no stops.
- `on_time`, counted only for delivered stops whose delivery has a window:
  - On time means `completed_at` ≤ `window_end` (a missing end means on time).
  - It returns `{ with_window, on_time }`.
  - The label reads "on time by the driver's tap".
- `by_day`: one entry per `plan_date` with delivered, failed and pending counts. The array holds every day of the range, including empty ones.
- `failure_reasons`: `[{ reason, count }]`, from `route_stops.failure_reason`.

**Fleet** (*planned*):
- Returns one row per vehicle that had a dispatched route in the range, with these fields:
  - `routes` and `completed_routes`
  - `planned_distance_m` and `planned_duration_s` (drive + service)
  - `stops`
  - `avg_load_pct`: the mean of `load_g / capacity_g` per route, using the vehicle's current capacity
  - `estimated_cost_centavos`
- Plus a `totals` row.
- Deleted vehicles keep their name; reads include soft-deleted rows.

**Optimization:**
- Scope: jobs whose `created_at` falls in the range (workspace time zone), across all plans.
- `runs`: total, completed, failed, cancelled.
- `avg_solve_ms`: the average `wall_ms` of completed runs, or null.
- `failure_codes`: `[{ code, count }]`.
- `savings`, over completed jobs where optimized and baseline served the same number of stops:
  - `{ compared_runs, skipped_runs, distance_m, duration_s, cost_centavos }`
  - Each value is the sum of baseline − optimized, and can be negative. It is shown as is, never clipped.
- `unassigned_reasons`: `[{ reason, count }]` from the optimized kind of completed runs.
- `objectives`: `[{ objective, count }]`. From 7c on, `submit` records the plan's objective in `solver_params["objective"]`. Older jobs count as `not_recorded`.

### Usage (`GET /workspaces/{ws}/usage?from=&to=`)

- Permission: `usage.read`, which covers owner, admin and dispatcher. The range rules are the same as Reports, but in UTC days, because counters and provider quotas reset at UTC midnight. The UI says so.
- `days`: `[{ day, provider, endpoint, requests, cache_hits, errors, rate_limited }]` for this workspace only.
- `today`: one row per budgeted `(provider, endpoint)`, with these fields:
  - `{ workspace_used, workspace_budget, global_used, global_budget }`
  - `status`, from the tighter of the two shares:
    - `ok` below 80%
    - `warning` from 80% to below 100%
    - `exhausted` at 100% or more
- Budgets come from config: geocode, routing matrix and routing directions, at both workspace and global level.
- Global counts are app-wide totals. They are shown only as a share of the global budget, which leaks no other workspace's details. Owners need this because the free quota is shared.

### Notifications

**Storage:**
- Table `notifications`: `id`, `workspace_id`, `user_id`, `type`, `payload jsonb`, `read_at`, `created_at`.
- Indexes:
  - `(user_id, workspace_id, read_at)`
  - `(user_id, workspace_id, created_at desc)`
- Migration 0007.
- `services/notifications.notify(db, workspace_id, user_ids, type, payload)` adds rows inside the caller's transaction. A rolled-back event leaves no notification.
- It skips `None` user ids and the acting user: you are never notified of your own action.

**Events:**

| Type | When | To | Payload |
|---|---|---|---|
| `route_assigned` | publish (each route); reassign (new driver) | the driver's linked user | plan_id, plan_name, route_id, vehicle_name, plan_date, stops |
| `route_unassigned` | reassign (old driver); unpublish (each route) | the driver's linked user | plan_id, plan_name, vehicle_name, plan_date |
| `optimization_completed` | job completes | job `created_by` | plan_id, plan_name, routes, unassigned |
| `optimization_failed` | job fails (incl. `WORKER_LOST`) | job `created_by` | plan_id, plan_name, error_code |
| `stop_failed` | driver records a failed stop | plan `published_by` | plan_id, plan_name, route_id, reference, reason |
| `route_completed` | last stop of a route recorded | plan `published_by` | plan_id, plan_name, route_id, vehicle_name, delivered, failed |

- Cancelled jobs don't notify, because the user did it.
- Drivers without a linked account get nothing.
- Payloads hold display snapshots, so later renames don't rewrite history. The frontend builds the text and the link from the type and payload.

**API:**
- `GET /workspaces/{ws}/notifications?unread=` returns the caller's latest 50 in this workspace, plus `unread_count`.
- `POST /workspaces/{ws}/notifications/{id}/read` returns 404 for anyone else's notification.
- `POST /workspaces/{ws}/notifications/read-all` returns `{ updated }`.
- Any member role can use these.

### Frontend

**Reports page:**
- Range presets: 7 days, 30 days, 90 days, and a custom from/to.
- Three sections built from KPI tiles and charts:
  - Deliveries per day: a stacked bar of delivered, failed and pending.
  - Failure reasons and unassigned reasons: bars.
  - Fleet: a table with planned km and planned hours.
- Every section carries a caption saying "planned" or "recorded by drivers".
- Empty states for each section.
- Recharts is lazy-loaded.

**Settings → Usage:**
- Visible to `usage.read` roles.
- Today's budget meters, with warning and exhausted copy.
- A daily table with the UTC note.

**Notifications bell:**
- Sits in the top bar for all roles, with a badge showing the unread count ("9+" above 9).
- Opens a popover list with relative times and "Mark all read".
- Clicking an item marks it read and navigates:
  - Driver events go to `my-route`.
  - Plan events go to `planner/{plan_id}`.
- Polling uses TanStack Query `refetchInterval: 60_000`, and stops when the tab is hidden.

**Overview:** a "Last 7 days" strip showing delivered, failed, completion rate and planned km, for `reports.read` roles. The setup copy is fixed to match what ships.

## Decisions settled during design (builder's calls, flagged for the user)

- **What a report counts.** Only dispatched plans count as operations, by `plan_date`. Optimization runs count by when they ran. This keeps a re-optimized-but-unpublished plan from inflating fleet km.
- **On time.** "On time" is judged against the delivery's current window and the moment the driver tapped. There is no GPS. The label says so.
- **Savings only like-for-like.** A run where the baseline served a different number of stops is counted in `skipped_runs`, not in savings.
- **Usage days are UTC.** They match the counters and the provider quota reset. Reports use the workspace time zone.
- **No self-notifications, no cancel notifications.**
- **Retention.** Notifications are kept; the list shows the latest 50. Pruning is a later hardening item.

## Settled in the builder check

- **Load share** is `load_g / (capacity_kg × 1000)`. It uses kg only; volume is ignored. A route with load 0 counts as 0%. A vehicle with no capacity is left out of the average.
- **Worker notifications.**
  - `notify` is called only inside `_finish`. It never commits or flushes, so it rides in `_end`'s locked transaction, or in `recover_expired`'s single commit.
  - The lease-lost path writes nothing.
  - The worker has no acting user, so "skip the actor" applies only to API paths.
  - `_finish` reads the plan for `plan_name`.
- **Recipients.**
  - Read the old driver before `assign`/`unpublish` overwrite `driver_id`.
  - A reassign to the same driver sends nothing.
  - A null `published_by`, `created_by` or `Driver.user_id` means no notification.
- **Report scope** joins on `published_job_id`, not on `plan_date` alone. An unpublished plan therefore drops out.
- **Time-zone bucketing.** Local `from` and `to + 1 day` are converted to UTC instants in Python (zoneinfo). Rows are filtered with `created_at >= lo AND < hi`. Plan dates are already local dates.
- **Recorded objective.** The worker writes `solver_params["objective"]` with the objective it actually solved with. Then a change while the job is queued can't mislabel the run.
- **Served** = the count of `route_stops` per `(job_id, kind)`. Like-for-like means equal counts for optimized and baseline.
- **Usage keys.**
  - The budgeted rows are built from the configured providers' `.name` and the endpoint constants: geocoding `ENDPOINT`, and routing `"matrix"` and `"directions"`.
  - `global_used` includes rows with a null workspace, as `used_today` does.
- **Frontend gates.**
  - Every role can open Settings. The Usage tab and the Overview strip are gated by new `canReadUsage` and `canReadReports` helpers.
  - The bell lives in the shared `TopNav`, which drivers also use.
  - `overview.test.tsx` changes with the setup step.
