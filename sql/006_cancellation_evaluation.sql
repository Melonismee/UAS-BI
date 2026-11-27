CREATE TABLE IF NOT EXISTS analytics.cancellation_evaluation_2017 (
    run_id uuid PRIMARY KEY REFERENCES analytics.ml_run(run_id),
    report jsonb NOT NULL
);

CREATE OR REPLACE VIEW mart.cancellation_evaluation_2017 AS
SELECT e.run_id, e.report
FROM analytics.cancellation_evaluation_2017 e
JOIN mart.ml_run r USING (run_id)
WHERE r.matches_current_sources;

GRANT SELECT ON mart.cancellation_evaluation_2017 TO nhg_reader;

CREATE TABLE IF NOT EXISTS analytics.cancellation_priority_2017 (
    run_id uuid NOT NULL REFERENCES analytics.cancellation_evaluation_2017(run_id),
    experiment text NOT NULL,
    cohort_week date NOT NULL,
    source_row_number integer NOT NULL,
    probability double precision NOT NULL CHECK (probability BETWEEN 0 AND 1),
    weekly_rank integer NOT NULL CHECK (weekly_rank > 0),
    PRIMARY KEY (run_id, cohort_week, experiment, weekly_rank)
);

CREATE OR REPLACE VIEW mart.cancellation_priority_2017 AS
SELECT p.*, h.hotel_name, arrival.full_date AS arrival_date, booking.full_date AS booking_date_estimated,
       s.market_segment_name, (b.reservation_status = 'Canceled') AS canceled
FROM analytics.cancellation_priority_2017 p
JOIN mart.ml_run r USING (run_id)
JOIN dwh.fact_booking b ON b.snapshot_id=r.booking_snapshot_id AND b.source_row_number=p.source_row_number
JOIN dwh.dim_hotel h USING (hotel_key)
JOIN dwh.dim_date arrival ON arrival.date_key=b.arrival_date_key
JOIN dwh.dim_date booking ON booking.date_key=b.booking_date_key
JOIN dwh.dim_market_segment s USING (market_segment_key)
WHERE r.matches_current_sources;

GRANT SELECT ON mart.cancellation_priority_2017 TO nhg_reader;
