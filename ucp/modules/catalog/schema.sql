CREATE SCHEMA IF NOT EXISTS catalog;

-- ADR-011: drops an agent asked UCP to watch. The known_* columns are what the shop said last time, so a change
-- is noticed once and reported once.
CREATE TABLE IF NOT EXISTS catalog.drop_watches (
    id                    uuid PRIMARY KEY,
    agent_id              uuid NOT NULL,
    platform_id           text NOT NULL,
    product_id            text NOT NULL,
    known_state           text NOT NULL,
    known_early_access_at timestamptz,
    known_opens_at        timestamptz,
    next_check_at         timestamptz NOT NULL,
    checked_at            timestamptz,
    created_at            timestamptz NOT NULL DEFAULT now(),
    UNIQUE (agent_id, platform_id, product_id)
);
CREATE INDEX IF NOT EXISTS drop_watches_due ON catalog.drop_watches (next_check_at);

-- Transactional outbox (hard rule 9), the same shape as trade.outbox.
CREATE TABLE IF NOT EXISTS catalog.outbox (
    id           uuid PRIMARY KEY, -- consumers dedupe on this
    seq          bigserial,
    type         text NOT NULL,
    agent_id     uuid NOT NULL,
    payload      jsonb NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    delivered_at timestamptz,
    attempts     int NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS outbox_pending ON catalog.outbox (seq) WHERE delivered_at IS NULL;
-- dead-letter (ADR-010): an event that keeps failing is set aside after many attempts over some minutes, so it
-- cannot block the events behind it. dead_at is set by the relay; ucp.tools.outbox lists and retries them.
ALTER TABLE catalog.outbox ADD COLUMN IF NOT EXISTS first_failed_at timestamptz;
ALTER TABLE catalog.outbox ADD COLUMN IF NOT EXISTS dead_at timestamptz;
