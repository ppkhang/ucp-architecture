CREATE SCHEMA IF NOT EXISTS trade;

-- No foreign keys into identity: agent_id and link_id are plain ids (one context, one schema).
CREATE TABLE IF NOT EXISTS trade.checkouts (
    id                   uuid PRIMARY KEY,
    agent_id             uuid NOT NULL,
    link_id              uuid NOT NULL,
    platform_id          text NOT NULL,
    platform_user        text NOT NULL,
    platform_checkout_id text NOT NULL,
    items                jsonb NOT NULL,
    region               text NOT NULL,
    proposal             jsonb NOT NULL,
    proposal_hash        text NOT NULL,
    expires_at           timestamptz NOT NULL,
    hold_expires_at      timestamptz,
    -- the user's confirmation, bound to the hash, the user and the agent (hard rule 3)
    confirmed_at         timestamptz,
    confirmed_hash       text,
    confirmed_user       text,
    consumed_at          timestamptz,
    created_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS trade.confirm_states (
    state       text PRIMARY KEY,
    checkout_id uuid NOT NULL REFERENCES trade.checkouts(id),
    expires_at  timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS trade.orders (
    id                uuid PRIMARY KEY,
    checkout_id       uuid NOT NULL UNIQUE REFERENCES trade.checkouts(id),
    agent_id          uuid NOT NULL,
    platform_id       text NOT NULL,
    link_id           uuid NOT NULL,
    idempotency_key   text NOT NULL UNIQUE, -- the key forwarded to the platform, namespaced by agent
    platform_order_id text,
    status            text NOT NULL DEFAULT 'pending_payment',
    payment_status    text NOT NULL DEFAULT 'pending',
    reconciling       boolean NOT NULL DEFAULT true,
    total             bigint,
    payment_url       text,
    created_at        timestamptz NOT NULL DEFAULT now(),
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS orders_platform_order
    ON trade.orders (platform_id, platform_order_id) WHERE platform_order_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS trade.idempotency (
    agent_id     uuid NOT NULL,
    key          text NOT NULL,
    request_hash text NOT NULL,
    response     jsonb, -- NULL while the first request is still running
    created_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (agent_id, key)
);

CREATE TABLE IF NOT EXISTS trade.platform_events (
    platform_id text NOT NULL,
    event_id    text NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (platform_id, event_id)
);

-- Transactional outbox (hard rule 9): written in the same transaction as the state change.
-- agent_id is its own column so the notification context can fan out per agent without reading trade tables.
CREATE TABLE IF NOT EXISTS trade.outbox (
    id           uuid PRIMARY KEY, -- consumers dedupe on this
    seq          bigserial,
    type         text NOT NULL,
    agent_id     uuid NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    delivered_at timestamptz,
    attempts     int NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS outbox_pending ON trade.outbox (seq) WHERE delivered_at IS NULL;
-- dead-letter (ADR-010): an event that keeps failing is set aside after many attempts over some minutes, so it
-- cannot block the events behind it. dead_at is set by the relay; ucp.tools.outbox lists and retries them.
ALTER TABLE trade.outbox ADD COLUMN IF NOT EXISTS first_failed_at timestamptz;
ALTER TABLE trade.outbox ADD COLUMN IF NOT EXISTS dead_at timestamptz;

-- CREATE TABLE IF NOT EXISTS never adds columns to a table from an older step, so changes go here.
ALTER TABLE trade.checkouts ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'open';
ALTER TABLE trade.orders ADD COLUMN IF NOT EXISTS synced_at timestamptz; -- worker poll marker, so updated_at only moves on real changes

-- Step 9: checkout changes, the refund reference, and cancel requests confirmed on the same page (ADR-007).
ALTER TABLE trade.checkouts ADD COLUMN IF NOT EXISTS shipping_method_id text;
ALTER TABLE trade.checkouts ADD COLUMN IF NOT EXISTS promo_code text;
ALTER TABLE trade.checkouts ADD COLUMN IF NOT EXISTS extended_at timestamptz;
ALTER TABLE trade.checkouts ADD COLUMN IF NOT EXISTS failure_code text; -- why the shop refused the order
ALTER TABLE trade.orders ADD COLUMN IF NOT EXISTS refund_ref text; -- tracked by the payment context later (ADR-008)
CREATE INDEX IF NOT EXISTS checkouts_shop_user ON trade.checkouts (platform_id, platform_user);

CREATE TABLE IF NOT EXISTS trade.cancel_requests (
    id              uuid PRIMARY KEY,
    order_id        uuid NOT NULL REFERENCES trade.orders(id) ON DELETE CASCADE,
    agent_id        uuid NOT NULL,
    platform_user   text NOT NULL,
    snapshot        jsonb NOT NULL,
    snapshot_hash   text NOT NULL,
    expires_at      timestamptz NOT NULL,
    confirmed_at    timestamptz,
    confirmed_hash  text,
    confirmed_user  text,
    idempotency_key text, -- set when the confirmation is used; a retry after a lost answer resends this one
    outcome         text, -- NULL until the platform answers: 'cancelled' or 'refused'
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- A confirmation login belongs to a checkout or to a cancel request.
ALTER TABLE trade.confirm_states ALTER COLUMN checkout_id DROP NOT NULL;
ALTER TABLE trade.confirm_states ADD COLUMN IF NOT EXISTS cancel_id uuid REFERENCES trade.cancel_requests(id) ON DELETE CASCADE;

-- What the platform refused while UCP placed or reconciled an order. The order row itself is deleted then (the checkout
-- keeps failure_code and a CheckoutCancelled goes out), so this is the trace of the attempt: key, code, the shop's words.
CREATE TABLE IF NOT EXISTS trade.order_refusals (
    order_id        uuid PRIMARY KEY,
    checkout_id     uuid NOT NULL,
    agent_id        uuid NOT NULL,
    platform_id     text NOT NULL,
    idempotency_key text NOT NULL,
    code            text NOT NULL,
    message         text,
    created_at      timestamptz NOT NULL DEFAULT now()
);
