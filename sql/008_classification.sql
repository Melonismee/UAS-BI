CREATE TABLE IF NOT EXISTS analytics.classification_run (
    run_id uuid PRIMARY KEY,
    booking_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    external_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    protocol text NOT NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status text NOT NULL CHECK (status IN ('running','failed','completed')),
    airflow_run_id text NOT NULL,
    report jsonb,
    CHECK ((status='completed') = (report IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS classification_success_idx
ON analytics.classification_run(booking_snapshot_id,external_snapshot_id,protocol)
WHERE status='completed';
CREATE OR REPLACE VIEW mart.current_classification AS
SELECT r.run_id,
       CASE WHEN r.status='running' AND NOT EXISTS (
           SELECT 1 FROM pg_locks
           WHERE locktype='advisory' AND granted AND classid=0 AND objid=84102717 AND objsubid=1
             AND database=(SELECT oid FROM pg_database WHERE datname=current_database())
       ) THEN 'failed' ELSE r.status END AS status,
       r.started_at,r.finished_at,r.report,r.airflow_run_id
FROM analytics.classification_run r
JOIN audit.active_snapshot b ON b.source_name='hotel' AND b.snapshot_id=r.booking_snapshot_id
JOIN audit.active_snapshot e ON e.source_name='external' AND e.snapshot_id=r.external_snapshot_id
WHERE r.protocol='classification-2017-v1';
GRANT SELECT ON mart.current_classification TO nhg_reader;
CREATE OR REPLACE VIEW mart.cancellation_benchmark AS
SELECT run_id, jsonb_build_object('benchmark',report) AS report
FROM mart.current_classification WHERE status='completed';
GRANT SELECT ON mart.cancellation_benchmark TO nhg_reader;
