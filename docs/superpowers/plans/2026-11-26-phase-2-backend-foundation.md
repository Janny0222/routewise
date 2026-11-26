# Phase 2 — Backend Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A running FastAPI backend with Postgres, migrations, secure cookie-based auth, workspaces with role-based access and strict tenant isolation, tested and runnable via Docker Compose and CI.

**Architecture:** Layered FastAPI app (`api → services → repositories → models`) using async SQLAlchemy 2 on psycopg 3. Auth uses a short-lived JWT access cookie plus a rotating opaque refresh token stored hashed in the DB, with double-submit CSRF. Every tenant route lives under `/api/v1/workspaces/{workspace_id}` and is guarded by one dependency that returns 404 to non-members.

**Tech Stack:** Python 3.12 (uv-managed), FastAPI 0.165, Starlette 1.10, Pydantic 2.14 + pydantic-settings 2.16, SQLAlchemy 2.1 (asyncio), psycopg 3.3, Alembic 1.20, PyJWT 2.15, pwdlib[argon2] 0.4, structlog 26.1, uuid6, pytest 9 + pytest-asyncio 1.5, httpx 0.28, ruff, mypy. Postgres via `postgis/postgis:17-3.5`.

**Spec:** [docs/phase-1/routewise-phase-1-architecture.md](../../phase-1/routewise-phase-1-architecture.md) — sections C (backend), E (database), F (API conventions, roles, auth endpoints), K (approved decisions).

## Global Constraints

- Python ≥ 3.12; dependencies pinned by `uv.lock`; versions above are the floor.
- All IDs are UUIDv7 generated in the app (`uuid6.uuid7()`); all timestamps `timestamptz` UTC.
- Base path `/api/v1`; tenant resources under `/api/v1/workspaces/{workspace_id}/…`; non-members get **404**.
- Error envelope: `{"error": {"code", "message", "details", "request_id"}}`.
- Lists: `{"items", "page", "page_size", "total"}`, `page_size` max 100.
- Cookies: `access_token` (HttpOnly, Secure, SameSite=Lax, path `/api`), `refresh_token` (HttpOnly, Secure, SameSite=Strict, path `/api/v1/auth`), `csrf_token` (readable, Secure, SameSite=Lax, path `/`). `Secure` configurable via `COOKIE_SECURE` (default true).
- Access token TTL 15 min, refresh 14 days, password reset 30 min, invitation 7 days.
- Passwords: Argon2id via pwdlib; 10–128 chars; must not equal the email.
- Never log passwords, tokens, cookies or reset links outside `ENV=development`.
- No paid services. No Redis. Rate limiting is in-process (single instance).
- Roles: `owner`, `admin`, `dispatcher`, `driver`, `viewer` with the permission matrix in spec §F.

## Review Focus

1. Same email in different case registers twice → must be **409** (citext column + lowercase normalization). Test in Task 5.
2. A rotated-out refresh token is replayed (stolen) → whole token family revoked, both old and new fail. Test in Task 5.
3. A member of workspace A calls GET/PATCH/DELETE on workspace B, its settings or members → **404** everywhere, never 403. Test in Task 7/8.
4. Owner tries to demote/remove themselves, or an admin tries to touch the owner or grant admin → **409/403** with a clear code. Test in Task 8.
5. Password reset must kill existing sessions: old access cookie rejected immediately (`session_version` bump) and refresh family revoked. Test in Task 6.

---

## File Structure

```
.gitignore  .env.example  docker-compose.yml  README.md
.github/workflows/backend-ci.yml
docker/postgres-init/01-test-db.sql          # creates routewise_test
backend/
  pyproject.toml  uv.lock  Dockerfile  .dockerignore  alembic.ini
  migrations/env.py  migrations/script.py.mako  migrations/versions/0001_initial.py
  app/
    main.py                     # create_app(), lifespan, routers, middleware
    core/config.py              # Settings (pydantic-settings), get_settings()
    core/logging.py             # structlog setup, request-id middleware
    core/errors.py              # AppError + exception handlers
    core/security.py            # hash/verify password, JWT, random tokens, sha256
    core/rate_limit.py          # in-memory fixed-window limiter + dependency factory
    core/csrf.py                # CSRF middleware
    core/cookies.py             # set/clear auth cookies
    db/base.py                  # Base, uuid7 pk mixin, timestamps mixin
    db/session.py               # engine, sessionmaker, get_db()
    models/user.py              # User, RefreshToken, PasswordResetToken
    models/workspace.py         # Workspace, WorkspaceMember, WorkspaceInvitation, WorkspaceSettings
    models/activity.py          # ActivityLog
    models/__init__.py          # imports all models (Alembic autogenerate)
    permissions.py              # Role, Permission, ROLE_PERMISSIONS, assignable roles
    schemas/common.py  schemas/auth.py  schemas/workspace.py
    repositories/users.py  repositories/tokens.py  repositories/workspaces.py  repositories/activity.py
    services/auth.py  services/workspaces.py  services/members.py  services/mail.py
    api/deps.py                 # get_current_user, WorkspaceContext, get_workspace_context, require()
    api/v1/router.py  api/v1/health.py  api/v1/auth.py  api/v1/workspaces.py  api/v1/members.py  api/v1/invitations.py
  tests/
    conftest.py                 # settings override, migrated test DB, per-test savepoint session, client, helpers
    unit/test_security.py  unit/test_rate_limit.py  unit/test_permissions.py
    api/test_health.py  api/test_errors.py  api/test_auth.py  api/test_password_reset.py
    api/test_csrf.py  api/test_workspaces.py  api/test_members.py  api/test_tenant_isolation.py
```

---

### Task 1: Repository & toolchain scaffold

**Files:** Create `.gitignore`, `.env.example`, `docker-compose.yml` (db only), `docker/postgres-init/01-test-db.sql`, `backend/pyproject.toml`, `backend/app/main.py`, `backend/app/api/v1/health.py`, `backend/tests/api/test_health.py`, minimal `backend/tests/conftest.py`.

**Interfaces:**
- Produces: `create_app() -> FastAPI` in `app/main.py`; `GET /healthz → 200 {"status":"ok"}`.

- [ ] `git init -b main`; `.gitignore` covers `.venv`, `__pycache__`, `.env`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `node_modules`, `.remember/`, `.claude/settings.local.json`.
- [ ] `uv init` backend project (`routewise-backend`, Python 3.12, package `app`), add runtime + dev deps from Tech Stack; ruff (line 100, rules E,F,I,UP,B,S,ASYNC), mypy strict on `app`, pytest `asyncio_mode=auto`, `testpaths=["tests"]`.
- [ ] Compose `db`: `postgis/postgis:17-3.5`, port 5432, user/pass `routewise`, db `routewise`, healthcheck `pg_isready`, init script creating `routewise_test`.
- [ ] Test: `test_healthz_ok` → `GET /healthz` returns 200 and `{"status": "ok"}`. Run, see fail, implement, pass.
- [ ] Commit `chore: scaffold backend project and local postgres`.

### Task 2: Config, logging, request IDs, error envelope

**Files:** `app/core/config.py`, `app/core/logging.py`, `app/core/errors.py`; tests `tests/api/test_errors.py`.

**Interfaces:**
- `class Settings(BaseSettings)`: `env: Literal["development","test","production"]`, `database_url: str`, `db_disable_prepared: bool=False`, `jwt_secret: SecretStr` (min 32 chars), `access_token_ttl_min=15`, `refresh_token_ttl_days=14`, `password_reset_ttl_min=30`, `invitation_ttl_days=7`, `cookie_secure=True`, `cors_origins: list[str]=[]`, `trust_proxy=False`, `frontend_url="http://localhost:5173"`, `mail_provider: Literal["console","memory","disabled"]="console"`, `enable_docs=True`, `log_level="INFO"`, `log_json=False`. `get_settings() -> Settings` (lru_cache).
- `class AppError(Exception)`: `(status_code: int, code: str, message: str, details: dict | None = None)`; helpers `not_found(resource) `, `conflict(code,msg)`, `forbidden(code,msg)`, `unauthorized(code="NOT_AUTHENTICATED")`.
- `register_exception_handlers(app)`; `RequestIdMiddleware` (reads/echoes `X-Request-ID`, else uuid4 hex; binds to structlog contextvars).

- [ ] Tests: `test_unknown_route_uses_envelope` (404 → `error.code == "NOT_FOUND"`, has `request_id`); `test_validation_error_envelope` (422 → `VALIDATION_ERROR`, `details.errors` list); `test_request_id_echoed` (send `X-Request-ID: abc` → response header `abc`); `test_unhandled_error_is_500_without_leak` (test-only route raising `RuntimeError("secret")` → 500 `INTERNAL_ERROR`, body lacks "secret").
- [ ] Implement, pass, commit `feat: config, structured logging and error envelope`.

### Task 3: Database base, models, initial migration

**Files:** `app/db/base.py`, `app/db/session.py`, `app/models/*.py`, `alembic.ini`, `migrations/*`, `migrations/versions/0001_initial.py`; test fixture in `tests/conftest.py`.

**Interfaces:**
- `Base(DeclarativeBase)`; `UUIDPkMixin.id: Mapped[UUID]` default `uuid7`; `TimestampMixin.created_at/updated_at`.
- `get_db() -> AsyncIterator[AsyncSession]`; `engine` built from settings with `connect_args={"prepare_threshold": None}` when `db_disable_prepared`.
- Models per spec §E: `User(email citext unique, password_hash, full_name, session_version int=0, email_verified_at?)`, `RefreshToken(user_id, token_hash unique, family_id, expires_at, revoked_at?, replaced_by_id?, user_agent?, created_at)`, `PasswordResetToken(user_id, token_hash unique, expires_at, used_at?)`, `Workspace(name, slug unique, timezone="Asia/Manila", currency="PHP", distance_unit="km", created_by, deleted_at?)`, `WorkspaceMember(PK(workspace_id,user_id), role enum, joined_at)`, `WorkspaceInvitation(workspace_id, email citext, role, token_hash unique, invited_by, expires_at, accepted_at?, revoked_at?)`, `WorkspaceSettings(workspace_id PK, fuel_price_per_l numeric(10,2)=62.50, driver_hourly_cost numeric(10,2)=100.00, maint_cost_per_km numeric(10,2)=0, solver_time_limit_s int=10 CHECK 1..60, allow_drops_default bool=false)`, `ActivityLog(workspace_id, actor_user_id?, action, resource_type, resource_id?, metadata jsonb, created_at)`.
- Role stored as Postgres enum `workspace_role`.
- Migration `0001` creates `citext` extension first, then tables; partial unique index on invitations `(workspace_id, email) WHERE accepted_at IS NULL AND revoked_at IS NULL`; index `activity_logs(workspace_id, created_at desc)`.
- Test harness: session-scoped fixture runs `alembic upgrade head` against `routewise_test` (drop & recreate `public` schema first); per-test `AsyncSession` bound to a connection in an outer transaction with `join_transaction_mode="create_savepoint"`, rolled back after each test; `get_db` overridden.

- [ ] Autogenerate migration, review it by hand, add the extension/indices; `alembic upgrade head` then `alembic downgrade base` both succeed on a clean DB.
- [ ] Test `test_readyz_checks_db` (`GET /readyz` → 200 `{"status":"ok","database":"ok"}`).
- [ ] Commit `feat: database models and initial migration`.

### Task 4: Security primitives & rate limiter (unit)

**Files:** `app/core/security.py`, `app/core/rate_limit.py`, `app/permissions.py`; tests `tests/unit/*`.

**Interfaces:**
- `hash_password(pw: str) -> str`, `verify_password(pw: str, hash: str) -> bool` (Argon2id; dummy verify on unknown user to equalize timing — `verify_dummy()`).
- `create_access_token(user_id: UUID, session_version: int, settings) -> str` (HS256, claims `sub, ver, type="access", iat, exp, jti`); `decode_access_token(token, settings) -> AccessClaims` raising `AppError(401,"TOKEN_INVALID")`/`"TOKEN_EXPIRED"`.
- `new_opaque_token() -> str` (`secrets.token_urlsafe(32)`), `sha256_hex(token: str) -> str`.
- `class FixedWindowLimiter(limit: int, window_s: int, clock=time.monotonic)`: `hit(key: str) -> bool`. `rate_limit(name, limit, window_s, key_fn)` → FastAPI dependency raising `AppError(429,"RATE_LIMITED", details={"retry_after_s"})` and setting `Retry-After`.
- `Role(StrEnum)`, `Permission(StrEnum)` (`workspace.manage`, `workspace.settings`, `members.manage`, `resources.write`, `resources.read`, `plans.write`, `reports.read`, `usage.read`, `routes.own`), `ROLE_PERMISSIONS: dict[Role, frozenset[Permission]]` exactly per spec §F, `assignable_roles(actor: Role) -> frozenset[Role]` (owner → admin/dispatcher/driver/viewer; admin → dispatcher/driver/viewer; others → ∅).

- [ ] Tests: hash ≠ plaintext and verifies, wrong pw false; token roundtrip; expired token → `TOKEN_EXPIRED`; tampered → `TOKEN_INVALID`; wrong `type` → invalid; limiter allows `limit` hits then blocks, resets after window (fake clock); permission matrix spot checks (viewer lacks `resources.write`, driver has only `routes.own`, admin lacks `workspace.manage`); `assignable_roles` values.
- [ ] Implement, pass, commit `feat: security primitives, rate limiter and role permissions`.

### Task 5: Auth API — register, login, me, refresh, logout, CSRF

**Files:** `app/core/cookies.py`, `app/core/csrf.py`, `app/schemas/auth.py`, `app/repositories/users.py`, `app/repositories/tokens.py`, `app/services/auth.py`, `app/api/deps.py`, `app/api/v1/auth.py`; tests `tests/api/test_auth.py`, `tests/api/test_csrf.py`.

**Interfaces:**
- `POST /api/v1/auth/register {email, password, full_name}` → 201 `UserOut{id,email,full_name,created_at}` and logs in (sets cookies). Errors 409 `EMAIL_TAKEN`, 422.
- `POST /auth/login {email,password}` → 200 `MeOut`; 401 `INVALID_CREDENTIALS` (same message for unknown email); 429 after 10/min per (ip,email).
- `GET /auth/me` → `MeOut{user: UserOut, memberships: [{workspace_id, workspace_name, role}]}`.
- `POST /auth/refresh` → 200, rotates; 401 `REFRESH_INVALID`; reuse → 401 `REFRESH_REUSED` and family revoked.
- `POST /auth/logout` → 204, revokes current family, clears cookies.
- `get_current_user(request, db) -> User`: reads `access_token` cookie, decodes, loads user, requires `claims.ver == user.session_version`, else 401.
- `CSRFMiddleware`: on POST/PUT/PATCH/DELETE, if request carries `access_token` or `refresh_token` cookie, require header `X-CSRF-Token` equal to `csrf_token` cookie (`hmac.compare_digest`), else 403 `CSRF_FAILED`. CSRF cookie issued on every login/register/refresh.
- Test helpers in conftest: `register(client, email=…, password=…) -> dict`, `csrf_headers(client) -> dict`. Test client base URL `https://testserver`.

- [ ] Tests: register sets 3 cookies with correct flags (HttpOnly on access/refresh, SameSite values, paths); register `Jan@Example.com` then `jan@example.com` → 409 (**Review Focus 1**); login wrong password and unknown email → identical 401 bodies; `/me` without cookie → 401 `NOT_AUTHENTICATED`; refresh rotates (new refresh cookie differs); replaying the old refresh token → 401 `REFRESH_REUSED` and then the new token also fails (**Review Focus 2**); logout → subsequent refresh 401; login rate limit → 11th attempt 429 with `Retry-After`; CSRF: authenticated POST without header → 403 `CSRF_FAILED`, with wrong header → 403, with correct header → passes; unauthenticated register without header → allowed.
- [ ] Implement, pass, commit `feat: cookie-based auth with refresh rotation and CSRF`.

### Task 6: Password reset & mail provider

**Files:** `app/services/mail.py`, extend `services/auth.py`, `api/v1/auth.py`; tests `tests/api/test_password_reset.py`.

**Interfaces:**
- `class MailProvider(Protocol)`: `async send(to: str, subject: str, body: str) -> None`. Implementations: `ConsoleMailProvider` (prints only when `env=="development"`), `MemoryMailProvider` (keeps `outbox: list[Mail]`, used in tests), `DisabledMailProvider` (logs `mail_disabled` without body). `get_mail_provider() -> MailProvider` (dependency, overridable).
- `POST /auth/forgot-password {email}` → always 202 `{"status":"accepted"}`; rate-limited 5/15 min per IP. If user exists: invalidate prior unused tokens, create token, send link `{frontend_url}/reset-password?token=…`.
- `POST /auth/reset-password {token, password}` → 204; 400 `RESET_TOKEN_INVALID` for unknown/used/expired; on success: set hash, `session_version += 1`, revoke all refresh tokens, mark token used.

- [ ] Tests: unknown email → 202 and empty outbox; known email → 202 and one mail containing a token; reset with token → 204, login with new password works, old password fails; token reuse → 400; expired token (set `expires_at` in past) → 400; **Review Focus 5**: client logged in before reset → its old access cookie now 401 on `/me` and its refresh → 401.
- [ ] Implement, pass, commit `feat: password reset with session revocation`.

### Task 7: Workspaces, settings & tenant guard

**Files:** `app/schemas/workspace.py`, `app/repositories/workspaces.py`, `app/repositories/activity.py`, `app/services/workspaces.py`, extend `app/api/deps.py`, `app/api/v1/workspaces.py`; tests `tests/api/test_workspaces.py`, `tests/api/test_tenant_isolation.py`.

**Interfaces:**
- `@dataclass WorkspaceContext(workspace: Workspace, membership: WorkspaceMember, user: User)`; `get_workspace_context(workspace_id: UUID, user, db) -> WorkspaceContext` → 404 `NOT_FOUND` if not a member or workspace soft-deleted. `require(permission: Permission)` → dependency returning `WorkspaceContext`, 403 `FORBIDDEN` if role lacks it (only reachable by members).
- `POST /workspaces {name, timezone?, currency?}` → 201 `WorkspaceOut{id,name,slug,timezone,currency,distance_unit,role,created_at}`; creates settings row and owner membership; slug = slugified name + short suffix on collision. Timezone validated with `zoneinfo`; currency ISO-4217 3 uppercase letters.
- `GET /workspaces` → list of caller's workspaces (paginated envelope). `GET /workspaces/{id}`; `PATCH /workspaces/{id}` (`workspace.settings`); `DELETE /workspaces/{id}` (`workspace.manage`, soft delete → 204).
- `GET/PATCH /workspaces/{id}/settings` (`resources.read` / `workspace.settings`); numeric fields ≥ 0, `solver_time_limit_s` 1–60.
- `record_activity(db, ctx, action, resource_type, resource_id, metadata)` writes `ActivityLog` (no PII in metadata).

- [ ] Tests: create → owner role, settings defaults (`fuel_price_per_l == "62.50"`, timezone `Asia/Manila`, currency `PHP`); invalid timezone → 422; list shows only own workspaces; patch name; delete then GET → 404; **Review Focus 3** in `test_tenant_isolation.py`: user B gets 404 for GET/PATCH/DELETE workspace A, GET/PATCH settings A, GET members A; random UUID → 404.
- [ ] Implement, pass, commit `feat: workspaces, settings and tenant guard`.

### Task 8: Members, invitations, role rules, activity

**Files:** `app/services/members.py`, `app/api/v1/members.py`, `app/api/v1/invitations.py`; tests `tests/api/test_members.py`.

**Interfaces:**
- `GET /workspaces/{id}/members` (`resources.read`) → `[{user_id, email, full_name, role, joined_at}]`.
- `PATCH /workspaces/{id}/members/{user_id} {role}` (`members.manage`) — target role must be in `assignable_roles(actor)`, target member's current role must also be in it, cannot target self → 409 `CANNOT_MODIFY_SELF` / 403 `ROLE_NOT_ASSIGNABLE`; owner cannot be changed → 409 `OWNER_IMMUTABLE`.
- `DELETE /workspaces/{id}/members/{user_id}`: actor with `members.manage` and target role assignable by actor, or any non-owner removing self (leave). Owner cannot leave/remove → 409 `OWNER_IMMUTABLE`.
- `POST /workspaces/{id}/invitations {email, role}` (`members.manage`, role assignable) → 201 `InvitationOut{id,email,role,expires_at}`; mails link `{frontend_url}/invitations/{token}`; 409 `ALREADY_MEMBER` / `INVITATION_PENDING`.
- `GET /workspaces/{id}/invitations` (pending only); `DELETE /workspaces/{id}/invitations/{inv_id}` → revoke.
- `POST /api/v1/invitations/{token}/accept` (authenticated; caller email must equal invitation email, case-insensitive) → 200 `WorkspaceOut`; 400 `INVITATION_INVALID` (unknown/expired/revoked/used), 403 `INVITATION_EMAIL_MISMATCH`.
- Activity actions: `workspace.created`, `workspace.updated`, `workspace.deleted`, `settings.updated`, `member.role_changed`, `member.removed`, `invitation.created`, `invitation.revoked`, `invitation.accepted`.

- [ ] Tests: owner invites dispatcher → mail sent → invitee registers & accepts → appears in members with role dispatcher; wrong-email user accept → 403; reuse accepted token → 400; viewer invites → 403; admin grants admin → 403 `ROLE_NOT_ASSIGNABLE`; **Review Focus 4**: owner patches own role → 409, admin patches owner → 409 `OWNER_IMMUTABLE`, owner leaves → 409; dispatcher leaves → 204 and loses access (404); role change writes an activity row.
- [ ] Implement, pass, commit `feat: members, invitations and role rules`.

### Task 9: Container, compose, CI, docs, full verification

**Files:** `backend/Dockerfile`, `backend/.dockerignore`, `docker-compose.yml` (+ `backend` service), `.github/workflows/backend-ci.yml`, `.env.example`, `README.md`.

- [ ] Dockerfile: multi-stage, `ghcr.io/astral-sh/uv` copy into `python:3.12-slim`, `uv sync --frozen --no-dev`, non-root user, `CMD` runs `alembic upgrade head` then `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers`; `HEALTHCHECK` on `/healthz`.
- [ ] Compose `backend` service depends on healthy `db`, env from `.env`, port 8000.
- [ ] CI: on push/PR touching `backend/**`; Postgres service `postgis/postgis:17-3.5` with `routewise_test`; steps `uv sync --frozen`, `ruff check`, `ruff format --check`, `mypy app`, `pytest -q`, plus `alembic upgrade head && alembic downgrade base && alembic upgrade head` (migration round-trip).
- [ ] README: what Phase 2 includes, local setup (uv, compose), env vars, how to run tests, how to try the API in Swagger.
- [ ] Verify: `ruff check`, `ruff format --check`, `mypy app`, `pytest` all green locally; `docker compose up --build` → `curl /healthz` and `/readyz` OK; manual Swagger smoke (register → create workspace).
- [ ] Commit `chore: docker image, compose and CI`.
