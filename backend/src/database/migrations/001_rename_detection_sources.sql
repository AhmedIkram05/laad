-- Migration: Rename anomaly detection sources
-- Old values: CLASSIFIER, SIGNAL_CORRELATOR
-- New values: ML_ENSEMBLE, HEURISTIC
-- ZSCORE stays unchanged
--
-- Migrations are applied manually, so the batching below only matters when
-- the anomalies table is already large: both renames rewrite every matching
-- row. Each source is renamed in batches of 5000. The migration runner
-- (init_db._apply_migrations) executes this file inside the transaction
-- its caller commits, so no explicit BEGIN/COMMIT here: an inner COMMIT
-- would break that atomicity (and an inner BEGIN would warn). An
-- interrupted run rolls back instead of leaving the table half-renamed.
--
-- explanation is free TEXT and legacy rows may hold non-JSON prose. The
-- ::jsonb casts are guarded by CASE on rows whose text looks like a JSON
-- object/array (leading { or [), so non-JSON rows are left untouched
-- instead of aborting startup. Idempotent: renamed rows no longer match.

DO $$
DECLARE
    batch_size CONSTANT int := 5000;
    affected int;
    rename_rec RECORD;
BEGIN
    FOR rename_rec IN
        SELECT * FROM (VALUES
            ('CLASSIFIER', 'ML_ENSEMBLE'),
            ('SIGNAL_CORRELATOR', 'HEURISTIC')
        ) AS v(old_source, new_source)
    LOOP
        LOOP
            UPDATE anomalies
            SET explanation = CASE
                WHEN explanation ~ '^\s*[\{\[]' THEN jsonb_set(
                    explanation::jsonb,
                    '{source}',
                    to_jsonb(rename_rec.new_source)
                )::text
                ELSE explanation
            END
            WHERE id IN (
                SELECT id
                FROM anomalies
                WHERE CASE
                    WHEN explanation ~ '^\s*[\{\[]'
                    THEN (explanation::jsonb)->>'source' = rename_rec.old_source
                END
                ORDER BY id
                LIMIT batch_size
            );
            GET DIAGNOSTICS affected = ROW_COUNT;
            EXIT WHEN affected = 0;
        END LOOP;
    END LOOP;
END $$;
