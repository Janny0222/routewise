# Phase 5 — Map & Road Routing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A map-first Route Planner where a dispatcher picks a depot, deliveries and vehicles, checks that every stop is reachable by road (with distances and times from a real routing matrix), and previews the road route in the chosen order — the inputs and plumbing Phase 6's optimizer needs.

**Architecture:** A routing provider abstraction (`matrix`, `route`) with two implementations: openrouteservice on `api.heigit.org` (real roads; needs the user's key) and a straight-line **estimator** (haversine × detour factor) whose every result is flagged `estimated` and labeled as such in the UI. A `RoutingGateway` adds a per-pair matrix cache, daily budgets (app-wide and per workspace), size limits, timeouts and usage counters — same pattern as geocoding. The planner page is a full-bleed MapLibre canvas (GeoJSON sources and style layers, not DOM markers) with floating panels; selection state lives in a Zustand store.

**Spec:** docs/phase-1/routewise-phase-1-architecture.md — §C (routing abstraction, gateway, mapping architecture), §D (matrix strategy: asymmetric, null pairs, integer meters/seconds, pair cache, size limits), §G (Route Planner layout, map layers, 2D/3D, motion, accessibility), §H (ORS limits: 3,500 cells/request, 50 waypoints; Standard plan ~2,000 directions/day, 40/min).

## Global Constraints

- Never present straight lines as roads: estimated results carry `estimated: true` end to end and the UI says "Straight-line estimate, not road data".
- ORS key server-side only (`ORS_API_KEY`); `ROUTER=ors` requires it (startup error otherwise). Default `ROUTER=estimate`.
- Matrix ≤ `MAX_MATRIX_LOCATIONS` (default 32: 30 stops + depot + end) and ≤ 3,500 cells; directions ≤ 50 waypoints.
- Only located (`verified`), non-cancelled deliveries of the workspace and a located depot can be routed.
- Integer meters and seconds; unreachable pairs are `null`, never 0 or a guess.
- Budgets: `ROUTING_DAILY_BUDGET_MATRIX` / `_DIRECTIONS` app-wide and per workspace; exhausted → 503 with a clear message; no paid fallback.
- Pair cache TTL `ROUTING_CACHE_DAYS` (30), disable-able via `ROUTING_CACHE_ENABLED` (ORS caching terms not readable at time of writing).

## Review Focus

1. A delivery that no road reaches (null pairs) → flagged unreachable with a reason; nothing pretends it's 0 m.
2. Second check of the same stops → served from the pair cache, zero provider calls; adding one stop → one new provider call, cached pairs reused.
3. Estimator results reach the screen → always labeled as estimates (check panel, preview card, map line style).
4. A delivery ID from another workspace (or cancelled/unlocated) in a request → 422/404, never routed.
5. Map with 30 stops and theme switch/2D↔3D toggle → layers re-added after style reload; no console errors.

### Task 1: Routing providers
`app/integrations/routing/{base,ors,estimate,factory}.py`; unit tests with httpx MockTransport. ORS: `POST {base}/v2/matrix/{profile}` body `{locations:[[lng,lat]], metrics:["distance","duration"], units:"m"}`, `POST {base}/v2/directions/{profile}/geojson` body `{coordinates}`; `Authorization: <key>`; 403→quota (not retried), 429→rate limited, 5xx/timeout→transient. Null → None. Estimator: haversine × 1.3 detour, 30 km/h urban speed, straight geometry, `estimated=True`.

### Task 2: Pair cache + gateway + endpoints
Migration 0003 `routing_pair_cache`; `RoutingGateway.matrix/route`; `POST /workspaces/{ws}/routing/check` and `/routing/preview`. Tests: cache hit/partial miss, budget, size limit, cross-tenant/cancelled/unlocated IDs, unreachable stop, estimated flag propagation.

### Task 3: Planner map canvas
`components/map/PlannerMap.tsx` (lazy): depot + stops + route GeoJSON layers, numbered stops in preview order, status colors, hover/selection sync, fit bounds, 2D/3D with OpenFreeMap building extrusions, layers survive theme/style reload, reduced motion.

### Task 4: Planner page
`features/planner/*`: Zustand store (depot, selected deliveries, selected vehicles, preview), floating panels (collapsible; bottom sheet on mobile), check-road-access results, route preview card, capacity sum vs selected weight, honest empty states. Tests with mocked map.

### Task 5: E2E, docs, review
Playwright: import located deliveries → planner → select → check → preview → estimate label; no console errors. README routing section. Fresh review; fix Critical/Important RED→GREEN.
