-- Migration: Kafka idempotency keys on events/metrics (KAF-17)
--
-- A crash after the Postgres batch commit but before consumer.commit()
-- redelivers the poll batch. The Redis/memory dedup is best-effort
-- (1 h TTL, resets on restart), so redelivery used to land duplicate
-- rows permanently. Persisting message_id with a partial unique index
-- makes the consumer's batched insert idempotent:
-- ON CONFLICT (message_id) WHERE message_id IS NOT NULL DO NOTHING.
--
-- Existing duplicates (same message_id) are removed first — lowest id
-- kept — so the index can be created on live data. Rows inserted by the
-- offline parsers carry no message_id (NULL) and stay unconstrained.

ALTER TABLE events ADD COLUMN IF NOT EXISTS message_id TEXT;
ALTER TABLE metrics ADD COLUMN IF NOT EXISTS message_id TEXT;

DELETE FROM events a
USING events b
WHERE a.id > b.id
  AND a.message_id IS NOT NULL
  AND a.message_id = b.message_id;

DELETE FROM metrics a
USING metrics b
WHERE a.id > b.id
  AND a.message_id IS NOT NULL
  AND a.message_id = b.message_id;

CREATE UNIQUE INDEX IF NOT EXISTS uq_events_message_id
    ON events (message_id) WHERE message_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_metrics_message_id
    ON metrics (message_id) WHERE message_id IS NOT NULL;
