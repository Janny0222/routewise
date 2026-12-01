# RouteWise

**Smarter routes. Better deliveries.** A fleet and route-optimization SaaS built with FastAPI, PostgreSQL, Google OR-Tools, React and MapLibre.

> Status: **Phase 3 — Frontend foundation.** Auth, workspaces, roles and tenant isolation work end to end in the web app. Fleet, deliveries, maps and route optimization arrive in the next phases. See the [Phase 1 architecture](docs/phase-1/routewise-phase-1-architecture.md) and the [design prototype](docs/phase-1/design-prototype.html).

## What works today

- Cookie-based auth: register, login, logout, `/me`, forgot/reset password
  - Short-lived JWT access cookie (HttpOnly), rotating refresh token stored hashed, reuse detection that revokes the whole session family
  - Double-submit CSRF protection, Argon2id password hashing, login/register/reset rate limits
  - Password reset ends every existing session immediately
- Workspaces with settings (fuel price, driver cost, solver time limit), soft delete
- Members, invitations and five roles (owner, admin, dispatcher, driver, viewer) with a permission matrix
- Strict tenant isolation: non-members get `404` for anything in another workspace
- Activity log for workspace and membership changes
- One error envelope everywhere: `{"error": {"code", "message", "details", "request_id"}}`
- 90 automated tests against a real Postgres, Alembic migrations, ruff + mypy (strict), Docker image, GitHub Actions CI

## Run it locally

Prerequisites: [uv](https://docs.astral.sh/uv/) and Docker.

```bash
# 1. Start Postgres (host port 55432, so it won't clash with a local Postgres)
docker compose up -d db

# 2. Backend
cd backend
cp ../.env.example .env          # then set JWT_SECRET to a long random string
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

Open http://localhost:8000/docs for Swagger.

> **Windows:** psycopg's async driver can't use Windows' default event loop. Add `--loop asyncio:SelectorEventLoop` to the uvicorn command, otherwise `/readyz` reports the database as down.

Or run everything in containers:

```bash
docker compose up --build
```

## Frontend

React 19 + TypeScript + Vite, Tailwind CSS v4 with shadcn/ui, TanStack Query, React Router. The dev server proxies `/api` to the backend on `:8000`, so the browser only talks to `localhost:5173` and auth cookies stay first-party (production does the same through a Cloudflare Pages Function).

```bash
docker compose up -d     # Postgres + API
cd frontend
npm install
npm run dev              # http://localhost:5173
```

| Command | What it does |
|---|---|
| `npm test` | Unit and component tests (Vitest + Testing Library + MSW) |
| `npm run e2e` | End-to-end smoke tests in Chromium against the running API (`npx playwright install chromium` once) |
| `npm run typecheck` / `npm run lint` | TypeScript and oxlint |
| `npm run gen:api` | Regenerate API types from the backend's OpenAPI schema (CI fails if they're stale) |

What works in the UI today: sign up, sign in, forgot/reset password, onboarding, workspace switching (top bar and `Ctrl/⌘ K`), light/dark mode, workspace settings and cost settings, members and roles, invitations with shareable links, and an Overview that only shows real data. Planner, Deliveries, Fleet and Reports say what they'll do and show no sample data.

## Tests and checks

```bash
cd backend
uv run pytest          # needs the compose db running (uses the routewise_test database)
uv run ruff check . && uv run ruff format --check .
uv run mypy
```

Tests run each case inside a transaction that is rolled back, against a schema built by the real Alembic migrations.

## Project layout

```
backend/
  app/
    api/          # FastAPI routers (thin) and shared dependencies (auth, tenant guard)
    core/         # config, security, cookies, CSRF, errors, logging, rate limiting
    db/           # SQLAlchemy base and session
    models/       # ORM models
    repositories/ # queries
    schemas/      # Pydantic request/response models
    services/     # business logic and transactions
  migrations/     # Alembic
  tests/
docs/
  phase-1/        # architecture spec and design prototype
```

## Free-tier notes

Designed for zero-cost hosting (Cloudflare Pages, Render free, Neon free). For Neon, use the **pooled** connection string with `postgresql+psycopg://` and set `DB_DISABLE_PREPARED=true`. Email is not sent in the MVP: in development, reset and invitation links print to the console.
