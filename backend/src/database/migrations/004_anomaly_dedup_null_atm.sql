-- Migration 004 (API-21): anomaly dedup must also cover atm_id IS NULL.
--
-- A plain UNIQUE (anomaly_type, atm_id, detected_at) treats NULL atm_id
-- values as distinct, so A7 anomalies with atm_id NULL never conflict and
-- racing detector workers insert duplicates. PostgreSQL 15+ supports
-- NULLS NOT DISTINCT unique indexes (deployment is PG16); the plain
-- column-list ON CONFLICT in both detectors matches this index.
--
-- Existing duplicates are removed first (lowest id kept, NULL-safe
-- IS NOT DISTINCT FROM comparison) so the swap can run on live data.
-- Idempotent: safe to re-run.

DELETE FROM anomalies a
USING anomalies b
WHERE a.id > b.id
  AND a.anomaly_type = b.anomaly_type
  AND a.atm_id IS NOT DISTINCT FROM b.atm_id
  AND a.detected_at = b.detected_at;

ALTER TABLE anomalies
    DROP CONSTRAINT IF EXISTS uq_anomalies_type_atm_detected;
ALTER TABLE anomalies
    DROP CONSTRAINT IF EXISTS anomalies_anomaly_type_atm_id_detected_at_key;
DROP INDEX IF EXISTS uq_anomalies_type_atm_detected;
DROP INDEX IF EXISTS anomalies_anomaly_type_atm_id_detected_at_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_anomalies_type_atm_detected
    ON anomalies (anomaly_type, atm_id, detected_at) NULLS NOT DISTINCT;
