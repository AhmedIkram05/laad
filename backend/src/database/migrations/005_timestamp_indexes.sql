-- Migration 005 (API-24): leading-column timestamp indexes for range
-- analytics queries that filter on timestamp/detected_at without an
-- atm_id, is_active, or anomaly_type prefix. Idempotent.

CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_source_time ON events(source, timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_timestamp ON metrics(timestamp);
CREATE INDEX IF NOT EXISTS idx_metrics_source_time ON metrics(source, timestamp);
CREATE INDEX IF NOT EXISTS idx_anomalies_detected_at ON anomalies(detected_at);
CREATE INDEX IF NOT EXISTS idx_anomalies_active_detected_severity
    ON anomalies(is_active, detected_at, severity);
