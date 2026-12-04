# RouteWise security

What protects a free-tier, multi-tenant app with a public one-click demo, and what is
knowingly left open. Paths are relative to the repo root.

## Threat model

| Asset | Who might go after it | What we care about |
|---|---|---|
| Tenant data (deliveries, addresses, routes) | Other signed-in users, demo visitors | No reads or writes across workspaces |
| Sessions | Hostile web pages, token thieves | No CSRF, no session swap, short-lived access tokens |
| The demo | Bots, a hostile page driving visitors' browsers | One visitor can't make the demo unusable for the next recruiter |
| Shared free quotas (ORS, Nominatim, Neon 0.5 GB, one worker) | Any user, guests above all | No single workspace can drain what every tenant shares |
| The ORS API key | Anyone | Never leaves the backend (Render env only) |

Out of scope: a compromised Cloudflare/Render/Neon account, and volumetric DDoS (left to
Cloudflare's edge).

## Controls

**Authentication** (`backend/app/services/auth.py`, `backend/app/api/deps.py`)
- Argon2id, run off the event loop with a concurrency cap; unknown emails and guests
  still burn a dummy hash, so timing doesn't reveal accounts.
- JWT access tokens: HS256 pinned, `sub`/`exp`/`type`/`ver` required, 15 minutes;
  `session_version` checked on every request and bumped on password reset.
- Refresh tokens: 256-bit opaque, stored as SHA-256, rotated, row-locked; reuse outside a
  30 s grace window revokes the whole family.
- Cookies are host-only and Secure: access `HttpOnly; SameSite=Lax; Path=/api`, refresh
  `HttpOnly; SameSite=Strict; Path=/api/v1/auth`, CSRF readable by JS.

**CSRF** (`backend/app/core/csrf.py`, `backend/app/api/v1/demo.py`)
- Double-submit token (constant-time compare) on every unsafe request that carries a
  session cookie.
- `POST /demo` has no session yet, so it requires a same-site request instead:
  `Sec-Fetch-Site: same-origin`, or `Origin` equal to `FRONTEND_URL` when that header is
  missing. A hostile page can't create sandboxes from its visitors' browsers or swap their
  session for a guest one.

**Tenant isolation** (`backend/app/api/deps.py`, `backend/app/repositories/workspaces.py`)
- Every `/workspaces/{id}` route resolves membership first; non-members get 404, never 403.
- Services filter on `workspace_id`, and cross-references (plan deliveries, vehicles,
  drivers, a driver's linked user) are re-checked inside the workspace. Composite foreign
  keys keep references inside one workspace at the database level.
- The demo template is hidden from every listing and lookup; its only member is a guest
  with no password and no sessions. Sandboxes are clones with every id remapped.

**Guests** (`NoGuest` in `backend/app/api/deps.py`)
- Guests can't sign in with a password, reset one, create, rename or delete workspaces,
  or invite, change or remove members. They can use everything inside their own sandbox.
- `/demo/switch` only moves between the guest owner and guest driver of the caller's own
  sandbox.

**Proxy trust** (`frontend/functions/api/[[path]].ts`, `backend/app/core/rate_limit.py`)
- The Pages Function overwrites `x-routewise-client-ip` (from `cf-connecting-ip`) and
  `x-proxy-secret`. The backend trusts the IP header only when `TRUST_PROXY` is on and
  the secret matches; it never reads `X-Forwarded-For`.
- IPv6 clients are keyed by their /64, so one home connection is one bucket.

**Rate limits** (`backend/app/main.py`, `backend/app/core/rate_limit.py`)
- Login 10/min per IP and email, register 5/min per IP, forgot-password 5 per 15 min per
  IP, geocode 60/min per workspace.
- Demo: 3 new sandboxes per IP per hour and 30 per hour for everyone together. Waiting for
  the template doesn't count against a visitor.

**Shared quotas** (`backend/app/services/quotas.py`, `routing.py`, `geocoding.py`,
`optimization_jobs.py`)
- Daily provider budgets per workspace; demo sandboxes get small shares (10 matrix,
  40 directions, 20 geocodes), so a few sandboxes can't exhaust the global budget.
- Row caps on create and CSV import: sandboxes 300 deliveries, 40 plans, 20 vehicles,
  20 drivers, 10 warehouses, counting every row ever written. Real workspaces 5000 open
  deliveries, 2000 plans in the last 30 days, 200 vehicles, 200 drivers, 50 depots,
  counting only what is live, so a tenant's history never locks them out. Over the cap
  the API returns 409 `WORKSPACE_LIMIT_REACHED`.
- Optimization runs (each adds routes, stops and geometry): 60 per sandbox, cloned runs
  included, and 200 per day for a real workspace.
- One queued or running optimization per workspace (409 `JOB_ACTIVE`), and sandboxes
  solve in at most 5 s, so nobody can hold the single worker's queue.
- Owner ⇄ driver switches in a sandbox: 60 per hour (each one writes a session row).
- At most 100 live sandboxes (about 21 MB of rows). At the cap the oldest sandbox is
  recycled instead of refusing new visitors; creation is serialized with a Postgres
  advisory lock. Sandboxes expire after 7 days and are purged hourly with their guests.

**Uploads** (`backend/app/services/csv_import.py`): 1 MB, 500 rows, UTF-8 only, the csv
module's field limit; malformed files are a 422. There is no CSV export, so no formula
injection.

**Browser headers** (`frontend/public/_headers`)
- Strict CSP: scripts only from the site itself plus one hashed inline script (the theme
  bootstrap); the only outside host is `tiles.openfreemap.org`, for map data and images
  (`connect-src`, `img-src`); fonts come from the site or `data:`; `object-src 'none'`,
  `frame-ancestors 'none'`, `base-uri 'self'`, `form-action 'self'`. Checked in the
  browser: the overview, planner map and driver map load with no violations. Inline styles
  are allowed (`style-src 'self' 'unsafe-inline'`) because MapLibre and the UI kit set them.
- `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`,
  `X-Frame-Options: DENY`, `Permissions-Policy` (camera, microphone, geolocation, payment,
  usb off), `Cross-Origin-Opener-Policy: same-origin`, HSTS.

**Secrets**: the ORS key and `JWT_SECRET` live only in Render's environment; `.env` files
are git-ignored; production runs with `ENABLE_DOCS=false` and no CORS (same origin).

## Dependency audit (2026-12-04)

- Backend: `uv run pip-audit` found no known vulnerabilities.
- Frontend: `npm audit --omit=dev` found 0 vulnerabilities.

## Review findings (Phase 8)

A read-only review of the branch found no Critical issues. Fixed:

| # | Finding | Fix |
|---|---|---|
| F1 | 100-sandbox cap easy to fill, then "busy" for 7 days | Recycle the oldest sandbox at the cap; global 30/hour; IPv6 keyed by /64 |
| F2 | Any site could `POST /demo` from its visitors' browsers (sandbox spam, session swap) | Same-site check on `POST /demo` |
| F3 | A few sandboxes could drain the shared ORS/Nominatim budgets | Small per-sandbox shares |
| F4 | Unlimited writes could fill the free database | Per-workspace row caps on create and import |
| F5 | One workspace could hold up the optimization queue | One active job per workspace; 5 s solves in sandboxes |
| F6 | Waiting for the template used up the visitor's demo limit | Template check before the rate limits |
| F7 | Concurrent requests could overshoot the sandbox cap | Advisory lock around count and create |
| F8 | `/demo/switch` called a logout that could never see the refresh cookie | Dead call removed; the old guest session is purged with the sandbox |

## Accepted for now

- **Direct backend access** (F9): the Render URL answers without the proxy. Limits fail
  safe (all direct callers share one bucket); a proxy-secret gate would close it.
- **Invitation token in the URL path** (F10): it reaches access logs. Move it to the body
  or redact paths in logs.
- **API responses carry no browser headers** (F11): `_headers` doesn't apply to Pages
  Function responses. JSON responses aren't rendered, but `nosniff` and `no-store` belong
  in the proxy or a backend middleware.
- **Logout CSRF**: a hostile page can sign a user out. Annoying, not harmful.
- **No per-user write rate limit**: row and run caps bound what a workspace can store;
  tables outside them (status history, activity log, notifications) grow only with
  actions on capped rows. A general unsafe-request limit would bound the rate.
- **Hardening notes** (F12): `__Host-` cookie prefix, access tokens valid up to 15 min after
  logout, 30 s refresh-reuse grace, in-memory limiters that reset when the free instance
  sleeps, Docker base image not pinned by digest. All known trade-offs.
