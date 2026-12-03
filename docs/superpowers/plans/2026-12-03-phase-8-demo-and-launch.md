# Phase 8 — One-click Demo, Hardening & Launch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A recruiter opens `/demo` and lands, signed in, in a private MetroSwift Logistics sandbox. They can press Optimize and get real OR-Tools routes, and the sample history is clearly labelled. The rest of the phase makes CI green and complete, adds a security review, a performance budget, diagrams and a recruiter-facing README.

**Architecture:** The worker builds a **template workspace** from code-defined seed data, running the real optimization path. `POST /api/v1/demo` then clones that template into a new workspace in one transaction, owned by a fresh guest user, with every timestamp shifted so the sample week ends yesterday. Expired sandboxes are purged by the worker. On the frontend, a `/demo` page wakes the sleeping backend, creates the sandbox, and a demo banner provides "Switch to driver". A directions cache keeps ORS usage flat.

**Tech Stack:** FastAPI, SQLAlchemy 2 async + psycopg 3, Alembic, OR-Tools, React 19 + TanStack Query + React Router, Vitest + MSW, Playwright, GitHub Actions, Mermaid.

**Spec:** `docs/superpowers/specs/2026-12-03-phase-8-demo-and-launch-design.md`. Its "Settled in the builder check" section overrides the body.

## Global Constraints

- Free-first: no new paid services, accounts or keys.
- Optimization only through OR-Tools (`_process`). Nothing is presented as measured or real when it is planned or sample.
- Sample outcomes carry `route_stops.source = 'sample'`. Every view that counts or shows them displays "Sample history" or "Includes sample history".
- Demo banner copy: `Demo workspace: MetroSwift is a sample company. Resets {date}.`
- Demo limits:
  - 3 sandboxes per client IP per hour (limiter window 3600 s);
  - expiry 7 days after creation;
  - at most 100 live sandboxes (`503 DEMO_BUSY` beyond that).
- Guest-forbidden actions return `403 GUEST_NOT_ALLOWED`, message "Not available in the demo."
- Template not ready: `503 DEMO_PREPARING` with `details.retry_after_s = 10`.
- Initial JS budget: at most 250 KB gzipped, excluding the map chunk (maplibre).
- The ORS key stays server-side. Never print it. Tests ignore `backend/.env`.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Test commands:
  - backend: `cd backend && uv run pytest -q -o addopts=""`
  - frontend: `cd frontend && npm test`
  - E2E: `docker compose up -d --build backend && cd frontend && npx playwright test`

## Review Focus

1. **Date rollover in the workspace time zone.** A sandbox created at 00:30 Asia/Manila (16:30 UTC the day before) must date "today" by the Manila day. Pinned by `test_clone_dates_follow_workspace_today` in Task 5.
2. **Visitor arrives mid-build.** `/demo` while the template is building returns `DEMO_PREPARING`, never a half-built copy. Pinned by `test_demo_preparing_while_template_incomplete` in Task 5: only a template marked `demo_ready_at` is cloned.
3. **A sandbox session outlives its purge.** After a purge, the guest's next request gets a clean 401, and the frontend returns to `/login` with "Your demo expired". Pinned by `test_purged_guest_session_is_401` in Task 5 and the "expired demo" test in Task 6.
4. **Double start.** React StrictMode or a double click must create one sandbox, not two. Pinned by the "posts once" test in Task 6.
5. **The template leaks.** No user can read the template workspace by id, and no cloned row references a template id. Pinned by `test_template_not_reachable` and `test_clone_has_no_template_refs` in Task 5.

---

### Task 1: CI back to green

**Files:**
- Modify: `frontend/src/features/reports/parts.tsx:79` (oxlint `control-has-associated-label` on the bar `<td>`)
- Modify: `frontend/src/features/settings/UsageTab.tsx:44-58` (oxlint `prefer-tag-over-role`)
- Test: existing `reports.test.tsx` and `settings.test.tsx`

- [ ] **Step 1:** Run `cd frontend && npx oxlint src --ignore-pattern "src/components/ui/**" --deny-warnings`. Expected: exits non-zero with exactly those 2 warnings (this is the RED).
- [ ] **Step 2:** In `parts.tsx`, give the bar cell's content an accessible name: `aria-label={`${r.count}`}` on the `<td>`. If the rule still fires, restructure so the count is the cell's only text. In `UsageTab.tsx`, replace the `div role="meter"` with a native `<meter>` (`min={0} max={workspace_budget} value={workspace_used} aria-label=…`), styled with `appearance-none` and the same classes and colour. Keep the visible bar.
- [ ] **Step 3:** Re-run the lint command (expected: exit 0, no warnings), then `npm test` (all pass). Update `settings.test.tsx` meter queries only if they relied on `div` attributes; `getByRole('meter')` still works.
- [ ] **Step 4:** Commit `fix(frontend): lint warnings that failed CI`.

### Task 2: Directions cache

**Files:**
- Create: `backend/migrations/versions/0008_routing_route_cache.py`
- Modify: `backend/app/models/geo.py` (new `RoutingRouteCache`), `backend/app/models/__init__.py`, `backend/app/services/routing.py:216-230`
- Test: `backend/tests/api/test_routing.py` (append)

**Interfaces:**
- Produces: `RoutingRouteCache(provider, profile, waypoints_key PK; distance_m, duration_s, coordinates JSONB, leg_distances_m JSONB, leg_durations_s JSONB, fetched_at, expires_at)`. `waypoints_key` = sha256 hex of `"|".join(p.key() for p in waypoints)`. `RoutingGateway.route()` returns the cached `RouteGeometry(estimated=False)` on a hit. It writes a row on a fresh, non-estimated result, using TTL `settings.routing_cache_days` and honouring `settings.routing_cache_enabled`.

- [ ] **Step 1: Failing tests** in `test_routing.py`, using the existing fake provider pattern:
  - `test_route_cache_hit_skips_provider_and_budget`: two identical `route()` calls → the provider's `route` is called once, and `api_usage_daily` directions requests == 1.
  - `test_route_cache_misses_on_different_order`: waypoints [A,B,C] then [A,C,B] → 2 provider calls.
  - `test_route_cache_expired_refetches`: set `expires_at` in the past → provider called again, row refreshed.
  - `test_estimate_router_never_cached`: estimate provider → no cache row.
- [ ] **Step 2:** Run `uv run pytest -q -o addopts="" tests/api/test_routing.py -k route_cache`. Expected: FAIL (no model).
- [ ] **Step 3:** Add the model and an autogenerated migration (`uv run alembic revision --autogenerate -m "routing route cache"`, renamed to `0008`, down_revision `0007`). Implement the lookup before `_check_budget` and the upsert after a fresh call (`insert … on_conflict_do_update`).
- [ ] **Step 4:** Run the tests (PASS). Round-trip the migration: `uv run alembic upgrade head && uv run alembic downgrade -1 && uv run alembic upgrade head`.
- [ ] **Step 5:** Commit `feat: cache road directions like matrix pairs`.

### Task 3: Guest users and demo columns

**Files:**
- Create: `backend/migrations/versions/0009_demo.py`
- Modify:
  - `backend/app/models/user.py` (`is_guest: bool`, server_default false)
  - `backend/app/models/workspace.py` (`demo_expires_at: datetime | None`, `demo_template_version: int | None`, `demo_ready_at: datetime | None`)
  - `backend/app/models/planning.py` (`RouteStop.source: StopSource`, server_default `driver`)
  - `backend/app/domain.py` (`StopSource(StrEnum): DRIVER="driver", SAMPLE="sample"`)
  - `backend/app/services/workspaces.py`, `backend/app/api/v1/workspaces.py`, `invitations.py`, `members.py`, `auth.py` (guards)
  - `backend/app/schemas/` (`UserOut.is_guest`, `WorkspaceOut.demo_expires_at`)
  - `backend/app/api/deps.py` (`forbid_guest` dependency)
  - every workspace-listing query (exclude `demo_template_version IS NOT NULL`)
- Test: `backend/tests/api/test_guests.py`

**Interfaces:**
- Produces:
  - `async def forbid_guest(user: CurrentUser) -> None` in `app/api/deps.py`, raising `AppError(403, "GUEST_NOT_ALLOWED", "Not available in the demo.")`;
  - `def guest_email(user_id: UUID) -> str` in `app/services/auth.py`, returning `f"guest-{user_id}@demo.routewise.invalid"`;
  - `UNUSABLE_PASSWORD = "!guest"`. The verifier must return False for it without hashing.
  - Template workspaces are those with `demo_template_version IS NOT NULL`. They are never returned by membership or workspace listing, and `get_workspace_context` 404s on them for everyone.

- [ ] **Step 1: Failing tests** in `test_guests.py`, creating a guest directly with `User(is_guest=True, email=guest_email(id), password_hash=UNUSABLE_PASSWORD)`, making it the owner of a workspace with `demo_expires_at` set, and issuing a session through the auth service helper:
  - `test_guest_cannot_create_workspace`: `POST /workspaces` → 403 `GUEST_NOT_ALLOWED`.
  - `test_guest_cannot_rename_or_delete_workspace`: PATCH and DELETE → 403.
  - `test_guest_cannot_invite_or_change_members` → 403.
  - `test_guest_cannot_login_with_password`: login with the guest email and any password → 401 `INVALID_CREDENTIALS`.
  - `test_guest_forgot_password_is_silent`: 204, and no reset token row is created.
  - `test_guest_can_optimize_and_publish`: a smoke test that the normal owner flow is unaffected.
  - `test_me_reports_is_guest`: `GET /auth/me` → `user.is_guest is True`, and the workspace has `demo_expires_at`.
  - `test_template_not_reachable`: a workspace with `demo_template_version=1` and a real user as owner → its id 404s and it is absent from `/auth/me` memberships.
- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement the model columns and enum, autogenerate `0009` (down_revision `0008`), add the guards and listing exclusions, and regenerate frontend types (`JWT_SECRET=gen-only-0000000000000000000000000000000 npm run gen:api`).
- [ ] **Step 4:** Run `test_guests.py`, then the full backend suite. Expected: all pass, including `test_tenant_isolation.py`.
- [ ] **Step 5:** Commit `feat: guest users and demo workspace columns`.

### Task 4: MetroSwift seed and template builder

**Files:**
- Create:
  - `backend/app/demo/__init__.py`
  - `backend/app/demo/seed.py` (data only)
  - `backend/app/demo/template.py` (builder)
  - `backend/scripts/build_demo_template.py` (local CLI)
- Modify:
  - `backend/app/services/optimization_jobs.py` (add `run_job_now`)
  - `backend/app/worker.py` (idle tick calls `ensure_template`)
- Test: `backend/tests/api/test_demo_template.py`

**Interfaces:**
- Produces:
  - `DEMO_SEED_VERSION: int = 1` in `seed.py`.
  - `SEED: DemoSeed` with:
    - `company` (name `"MetroSwift Logistics (Demo)"`, Asia/Manila, PHP);
    - `depot` ("MetroSwift Pasig", lat 14.5794, lng 121.0819, hours 06:00–20:00);
    - `vehicles` (5);
    - `drivers` (5; the first, "Ina Reyes", is linked to the guest driver);
    - `today_deliveries` (25, real Metro Manila streets, fixed lat/lng, weights 2–80 kg, about 6 with windows);
    - `morning_run` (6 deliveries for the published in-progress plan, 2 of them marked delivered);
    - `history` (7 days, `day_offset` −7…−1, 10–20 deliveries each, each with an outcome `delivered | failed(reason)`, about 85% delivered, `completed_at` offsets in minutes).
  - `async def run_job_now(sessions: SessionFactory, router: RoutingProvider, settings: Settings, job_id: UUID) -> None` in `optimization_jobs.py`. It marks the job PROCESSING (attempts+1, lease) and calls `_process`. It never goes through `claim`.
  - `async def ensure_template(sessions: SessionFactory, router: RoutingProvider, settings: Settings) -> UUID | None` in `template.py`:
    - returns the ready template id for `DEMO_SEED_VERSION`, or builds it and returns the id;
    - deletes templates with an older version **after** the new one has `demo_ready_at` set;
    - its owner is a non-login guest user named "MetroSwift template";
    - for each history day and for the morning run: creates a plan (`plan_date` = build day + offset), its selection, and a job via the same row shape `submit` builds; runs `run_job_now`; then writes published state directly (`status=completed` for history, `in_progress` for the morning run, `published_job_id`, `published_at`, driver assignment) and the outcomes on optimized-kind stops with `source='sample'`;
    - sets baseline-kind routes' `geometry` to `{"type":"LineString","coordinates":[]}` for history days, keeping the figures;
    - leaves today's 25 deliveries pending and unplanned;
    - sets `demo_ready_at` last, in its own commit.

- [ ] **Step 1: Failing tests** in `test_demo_template.py`, with the estimate router and a 1 s solver limit via settings override:
  - `test_template_builds_real_routes`: `ensure_template` → workspace with `demo_ready_at`; 8 plans (7 history + morning run); every plan has a completed `OptimizationJob` with `result_summary` from the solver; history plans are status completed with `plan_date` = today−7…today−1.
  - `test_sample_outcomes_are_marked`: every optimized-kind stop in history plans has `status` in (delivered, failed) and `source == 'sample'`; failed stops have a reason.
  - `test_template_idempotent`: calling `ensure_template` twice → same id, one template.
  - `test_template_rebuilds_on_new_version`: monkeypatch `DEMO_SEED_VERSION=2` → new template ready, old one deleted.
  - `test_template_jobs_bypass_queue`: a queued visitor job exists before the build → after the build it is still QUEUED (the builder didn't claim it) and the template jobs are completed.
- [ ] **Step 2:** Run. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement `seed.py` (choose real street addresses; every point on land in Metro Manila, within 25 km of the depot), `run_job_now`, and `template.py`. In `worker._loop`, when `run_one_job` returns None and at most once per 60 s, call `ensure_template`, logging and swallowing errors. Add the CLI script that calls `ensure_template` with `get_settings()`.
- [ ] **Step 4:** Run the tests (PASS), then the full backend suite.
- [ ] **Step 5:** Commit `feat: MetroSwift demo template built by the real solver`.

### Task 5: Sandbox clone, demo API and purge

**Files:**
- Create:
  - `backend/app/demo/clone.py`
  - `backend/app/demo/purge.py`
  - `backend/app/api/v1/demo.py`
  - `backend/app/schemas/demo.py`
- Modify:
  - `backend/app/api/v1/router.py`
  - `backend/app/main.py` (limiter `"demo": FixedWindowLimiter(settings.demo_per_hour, 3600)`)
  - `backend/app/core/config.py` (`demo_enabled: bool = True`, `demo_per_hour: int = 3`, `demo_ttl_days: int = 7`, `demo_max_live: int = 100`)
  - `backend/app/worker.py` (hourly purge)
  - `backend/app/services/reports.py` and `backend/app/schemas/reports.py` (`DeliveriesReport.includes_sample: bool`)
  - `backend/app/schemas/route_plans.py` or the plan out (`sample: bool`)
  - `DriverRouteOut.sample: bool`
- Test: `backend/tests/api/test_demo.py`

**Interfaces:**
- Consumes: Task 3 guest helpers; Task 4 `ensure_template`-built template (`demo_ready_at` not null, `demo_template_version == DEMO_SEED_VERSION`).
- Produces:
  - `async def clone_sandbox(db: AsyncSession, template_id: UUID, owner: User, driver_user: User, now: datetime) -> Workspace`: one transaction, fresh ids, FK remap. Tables per spec Settled #9. All dates and timestamps shift by `delta = local_today(ws tz, now) − template build day`. Owner and actor columns are re-pointed to `owner`, `completed_by` to `driver_user`. Seed driver "Ina Reyes" gets `user_id = driver_user.id`. Sets `demo_expires_at = now + demo_ttl_days`, `name = "MetroSwift Logistics (Demo)"`, a fresh slug, and members (owner→owner, driver_user→driver).
  - `async def purge_expired(db: AsyncSession, now: datetime) -> int`: deletes expired sandbox workspaces, then guests with no membership. Never touches templates. Returns the count of workspaces deleted.
  - `POST /api/v1/demo` → 201 `MeOut` plus `workspace_id` (schema `DemoStartOut`), and sets session cookies exactly as login does. It is rate-limited by `client_ip`. Errors: `503 DEMO_PREPARING`, `503 DEMO_BUSY` (live sandboxes ≥ `demo_max_live`), `404 NOT_FOUND` when `demo_enabled` is false.
  - `GET /api/v1/demo/health` → `{"status":"ok"}` (no DB; `/healthz` is outside the `/api` proxy, so the wake screen needs this).
  - `POST /api/v1/demo/switch` (auth, guest only, CSRF like other POSTs) → swaps the session to the other guest of the same sandbox and returns `MeOut` plus `workspace_id`. A non-guest caller → 403 `GUEST_NOT_ALLOWED`.

- [ ] **Step 1: Failing tests** in `test_demo.py`, building the template once per module via `ensure_template` with the estimate router:
  - `test_demo_start_signs_in_owner_of_fresh_sandbox`: 201; cookies set; `/auth/me` works with them; the user `is_guest`; one membership with role owner; the workspace has `demo_expires_at` ≈ now+7 d.
  - `test_clone_has_no_template_refs`: for every tenant table, no row in the sandbox has `workspace_id` = the template, and no FK column (plan, job, route, delivery, vehicle, driver, warehouse ids) holds a template row's id.
  - `test_clone_dates_follow_workspace_today`: freeze `now` = 2026-12-02T16:30Z (00:30 Dec 3 in Manila) → the morning-run plan's `plan_date` = 2026-12-03, history = 11-26…12-02, and the deliveries report for that range counts the sample week.
  - `test_reports_flag_sample_history`: the deliveries report on the sandbox → `includes_sample is True`; on a normal workspace → False.
  - `test_switch_to_driver_shows_morning_run`: switch → `/workspaces/{id}/my-routes` lists one in-progress route with 2 of 6 stops done and `sample is True`; switch back → owner again.
  - `test_switch_refused_for_real_user` → 403.
  - `test_demo_rate_limited_per_ip`: the 4th start from the same IP within the hour → 429.
  - `test_demo_busy_at_cap`: `demo_max_live=1`, two starts → the second gets 503 `DEMO_BUSY`.
  - `test_demo_preparing_while_template_incomplete`: the template row exists with `demo_ready_at=None` → 503 `DEMO_PREPARING`, `details.retry_after_s == 10`.
  - `test_purge_removes_expired_only`: two sandboxes, one expired → `purge_expired` returns 1; its workspace and guests are gone; the other and the template remain.
  - `test_purged_guest_session_is_401`: start, purge with `now` + 8 d, then `/auth/me` with the old cookies → 401.
  - `test_demo_health_ok`: 200 `{"status":"ok"}` without auth.
  - `test_visitor_optimize_runs_solver`: in a sandbox, select today's deliveries plus 3 vehicles, submit, run the job → completed with routes.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement clone (an explicit table order and id maps; prefer `insert().values([...])` batches over per-row ORM), the purge, the endpoints, the limiter, the config, and the worker purge tick (at most once per 3600 s). Add `includes_sample` (exists optimized stops with `source='sample'` in the counted plans) and the `sample` flags. Regenerate frontend types.
- [ ] **Step 4:** Run `test_demo.py` and the full backend suite. ruff and mypy must be clean.
- [ ] **Step 5:** Commit `feat: one-click demo sandboxes with purge`.

### Task 6: Demo frontend

**Files:**
- Create:
  - `frontend/src/features/demo/api.ts`
  - `frontend/src/features/demo/DemoStartPage.tsx`
  - `frontend/src/features/demo/DemoBanner.tsx`
  - `frontend/src/features/demo/SampleBadge.tsx`
  - `frontend/src/features/demo/demo.test.tsx`
- Modify:
  - `frontend/src/router.tsx` (public `/demo` route, lazy)
  - the login page in `frontend/src/features/auth/pages/` ("Try the demo" link to `/demo`)
  - `frontend/src/layouts/AppShell.tsx` (banner when `workspace.demo_expires_at`)
  - `frontend/src/features/reports/Sections.tsx` and `frontend/src/features/dashboard/LastWeek.tsx` (badge when `includes_sample`)
  - the planner plan header and driver route card (chip when `sample`)
  - UI that guests can't use (create workspace, invite, members, rename/delete), hidden when `user.is_guest`
  - the 401 handling (when the last user was a guest, the redirect to `/login` carries `?expired=demo` and shows "Your demo expired. Start a new one.")

**Interfaces:**
- Consumes: Task 5 endpoints and fields (`DemoStartOut`, `includes_sample`, `sample`, `is_guest`, `demo_expires_at`).
- Produces: `useStartDemo()`, `useSwitchDemoUser()`, and `waitForBackend(signal, onTick) -> Promise<void>`, which polls `GET /api/v1/demo/health` (Task 5) every 3 s and gives up after 180 s.

- [ ] **Step 1: Failing tests** in `demo.test.tsx` (MSW):
  - "wakes the server then starts the demo": health returns 502 `BACKEND_UNREACHABLE` twice, then 200 → the text "Waking the demo server…" is visible, then the app navigates to `/w/{id}/overview`.
  - "posts once under StrictMode": the start handler is called exactly once.
  - "shows preparing while the template builds": `DEMO_PREPARING` then 201 → "Preparing the demo company…" then navigation.
  - "busy and give-up states": `DEMO_BUSY` → "The demo is busy right now. Try again in a few minutes." with a Retry button; health failing past the timeout (fake timers) → "The demo server didn't wake up." with Retry.
  - "banner and switch": on a workspace with `demo_expires_at` → the banner text from Global Constraints with the formatted date; clicking "Switch to driver" calls switch and lands on `/w/{id}/my-route`; the driver banner shows "Viewing as driver · Switch back".
  - "sample badges": a reports deliveries fixture with `includes_sample: true` → "Includes sample history" is visible in the Deliveries section and the Last 7 days card; false → absent.
  - "guest hides account actions": with `is_guest`, there is no "Create workspace" or "Invite" control.
  - "expired demo": an `?expired=demo` login → the message is visible.
  - The login page shows a "Try the demo" link to `/demo`.
- [ ] **Step 2:** `npm test -- demo`. Expected: FAIL.
- [ ] **Step 3:** Implement. Use one `useRef` guard plus mutation state for the single start. The banner is sticky under TopNav and uses the brand-neutral `bg-muted`. The SampleBadge is a `Badge` with tooltip text "Outcomes before today were generated for the demo; routes were optimized by OR-Tools."
- [ ] **Step 4:** `npm test`, `npm run typecheck`, and the lint command from Task 1. All clean.
- [ ] **Step 5:** Commit `feat(frontend): one-click demo, wake screen and sample labels`.

### Task 7: E2E in CI, demo E2E, bundle budget

**Files:**
- Create:
  - `frontend/e2e/demo.spec.ts`
  - `frontend/scripts/check-bundle.mjs`
  - `frontend/e2e/screenshots.spec.ts`
- Modify:
  - `.github/workflows/frontend-ci.yml` (bundle check after build; new `e2e` job)
  - `frontend/package.json` (`"check:bundle": "node scripts/check-bundle.mjs"`, `"smoke:live": "playwright test e2e/demo.spec.ts --config playwright.live.config.ts"`)
  - Create `frontend/playwright.live.config.ts` (baseURL from `SMOKE_BASE_URL`, no webServer, no globalSetup, 4-minute timeout)

**Interfaces:**
- Consumes: Task 6 UI copy.
- `check-bundle.mjs` reads `dist/index.html`, collects the entry script plus its `modulepreload` chunks, gzips each, excludes any chunk whose name contains `maplibre`, prints a table, and exits 1 if the total exceeds 250 × 1024 bytes.

- [ ] **Step 1:** Write `demo.spec.ts`:
  - `/demo` → Overview with the banner;
  - Planner → select all of today → Optimize → the "Optimization result" region is visible;
  - Reports → "Includes sample history";
  - Switch to driver → the morning-run route is visible with the sample chip;
  - Switch back.

  Write `screenshots.spec.ts`, which captures Overview, Planner with result, Reports, and the driver phone view, in light and dark, to `docs/screenshots/*.png`. It is skipped unless `SCREENSHOTS=1`.
- [ ] **Step 2:** Run `docker compose up -d --build backend`, then `npx playwright test demo`. Expected: PASS. The template builds on backend start; the spec waits through `DEMO_PREPARING`. Then run `npm run build && npm run check:bundle`. If it is over budget, lazy-load the heaviest entry-imported modules (check which route pages and libraries are in the entry chunk) until it is under budget, and record the final number.
- [ ] **Step 3:** CI `e2e` job:
  - ubuntu, `docker compose up -d --build`, wait for `localhost:8000/readyz`;
  - `npm ci`, `npx playwright install --with-deps chromium`, `npx playwright test` with env `REGISTRATIONS_PER_MIN` already set by compose;
  - upload `test-results` on failure.

  Add `npm run check:bundle` after Build in the test job.
- [ ] **Step 4:** Run the full local E2E suite (12+ specs pass) and `SCREENSHOTS=1 npx playwright test screenshots`. Check that the PNGs exist and look right; read two of them.
- [ ] **Step 5:** Commit `test: demo end to end, E2E in CI, bundle budget`.

### Task 8: Security review

**Files:**
- Create: `docs/security.md`
- Modify: whatever the review's Critical and Important findings touch, each with a regression test

- [ ] **Step 1:** Run `cd backend && uvx pip-audit` and `cd frontend && npm audit --omit=dev`. Record the results.
- [ ] **Step 2:** Dispatch a fresh reviewer (most capable model) with this checklist. It reports findings with severity and file:line:
  - auth, refresh rotation and cookies (flags, SameSite, path);
  - CSRF on every unsafe method, including `/demo` and `/demo/switch`;
  - proxy trust (`TRUST_PROXY`, `PROXY_SECRET`, header overwrite);
  - rate limits;
  - workspace scoping on every route, including the template;
  - guest guards;
  - the demo endpoints (enumeration, cap, purge races);
  - the CSV import;
  - geocode and routing input limits;
  - secrets in logs;
  - Pages `_headers` (add a CSP that allows OpenFreeMap tiles and fonts);
  - Docker non-root;
  - dependency audit results.
- [ ] **Step 3:** For each Critical or Important finding: write a failing test, fix, then green. Minor findings go to `docs/security.md` under "Accepted / later".
- [ ] **Step 4:** Write `docs/security.md`: the threat model in a few lines, the controls with file pointers, the audit output summary, the findings with fixes, and accepted risks. Run the full backend, frontend and E2E suites.
- [ ] **Step 5:** Commit `security: review findings fixed; docs/security.md`.

### Task 9: Architecture docs, README, measured numbers

**Files:**
- Create: `docs/architecture.md`
- Modify: `README.md`, `docs/deploy.md` (demo section)

- [ ] **Step 1:** Measure one sandbox's size locally:

  ```sql
  SELECT sum(pg_column_size(t.*)) FROM <each tenant table> t WHERE workspace_id = :id
  ```

  Sum it and confirm that `100 × size` is under 40% of 0.5 GB. If not, lower `demo_max_live` in config and the spec, and record why.
- [ ] **Step 2:** Write `docs/architecture.md` with Mermaid:
  - (a) the system: browser → Pages (static + Function) → Render (API + worker process) → Neon; ORS, Nominatim, OpenFreeMap;
  - (b) the optimization job sequence: submit → queue → worker claim → matrix (cache) → OR-Tools → directions (cache) → result → notification;
  - (c) the demo flow: `/demo` → wake → clone → session;
  - (d) the ERD of the core tables, with columns abbreviated.
- [ ] **Step 3:** Rewrite the README top for a recruiter:
  - title, one-line pitch, and a **Live demo** link (`https://routewise-6ot.pages.dev/demo`) with the wake note;
  - the screenshot gallery from `docs/screenshots`;
  - "What's real" (OR-Tools, ORS roads, recorded outcomes) versus "What's estimated or sample" (costs, ETAs, the demo history);
  - the stack, an architecture link, the bundle size, the benchmark, the sandbox size, and free-tier limits.

  Keep the existing detailed sections below. Update the test counts from real runs.
- [ ] **Step 4:** Run the full backend, frontend, E2E and bundle check. Verify the README links resolve (`docs/...` paths exist).
- [ ] **Step 5:** Commit `docs: architecture diagrams, recruiter README, measured limits`.
