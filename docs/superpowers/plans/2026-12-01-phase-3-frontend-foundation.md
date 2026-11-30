# Phase 3 — Frontend Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A React SPA that talks to the Phase 2 API through a same-origin `/api` proxy: sign up, sign in, password reset, accept invitations, create and switch workspaces, manage workspace settings and members, inside the RouteWise design system (top nav, light/dark, responsive), with an honest Overview shell.

**Architecture:** Vite + React 19 + TypeScript SPA in `frontend/`. React Router (data mode, `createBrowserRouter`) with workspace-scoped URLs `/w/:workspaceId/...` mirroring the API's tenant paths. TanStack Query owns all server state; a small Zustand store holds UI preferences (theme, last workspace). One Axios client adds the CSRF header, normalizes the error envelope into `ApiError`, and transparently refreshes the session once on 401. API types are generated from the backend's OpenAPI schema.

**Tech Stack (resolved 2026-12-01):** Vite 8.4, React 19.3, TypeScript 7.0 (official template), oxlint, Tailwind CSS 4.3 (`@tailwindcss/vite`), shadcn CLI 4.23 (Radix-based components), lucide-react, React Router 8.5, TanStack Query 5.108, Zustand 5.1, React Hook Form 7.92 + Zod 4.6 + @hookform/resolvers 7, Axios 1.21, Motion 14, sonner (toasts), cmdk (via shadcn Command), @fontsource-variable/plus-jakarta-sans + geist-mono, openapi-typescript 7.13. Tests: Vitest 5.1 + jsdom 31 + Testing Library + MSW 3; Playwright 1.65 for E2E.

**Spec:** [docs/phase-1/routewise-phase-1-architecture.md](../../phase-1/routewise-phase-1-architecture.md) — sections C (frontend architecture, deployment/same-origin proxy), F (API conventions, roles), G (UI/UX: tokens, typography, navigation, Overview, motion, responsive, accessibility), I (Phase 3 row). Backend contract: `backend/app/api/v1/*`.

## Global Constraints

- All API calls go to relative `/api/v1/...`; dev uses the Vite proxy to `http://localhost:8000` (production uses the Pages Function). Never call the backend origin directly; never store tokens in JS-readable storage.
- Unsafe requests send `X-CSRF-Token` = value of the `csrf_token` cookie.
- Colors, type and motion tokens exactly per spec §G (primary `#0D9488`/dark `#14B8A6`, navy `#0F172A`, accent `#06B6D4`, bg `#F8FAFC`/`#0B1220`, surface `#FFFFFF`/`#111A2E`, border `#E2E8F0`/`#1E293B`, muted `#64748B`/`#94A3B8`, success/warning/error per §G). Plus Jakarta Sans for UI, Geist Mono (tabular) for numbers. Fonts self-hosted via @fontsource.
- Horizontal top nav: Overview · Route Planner · Deliveries · Fleet · Reports; mobile (<768px) bottom nav. No permanent left sidebar.
- No fake data: KPIs, charts or routes appear only when backed by real API data. Pages whose backend lands later show an honest empty state naming what the page will do.
- Copy: sentence case, plain verbs, no ALL-CAPS labels, errors say what happened and what to do.
- Accessibility: WCAG 2.2 AA contrast, visible focus rings, every form field labeled, errors linked via `aria-describedby`, full keyboard path, `prefers-reduced-motion` respected.
- No horizontal overflow at 375px.
- Scripts: `npm run dev | build | typecheck | lint | test | e2e | gen:api`.

## Review Focus

1. Access cookie expires mid-session (15 min) while several queries fire at once → exactly one `/auth/refresh`, all requests retried, no logout. Test in Task 3.
2. Refresh fails (reuse/expired) → user lands on `/login?next=<current path>` with cached data cleared, not an infinite refresh loop. Test in Task 3.
3. Deep link to `/w/<id-of-workspace-I-left>/overview` → friendly "workspace not available" state with a way back, not a crash or blank page (API returns 404). Test in Task 5.
4. `next` redirect parameter must only allow same-site relative paths (`/w/...`), never `//evil.com` or `https://...` (open redirect). Test in Task 4.
5. Invitation link opened while signed out (or signed in as another email) → sign in/up first, then return to accept; mismatch shows the backend's message. Test in Task 4/7.

---

## File Structure

```
frontend/
  index.html  package.json  vite.config.ts  tsconfig*.json  components.json  .oxlintrc.json
  playwright.config.ts
  e2e/smoke.spec.ts
  src/
    main.tsx                     # providers + RouterProvider
    router.tsx                   # route table
    styles/globals.css           # Tailwind, tokens (light/dark), base
    lib/utils.ts                 # cn()
    lib/api/client.ts            # axios instance, CSRF, ApiError, refresh-once
    lib/api/errors.ts            # ApiError, toFieldErrors()
    lib/api/schema.d.ts          # generated (openapi-typescript)
    lib/api/types.ts             # friendly aliases over schema
    lib/safe-redirect.ts         # safeNext()
    stores/ui.ts                 # theme + lastWorkspaceId (zustand/persist)
    hooks/use-theme.ts
    features/auth/api.ts  queries.ts  schemas.ts
    features/auth/pages/LoginPage.tsx RegisterPage.tsx ForgotPasswordPage.tsx ResetPasswordPage.tsx
    features/auth/RequireAuth.tsx  RedirectIfAuthed.tsx  AuthLayout.tsx
    features/workspaces/api.ts queries.ts schemas.ts
    features/workspaces/pages/OnboardingPage.tsx  WorkspaceHome.tsx (index redirect)
    features/workspaces/WorkspaceLayout.tsx      # resolves :workspaceId, 404 state
    features/invitations/AcceptInvitationPage.tsx
    features/settings/pages/SettingsPage.tsx GeneralTab.tsx CostsTab.tsx MembersTab.tsx
    features/dashboard/OverviewPage.tsx
    features/placeholders/ComingSoonPage.tsx     # planner, deliveries, fleet, reports
    layouts/AppShell.tsx  TopNav.tsx  BottomNav.tsx  WorkspaceSwitcher.tsx  UserMenu.tsx  CommandPalette.tsx
    components/ui/*              # shadcn-generated
    components/Logo.tsx  EmptyState.tsx  FormField.tsx  PageHeader.tsx
    test/setup.ts  test/msw.ts  test/render.tsx
backend/scripts/export_openapi.py
```

---

### Task 1: Scaffold, tokens, fonts, base components

**Files:** `frontend/*` from the react-ts template; `vite.config.ts`, `styles/globals.css`, `components.json`, `lib/utils.ts`, `components/Logo.tsx`; `src/App.test.tsx`; root `.gitignore` already covers `node_modules`/`dist`.

- [ ] `npm create vite@latest frontend -- --template react-ts`; add Tailwind (`@tailwindcss/vite`), `@` alias → `src`, Vite dev proxy `/api` → `http://localhost:8000` (`changeOrigin: false`, so cookies stay on localhost:5173).
- [ ] `npx shadcn init` (Vite, CSS variables). Replace generated theme values with spec §G tokens (light + `.dark`), add `--success`, `--warning`, route colors `--v1..--v5`, `--font-sans` Plus Jakarta Sans, `--font-mono` Geist Mono; `.tabular { font-variant-numeric: tabular-nums }`; reduced-motion rule.
- [ ] Add shadcn components: button, input, label, card, dropdown-menu, dialog, command, select, tabs, sonner, skeleton, badge, separator, avatar, tooltip, alert.
- [ ] Vitest config (jsdom, setupFiles `src/test/setup.ts` with jest-dom matchers), MSW server in setup, `test/render.tsx` (QueryClient + MemoryRouter helper).
- [ ] Test `renders logo wordmark` (`<Logo />` → accessible name "RouteWise"). RED → implement → GREEN.
- [ ] `npm run build`, `typecheck`, `lint` pass. Commit `chore(frontend): scaffold Vite app with design tokens`.

### Task 2: OpenAPI types export

**Files:** `backend/scripts/export_openapi.py`, `frontend/src/lib/api/schema.d.ts`, `frontend/package.json` (`gen:api`).

- [ ] `export_openapi.py` builds the app with a throwaway JWT secret and writes `app.openapi()` JSON to stdout (no server, no DB).
- [ ] `gen:api` = `uv --directory ../backend run python scripts/export_openapi.py > src/lib/api/openapi.json && openapi-typescript src/lib/api/openapi.json -o src/lib/api/schema.d.ts`.
- [ ] `types.ts` exports `User`, `Me`, `Membership`, `Workspace`, `WorkspaceSettings`, `Member`, `Invitation`, `InvitationCreated`, `Role`, `Page<T>` from `components["schemas"]`.
- [ ] Commit `chore: generate frontend API types from OpenAPI`.

### Task 3: API client

**Files:** `lib/api/client.ts`, `lib/api/errors.ts`; test `lib/api/client.test.ts`.

**Interfaces:**
- `class ApiError extends Error { status: number; code: string; details: Record<string, unknown>; requestId: string | null }`; `isApiError(e): e is ApiError`; `toFieldErrors(e: ApiError): Record<string,string>` maps `details.errors[].loc` (last segment) → `msg`.
- `api` (axios instance, `baseURL: "/api/v1"`, `withCredentials: true`).
- `setUnauthorizedHandler(fn: () => void)` — called when refresh fails.
- Refresh rule: on 401 whose request is not `/auth/login|register|refresh|forgot-password|reset-password`, run one shared `POST /auth/refresh` promise; on success retry the original once; on failure call the handler and reject with the original ApiError.

- [ ] Tests (MSW): `adds CSRF header on POST from cookie`; `does not add CSRF header on GET`; `maps error envelope to ApiError` (code, message, requestId); `network failure becomes ApiError NETWORK_ERROR`; **Review Focus 1** `three concurrent 401s trigger one refresh and all retry`; **Review Focus 2** `failed refresh calls unauthorized handler once and does not loop`.
- [ ] Implement, pass, commit `feat(frontend): API client with CSRF and single-flight refresh`.

### Task 4: Auth flows and guards

**Files:** `features/auth/*`, `lib/safe-redirect.ts`, `router.tsx`, `main.tsx`.

**Interfaces:**
- `useMe()` → TanStack query key `["me"]`, `GET /auth/me`, `retry: false`, `staleTime: 60s`; returns `Me | null` (401 → `null`).
- `useLogin()`, `useRegister()`, `useLogout()`, `useForgotPassword()`, `useResetPassword()` mutations; login/register set `["me"]` data; logout clears the whole query cache.
- `safeNext(raw: string | null, fallback = "/"): string` — accepts only strings starting with a single `/` (not `//`, not `/\`), else fallback.
- `<RequireAuth>`: loading → full-page skeleton; `null` → `<Navigate to={"/login?next=" + encodeURIComponent(path)} replace />`.
- `<RedirectIfAuthed>` for /login, /register: signed in → `safeNext(next)`.
- Zod schemas mirror backend rules: email; password 10–128 and ≠ email (register/reset); full name 1–120.
- Server errors: `EMAIL_TAKEN` shown on the email field; `INVALID_CREDENTIALS`, `RATE_LIMITED` (with retry seconds) shown as a form alert; 422 details mapped to fields.

- [ ] Tests: `safeNext` table (`/w/1` ok; `//evil.com`, `https://evil.com`, `/\evil`, `javascript:` → fallback) (**Review Focus 4**); LoginPage `shows field errors on empty submit`, `shows server error on 401`, `navigates to next on success`; RegisterPage `password equal to email is rejected client-side`, `EMAIL_TAKEN lands on email field`; RequireAuth `redirects to /login?next=... when signed out`; ResetPasswordPage `missing token shows request-new-link state`, `success navigates to login with toast`.
- [ ] Implement, pass, commit `feat(frontend): sign in, sign up, password reset and route guards`.

### Task 5: App shell and workspaces

**Files:** `layouts/*`, `features/workspaces/*`, `stores/ui.ts`, `hooks/use-theme.ts`, `components/EmptyState.tsx`.

**Interfaces:**
- Routes: `/` → `WorkspaceHome` (signed in: last workspace if still a member, else first membership, else `/onboarding`); `/onboarding`; `/w/:workspaceId` → `WorkspaceLayout` (fetches `GET /workspaces/:id`; 404 → "This workspace isn't available" + switcher) with children `overview` (index redirect), `planner`, `deliveries`, `fleet`, `reports`, `settings/*`.
- `useUiStore`: `theme: "light"|"dark"|"system"`, `lastWorkspaceId: string|null`; persisted (`routewise-ui`, try/catch safe).
- `useTheme()` applies `.dark` on `<html>` from store + `matchMedia`.
- TopNav: logo, WorkspaceSwitcher (memberships from `useMe`, "Create workspace"), nav links (active = `aria-current="page"`), search button (opens CommandPalette, `Ctrl/⌘K`), theme toggle, UserMenu (name, email, Sign out). BottomNav under 768px.
- CommandPalette: go to each page, switch workspace, toggle theme, sign out.
- OnboardingPage: create workspace form (name, timezone select default Asia/Manila, currency default PHP) → navigate to `/w/:id/overview`.

- [ ] Tests: WorkspaceHome `redirects to onboarding with no memberships`, `prefers last workspace when still a member`; WorkspaceLayout **Review Focus 3** `404 shows not-available state with link to switch`; TopNav `marks current page with aria-current`; theme toggle `adds dark class`.
- [ ] Implement, pass, commit `feat(frontend): app shell, workspace switching and onboarding`.

### Task 6: Overview and placeholder pages

**Files:** `features/dashboard/OverviewPage.tsx`, `features/placeholders/ComingSoonPage.tsx`, `components/PageHeader.tsx`.

- [ ] Overview: greeting with user's first name and today's date in the workspace time zone; "Get set up" checklist bento (Add a warehouse · Add vehicles · Import deliveries · Plan your first route), each marked "Available in an upcoming update" and not clickable; workspace facts card (time zone, currency, your role) from real data; no KPI numbers.
- [ ] ComingSoonPage(title, description) used for Planner, Deliveries, Fleet, Reports — describes what the page will do, no fake content.
- [ ] Tests: Overview `greets user by first name`, `shows workspace time zone and role`, `renders no numeric KPIs`.
- [ ] Commit `feat(frontend): overview shell and upcoming-page states`.

### Task 7: Settings, members, invitations

**Files:** `features/settings/*`, `features/invitations/AcceptInvitationPage.tsx`.

**Interfaces:**
- `/w/:id/settings` tabs: General (name, timezone, currency; owner/admin can edit, others read-only), Costs (fuel ₱/L, driver ₱/h, maintenance ₱/km, solver time limit 1–60 s, allow drops), Members (list; invite email+role → dialog showing `accept_url` with Copy button; change role select limited to `assignableRoles(myRole)` mirroring backend; remove/leave with confirm), pending invitations with Revoke. Delete workspace (owner) with typed-name confirmation.
- `/invitations/:token`: signed out → links to sign in / create account with `next` back here; signed in → "Join {workspace}" button → POST accept → navigate to `/w/:id/overview`; show `INVITATION_INVALID` / `INVITATION_EMAIL_MISMATCH` messages.

- [ ] Tests: MembersTab `invite shows copyable link`, `role options exclude owner and, for admins, admin`; viewer sees read-only General; AcceptInvitationPage **Review Focus 5** `signed-out shows sign-in link with next`, `email mismatch message`.
- [ ] Commit `feat(frontend): workspace settings, members and invitations`.

### Task 8: E2E smoke, CI, docs, review

**Files:** `playwright.config.ts`, `e2e/smoke.spec.ts`, `.github/workflows/frontend-ci.yml`, `README.md`.

- [ ] Playwright (Chromium) against `npm run dev` with the compose backend: register → onboarding → create workspace → Overview shows workspace name → sign out → sign in → lands on Overview; invite link flow with a second browser context; screenshot desktop + mobile (375px) with no horizontal overflow.
- [ ] CI: Node 24, `npm ci`, lint, typecheck, `vitest run`, build (E2E stays local this phase: it needs the backend stack).
- [ ] README: frontend dev instructions.
- [ ] Final fresh-context review; fix Critical/Important with RED→GREEN tests.
