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
CREATE OR REPLACE VIEW mart.current_booking_model_evaluation AS
SELECT r.run_id,r.finished_at,r.report
FROM analytics.classification_run r
JOIN audit.active_snapshot b ON b.source_name='hotel' AND b.snapshot_id=r.booking_snapshot_id
JOIN audit.active_snapshot e ON e.source_name='external' AND e.snapshot_id=r.external_snapshot_id
WHERE r.protocol LIKE 'booking-model-selection-v1/%' AND r.status='completed'
ORDER BY r.finished_at DESC,r.run_id DESC LIMIT 1;
GRANT SELECT ON mart.current_booking_model_evaluation TO nhg_reader;

CREATE OR REPLACE VIEW mart.latest_historical_booking_evaluation AS
SELECT finished_at,report FROM analytics.classification_run
WHERE protocol LIKE 'booking-model-selection-v1/%' AND status='completed'
ORDER BY finished_at DESC,run_id DESC LIMIT 1;
GRANT SELECT ON mart.latest_historical_booking_evaluation TO nhg_reader;

CREATE OR REPLACE VIEW mart.historical_catboost_by_hotel AS
SELECT finished_at, report->'selected_by_hotel' AS hotels
FROM analytics.classification_run
WHERE protocol LIKE 'booking-model-selection-v1/%' AND status='completed'
  AND report->'candidate_plans'->(report->>'selected_before_test')->>'algorithm' = 'catboost'
  AND jsonb_typeof(report->'selected_by_hotel') = 'object'
  AND report->'selected_by_hotel' <> '{}'::jsonb
ORDER BY finished_at DESC, run_id DESC LIMIT 1;
GRANT SELECT ON mart.historical_catboost_by_hotel TO nhg_reader;

CREATE OR REPLACE VIEW mart.cancellation_benchmark AS
SELECT run_id, jsonb_build_object('benchmark',report) AS report
FROM mart.current_classification WHERE status='completed';
GRANT SELECT ON mart.cancellation_benchmark TO nhg_reader;
CREATE TABLE IF NOT EXISTS analytics.rf_booking_score (
    run_id uuid REFERENCES analytics.classification_run NOT NULL,
    source_row_number integer NOT NULL,
    probability double precision NOT NULL CHECK(probability BETWEEN 0 AND 1),
    at_risk boolean NOT NULL,
    PRIMARY KEY(run_id,source_row_number)
);
CREATE OR REPLACE VIEW mart.rf_booking_risk AS
SELECT s.run_id,s.source_row_number,s.probability,s.at_risk,b.hotel_name,b.market_segment_name,
       b.booking_date_estimated,b.arrival_date,b.status_date,b.total_nights
FROM analytics.rf_booking_score s JOIN mart.current_classification r USING(run_id)
JOIN mart.booking_detail b USING(source_row_number)
WHERE r.status='completed';
GRANT SELECT ON mart.rf_booking_risk TO nhg_reader;

CREATE TABLE IF NOT EXISTS analytics.catboost_booking_score (
    run_id uuid REFERENCES analytics.classification_run NOT NULL,
    source_row_number integer NOT NULL,
    probability double precision NOT NULL CHECK (probability BETWEEN 0 AND 1),
    at_risk boolean NOT NULL,
    PRIMARY KEY (run_id,source_row_number)
);
CREATE OR REPLACE VIEW mart.catboost_booking_risk AS
SELECT s.run_id,s.source_row_number,s.probability,s.at_risk,b.hotel_name,b.market_segment_name,
       b.booking_date_estimated,b.arrival_date,b.status_date,b.total_nights
FROM analytics.catboost_booking_score s JOIN mart.current_classification r USING(run_id)
JOIN mart.booking_detail b USING(source_row_number)
WHERE r.status='completed' AND r.report->'models' ? 'catboost';
GRANT SELECT ON mart.catboost_booking_risk TO nhg_reader;
