CREATE SCHEMA IF NOT EXISTS analytics;

CREATE OR REPLACE VIEW mart.booking_scoring_features AS
SELECT c.snapshot_id,c.external_snapshot_id,c.source_row_number,c.hotel_name,
       c.market_segment_name,c.distribution_channel_name,c.guest_country_code,
       r.room_type_code AS reserved_room_type,c.source_attributes->>'meal' AS meal,
       c.lead_time,c.total_nights,c.adults,c.children,c.babies,
       c.arrival_date,c.booking_date_estimated,c.status_date,c.reservation_status,
       c.is_cancellation::int AS target,
       extract(month FROM c.arrival_date)::int AS arrival_month,
       extract(isodow FROM c.arrival_date)::int AS arrival_weekday,
       extract(isodow FROM c.booking_date_estimated)::int AS booking_weekday,
       c.arrival_is_national_public_holiday::int AS arrival_public_holiday,
       c.arrival_is_national_optional_holiday::int AS arrival_optional_holiday,
       c.stay_national_public_holiday_dates::int AS stay_public_holiday_dates,
       c.arrival_calendar_covered,c.stay_calendar_covered,
       (c.source_attributes->>'booking_changes')::integer AS booking_changes_for_audit,
       md5(c.source_attributes::text) AS full_source_row_hash
FROM mart.booking_context c
JOIN dwh.dim_room_type r ON r.room_type_key=c.reserved_room_type_key
;
CREATE OR REPLACE VIEW mart.booking_ml_features AS
SELECT * FROM mart.booking_scoring_features WHERE reservation_status IN ('Canceled','Check-Out');

CREATE TABLE IF NOT EXISTS analytics.ml_run (
    run_id uuid PRIMARY KEY,
    signature text NOT NULL,
    booking_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    external_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    status text NOT NULL CHECK(status IN ('running','completed','failed')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    selected_experiment text,
    config jsonb NOT NULL,
    report jsonb,
    error text
);
ALTER TABLE analytics.ml_run DROP CONSTRAINT IF EXISTS ml_run_signature_key;
CREATE UNIQUE INDEX IF NOT EXISTS ml_run_active_signature_idx ON analytics.ml_run(signature)
WHERE status IN ('running','completed');
CREATE TABLE IF NOT EXISTS analytics.ml_experiment (
    run_id uuid NOT NULL REFERENCES analytics.ml_run,
    experiment text NOT NULL,
    artifact_path text NOT NULL,
    artifact_sha256 text NOT NULL,
    threshold numeric NOT NULL,
    parameters jsonb NOT NULL,
    validation_metrics jsonb NOT NULL,
    test_metrics jsonb NOT NULL,
    PRIMARY KEY(run_id,experiment)
);
CREATE TABLE IF NOT EXISTS analytics.ml_membership (
    run_id uuid NOT NULL REFERENCES analytics.ml_run,
    split text NOT NULL CHECK(split IN ('train','validation','refit','test')),
    source_row_number integer NOT NULL,
    PRIMARY KEY(run_id,split,source_row_number)
);
CREATE TABLE IF NOT EXISTS analytics.ml_prediction (
    run_id uuid NOT NULL REFERENCES analytics.ml_run,
    experiment text NOT NULL,
    split text NOT NULL CHECK(split IN ('validation','test')),
    source_row_number integer NOT NULL,
    probability double precision NOT NULL CHECK(probability BETWEEN 0 AND 1),
    target integer NOT NULL CHECK(target IN (0,1)),
    predicted integer NOT NULL CHECK(predicted IN (0,1)),
    cohort_week date NOT NULL,
    review_date date NOT NULL,
    review_eligible boolean NOT NULL,
    review_rank integer,
    lead_time_rank integer,
    PRIMARY KEY(run_id,experiment,split,source_row_number),
    FOREIGN KEY(run_id,experiment) REFERENCES analytics.ml_experiment(run_id,experiment)
);
CREATE TABLE IF NOT EXISTS analytics.active_ml_run (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    run_id uuid NOT NULL REFERENCES analytics.ml_run
);
CREATE OR REPLACE VIEW mart.ml_run AS
SELECT r.*, (r.booking_snapshot_id=h.snapshot_id AND r.external_snapshot_id=e.snapshot_id) AS matches_current_sources
FROM analytics.ml_run r JOIN analytics.active_ml_run a USING(run_id)
LEFT JOIN audit.active_snapshot h ON h.source_name='hotel'
LEFT JOIN audit.active_snapshot e ON e.source_name='external';
CREATE OR REPLACE VIEW mart.ml_experiments AS
SELECT x.*,r.selected_experiment,(x.experiment=r.selected_experiment) AS is_selected,r.matches_current_sources
FROM analytics.ml_experiment x JOIN mart.ml_run r USING(run_id);
CREATE OR REPLACE VIEW mart.ml_predictions AS
SELECT p.*,r.booking_snapshot_id,r.external_snapshot_id,r.selected_experiment,r.matches_current_sources,
       h.hotel_name,s.market_segment_name,f.lead_time,f.total_nights,
       arrival.full_date AS arrival_date,booking.full_date AS booking_date_estimated,
       'Historical evaluation simulation'::text AS evaluation_context
FROM analytics.ml_prediction p JOIN mart.ml_run r USING(run_id)
JOIN dwh.fact_booking f ON f.snapshot_id=r.booking_snapshot_id AND f.source_row_number=p.source_row_number
JOIN dwh.dim_hotel h ON h.hotel_key=f.hotel_key
JOIN dwh.dim_market_segment s ON s.market_segment_key=f.market_segment_key
JOIN dwh.dim_date arrival ON arrival.date_key=f.arrival_date_key
JOIN dwh.dim_date booking ON booking.date_key=f.booking_date_key;
-- Keep estimates current after initial COPY and before dashboard aggregation.
ANALYZE analytics.ml_run;
ANALYZE analytics.ml_experiment;
ANALYZE analytics.ml_membership;
ANALYZE analytics.ml_prediction;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO nhg_reader;
