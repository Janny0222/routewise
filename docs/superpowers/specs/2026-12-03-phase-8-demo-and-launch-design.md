# Phase 8 — One-click demo, hardening & launch

Status: draft for approval · 2026-12-03 · master spec: `docs/phase-1/routewise-phase-1-architecture.md` (Phase 8 row, decision 6, §J)

## Intent

RouteWise is a portfolio project. It is live at https://routewise-6ot.pages.dev, with the API on Render free and the database on Neon free. The person who matters most is a **recruiter who clicks a link in the owner's portfolio**. In about two minutes, with no sign-up, they should:

- land in a working fleet company;
- press **Optimize** and see real OR-Tools routes on real roads;
- see that the app has depth: dispatch, a driver view, reports, and usage.

Phase 8 also finishes the launch items from the master spec:

- CI that is green and covers E2E;
- a security review;
- a performance budget;
- a live smoke test;
- diagrams, screenshots and a final README.

## Goals

1. **One-click demo.** Opening `/demo` (and pressing "Try the demo" on the sign-in page) creates a private **sandbox copy of MetroSwift Logistics** for this visitor and signs them in as its owner. There is no form and no email.
2. **Wake screen.** If the Render backend is asleep, the visitor sees "Waking the demo server…" with progress, and the app continues by itself once `/healthz` answers. It never shows a raw error.
3. **The sandbox is full on arrival:**
   - depot, vehicles, drivers, and about 25 pending deliveries for today, ready to optimize;
   - **a sample past week**: published plans whose routes are **real solver output**, with delivered and failed outcomes that are **sample records**, labelled as such wherever they appear.
4. **The visitor can do everything an owner can:**
   - optimize, publish, reassign, record outcomes, and view reports and usage;
   - **switch to the driver view** of a linked sample driver, to see the phone flow.
5. **Sandboxes expire 7 days after creation** and are purged automatically. Creating them is rate-limited so the free database can't be filled.
6. **Hardening and launch:**
   - CI green, with the E2E suite in CI;
   - a written security review with fixes;
   - initial JS ≤ 250 KB gzipped (map excluded), enforced in CI;
   - a live smoke test script;
   - ERD and architecture diagrams;
   - light and dark screenshots;
   - a README written for a recruiter;
   - the free-tier limitations documented.

## Non-goals

- Turning a guest into a real account.
- Email of any kind (this stays the Phase 1 decision 5).
- A marketing landing page. The sign-in page plus `/demo` is the entry point.
- Paid hosting or keep-alive pinging services. Waking from sleep is accepted and handled with the wake screen.
- Multi-depot demos, live traffic, or GPS.

## Anti-goals (failure even if it "works")

- **Anything that passes for real data without a label.** Sample history must say "Sample history" in reports, the Overview and the route views. The demo banner must say "Demo workspace: sample company".
- **Fake optimization.** Every route shown, including the sample week, comes from OR-Tools on the configured router. A visitor's Optimize runs the real solver.
- **One visitor seeing or changing another visitor's data.** There are no shared demo logins.
- **The demo using up provider quotas.** Seed coordinates are pre-geocoded, so there are no Nominatim calls. Stops are identical across sandboxes, so ORS matrix results come from the pair cache, and directions results come from a new directions cache (see Settled #6).
- **The demo leaking into real accounts.** Guests can't invite real emails, can't change email or password, and can't be listed by another workspace.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Per-visitor sandbox: a guest user plus a cloned MetroSwift workspace, purged after 7 days | Most work (guest sessions, cloning, purge), but the visitor can press Optimize and Publish safely |
| B | One shared read-only demo login | Fastest, but the visitor can't Optimize or Publish (the best part); without read-only mode, anyone can vandalize it |
| C | Browser-only demo with mocked API | Instant, no wake wait, but the optimization is fake, which breaks the owner's core rule. Dropped. |

The owner picked **A**. For sample history, the owner picked **"sample past week, clearly labelled"** over "empty reports until the visitor acts".

## Design

### Demo template (built once, cloned per visitor)

- **The seed is code.** `app/demo/seed.py` holds MetroSwift Logistics:
  - name "MetroSwift Logistics (Demo)", Asia/Manila, PHP;
  - depot "MetroSwift Pasig";
  - 5 vehicles with mixed capacity and fuel figures;
  - 5 drivers;
  - about 25 deliveries spread across Metro Manila, with real-looking addresses and **fixed lat/lng**, weights, and a few delivery windows;
  - **7 past days** of 10–20 stops each.

  Coordinates are fixed in code, so no geocoding happens at runtime.
- **A template workspace lives in the database.** It is marked `demo_template` with a `DEMO_SEED_VERSION` constant. It is built when no template exists for the current seed version.
- **How the template is built:** for each past day it creates a plan, runs the **real optimization job path** (`run_one_job` with the configured router), and publishes it. It then writes sample outcomes to the published stops: mostly delivered, a few failed with realistic reasons. Every sample stop status carries a `sample` marker (see Labelling).
- **When it is built:** by the worker, at startup and on its loop, when the template is missing or outdated. It runs as a normal background task, so a deploy doesn't block. Building can take a few minutes on 0.1 CPU. If a visitor arrives first, `/demo` waits on the wake screen until the template is ready.
- **No shell needed.** Render free has no shell or one-off jobs, so the template must build itself. A management command also exists for local use.

### Cloning a sandbox

- `POST /api/v1/demo` (no auth, rate-limited per client IP, 3 per hour, using the existing proxy-trusted IP) does all of the following in one transaction:
  - creates a **guest user**: `is_guest = true`, email `guest-<uuid>@demo.routewise.invalid`, an unusable password hash, and the name "Demo visitor";
  - creates a **guest driver user** for the "Switch to driver" button;
  - copies the template's rows into a new workspace with fresh ids, remapping foreign keys. This covers the workspace, settings, warehouses, vehicles, drivers, deliveries, plans, jobs, routes, stops, unassigned rows, and status history;
  - **shifts every date** so the sample week ends yesterday and today's deliveries are dated today in the workspace time zone;
  - sets `workspaces.demo_expires_at = now + 7 days`;
  - issues a normal session (the existing cookie path) for the guest owner and returns `MeOut` plus the workspace id.
- If no template exists yet, the response is `503 DEMO_PREPARING` with `retry_after_s`. The wake screen keeps polling.

### Sessions and guest limits

- A guest is a normal user for auth purposes: same tokens and cookies, same roles.
- Guards on guests: password change, password reset, and email-based flows return `403 GUEST_NOT_ALLOWED`. Invitations from a guest workspace are disabled.
- **Switch to driver:** `POST /api/v1/demo/switch` swaps the session between the sandbox's guest owner and its guest driver. It is allowed only for guests of the same sandbox. The demo banner shows "Viewing as driver · Switch back".

### Purge

- The worker loop runs a purge at most once per hour.
- It deletes workspaces whose `demo_expires_at` has passed (rows cascade), then guest users who have no remaining membership.
- The template is never purged. It is replaced when the seed version changes.

### Labelling (the no-fake rule)

- `delivery_status_history` (or the stop record) gains a `source` field with the values `driver | sample`.
- **Reports:** if any counted record is a sample, the Deliveries section shows a "Includes sample history" badge with a tooltip: "Outcomes before today were generated for the demo; routes were optimized by OR-Tools."
- **Overview "Last 7 days":** the same badge.
- **Route and plan views:** past demo plans show the "Sample history" chip.
- **Demo banner** (every page in a demo workspace): "Demo workspace: MetroSwift is a sample company. Resets <date>." It includes the Switch to driver control.

### Wake screen (frontend)

- The `/demo` route, and the "Try the demo" button on `/login`:
  1. ping `/api/v1/…/healthz` through the proxy, with a timeout;
  2. while the backend is asleep or the proxy returns `BACKEND_UNREACHABLE`, show "Waking the demo server… (free hosting sleeps when idle, this takes up to a minute)" with an elapsed timer;
  3. then `POST /demo`, and on `DEMO_PREPARING` show "Preparing the demo company…";
  4. finally navigate to the sandbox Overview.
- After about 3 minutes it gives up with a retry button.

### Hardening and launch

- **CI:**
  - fix the two oxlint warnings that fail `--deny-warnings` (`reports/parts.tsx`, `settings/UsageTab.tsx`);
  - add an **E2E job** (compose Postgres + the API image + `vite preview` or the dev server; Playwright Chromium);
  - add a **bundle-budget check** (initial JS ≤ 250 KB gz, map chunk excluded).
- **Security review:** a reviewer pass over auth, cookies, CSRF, the proxy trust, rate limits, workspace scoping, guest/demo endpoints, headers, and dependency audit (`pip-audit`, `npm audit --omit=dev`). Findings and fixes go in `docs/security.md`. Critical and Important findings are fixed in this phase.
- **Performance:** measure the build, then lazy-load whatever pushes initial JS over budget. Record the numbers in the README.
- **Live smoke test:** `npm run smoke:live` runs one Playwright spec against `SMOKE_BASE_URL`. It opens `/demo`, waits through wake, optimizes, and checks the routes and reports badge. It is run manually, not in CI, so CI doesn't wake the server or use ORS quota.
- **Docs:**
  - `docs/architecture.md` with Mermaid diagrams: the system diagram (Pages → Function → Render → Neon, ORS, Nominatim, OpenFreeMap), the optimization job flow, and the ERD;
  - README rewritten for a recruiter: a demo link at the top, a screenshot gallery (light and dark, desktop and phone, captured by an E2E spec), stack, what's real versus estimated, free-tier limits, and how to run locally.

## Constraints

- Free-first: no new paid services, accounts or keys. **No new accounts or keys are needed for this phase.**
- Render free: 512 MB, about 0.1 CPU, sleeps after 15 minutes, no shell. Neon free storage is small (0.5–1 GB depending on plan generation).
  - Size is dominated by route polylines (see Settled #3). **My call:** a global cap of 100 live sandboxes. Past the cap, `/demo` answers "Demo is busy, try later".
- Existing rules hold: optimization goes only through OR-Tools; the ORS key stays server-side; nothing is presented as measured or real when it is planned or sample.

## Calls I made (correct any)

- `/demo` as the shareable link for the portfolio, plus a button on `/login`.
- 3 demos per IP per hour, a 7-day expiry, and a 100 live-sandbox cap.
- "Switch to driver" uses a second guest user rather than impersonation.
- The template is built by the worker at runtime, because Render has no shell.
- A `source = sample` marker on status records drives the labels, rather than labelling whole workspaces.
- The live smoke test is manual, not in CI.

## Settled in the builder check

A reviewer read this design as its builder and checked it against the code. These answers override anything above that conflicts with them.

1. **Where the sample marker lives.** It goes on `route_stops.source` (`driver | sample`), because reports count `RouteStop` rows. Each badge is driven by the same rows it labels, so the counts and the badge can never disagree.
2. **Driver view on arrival.** Today in the sandbox includes one already published plan, "Morning run". It is solved by OR-Tools when the template is built, assigned to the guest driver, and in progress with a couple of stops done (`source = sample`). The 25 pending deliveries stay unplanned for the visitor to optimize. "Switch to driver" therefore shows a live route immediately.
3. **Storage.** Road polylines dominate size, roughly tens of KB each. Two measures keep it down:
   - Sample-week **baseline** routes keep their figures but store no geometry. Only the optimized routes are drawn.
   - The live-sandbox cap drops to **100**.

   The builder measures one sandbox's real size, records it in the README, and keeps cap × size under 40% of Neon's storage.
4. **Template build vs. visitors.** The template builder runs its own optimization jobs directly through the job processing path, not through the shared queue. A visitor's Optimize never waits behind it. A build is triggered from the worker loop's idle tick and runs as one task at a time.
5. **What guests can do.** Guests can't create, delete or rename workspaces, can't invite, can't change members, and can't use forgot or reset password. Each of these returns `403 GUEST_NOT_ALLOWED`. The guards apply only to flows that exist: there is no password-change or email-change endpoint.
6. **Directions results are cached.** Until now only matrix pairs were cached, so every Optimize spent about 5 ORS directions calls out of 1000 a day globally. A **directions cache** keyed by profile and the exact waypoint sequence (30-day TTL, like the pair cache) is added. It helps every workspace, not only the demo. Directions calls stay inside the existing budgets.
7. **Publishing past plans.** The template builder writes sample-week plans as published directly, because `dispatch.publish` refuses dates before yesterday. Visitors keep the normal publish rules.
8. **Date shifting.** Cloning shifts **every** date and timestamp column by the same offset. That covers `plan_date`, delivery windows, `created_at`/`updated_at`, job timestamps, `completed_at`, history timestamps and published timestamps, so reports, on-time results and "runs started in period" stay consistent.
9. **What gets cloned.** Cloned tables: workspace, settings, members, warehouses, vehicles, drivers, deliveries, delivery status history, route plans, `route_plan_deliveries`, `route_plan_vehicles`, optimization jobs, optimized routes, route stops, and unassigned deliveries. Activity logs and notifications start empty. API usage belongs to the template, so it is not copied. A test asserts that no cloned row references a template id.
10. **Template owner.** A non-login system guest, "MetroSwift template", owns the template and is the actor for template jobs and sample outcomes. Sandbox rows are re-pointed to the visitor's guest owner, or to the guest driver for driver actions.

## Left to the builder

- Exact MetroSwift addresses and coordinates. They must be real Metro Manila streets, on land, and within the depot's reach.
- Exact clone mechanics, either ORM copies or `INSERT … SELECT` with id maps. Either way it needs one transaction and a test that no row points into the template.
- Tooltip wording, as long as it carries the meaning above.
- How the E2E job starts the stack in CI.
