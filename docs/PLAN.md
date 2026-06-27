# Family Grocery Order Automation — Architecture Plan

> **Status:** Draft — subject to future refinement  
> **Last updated:** 2026-06-27  
> **Overview:** React SPA frontend + Flask REST API on AWS Lambda. Ingests family grocery requests via WhatsApp Business API, stores them in PostgreSQL, syncs carts hourly via Zepto's official MCP API, and triggers a daily 6 PM COD order with admin WhatsApp approval.

---

## Implementation checklist

| ID | Task | Status |
|----|------|--------|
| scaffold | Scaffold Flask API app factory, pyproject.toml, Docker Compose Postgres, Alembic, ruff/pytest | in progress |
| react-frontend | Scaffold React (Vite + TypeScript) SPA in `frontend/`; coming-soon page; proxy `/api` to Flask in dev | pending |
| security-baseline | Enforce security baseline: headers, validation, webhook HMAC, secrets, allowlists, audit log, CI scans | pending |
| domain-models | Define SQLAlchemy models, enums, repositories, and Alembic initial migration | pending |
| whatsapp-webhook | Implement WhatsApp webhook (verify, HMAC, ingest, parse, auto-reply) + MessageIngestionService | pending |
| approval-flow | Build OrderApprovalService state machine and admin CONFIRM/CANCEL/EDIT handling | pending |
| platform-adapters | Define DeliveryPlatformPort + ZeptoMcpAdapter (official MCP) with product matching | pending |
| cart-worker | Implement cart sync in cart_sync Lambda via ZeptoMcpAdapter (search + add_to_cart) | pending |
| schedulers | Add cart_sync and daily_order Lambda handlers with EventBridge schedules | pending |
| aws-sam | Create SAM template: API Lambda, schedulers, RDS, Secrets Manager | pending |
| tests-docs | Add unit/integration tests and README with Meta webhook + deploy instructions | pending |

---

## Context and constraints

This is a **greenfield project**. The workspace is empty.

- **Frontend**: React SPA (Vite + TypeScript) — all user-facing UI
- **Backend**: Flask REST API only — webhooks, JSON endpoints, scheduled jobs (no server-rendered HTML)
- **WhatsApp**: Official Business API — family members forward/DM items to a dedicated bot number
- **Platform (v1)**: Zepto only via official MCP — Blinkit deferred to a later phase

> **Note:** The current scaffold uses Flask/Jinja templates as a temporary placeholder. The coming-soon page will move to React; Flask will serve `/api/*` and webhooks only.

For **Zepto**, the official integration path is the **[Zepto MCP server](https://github.com/zeptonow/mcp)** at `https://mcp.zepto.co.in/mcp`. It exposes programmatic tools for product search, cart management, and order placement (including COD), authenticated via OAuth 2.1 (phone + OTP). All cart sync and checkout runs as lightweight MCP calls from Lambda — no browser automation needed.

### Architecture diagram

```mermaid
flowchart TB
  subgraph frontend [React_SPA]
    Browser[Browser] --> ReactApp[React_Vite]
    ReactApp -->|"/api/*"| APIGW
  end

  subgraph ingest [Ingestion]
    Family[FamilyMembers] -->|DM_or_forward| WABA[WhatsAppBusinessAPI]
    WABA -->|webhook| APIGW[APIGateway]
  end

  subgraph api [FlaskAPI_Lambda]
    APIGW --> FlaskApp[FlaskApp_Mangum]
    FlaskApp --> PG[(PostgreSQL)]
  end

  subgraph zeptoPath [Zepto_MCP]
    CartSync[cart_sync_handler] --> McpClient[ZeptoMcpAdapter]
    McpClient --> ZeptoMCP["mcp.zepto.co.in"]
    McpClient --> PG
  end

  subgraph schedule [Schedules]
    EB1[EventBridge_hourly] --> CartSync
    EB2[EventBridge_6PM_IST] --> OrderFlow[daily_order_handler]
    OrderFlow --> FlaskApp
  end

  subgraph review [HumanReview]
    OrderFlow -->|WhatsApp_summary| Admin[AdminPhone]
    Admin -->|CONFIRM_or_CANCEL| WABA
    WABA --> FlaskApp
  end

  subgraph staticHost [Frontend_Prod]
    ReactBuild[React_build] --> S3[S3_CloudFront]
    S3 --> Browser
  end
```

---

## High-level architecture

| Component | Role | Deploy target |
|-----------|------|---------------|
| React SPA | Landing page, admin dashboard (future), calls Flask JSON API | S3 + CloudFront (prod); Vite dev server (local) |
| Flask API | Webhooks, REST `/api/*`, health, scheduled job handlers | AWS Lambda + API Gateway (Mangum) |
| Scheduled handlers | Hourly cart sync; 6 PM daily order kickoff | Separate Lambda functions (EventBridge) |
| Zepto MCP adapter | Search, add-to-cart, get cart, place COD order | `cart_sync` Lambda (MCP HTTP client) |
| PostgreSQL | Source of truth for messages, requests, carts, orders | RDS PostgreSQL (or Neon/Aurora Serverless v2) |
| Secrets | WhatsApp tokens, Zepto OAuth tokens, DB creds | AWS Secrets Manager |

---

## Design patterns and layering

Follow a **ports-and-adapters (hexagonal)** layout on the backend and a **component-based** layout on the frontend:

```
frontend/                    # React SPA (Vite + TypeScript)
  src/
    components/              # Reusable UI (ComingSoon, Layout, …)
    pages/                   # Route-level views (Home, AdminDashboard, …)
    api/                     # Typed fetch wrappers for Flask `/api/*`
    App.tsx
    main.tsx
  vite.config.ts             # Dev proxy: /api → Flask :5001
  package.json

src/                         # Flask API (backend only)
  app/
    __init__.py              # Application factory
    config.py                # Env-based config (12-factor)
    extensions.py            # db, migrate
    models/                  # SQLAlchemy ORM models
    repositories/            # Repository pattern — DB access only
    services/                # Business logic
    ports/                   # Abstract interfaces (DeliveryPlatformPort)
    adapters/
      whatsapp/              # Meta Cloud API client
      zepto/                 # ZeptoMcpAdapter — official MCP client
    routes/
      api/                   # JSON REST blueprints (/api/…)
      webhooks.py            # GET verify + POST messages
      health.py
    handlers/                # Lambda entry points (api, cart_sync, daily_order)
    parsers/                 # Grocery item extraction from free text
  worker/
    zepto_oauth.py           # One-time OAuth setup + token refresh for Zepto MCP
  migrations/                # Alembic
tests/
  unit/
  integration/
infrastructure/
  template.yaml              # AWS SAM (API Lambda + optional S3/CloudFront)
```

**Patterns to apply:**

- **Application Factory** — `create_app(config_name)` for testability and Lambda reuse
- **Repository** — `GroceryRequestRepository`, `OrderRepository` isolate SQLAlchemy
- **Service Layer** — `MessageIngestionService`, `CartSyncService`, `OrderApprovalService`
- **Strategy** — `ZeptoMcpAdapter` implements `DeliveryPlatformPort` (interface kept swappable for future platforms)
- **State Machine** — order lifecycle: `collecting → pending_review → approved → placing → placed | failed | cancelled`
- **Idempotency** — dedupe by WhatsApp `message_id`; cart sync keyed by `request_id`

---

## Core domain model (PostgreSQL)

```mermaid
erDiagram
  family_members ||--o{ grocery_requests : submits
  grocery_requests ||--o| cart_items : matched_to
  daily_orders ||--o{ cart_items : contains
  daily_orders ||--o{ order_events : audit
  whatsapp_messages ||--o| grocery_requests : parsed_from

  family_members {
    uuid id PK
    string phone_e164 UK
    string display_name
    bool is_admin
  }

  whatsapp_messages {
    uuid id PK
    string wa_message_id UK
    string from_phone
    text raw_body
    timestamptz received_at
    string parse_status
  }

  grocery_requests {
    uuid id PK
    uuid message_id FK
    uuid member_id FK
    string item_text
    int quantity
    string unit
    string status
  }

  cart_items {
    uuid id PK
    uuid request_id FK
    uuid order_id FK
    string platform
    string product_name
    string product_url
    int quantity
    decimal price
    string match_confidence
    string status
  }

  daily_orders {
    uuid id PK
    date order_date UK
    string status
    string selected_platform
    decimal estimated_total
    timestamptz review_sent_at
    timestamptz confirmed_at
  }
```

**Status enums:**

- `grocery_requests.status`: `pending | matched | in_cart | unavailable | cancelled`
- `daily_orders.status`: `collecting | pending_review | approved | placing | placed | failed | cancelled`

---

## End-to-end flows

### 1. Family submits items (real-time webhook)

1. Family member sends: `"2L Amul milk, 1kg tomatoes"` to the bot number (DM or forward).
2. Meta POSTs to `GET/POST /webhook/whatsapp`.
3. Flask verifies `X-Hub-Signature-256`, stores raw message, parses items via `GroceryParserService`.
4. Bot replies: `"Added: Amul Milk 2L, Tomatoes 1kg. Will add to cart within the hour."`

**Parser v1**: regex + keyword rules (`2L`, `1kg`, `x2`). **Parser v2** (optional): LLM via structured output for messy Hindi/English mix.

### 2. Hourly cart sync (EventBridge `rate(1 hour)`)

1. `cart_sync_handler` Lambda queries `grocery_requests` where `status = pending`.
2. For each request, calls MCP tools `search_products` and `add_to_cart` via `ZeptoMcpAdapter`.
3. Persist `cart_items`; update request status to `in_cart` or `unavailable`.
4. On low-confidence match or failure, mark `unavailable` and notify admin via WhatsApp digest (optional v1).

**Product matching logic:**

```
for each pending request:
  result = zepto_mcp.search_products(query=item)
  if result.confidence >= 0.8:
    zepto_mcp.add_to_cart(product_id, qty)
    mark in_cart
  else:
    mark unavailable, flag for admin
```

### 3. Daily 6 PM order + human review (EventBridge `cron(30 12 * * ? *)` = 6:00 PM IST)

1. `daily_order_handler` creates/locks today's `daily_orders` row (`collecting → pending_review`).
2. Aggregates all `in_cart` items; sends WhatsApp to **admin**:

   ```
   Daily grocery cart (Zepto) — ₹842
   • Amul Milk 2L x1 — ₹62
   • Tomato 1kg x1 — ₹38
   ...
   Reply CONFIRM to order COD, CANCEL to skip, or EDIT <item> to remove.
   ```

3. Admin reply webhook routes to `OrderApprovalService`:
   - `CONFIRM` → MCP `place_order` with COD → status `placed`
   - `CANCEL` → status `cancelled`
   - `EDIT ...` → update cart items, resend summary

4. **Safety gate**: order is never placed without explicit admin `CONFIRM` and a `pending_review` state.

---

## Flask on Lambda — deployment approach

Use **AWS SAM** (`infrastructure/template.yaml`) with three functions sharing one codebase:

| Function | Trigger | Timeout | Memory |
|----------|---------|---------|--------|
| `api` | API Gateway HTTP API | 30s | 512 MB |
| `cart_sync` | EventBridge hourly | 60s | 256 MB |
| `daily_order` | EventBridge 6 PM IST | 60s | 256 MB |

**Lambda handler pattern:**

```python
# src/app/handlers/api.py
from mangum import Mangum
from app import create_app

app = create_app()
handler = Mangum(app, lifespan="off")
```

**PostgreSQL on Lambda**: use SQLAlchemy with `pool_pre_ping=True`, `pool_size=1`, `max_overflow=0` (or [RDS Proxy](https://aws.amazon.com/rds/proxy/) in production).

**Local dev**: run Flask API and Vite dev server side by side; Vite proxies `/api` to Flask. ngrok points at Flask for WhatsApp webhooks.

---

## Frontend — React (Vite + TypeScript)

All user-facing UI lives in a **React SPA**, separate from the Flask API.

**Stack:** React 18+, TypeScript, Vite, React Router (when multi-page needed).

**Structure:**

- `frontend/src/pages/Home.tsx` — coming-soon landing (replaces current Jinja template)
- `frontend/src/api/client.ts` — base fetch helper pointing at `/api`
- `frontend/src/components/` — shared UI

**Local dev:**

```bash
# Terminal 1 — Flask API
flask --app wsgi:app run --port 5001

# Terminal 2 — React
cd frontend && npm run dev   # Vite on :5173, proxies /api → :5001
```

**Vite proxy** (`frontend/vite.config.ts`):

```ts
server: {
  proxy: { '/api': 'http://localhost:5001' },
}
```

**Flask CORS** (dev only): enable `flask-cors` for `http://localhost:5173`.

**Production:** `npm run build` → static assets to S3 + CloudFront; API stays on Lambda/API Gateway. CloudFront serves React; `/api/*` routed to API Gateway.

**Migration from current scaffold:** remove `templates/` and `static/` from Flask once React coming-soon page is in place; keep Flask as pure JSON + webhooks.

---

## Zepto integration — official MCP

Grocery Zepto exposes an [official MCP server](https://github.com/zeptonow/mcp) (`https://mcp.zepto.co.in/mcp`) with tools for:

- Product search (real-time catalog)
- Cart management (add, update, remove)
- Order placement (COD, UPI, Zepto Cash)
- Order history

**Authentication**: OAuth 2.1 with PKCE — one-time setup with household Zepto account (Indian mobile + OTP). Store refresh/access tokens encrypted in Secrets Manager.

**Adapter design** (`ZeptoMcpAdapter` implements `DeliveryPlatformPort`):

```python
class ZeptoMcpAdapter(DeliveryPlatformPort):
    def search_products(self, query: str) -> list[ProductMatch]: ...
    def add_to_cart(self, product_id: str, qty: int) -> None: ...
    def get_cart_summary(self) -> CartSummary: ...
    def place_order_cod(self) -> OrderResult: ...
```

References: [Zepto MCP GitHub](https://github.com/zeptonow/mcp), [Zepto AI shopping blog](https://blog.zepto.com/how-zepto-enables-seamless-shopping-through-ai-fcc7d2e43c7b)

---

## WhatsApp Business API integration

**Prerequisites:**

1. Meta Business account + WhatsApp Business Platform app
2. Phone number registered to Cloud API
3. Webhook URL pointing to API Gateway
4. Subscribe to `messages` field
5. Env vars: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`

**Endpoints:**

- `GET /webhook/whatsapp` — Meta verification (`hub.challenge`)
- `POST /webhook/whatsapp` — HMAC signature validation, async processing (return 200 quickly)

---

## Tech stack

| Layer | Choice |
|-------|--------|
| **Frontend** | React 18 + TypeScript + Vite |
| **Frontend routing** | React Router (as app grows) |
| **Backend language** | Python 3.12 |
| **Backend framework** | Flask 3.x (REST API + webhooks only) |
| ORM / migrations | SQLAlchemy 2.x + Alembic |
| Validation | Pydantic v2 (API DTOs, webhook payloads) |
| HTTP client (backend) | httpx |
| HTTP client (frontend) | `fetch` via typed API module |
| Zepto integration | Official MCP client (`mcp` Python SDK) |
| Backend testing | pytest + pytest-flask + factory_boy |
| Frontend testing | Vitest + React Testing Library (when needed) |
| IaC | AWS SAM |
| Lint/format | ruff (Python), ESLint (TypeScript) |
| Config | pydantic-settings / python-dotenv |
| Security scanning | `pip-audit`, `npm audit`, optional Bandit; secrets scan in CI |
| Security headers | Flask-Talisman or API Gateway response headers |

---

## Security — major checkpoint (enforced)

Security is a **first-class requirement**, not an afterthought. No feature ships to production without passing the security checklist below. Treat every PR and deploy as a security gate.

### Security principles

1. **Least privilege** — minimal IAM, DB roles, and API access per component
2. **Defense in depth** — validate at edge (API Gateway), app (Pydantic), and DB (constraints)
3. **Fail closed** — reject on auth/signature/validation failure; never silently degrade
4. **No secrets in code** — Secrets Manager / env injection only; `.env` never committed
5. **Audit everything sensitive** — order approvals, admin actions, webhook failures (no raw PII in logs)

### Authentication and authorization

| Surface | Control |
|---------|---------|
| WhatsApp webhooks | HMAC-SHA256 `X-Hub-Signature-256` with constant-time compare; reject unsigned/invalid |
| Family message ingest | Allowlist `family_members.phone_e164` — ignore unknown senders (optional auto-reply) |
| Admin actions (CONFIRM/CANCEL/EDIT) | Verify `from_phone` matches `is_admin` row **and** order is in valid state |
| REST `/api/*` (admin dashboard) | JWT or session auth (Phase 2+); role-based access (`admin` vs `member`) |
| Internal Lambda handlers | Not publicly exposed; invoked only via EventBridge with IAM-scoped roles |
| Zepto MCP OAuth tokens | Encrypted at rest (Secrets Manager); scoped refresh; rotate on compromise |

### Input validation and injection prevention

- **All API inputs** validated with Pydantic v2 schemas — reject unknown fields, enforce types/lengths
- **SQLAlchemy ORM only** — parameterized queries; no raw SQL string concatenation
- **Grocery parser** — sanitize item text length; strip control characters; cap quantity bounds
- **WhatsApp payload** — parse JSON from raw body only after signature verification
- **React** — never use `dangerouslySetInnerHTML`; escape user content; validate API responses with Zod (frontend)

### API and network security

- **HTTPS only** in production (API Gateway + CloudFront enforce TLS 1.2+)
- **Security headers** on all responses:
  - `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`
  - `Content-Security-Policy` on React static host (strict script/style sources)
  - `Referrer-Policy: strict-origin-when-cross-origin`
- **CORS** — explicit allowlist (`localhost:5173` dev; production domain only); no `*` in prod
- **Rate limiting** — API Gateway throttling + per-IP limits on webhook endpoint (WAF optional)
- **Request size limits** — cap webhook body size; reject oversized payloads early
- **CSRF** — not needed for webhook (HMAC); use SameSite cookies + CSRF tokens if session auth added to admin UI

### Secrets and credentials

- **AWS Secrets Manager** for: WhatsApp tokens, Zepto OAuth, DB credentials, Flask `SECRET_KEY`
- **No secrets in logs, errors, or CloudWatch** — redact phone numbers (mask middle digits), never log tokens
- **`.env.example` only** — document variable names; real values local or in Secrets Manager
- **Lambda env** — reference Secrets Manager ARNs, not inline secret values
- **DB credentials** — dedicated app user with minimal grants (no superuser); RDS encryption at rest

### WhatsApp webhook hardening

```python
# Required pattern — verify before parsing JSON
raw_body = request.get_data()  # bytes, untouched
signature = request.headers.get("X-Hub-Signature-256", "")
if not verify_hmac_sha256(APP_SECRET, raw_body, signature):
    return "", 403
```

- Return **200 quickly** after enqueueing async work (avoid Meta retry storms)
- **Idempotency** — unique constraint on `wa_message_id`; ignore duplicates
- **Webhook verify token** — strong random value; reject GET verify with wrong token

### Order placement safety (financial impact)

- **Human-in-the-loop mandatory** — `place_order` only after admin `CONFIRM` in `pending_review` state
- **State machine guards** — reject CONFIRM if order expired, already placed, or cart empty
- **Cart value checks** — configurable min/max order total before allowing CONFIRM
- **Audit trail** — `order_events` table: who confirmed, when, from which phone, cart snapshot hash

### Database security

- Postgres **SSL required** in production (`sslmode=require`)
- **Row-level constraints** — enums, FK cascades, check constraints on status transitions
- **Backups** — automated RDS snapshots; test restore procedure
- **No PII in indexes** unless required; document retention policy for messages

### AWS infrastructure security

- **IAM least privilege** per Lambda (api, cart_sync, daily_order) — separate roles
- **VPC** for RDS — Lambda in VPC with security groups; no public DB access
- **S3 bucket** — block public access; CloudFront OAC for frontend assets
- **API Gateway** — resource policies; optional AWS WAF for DDoS / IP blocklists
- **CloudWatch alarms** — failed auth, 403 spikes, order placement errors
- **Encryption in transit and at rest** — RDS, S3, Secrets Manager

### Frontend (React) security

- **Dependency audit** — `npm audit` in CI; pin lockfile; Dependabot/Renovate
- **CSP** via CloudFront response headers — restrict scripts to self + known CDNs
- **No sensitive data in localStorage** — tokens in httpOnly cookies if session auth added
- **Environment variables** — only `VITE_*` public config; no API secrets in frontend bundle

### Supply chain and CI/CD gates

Every PR must pass before merge:

| Check | Tool |
|-------|------|
| Python dependency vulnerabilities | `pip-audit` |
| Python static security lint | `bandit` (optional, recommended) |
| JS dependency vulnerabilities | `npm audit --audit-level=high` |
| Secret leak detection | `gitleaks` or GitHub secret scanning |
| Lint + tests | ruff, pytest, ESLint, Vitest |

Production deploy additionally requires: SAM/template review, no open security todos marked blocking.

### OWASP-aligned coverage (API + SPA)

| Risk | Mitigation |
|------|------------|
| Broken access control | Phone allowlist, admin role checks, state machine guards |
| Cryptographic failures | TLS everywhere, HMAC webhooks, encrypted secrets/tokens |
| Injection | ORM, Pydantic validation, no raw SQL |
| Insecure design | Human approval before orders; fail-closed auth |
| Security misconfiguration | IaC defaults, no public S3/RDS, security headers |
| Vulnerable components | pip-audit, npm audit, pinned deps |
| Auth failures | Webhook HMAC, admin phone verification, future JWT for dashboard |
| Integrity failures | Idempotent webhooks, signed Meta payloads |
| Logging failures | Structured audit log; PII redaction |
| SSRF | No user-controlled URLs in server-side fetch (Zepto MCP fixed endpoint only) |

### Security testing (ongoing)

- Unit tests for webhook signature verification (valid, invalid, missing, timing-safe)
- Unit tests for admin authorization (wrong phone, wrong state → 403)
- Integration tests for idempotent duplicate webhook delivery
- Periodic manual review of IAM policies and Secrets Manager access

---

## Phased delivery

### Phase 1 — Foundation (MVP without live checkout)
- Flask API scaffold (done — temporary Jinja UI to be replaced)
- React (Vite + TypeScript) scaffold in `frontend/` with coming-soon page
- Remove Flask templates/static; Flask serves `/api/*` and webhooks only
- **Security baseline:** webhook HMAC verification, Pydantic validation, security headers, family phone allowlist, audit log schema, CI secret + dependency scans
- Docker Compose Postgres, Alembic migrations
- Domain models + repositories + services
- WhatsApp webhook (verify, receive, store, parse, auto-reply)
- Admin approval message flow (mock cart data)
- Unit tests for parser, state machine, webhook signature

### Phase 2 — Cart automation
- `DeliveryPlatformPort` + `ZeptoMcpAdapter` (OAuth setup + MCP tool calls)
- Hourly EventBridge cart sync in Lambda
- Product matching confidence scoring

### Phase 3 — Production AWS
- SAM template: Lambda, API Gateway, EventBridge, RDS, Secrets Manager
- S3 + CloudFront for React static build (CSP headers, OAC, no public buckets)
- **Production security:** VPC for RDS, WAF/rate limits, CloudWatch auth alarms, encrypted secrets rotation runbook
- 6 PM daily order handler + COD checkout via Zepto MCP
- CloudWatch alarms (failed jobs, webhook errors)
- README with Meta webhook setup and deployment steps

---

## Key files to create first

1. `pyproject.toml` — Flask API dependencies
2. `frontend/package.json` — React + Vite + TypeScript
3. `frontend/src/pages/Home.tsx` — coming-soon landing page
4. `src/app/__init__.py` — application factory (API-only)
5. `src/app/routes/api/` — JSON REST endpoints
6. `src/app/routes/webhooks.py` — WhatsApp ingress

---

## Open defaults

- **Platform**: Zepto only for v1 (Blinkit can be added later via new `DeliveryPlatformPort` adapter)
- **Review window**: admin must confirm within 30 minutes of 6 PM summary (configurable)
- **Pincode / address**: single household address stored in config/DB
- **Parser**: start with rule-based; add LLM only if family messages are too noisy

---

*Interactive visualization: open [`plan.html`](plan.html) in a browser.*
