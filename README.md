<div align="center">

# UCP: Universal Commerce Protocol

**One shared gateway for AI Agents to shop across many platforms, where the user is always the one who clicks agree.**

*Building an open and extensible system architecture for the Universal Commerce Protocol (UCP)*

[![CI](https://github.com/ppkhang/ucp-architecture/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ppkhang/ucp-architecture/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-1f2937?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-1f2937?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-1f2937?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-1f2937?logo=redis&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-1f2937)

[What is UCP?](#what-is-ucp) · [Implementation](#v11-implementation-in-progress) · [Try it out](#try-it-out) · [How it works](#how-it-works) · [STATIX](#test-platform-statix) · [Medusa](#test-platform-medusa) · [ADR](docs/adr/) · [API spec](specs/openapi.yaml)

**Project 2** · Semester 2, 2025-2026 · Faculty of Software Engineering, UIT - VNU<br>
**Student:** Phạm Phú Khang (23520706) · **Advisor:** MSc Nguyễn Công Hoan

</div>

---

## What is UCP?

UCP is an open standard protocol that lets AI Agents interact with e-commerce platforms (Shopify, Tiki, Shopee...) to shop on the user's behalf. UCP solves this problem: each platform has its own API, so an AI Agent has to integrate with each platform separately, which is time-consuming and does not scale.

| A protocol, not an app | Human-in-the-loop | Open and extensible |
|:---:|:---:|:---:|
| UCP is a specification + reference implementation | The Agent does not place orders on its own, the User must confirm | Add new platforms/services without changing old code |

## Architecture

```
AI Agent → UCP Gateway → Identity Service
                       → Catalog Service
                       → Trade Service → Payment Service (Mock)
                       → Notification Service
```

| v1.0 design | |
|---|---|
| **6 services** | Gateway, Identity, Catalog, Trade, Payment, Notification |
| **36 components** | across all services |
| **18 API endpoints** | 16 HTTP paths, Hybrid REST + JSON-RPC, 18 error codes |
| **5 databases** | DB per service (data isolation), 17 tables |
| **13 containers** | Docker Compose: 6 services, 5 PostgreSQL, Redis, RabbitMQ |
| **Analysis** | 41 domain events, 25 business rules, 13 risks, 9 use cases |

## v1.1 (proposal, November 2026)

After the defense, the v1.0 design was walked through failure scenarios (2 Agents buying the last item, a timeout after payment, an Agent confirming an order by itself, RabbitMQ or Redis going down...). The results and the revised design are in [`docs/UCP_v1.1_Addendum.md`](docs/UCP_v1.1_Addendum.md):

- **Part A:** 19 corrections (figures and names that disagreed between sections).
- **Part B:** 18 design weaknesses. Root cause: Trade treated stock, prices and orders as UCP's data, while the platform is the one that actually holds them.
- **Part C:** the v1.1 design, with the platform as the source of truth, together with [ADR-006 to ADR-010](docs/adr/). ADR-011 (drops, v1.2) and ADR-012 (honeytoken API keys, v1.2.1) were added later.
- **Part D:** the implementation order if UCP is built as running software.

v1.1 is a post-defense design and is not part of the submitted report. It is being implemented step by step, see [v1.1 implementation](#v11-implementation-in-progress). Changes to each file are listed in [`CHANGELOG.md`](CHANGELOG.md).

## v1.1 implementation (in progress)

> [!WARNING]
> **Under construction, not ready for real use.** Steps 1 to 10 are done, step 11 (deploy) is postponed with no date yet. There is no public demo before Drop 001 (20 December 2026). There are 3 platforms: the mock platform (`mock_platform/`), [STATIX](#test-platform-statix) and [Medusa](#test-platform-medusa). With STATIX and Medusa, browsing, account linking, ordering, paying (pretend), cancelling and webhooks have all been tried on a local machine. To connect with Claude: see the MCP server section below.

Implemented following `docs/UCP_v1.1_Addendum.md` part D (an 11-step build order). Python 3.12, FastAPI, modular monolith.

| Step | Content | Status |
|------|----------|------------|
| 1 | Repo skeleton, Docker Compose (Postgres, Redis), `/health`, CI | Done |
| 2 | [`specs/openapi.yaml`](specs/openapi.yaml), enum of 23 error codes | Done |
| 3 | Mock platform (OAuth, hold, orders, signed webhooks) | Done |
| 4 | Identity: agent registration, API key, `/v1/auth/token` (5-minute JWT), UserLink through the fake shop's OAuth | Done |
| 5 | Catalog: search, details, price, stock through the fake shop's adapter (UC-01) | Done |
| 6 | Trade: create checkout, the user's confirmation page, `confirm_order`, webhook, order `placed` (first end-to-end slice) | Done |
| 7 | Reliability: outbox, ExpiryWorker, OrderSyncWorker (reconciliation + order polling), platform token refresh, retry of stuck idempotency | Done |
| 8 | Notification: per-agent event log, SSE `/v1/events/stream`, replay `/v1/events?after=` | Done |
| 9 | Order cancellation (paid orders go through the confirmation page, clicking agree executes it right away), `select_shipping_method`, `apply_promotion`, `extend_checkout`, `cancel_checkout`, BR-26 | Done |
| 10 | MCP server (`mcp_server/`): 16 tools, stdio and Streamable HTTP with OAuth | Done. Tried in Claude chat through a custom connector. The last change (clicking agree executes right away) has only passed automated tests |
| 11 | Deploy | Postponed, no date yet |

Added after step 10 (see [`CHANGELOG.md`](CHANGELOG.md)):

- **Drops (ADR-011, v1.2):** intents `watch_drop` and `unwatch_drop` (only need `read_catalog`), DropWatcher, `availability_type: upcoming`. So far it only runs with the mock platform: STATIX does not send `drop` data yet.
- **Multi-platform search:** `GET /v1/products` accepts `platform_id` as a comma-separated list of up to 5 platforms. Results are merged, with `partial: true` when a platform does not answer. Details, price and stock are still single-platform.
- **Honeytoken API keys (ADR-012, v1.2.1):** honeytoken keys are stored as hashes. Hitting one returns exactly the same response as a wrong key and records a warning (table `identity.honeytoken_hits`, plus one rate-limited log line). Create and view them with `python -m ucp.tools.honeytoken new --planted-at "<where it is planted>"` and `hits`. Only plant honeytoken keys at deploy time.

- **Rate limits and quota (v1.2 part C):** each Agent is limited to 60 calls per minute (`RATE_LIMIT_PER_MINUTE`, 429 `UCP_RATE_LIMITED`) and 1000 `POST /v1/intent` per UTC day (`DAILY_INTENT_QUOTA`, 429 `UCP_QUOTA_EXCEEDED`), counted in Redis, with a `Retry-After` header. **Redis is required** (`REDIS_URL`) to run UCP and the tests. When Redis is down, read calls use an in-process counter, while `POST /v1/intent` is rejected with 503.
- **Additional reliability:** the outbox has a dead-letter (`python -m ucp.tools.outbox dead` and `retry`), a platform token rejected with 401 is refreshed once and the call is retried, and an order rejected by the platform during reconciliation leaves a trace in `trade.order_refusals`. Details are in [How it works](#how-it-works).

### Try it out

```bash
cp .env.example deploy/.env   # then set POSTGRES_PASSWORD, MOCK_WEBHOOK_SECRET, JWT_SECRET, TOKEN_KEY
python -c "import secrets;print(secrets.token_urlsafe(48))"                                 # value for JWT_SECRET
python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"    # value for TOKEN_KEY

docker compose -f deploy/docker-compose.yml up -d --build   # api :8000, mock platform :9000
curl localhost:8000/health
# fake shop UI (local use only, /_admin has no authentication yet): http://localhost:9000  (add ?view=testing to show the testing buttons)

pip install -e ".[dev]"
pytest   # needs Postgres and Redis both running (docker compose up -d postgres redis)
```

**Running and testing:** the tests need both Postgres and Redis. Redis db 15 belongs to the tests and is wiped on every run, so do not point `REDIS_URL` at a db you need to keep. Run one `pytest` process at a time, because the tests share that Postgres and Redis.

Compose does not start without `JWT_SECRET` or `TOKEN_KEY`: these two keys no longer have public default values. If you run outside compose without setting them, new keys are generated on every startup, so tokens and linked accounts stop working after each restart. The account linking flow does not work inside compose yet (the api needs separate internal and public addresses for the fake shop). The whole purchase flow has been run fully with `pytest` and uvicorn.

### Test platform: STATIX

[STATIX](https://github.com/ppkhang/STATIX) is a separate store (Next.js, Postgres) that sells numbered drops, built to try out UCP. It is the second platform after the mock platform, connected through the adapter in [`ucp/adapters/statix/`](ucp/adapters/statix/). STATIX is not deployed yet and only has pretend payment (no real money).

| Actions through UCP with `platform_id=statix` | Status |
|---|---|
| Search, product details, price, stock | Done |
| Account linking (OAuth), quote, shipping fee | Done |
| Hold (checkout), extend, release | Done. One number per product per person, held for about 10 minutes |
| Place order, pay (pretend), view order | Done. STATIX reports through a signed webhook. If the webhook is lost, UCP asks again on its own within about 30 seconds |
| Cancel order | Done. Unpaid orders are cancelled immediately. For paid orders the user agrees on the confirmation page, the number is voided and there is a refund |

It has been tried through the UCP API (REST) with STATIX on a local machine, with both apps running. It has not been tried from an Agent through MCP yet. Each platform has its own circuit breaker (after 5 consecutive failures it rejects for 15 seconds). Not done yet: real payment, choosing an address on the confirmation page (STATIX uses the user's default address), multi-step refunds.

Configuration (`.env`): `STATIX_CLIENT_SECRET` and `STATIX_WEBHOOK_SECRET` must equal STATIX's `UCP_CLIENT_SECRET` and `UCP_WEBHOOK_SECRET`. If left empty, STATIX linking or webhooks are disabled.

To try it: start STATIX following its README (port 3000 by default), set `STATIX_BASE_URL` in `.env` if it differs from `http://localhost:3000`, then call `/v1/products?platform_id=statix`.

### Test platform: Medusa

A self-hosted Medusa shop built to try out UCP. It is the third platform, connected through the adapter in [`ucp/adapters/medusa/`](ucp/adapters/medusa/). The shop is a separate project and is not part of this repo. Payment is pretend only.

| Actions through UCP with `platform_id=medusa` | Status |
|---|---|
| Search, product details | Done |
| Account linking (OAuth) | Done |
| Checkout, place order, pay (pretend), view order, look up by idempotency key | Done. No stock hold: the proposal says "stock not guaranteed", and `create_checkout` can return `UCP_INSUFFICIENT_STOCK` |
| Cancel order | Done. Unpaid orders are cancelled immediately. For paid orders the user agrees on the confirmation page and gets a refund |
| Webhook | Done. Signed. If the webhook is lost, UCP asks again on its own within about 30 seconds |

UCP does not store addresses: delivery uses the default address in the user's Medusa account. If there is none, the shop refuses (`UCP_FORBIDDEN`) and the user has to add an address in the shop. Medusa is not a drop-based platform.

Configuration (`.env`): `MEDUSA_BASE_URL` (default `http://localhost:9100`), `MEDUSA_PUBLISHABLE_KEY` (empty disables Medusa), `MEDUSA_CLIENT_ID`, `MEDUSA_CONFIRM_CLIENT_ID`, `MEDUSA_CLIENT_SECRET` (empty disables linking), `MEDUSA_WEBHOOK_SECRET` (empty rejects webhooks).

To try it: start the Medusa shop following its README (port 9100), fill in the values above in `.env`, then call `/v1/products?platform_id=medusa`.

### MCP server (connecting Claude to UCP)

Run UCP on your machine (not through compose). Set `JWT_SECRET` and `TOKEN_KEY` in the `.env` file in the root folder, start Postgres, then open 2 terminals (PowerShell):

```powershell
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d postgres
$env:MOCK_WEBHOOK_URL="http://127.0.0.1:8000/v1/platform-events/mock"; .venv\Scripts\python -m uvicorn mock_platform.main:app --port 9000
$env:WORKERS_INTERVAL_SECONDS="2"; .venv\Scripts\python -m uvicorn ucp.api.main:app --port 8000
```

`WORKERS_INTERVAL_SECONDS` must be greater than 0 for events to reach the Agent. Install and create the Agent once (put the printed `UCP_API_KEY=...` line into `.env`):

```powershell
.venv\Scripts\python -m pip install -e ".[dev,mcp]"
.venv\Scripts\python -m mcp_server register
```

**Local (stdio), for Claude Code.** Run from the root folder of the repo:

```powershell
claude mcp add ucp --env UCP_API_KEY=<key> -- D:\VSCode\UCP\.venv\Scripts\python.exe -m mcp_server
```

**Custom connector (HTTP + OAuth).** The connector calls from Anthropic's servers, so it needs a public HTTPS address. Only the MCP server needs to be public. UCP, the mock platform and the confirmation page stay on `localhost` (open them on this same machine).

1. Open a tunnel: `cloudflared tunnel --url http://127.0.0.1:8765`, and take the `https://….trycloudflare.com` address.
2. Set `MCP_PUBLIC_URL` (that address) and `MCP_OWNER_PASSWORD` (12 characters or more) in `.env`, then run `.venv\Scripts\python -m mcp_server http`.
3. In Claude, add a custom connector with the URL `<address>/mcp`, and sign in with the owner password.
4. Turn off the tunnel when the demo is done. The server keeps logins in memory: after a restart you have to add the connector again.

Structure: `ucp/` (API, each platform's adapter is in `ucp/adapters/`), `mock_platform/` (mock platform), `mcp_server/` (MCP), `specs/openapi.yaml` (API contract), `deploy/` (compose), `tests/`.

## How it works

This describes what the code currently does (not the v1.0 design). Where the code differs from the docs, it is marked "(code)". The underlying rules are in [`AGENTS.md`](AGENTS.md) section 3 and [ADR-006 to ADR-012](docs/adr/).

### 1. Layers and modules

<details>
<summary>View diagram and details</summary>

A single FastAPI process (modular monolith). Each context has its own Postgres schema, with no cross-schema joins. Modules talk through service functions or events.

```mermaid
flowchart LR
    Agent["AI Agent"] --> MCP["MCP server"]
    MCP -->|"HTTP /v1"| GW
    subgraph UCP["UCP api"]
        GW["Gateway: JWT, rate limit, quota"]
        ID["identity"]
        CA["catalog"]
        TR["trade"]
        NO["notification"]
        WK["workers: expiry, order sync, drop watcher, relay"]
    end
    GW --> ID
    GW --> CA
    GW --> TR
    GW --> NO
    GW -.-> RD[("Redis: counters")]
    ID --> PG[("PostgreSQL: schemas identity, catalog, trade, notification")]
    TR --> PG
    CA --> PG
    NO --> PG
    TR -->|"outbox"| NO
    CA -->|"outbox"| NO
    WK --> TR
    WK --> CA
    TR --> AD["adapters: one timeout and breaker per platform"]
    CA --> AD
    ID --> SH
    AD --> SH["Platforms: mock, statix, medusa"]
    SH -->|"signed webhook"| TR
```

- The actual schemas in the code are `identity`, `catalog`, `trade`, `notification`. There is no `payment` module yet (code): UCP only stores `payment_status` and `refund_ref` in `trade.orders`.
- `outbox` exists in two schemas (`trade`, `catalog`). The relay delivers events to `notification.record` within the same process, there is no RabbitMQ yet.
- Workers run inside the api process when `WORKERS_INTERVAL_SECONDS` is greater than 0. Order in each round: expiry, order sync, drop watcher, outbox relay. A failing worker does not block the others.
- Each platform has a 3-second timeout, its own connection pool and circuit breaker: after 5 consecutive failures it fails fast for 15 seconds, then lets one trial request through. Only connection errors, timeouts and 5xx count. Breaker state lives in each process (code).

</details>

### 2. Authentication and gateway

<details>
<summary>View diagram and details</summary>

An API key is exchanged for a JWT that lives 5 minutes. Every call rechecks the agent in Postgres and counts the limits in Redis.

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as UCP api
    participant D as Postgres
    A->>G: POST /v1/auth/token with X-API-Key
    G->>D: find agent by the key's hash
    alt key correct and agent active
        G-->>A: 5-minute JWT and list of scopes
    else wrong key
        G-->>A: 401 UCP_UNAUTHORIZED
    else honeytoken key
        G-->>A: 401 UCP_UNAUTHORIZED same as a wrong key
        G->>D: record the honeytoken hit after responding
    end
```

```mermaid
flowchart TD
    Call["Call with Bearer JWT"] --> J{"JWT valid and agent active"}
    J -->|"no"| E1["401 or UCP_SESSION_EXPIRED or UCP_AGENT_SUSPENDED"]
    J -->|"yes"| R{"Count against 60 per minute"}
    R -->|"over"| E2["429 UCP_RATE_LIMITED with Retry-After"]
    R -->|"ok"| I{"Is it POST /v1/intent"}
    I -->|"no"| OK["handle the read call"]
    I -->|"yes"| Q{"Redis is alive"}
    Q -->|"no"| E3["503 UCP_PLATFORM_UNAVAILABLE"]
    Q -->|"yes"| Q2{"Count against 1000 per UTC day"}
    Q2 -->|"over"| E4["429 UCP_QUOTA_EXCEEDED with Retry-After"]
    Q2 -->|"ok"| K["check Idempotency-Key then run the intent"]
```

- An API key only grants `read_catalog`. With an `active` UserLink it also gets `view_order`, `create_order`, `cancel_order`.
- The confirmation page's token (which has a `purpose` claim) shares the signing key but is rejected as an agent session.
- Redis down: read calls use an in-process counter (each instance counts on its own), and `POST /v1/intent` is rejected with 503 because money writes must not run without a shared counter. After a Redis error, UCP skips Redis for 5 seconds instead of waiting for a timeout on every request.
- The `Retry-After` header comes from the error's `details.retry_after`: until the end of the minute, until the end of the UTC day, or 5 seconds when Redis is down.
- Honeytoken keys (ADR-012): only looked up after the real keys fail to match. The response is identical to a wrong key. The recording (table `identity.honeytoken_hits`, at most one log line every 10 minutes per honeytoken and source) runs after the response has been sent. The source is the connection address, `X-Forwarded-For` is not trusted.

</details>

### 3. Account linking (OAuth with the platform)

<details>
<summary>View diagram and details</summary>

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as UCP api
    participant U as User
    participant S as Platform
    A->>G: POST links with platform_id
    G-->>A: auth_url with a single-use state
    A->>U: give auth_url
    U->>S: sign in and agree at the platform
    S-->>U: redirect to /oauth/callback with code and state
    U->>G: GET /oauth/callback
    G->>S: exchange code for access and refresh tokens
    G->>S: GET me to get the user id
    G->>G: encrypt the tokens, store them apart from UserLink
    G-->>U: linked page
```

1. The state starts with `l_` (linking) or `c_` (confirmation page). The callback uses the prefix to choose identity or trade. The state is single-use, and a `pending` link lives 10 minutes.
2. Platform tokens are encrypted with Fernet (`TOKEN_KEY`) and stored in `identity.platform_tokens`, separate from `identity.user_links`. They are never returned or logged.
3. When calling the platform with an access token that is about to expire, UCP refreshes first: it exchanges the refresh token for a new pair and replaces both (the platform rotates refresh tokens). The token row is locked for the duration of the call so two requests do not use the same refresh token.
4. The platform returns 401 for a token UCP believed was still valid: the adapter asks identity (`renew_rejected`) to refresh that exact link once, then calls again with the same Idempotency-Key. Only tokens UCP has seen in memory (the latest 4096 tokens) can be refreshed. After a restart it returns `UCP_LINK_EXPIRED` as before.
5. Dead refresh token (`INVALID_GRANT`): the link becomes `expired`, `UCP_LINK_EXPIRED` is returned, and the user links again. `INVALID_CLIENT` is a UCP configuration error, returns 500 and does not touch the link.
6. If `TOKEN_KEY` changes or is lost, tokens cannot be decrypted: `UCP_LINK_EXPIRED`, but the link is not marked as expired, so restoring the key makes all links usable again.
7. Unlinking (`DELETE .../links/{id}`) deletes the tokens immediately. The agent's next call is refused with `UCP_NO_USER_LINK`.

</details>

### 4. Search, products and drops

<details>
<summary>View diagram and details</summary>

```mermaid
flowchart TD
    Q["GET /v1/products?platform_id=a,b"] --> N{"How many platforms"}
    N -->|"one"| S1["ask one platform, the platform's error is the answer"]
    N -->|"2 to 5"| P["ask in parallel, each platform has its own timeout and breaker"]
    P --> F{"Which platforms did not answer"}
    F -->|"some platforms"| PT["merge results, partial is true"]
    F -->|"no platform answered"| ER["UCP_PLATFORM_UNAVAILABLE error"]
    F -->|"no platform failed"| AL["merge results, partial is false"]
    S1 --> L["filter category and max_price, then paginate"]
    PT --> L
    AL --> L
```

- Search always asks the platform live. There is no cache yet (code). Details, price and stock (`/v1/products/{id}`, `/price`, `/stock`) are for one platform at a time. Stock is for display only, the platform decides at checkout.
- An error other than `UCP_PLATFORM_UNAVAILABLE` on one platform (for example a platform that does not exist) makes the whole call fail, it does not become `partial`.
- `availability_type`: `in_stock`, `partial`, `out_of_stock`, or `upcoming` when the product is a drop that has not opened yet. The drop status is always the platform's (`scheduled` becomes `upcoming`, `public` becomes `open`...), not computed from UCP's clock.

</details>

### 5. From checkout to order (UC-02)

<details>
<summary>View diagram and details</summary>

Main flow. Part 1: creating the proposal and the user agreeing.

```mermaid
sequenceDiagram
    participant A as Agent
    participant T as Trade
    participant S as Platform
    participant U as User
    A->>T: intent create_checkout with Idempotency-Key
    T->>T: check UserLink and the BR-26 limit
    T->>S: createCheckout, platform holds stock if supported
    S-->>T: final total and hold expiry
    T->>T: save proposal, proposal_hash, expires_at
    T-->>A: proposal, confirm_url, expires_at
    A->>U: give confirm_url
    U->>T: GET /v1/confirm/id
    T-->>U: redirect to sign in at the platform, state c_
    U->>S: sign in with the platform account
    S-->>U: back to /oauth/callback
    U->>T: callback
    T-->>U: page showing the stored snapshot and the agree button
```

1. `expires_at` is the smaller of the checkout TTL (30 minutes) and the platform's hold expiry. If the platform does not hold stock (Medusa), `proposal.stock_guaranteed` is `false` and the page says "Stock is not guaranteed by the shop".
2. BR-26: at most 3 open checkouts per platform account, counted across all agents (an advisory lock per account so two agents cannot both take the last slot). Three checkouts expiring in a row blocks for 10 minutes. Both return `UCP_QUOTA_EXCEEDED`.
3. The confirmation page only shows the snapshot UCP stored (escaped), never anything the Agent sent. The callback must sign in as exactly the linked platform account, otherwise `UCP_FORBIDDEN`. The platform token from this sign-in is discarded, only the identity is used.
4. The page signs a 10-minute token containing the checkout, user, `proposal_hash` and `purpose`. A `confirm` token can never be used for cancellation and vice versa.
5. (code) UCP's confirmation page has no address selection step as `AGENTS.md` section 3 says. STATIX and Medusa use the user's default address at the platform.

Part 2: clicking agree, placing the order, paying.

```mermaid
sequenceDiagram
    participant U as User
    participant T as Trade
    participant S as Platform
    participant A as Agent
    U->>T: POST /v1/confirm, click agree
    T->>T: record a confirmation bound to the hash and user
    T->>S: getQuote to check the price
    T->>T: consume the confirmation and create the order row in one transaction
    T->>S: placeOrder with UCP's key
    S-->>T: order pending_payment and payment_url
    T-->>U: redirect to the platform's payment page
    U->>S: pay
    S->>T: signed order.paid webhook
    T->>T: pending_payment to placed, write OrderPlaced to outbox
    A->>T: confirm_order with Idempotency-Key
    T-->>A: return the existing order and payment_url
```

6. Clicking agree runs the same `confirm_order` as the Agent's intent (ADR-007, amended 25 November 2026), with its own key `page-<checkout_id>`. The key forwarded to the platform is prefixed with the agent (`agent_id:key`) because the platform's keys are global.
7. Check order: UserLink still alive, then price. If the platform quotes a price higher than the proposal, `UCP_PRICE_CHANGED` is returned and the confirmation is not consumed. If the price is lower or equal, the order goes ahead.
8. The confirmation is consumed with a single conditional `UPDATE`: confirmed, unused, `confirmed_hash = proposal_hash`, `confirmed_user = platform_user`, checkout still `open` and not expired. If it does not match, `UCP_CONFIRMATION_REQUIRED`. A confirmation can be used exactly once.
9. If the Agent calls `confirm_order` after the page has already placed the order, it gets that order back (no second order). The same applies if the page gets a second click or the agent arrives first. MCP `confirm_order` with `wait_for_user=true` retries every 5 seconds for up to 50 seconds while the user has not clicked.
10. Lost webhook: OrderSyncWorker asks the platform again (`getOrder`) for active orders at least 30 seconds after they were last touched, then applies the status through the same `apply_status` function as the webhook.
11. Webhook: the HMAC signature is verified on the raw bytes, a timestamp off by more than 5 minutes is rejected, and a duplicate event ID is dropped (`trade.platform_events`). A webhook that arrives before UCP has written `platform_order_id` is not recorded, and the platform resends it or the worker catches up.
12. Order status only changes according to the transition table (see section 9). If the cache missed a few steps, UCP follows the shortest path and emits an event for each step.

The timeout path when placing an order (hard rule 5: no blind resending):

```mermaid
flowchart TD
    P["placeOrder with key"] --> R{"Result"}
    R -->|"order exists"| OK["save platform_order_id, reconciling is false"]
    R -->|"timeout"| G["getOrder by idempotency key"]
    G -->|"order exists"| OK
    G -->|"not there yet"| W["order stays reconciling"]
    W --> SW["OrderSyncWorker after 30 seconds"]
    SW --> G2["getOrder by key, only then place again with the same key"]
    G2 --> R
    R -->|"platform refuses: out of stock, expired, not found or bad request"| D["delete the order row, write trade.order_refusals"]
    D --> F["checkout becomes failed, emit CheckoutCancelled"]
```

- Only four codes are treated as a definitive refusal by the platform: `UCP_INSUFFICIENT_STOCK`, `UCP_CHECKOUT_EXPIRED`, `UCP_NOT_FOUND`, `UCP_BAD_REQUEST`. Other errors (platform not answering, breaker open) keep the order in `reconciling` for retry.
- The order row is deleted but `trade.order_refusals` keeps a trace: the key, the error code and the platform's message. The checkout keeps `failure_code`, and later commands return that exact reason instead of "expired".
- A `reconciling` order is refused by `cancel_order` (`UCP_BAD_REQUEST`, try again later). The confirmation page then tells the user not to buy again.

</details>

### 6. Order cancellation (UC-03)

<details>
<summary>View diagram and details</summary>

```mermaid
flowchart TD
    C["intent cancel_order"] --> L["UserLink still alive"]
    L --> G["getOrder directly from the platform, do not trust the cache"]
    G --> X{"Status at the platform"}
    X -->|"already cancelled"| DN["update cache, return result"]
    X -->|"pending_payment and unpaid"| UP["cancelOrder only_if_unpaid"]
    X -->|"paid or being paid"| NC["needs the user's confirmation"]
    UP -->|"platform cancels and alerts the user"| DN2["confirmed_by_user is false"]
    UP -->|"platform reports it is paid"| NC
    NC --> RQ["create cancel_request, UCP_CONFIRMATION_REQUIRED with confirm_url"]
    RQ --> AG["user signs in, views the snapshot, agrees"]
    AG --> CX["cancelOrder with UCP's key"]
    CX -->|"success"| DN3["cancelled, refund_ref if paid"]
    CX -->|"platform refuses"| CN["UCP_CANNOT_CANCEL"]
```

| | Unpaid order | Paid or being-paid order |
|---|---|---|
| Condition | `pending_payment` and payment `pending` or `failed`, read directly from the platform | every other case that can still be cancelled |
| User click needed | No (ADR-007 exception) | Yes, through the confirmation page |
| What the platform does | Checks "unpaid" and cancels in one step, then alerts the user | Cancels, refunds, returns `refund_ref` |
| Result for the Agent | `confirmed_by_user: false` | `refund_ref` and `order_url` |

- UCP does not refuse based on the cache, because the cache may be stale. Only the platform says no. If the platform refuses, the cancel request records `outcome = refused` and the next time the Agent gets `UCP_CANNOT_CANCEL` right away, without making the user agree again.
- A cancel request lives 30 minutes. Its snapshot contains the order, item names and total, and does not show the Agent's `reason`. The confirmation is bound to the snapshot hash and the user, and is used only once with one key. If the response is lost, retry with that same key.
- Cancellation where the platform times out: UCP asks `getOrder`. If it sees `cancelled` it counts as done, and if not certain it reports an error so the caller retries with the same key.
- Refunds: UCP only stores `refund_ref` (code: the adapters have no `getRefund` yet) and does not execute refunds (ADR-008).

</details>

### 7. Idempotency, outbox, expiry and events

<details>
<summary>View diagram and details</summary>

```mermaid
flowchart TD
    I["POST /v1/intent with Idempotency-Key"] --> K{"Does this agent already have the key"}
    K -->|"no"| RUN["insert row, run intent, save result"]
    K -->|"yes, different body"| CF["UCP_IDEMPOTENCY_CONFLICT"]
    K -->|"yes, still running"| CF2["UCP_IDEMPOTENCY_CONFLICT"]
    K -->|"yes, finished"| RP["return the saved result"]
    RUN -->|"error"| FR["delete the key so the agent can retry"]
```

- A key is unique per agent and remembered for 24 hours. A request hung (crashed) for more than 2 minutes is forgotten. Only successful results are saved: errors release the key, and retrying is safe because order placement is idempotent at the platform through the forwarded key.

```mermaid
sequenceDiagram
    participant T as Trade or Catalog
    participant O as outbox
    participant R as Relay
    participant N as notification
    T->>O: write event in the same transaction as the state change
    R->>O: take undelivered events by seq
    R->>N: call the in-process handler
    N->>N: write notification.events per agent, dedupe by event id
    R->>O: mark as delivered
```

- The relay keeps order by `seq`, with one relay per schema at a time (advisory lock). If a handler fails, `attempts` is incremented and later events wait.
- Dead-letter: after 10 failures spread over at least 5 minutes, the event is set aside (`dead_at`, ERROR log) and later events move on, so one broken event does not block messages for all agents. View and retry: `python -m ucp.tools.outbox dead` and `python -m ucp.tools.outbox retry <schema> <event_id>`.
- ExpiryWorker reads `expires_at` in the `trade` schema and does not use a broker, so it keeps running when the broker is down. It marks overdue `open` or `updating` checkouts as `expired` (batches of 100, `SKIP LOCKED`), writes `CheckoutExpired`, then releases the hold if still alive (best effort, otherwise it expires on its own at the platform).
- Events for agents: `GET /v1/events?after=<seq>` replays, `GET /v1/events/stream` is SSE. Each agent has its own increasing `seq`. A new stream only sends new events. `Last-Event-ID` resumes after that seq. The stream closes after 300 seconds so the client reconnects. Heartbeat every 15 seconds. Permissions are rechecked on every poll, and unlinking hides order events.
- (code) The stream reads the log by polling every 1 second instead of the per-instance fanout in addendum C5, so every instance sees every event without a broker.
- Current events: `OrderPlaced`, `OrderCancelled`, `OrderStatusChanged`, `PaymentFailed`, `CheckoutExpired`, `CheckoutCancelled`, `CheckoutExtended`, `ShippingMethodSelected`, and `DropOpened`, `DropSoldOut`, `DropClosed`, `DropRescheduled`.

</details>

### 8. Drops

<details>
<summary>View diagram and details</summary>

```mermaid
sequenceDiagram
    participant A as Agent
    participant C as Catalog
    participant W as DropWatcher
    participant S as Platform
    participant N as notification
    A->>C: intent watch_drop only needs read_catalog
    C->>S: getProduct to check it is a drop
    C->>C: save catalog.drop_watches and next_check_at
    W->>C: when due, claim the product's watches
    W->>S: one getProduct per product per round
    W->>C: on status change, write a Drop event to catalog.outbox
    C->>N: relay puts the event into the log
    A->>N: GET /v1/events?after
```

- Each agent can watch at most 20 drops. Everyone watching the same product shares one schedule, so the number of calls to the platform scales with products, not agents.
- Polling rate: 5 minutes when far off, 15 seconds in the last 10 minutes before opening, 30 seconds after opening, never below 15 seconds. MCP waits by asking UCP every 5 seconds so it does not use up all 60 calls per minute.
- `Drop*` events are readable with the `read_catalog` scope. All other events need `view_order`. A watch is deleted automatically when the drop is `sold_out` or `closed`, or when the product disappears (treated as `closed`).
- Buying still needs a UserLink and clicking agree like any order. So far it only runs with the mock platform (CHANGELOG): STATIX does not send `drop` data yet.

</details>

### 9. State machines

<details>
<summary>View diagram and details</summary>

Orders (table `ORDER_TRANSITIONS`, anything not in the table is ignored):

```mermaid
stateDiagram-v2
    [*] --> pending_payment
    [*] --> pre_ordered
    pending_payment --> placed: webhook paid
    pending_payment --> cancelled
    pre_ordered --> processing
    pre_ordered --> cancelled
    placed --> processing
    placed --> cancelled
    processing --> shipped
    processing --> cancelled
    shipped --> delivered
    delivered --> [*]
    cancelled --> [*]
```

Payment (column `payment_status` in `trade.orders`) and refunds:

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> succeeded
    pending --> failed
    failed --> succeeded: pay again
    succeeded --> [*]
```

```mermaid
stateDiagram-v2
    [*] --> initiated
    initiated --> completed
    initiated --> failed
    completed --> [*]
    failed --> [*]
```

Checkout (column `status` in `trade.checkouts`):

```mermaid
stateDiagram-v2
    [*] --> open
    open --> updating: change shipping, promo code, extend, cancel
    updating --> open: done
    open --> expired: past deadline
    updating --> expired: past deadline
    updating --> cancelled: agent cancels
    open --> failed: platform refuses the order
    expired --> [*]
    cancelled --> [*]
    failed --> [*]
```

- (code) The payment state machine in `AGENTS.md` section 7 has `processing` and `failed_final` (retry up to 3 times). The code only has `pending`, `succeeded`, `failed`. Refunds: UCP only keeps `refund_ref` and does not track `initiated` or `completed` yet. `reservation` is not a separate column yet either.
- A used checkout stays `open` with `consumed_at` set. The order status lives in `trade.orders`. Changing shipping or the promo code creates a new checkout at the platform, a new snapshot and hash, and the old confirmation is cleared. `extend_checkout` works only once and never goes past the hold expiry.

</details>

### 10. Comparing the three platforms

<details>
<summary>View diagram and details</summary>

| | mock | statix | medusa |
|---|---|---|---|
| Stock hold | Yes, 600 seconds | Yes, about 10 minutes, one number per product per person | No. The proposal says "stock not guaranteed", `UCP_INSUFFICIENT_STOCK` can come at checkout creation |
| Delivery address | UCP does not ask (code) | The user's default address at STATIX | The default address at Medusa, `UCP_FORBIDDEN` if there is none |
| Payment page | The mock platform's `/pay/{order}`, succeeds or fails according to the test mode | STATIX's pretend payment | Pretend payment page via the `/ucp` route |
| Payment deadline | 1800 seconds, after which the platform cancels on its own (`order.cancelled` webhook) | Set by STATIX | Set by Medusa |
| Cancel unpaid | Atomic `only_if_unpaid`, the user receives an alert | Cancels immediately | Cancels immediately, one step under a lock |
| Cancel paid | User agrees, there is a `refund_ref` | User agrees, the number is voided, there is a refund | User agrees, refund first then cancel |
| Webhook | Signed, the `webhook_error` mode deliberately signs wrongly | Signed (`x-statix-*`) | Signed (`x-medusa-*`). (code) The adapter's `capabilities()` says `webhooks: false` |
| Drops | Yes (`/_admin/products/{id}/drop`) | The adapter has the mapping, but STATIX does not send `drop` data yet | No |
| Status mapping | Used as is | Reuses the mock adapter, adds `CAP_REACHED` to `UCP_MAX_PER_USER` | `canceled` becomes `cancelled`, paid becomes `placed`, the rest `pending_payment`. Payment `succeeded`, `failed` or `pending` is derived from the `paid` and `payment_failed` flags |

Mock platform test modes: `always_succeed`, `always_fail`, `random`, `webhook_error`, `slow`. The STATIX and Medusa adapters inherit from the mock platform's adapter, so they share the call framework, breaker and error code mapping.

</details>

## Deliverables

<details>
<summary><b>Architecture</b></summary>

| File | Description |
|------|-------|
| `docs/adr/` | 12 ADRs in Markdown (001 to 005 from v1.0, 006 to 010 proposed in v1.1, 011 v1.2, 012 v1.2.1) |
| `deliverables/ADRs.docx` | Word version of the ADRs |
| `deliverables/C4Model.docx` | C4 Level 1 to 3, Level 4 for extension interfaces |
| `deliverables/Bounded Context Map.docx` | Context map across 6 Bounded Contexts |
| `deliverables/APISpec.docx`, `specs/APISpecs.md` | 18 endpoints, 18 error codes, v1.1 changes |
| `deliverables/RiskAnalysis.docx` | 13 risks, Risk Matrix, new v1.1 risks |
| `deliverables/ProtocolComparison.docx` | Comparison of MCP, OpenAPI, GraphQL |

</details>

<details>
<summary><b>Business Analysis</b></summary>

| File | Description |
|------|-------|
| `deliverables/CungCoNenTang.docx` | Foundation research: market, customers, BMC |
| `deliverables/Vision + Stake Analysis + Cap Map.docx` | Vision, stakeholders, Capability Map |
| `deliverables/BizArch.docx` | Value Stream, processes, Business Objects, 25 Business Rules |
| `deliverables/ObjChain_KPI.docx` | Objective Chain and 16 KPIs |
| `deliverables/PeopleSystemModel.docx` | 9 Use Cases, Roles/Permissions, State Tables, Decision Tables |
| `deliverables/ProjectCharter.docx` | Project Charter |

</details>

<details>
<summary><b>Data</b></summary>

| File | Description |
|------|-------|
| `deliverables/DataModels.docx` | ERD, Data Dictionary (17 tables), Relationships |
| `deliverables/Domain Events.xlsx` | 41 domain events (sheet v1.1: 6 proposed events) |
| `deliverables/TraceabilityMatrix.xlsx` | UC → Service → Component → API → BR (sheet v1.1: ADR-006 to 010) |
| `deliverables/ReportTable.docx` | 20 reports |
| `deliverables/TechStack.xlsx` | Stack, design patterns, methodology |

</details>

<details>
<summary><b>Reference</b></summary>

| File | Description |
|------|-------|
| `deliverables/DA2_23520706_PhamPhuKhang.pdf`, `.docx` | Full project report, revised per the v1.0 corrections and with section 5.6 proposing v1.1 |
| `docs/UCP_Glossary.md` | Glossary |
| `docs/UCP_v1.1_Addendum.md`, `deliverables/UCP_v1.1_Addendum.docx` | Corrections and v1.1 proposal |
| `diagrams/` | All diagrams (BizArch, C4, Data, People & Systems) |

</details>

## Tech Stack
- **API:** Python / FastAPI
- **Database:** PostgreSQL 16 (5 instances)
- **Cache:** Redis 7
- **Message Broker:** RabbitMQ 3.13
- **Deployment:** Docker Compose (dev) / Kubernetes (production)

This is the stack of the v1.0 design. The v1.1 implementation runs one PostgreSQL with one schema per context, and RabbitMQ is only added when there is a second consumer (see ADR-010).

## ADR Summary
| ADR | Decision |
|-----|----------|
| ADR-001 | Hybrid Sync + Async (HTTP + RabbitMQ) |
| ADR-002 | Dual Auth (API Key + OAuth 2.1 + JWT) |
| ADR-003 | DB per Service |
| ADR-004 | Hybrid REST + JSON-RPC |
| ADR-005 | Payment Mock (Strategy Pattern) |
| ADR-006 | v1.1: The platform is the source of truth |
| ADR-007 | v1.1: User confirmation happens outside the Agent |
| ADR-008 | v1.1: The platform is the merchant of record |
| ADR-009 | v1.1: One shared gateway for multiple platforms |
| ADR-010 | v1.1: Outbox, idempotency, ExpiryWorker |
| ADR-011 | v1.2: Drop support, watched with `watch_drop` |
| ADR-012 | v1.2.1: Honeytoken API keys |

---

<div align="center"><sub>Project 2 · UIT · 2026</sub></div>
