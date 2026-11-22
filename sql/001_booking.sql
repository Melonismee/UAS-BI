SET ROLE nhg_pipeline;
CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS curated;
CREATE SCHEMA IF NOT EXISTS dwh;
CREATE SCHEMA IF NOT EXISTS mart;

CREATE TABLE IF NOT EXISTS audit.source_snapshot (
    snapshot_id text PRIMARY KEY,
    source_name text NOT NULL,
    sha256 text NOT NULL CHECK (length(sha256) = 64),
    byte_size bigint NOT NULL,
    raw_path text NOT NULL,
    parser_version text NOT NULL,
    ingested_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_name, sha256)
);
CREATE TABLE IF NOT EXISTS audit.pipeline_run (
    run_id uuid PRIMARY KEY,
    snapshot_id text REFERENCES audit.source_snapshot,
    source_name text NOT NULL,
    status text NOT NULL CHECK (status IN ('running', 'published', 'no_op', 'failed')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    input_rows integer,
    accepted_rows integer,
    quarantined_rows integer,
    details jsonb NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS audit.active_snapshot (
    source_name text PRIMARY KEY,
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    published_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit.quality_result (
    run_id uuid NOT NULL REFERENCES audit.pipeline_run,
    check_name text NOT NULL,
    issue_count integer NOT NULL,
    severity text NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    PRIMARY KEY (run_id, check_name)
);
CREATE TABLE IF NOT EXISTS staging.booking (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_row_number integer NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, source_row_number)
);
CREATE TABLE IF NOT EXISTS curated.booking (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_row_number integer NOT NULL,
    arrival_date date NOT NULL,
    booking_date_estimated date NOT NULL,
    status_date date NOT NULL,
    total_nights integer NOT NULL CHECK (total_nights >= 0),
    cancellation_days_before_arrival integer,
    quality_flags text[] NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, source_row_number)
);
CREATE TABLE IF NOT EXISTS audit.quarantine_booking (
    run_id uuid NOT NULL REFERENCES audit.pipeline_run,
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_row_number integer NOT NULL,
    reasons text[] NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (run_id, source_row_number)
);

CREATE TABLE IF NOT EXISTS dwh.dim_date (
    date_key integer PRIMARY KEY,
    full_date date NOT NULL UNIQUE,
    year integer NOT NULL,
    month integer NOT NULL,
    day integer NOT NULL
);
CREATE TABLE IF NOT EXISTS dwh.dim_hotel (
    hotel_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    hotel_name text NOT NULL UNIQUE,
    representative_location text NOT NULL,
    location_is_assumed boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS dwh.dim_market_segment (
    market_segment_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    market_segment_name text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dwh.dim_distribution_channel (
    distribution_channel_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    distribution_channel_name text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dwh.dim_country (
    country_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    guest_country_code text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dwh.dim_room_type (
    room_type_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    room_type_code text NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dwh.fact_booking (
    booking_key bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_row_number integer NOT NULL,
    hotel_key integer NOT NULL REFERENCES dwh.dim_hotel,
    market_segment_key integer NOT NULL REFERENCES dwh.dim_market_segment,
    distribution_channel_key integer NOT NULL REFERENCES dwh.dim_distribution_channel,
    guest_country_key integer NOT NULL REFERENCES dwh.dim_country,
    reserved_room_type_key integer NOT NULL REFERENCES dwh.dim_room_type,
    assigned_room_type_key integer NOT NULL REFERENCES dwh.dim_room_type,
    arrival_date_key integer NOT NULL REFERENCES dwh.dim_date,
    booking_date_key integer NOT NULL REFERENCES dwh.dim_date,
    status_date_key integer NOT NULL REFERENCES dwh.dim_date,
    reservation_status text NOT NULL CHECK (reservation_status IN ('Canceled','No-Show','Check-Out')),
    is_canceled_source boolean NOT NULL,
    lead_time integer NOT NULL CHECK (lead_time >= 0),
    total_nights integer NOT NULL CHECK (total_nights >= 0),
    adults integer NOT NULL CHECK (adults >= 0),
    children integer CHECK (children >= 0),
    babies integer NOT NULL CHECK (babies >= 0),
    adr numeric(12, 2) NOT NULL,
    cancellation_days_before_arrival integer,
    quality_flags text[] NOT NULL,
    source_attributes jsonb NOT NULL,
    UNIQUE (snapshot_id, source_row_number)
);
CREATE INDEX IF NOT EXISTS booking_snapshot_date_idx ON dwh.fact_booking(snapshot_id, arrival_date_key);
CREATE INDEX IF NOT EXISTS booking_hotel_segment_idx ON dwh.fact_booking(hotel_key, market_segment_key);

CREATE OR REPLACE VIEW mart.booking_detail AS
SELECT f.*, h.hotel_name, h.representative_location, s.market_segment_name,
       ch.distribution_channel_name, c.guest_country_code,
       a.full_date AS arrival_date, b.full_date AS booking_date_estimated,
       st.full_date AS status_date,
       (f.reservation_status = 'Canceled') AS is_cancellation,
       (f.reservation_status = 'No-Show') AS is_no_show,
       (f.reservation_status = 'Canceled' AND f.cancellation_days_before_arrival BETWEEN 0 AND 7) AS is_late_cancellation,
       CASE WHEN f.reservation_status = 'Canceled' THEN f.total_nights ELSE 0 END AS released_booking_nights
FROM dwh.fact_booking f
JOIN audit.active_snapshot active ON active.source_name = 'hotel' AND active.snapshot_id = f.snapshot_id
JOIN dwh.dim_hotel h USING (hotel_key)
JOIN dwh.dim_market_segment s USING (market_segment_key)
JOIN dwh.dim_distribution_channel ch USING (distribution_channel_key)
JOIN dwh.dim_country c ON c.country_key = f.guest_country_key
JOIN dwh.dim_date a ON a.date_key = f.arrival_date_key
JOIN dwh.dim_date b ON b.date_key = f.booking_date_key
JOIN dwh.dim_date st ON st.date_key = f.status_date_key;

CREATE OR REPLACE VIEW mart.booking_monthly AS
SELECT snapshot_id, hotel_name, date_trunc('month', arrival_date)::date AS arrival_month,
       market_segment_name, distribution_channel_name,
       count(*) AS reservations,
       count(*) FILTER (WHERE is_cancellation) AS cancellations,
       count(*) FILTER (WHERE is_no_show) AS no_shows,
       count(*) FILTER (WHERE reservation_status = 'Check-Out') AS check_outs,
       count(*) FILTER (WHERE is_cancellation)::numeric / nullif(count(*),0) AS cancellation_rate,
       sum(total_nights) AS booked_nights,
       sum(released_booking_nights) AS released_booking_nights,
       count(*) FILTER (WHERE is_late_cancellation) AS late_cancellations,
       coalesce(sum(total_nights) FILTER (WHERE is_late_cancellation),0) AS late_released_booking_nights
FROM mart.booking_detail
GROUP BY snapshot_id, hotel_name, date_trunc('month', arrival_date)::date,
         market_segment_name, distribution_channel_name;

GRANT USAGE ON SCHEMA mart TO nhg_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO nhg_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA mart GRANT SELECT ON TABLES TO nhg_reader;
RESET ROLE;
