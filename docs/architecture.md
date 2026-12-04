# RouteWise architecture

How the pieces fit, for a reader who has the code open. Detailed behaviour lives in the
[README](../README.md); deployment steps in [deploy.md](deploy.md); security controls in
[security.md](security.md).

## 1. The system

Everything runs on free tiers. The browser only ever talks to one origin: the Cloudflare
Pages site serves the built React app and, through a Pages Function, proxies `/api/*`
to the API on Render. So the session cookies are first-party, and the proxy is the one
place that sets the client IP the API rate-limits on.

```mermaid
flowchart LR
  B[Browser<br/>React + MapLibre]
  subgraph CF[Cloudflare Pages]
    S[Static app<br/>dist/]
    F[Pages Function<br/>functions/api]
  end
  subgraph R[Render free web service]
    A[FastAPI API]
    W[Worker loop<br/>same process]
  end
  N[(Neon Postgres)]
  ORS[openrouteservice<br/>matrix + directions]
  NOM[Nominatim<br/>geocoding]
  OFM[OpenFreeMap<br/>tiles, styles, fonts]

  B -->|HTML, JS| S
  B -->|/api/* + cookies| F
  F -->|x-routewise-client-ip<br/>x-proxy-secret| A
  A <--> N
  W <--> N
  W -->|cached| ORS
  A -->|1 req/s, cached| NOM
  A -->|road access, preview| ORS
  B -->|map tiles| OFM
```

- **API** (`backend/app/api/v1`): thin routers over `services/`; tenant scoping in
  `api/deps.py` (`get_workspace_context` → 404 for non-members).
- **Worker** (`backend/app/worker.py`): started by the API's lifespan when
  `WORKER_ENABLED=true`. It claims optimization jobs from a Postgres queue and, between
  jobs, runs the demo upkeep (template build, hourly purge).
- **Provider calls** go through gateways with caches and daily budgets
  (`integrations/routing`, `integrations/geocoding`, `api_usage_daily`).

## 2. An optimization job

```mermaid
sequenceDiagram
  participant P as Planner (browser)
  participant API
  participant DB as Postgres
  participant W as Worker
  participant ORS as openrouteservice

  P->>API: POST /route-plans/{id}/optimize (Idempotency-Key)
  API->>DB: insert job (queued), snapshot of plan
  API-->>P: 202 job
  loop every second
    P->>API: GET /optimization-jobs/{id} (real stage, no fake %)
  end
  W->>DB: claim job (SKIP LOCKED, lease + heartbeat)
  W->>DB: matrix pairs from routing_pair_cache
  W->>ORS: missing pairs only (budgeted)
  W->>W: OR-Tools (time limit) → independent validator
  W->>DB: routing_route_cache lookup per route
  W->>ORS: directions for uncached routes
  W->>DB: routes, stops, unassigned + notification, one transaction
  P->>API: GET result → map, comparison, Unassigned
```

A crash mid-job leaves no partial result: the lease expires, the job is retried once,
then marked `WORKER_LOST`.

## 3. The one-click demo

A recruiter clicks `/demo` and gets a private copy of a sample company with a week of
history. The template is built once by the worker through the real optimizer; each
visitor gets a cloned sandbox, so visitors never see each other's changes.

```mermaid
sequenceDiagram
  participant V as Visitor
  participant UI as /demo page
  participant API
  participant DB as Postgres
  participant W as Worker

  Note over W,DB: On start and every minute: ensure the MetroSwift template<br/>(7 days of history + today's morning run, solved by OR-Tools)
  V->>UI: open /demo
  loop every 3 s, up to 180 s
    UI->>API: GET /demo/health (wakes the free backend)
  end
  UI->>API: POST /demo
  alt template still building
    API-->>UI: 503 DEMO_PREPARING (retry in 10 s)
  else over the per-IP or global hourly limit
    API-->>UI: 429 / 503 DEMO_BUSY
  else
    API->>DB: advisory lock; at 100 live sandboxes recycle the oldest
    API->>DB: guest owner + guest driver, clone every tenant row<br/>(new ids, dates shifted to "today" in Asia/Manila)
    API-->>UI: 201 + session cookies (guest owner)
    UI->>V: Overview with the demo banner
  end
  Note over W,DB: Hourly: delete sandboxes past demo_expires_at (7 days) and their guests
```

- Clone: `backend/app/demo/clone.py` (one transaction, ids remapped, every date and
  timestamp shifted by the same number of days).
- Sample outcomes (the past week and the first two stops of today's run) are marked
  `route_stops.source = sample`; reports, plans and driver routes that count them say so
  ("Includes sample history"), and the demo banner names MetroSwift a sample company on
  every page.
- Guests can't sign in with a password, create workspaces, invite or manage members
  (`NoGuest` in `api/deps.py`).
- Limits: 3 sandboxes per IP per hour and 30 per hour overall; at most 100 live, the oldest
  recycled at the cap. One sandbox is about 210 KB of rows, so 100 stay far under Neon's
  0.5 GB. Sandboxes also get small provider budgets, row caps and 5 s solves; see
  [security.md](security.md).

## 4. Core tables

Every tenant table carries `workspace_id`; composite foreign keys keep references inside
one workspace. Columns abbreviated.

```mermaid
erDiagram
  users ||--o{ workspace_members : joins
  workspaces ||--o{ workspace_members : has
  workspaces ||--|| workspace_settings : has
  workspaces ||--o{ warehouses : has
  workspaces ||--o{ drivers : has
  workspaces ||--o{ vehicles : has
  workspaces ||--o{ deliveries : has
  drivers |o--o{ vehicles : "default driver"
  deliveries ||--o{ delivery_status_history : logs
  route_plans ||--o{ route_plan_deliveries : selects
  route_plans ||--o{ route_plan_vehicles : selects
  route_plans ||--o{ optimization_jobs : runs
  optimization_jobs ||--o{ optimized_routes : produces
  optimization_jobs ||--o{ unassigned_deliveries : lists
  optimized_routes ||--o{ route_stops : orders
  deliveries ||--o{ route_stops : "served by"

  users { uuid id PK
    citext email
    bool is_guest
    int session_version }
  workspaces { uuid id PK
    text name
    text timezone
    timestamptz demo_expires_at
    int demo_template_version }
  workspace_members { uuid workspace_id PK
    uuid user_id PK
    role role }
  deliveries { uuid id PK
    text reference
    float lat
    float lng
    numeric weight_kg
    timestamptz window_start
    status status }
  route_plans { uuid id PK
    date plan_date
    objective objective
    status status
    uuid published_job_id }
  optimization_jobs { uuid id PK
    status status
    stage stage
    timestamptz lease_expires_at
    int wall_ms }
  optimized_routes { uuid id PK
    uuid vehicle_id FK
    uuid driver_id FK
    kind kind
    int distance_m
    jsonb geometry }
  route_stops { uuid id PK
    int seq
    status status
    timestamptz completed_at
    source source }
```

Also: `refresh_tokens` and `password_reset_tokens` (per user); `workspace_invitations`,
`notifications`, `activity_logs` and `api_usage_daily` (per workspace); and the shared
provider caches `geocoding_cache`, `routing_pair_cache` and `routing_route_cache`.
