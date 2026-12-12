CREATE SCHEMA IF NOT EXISTS audit;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS curated;
CREATE SCHEMA IF NOT EXISTS dwh;
CREATE SCHEMA IF NOT EXISTS mart;

CREATE TABLE IF NOT EXISTS audit.external_bundle (
    snapshot_id text PRIMARY KEY REFERENCES audit.source_snapshot,
    mode text NOT NULL CHECK (mode IN ('snapshot','api','snapshot_fallback')),
    manifest jsonb NOT NULL,
    calendar_start date NOT NULL,
    calendar_end date NOT NULL
);
CREATE TABLE IF NOT EXISTS staging.external_record (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_name text NOT NULL,
    source_row_number integer NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (snapshot_id, source_name, source_row_number)
);
ALTER TABLE staging.external_record
    ADD COLUMN IF NOT EXISTS raw_snapshot_id text REFERENCES audit.source_snapshot,
    ADD COLUMN IF NOT EXISTS raw_record_number integer CHECK (raw_record_number > 0);
CREATE TABLE IF NOT EXISTS audit.quarantine_external (
    run_id uuid NOT NULL REFERENCES audit.pipeline_run,
    source_name text NOT NULL,
    source_row_number integer NOT NULL,
    reason text NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (run_id,source_name,source_row_number)
);
CREATE TABLE IF NOT EXISTS curated.external_record (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_name text NOT NULL,
    source_row_number integer NOT NULL,
    attributes jsonb NOT NULL,
    PRIMARY KEY (snapshot_id,source_name,source_row_number)
);
CREATE TABLE IF NOT EXISTS dwh.dim_location (
    location_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    location_name text NOT NULL UNIQUE,
    representative_latitude numeric(9,5) NOT NULL,
    representative_longitude numeric(9,5) NOT NULL,
    mapping_is_assumed boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS dwh.dim_period (
    period_key integer PRIMARY KEY,
    period_start date NOT NULL UNIQUE,
    period_grain text NOT NULL CHECK (period_grain='month')
);
CREATE TABLE IF NOT EXISTS dwh.dim_tourism_indicator (
    indicator_key integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    indicator_code text NOT NULL UNIQUE,
    indicator_name text NOT NULL
);
CREATE TABLE IF NOT EXISTS dwh.fact_weather_daily (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    location_key integer NOT NULL REFERENCES dwh.dim_location,
    date_key integer NOT NULL REFERENCES dwh.dim_date,
    temp_max_c numeric NOT NULL,
    temp_min_c numeric NOT NULL,
    precipitation_mm numeric NOT NULL CHECK (precipitation_mm >= 0),
    wind_speed_max_kmh numeric NOT NULL CHECK (wind_speed_max_kmh >= 0),
    PRIMARY KEY (snapshot_id,location_key,date_key),
    CHECK (temp_min_c <= temp_max_c)
);
CREATE TABLE IF NOT EXISTS dwh.calendar_holiday (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    holiday_number integer NOT NULL,
    date_key integer NOT NULL REFERENCES dwh.dim_date,
    country_code text NOT NULL,
    holiday_name text NOT NULL,
    local_name text NOT NULL,
    is_global boolean NOT NULL,
    is_fixed boolean,
    holiday_types text[] NOT NULL,
    subdivision_codes text[],
    source_year integer NOT NULL,
    quality_flags text[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (snapshot_id,holiday_number)
);
ALTER TABLE dwh.calendar_holiday ADD COLUMN IF NOT EXISTS quality_flags text[] NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS holiday_snapshot_date_idx ON dwh.calendar_holiday(snapshot_id,date_key);
CREATE TABLE IF NOT EXISTS dwh.fact_tourism (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    period_key integer NOT NULL REFERENCES dwh.dim_period,
    indicator_key integer NOT NULL REFERENCES dwh.dim_tourism_indicator,
    region_code text NOT NULL CHECK (region_code='PT'),
    accommodation_category text NOT NULL CHECK (accommodation_category='Total da hotelaria'),
    source_value_thousands numeric NOT NULL CHECK (source_value_thousands >= 0),
    observation_value numeric NOT NULL,
    source_archive text NOT NULL,
    source_table text NOT NULL,
    source_section text NOT NULL,
    source_row_number integer NOT NULL,
    PRIMARY KEY (snapshot_id,period_key,indicator_key,region_code,accommodation_category),
    CHECK (observation_value=source_value_thousands * 1000)
);

CREATE OR REPLACE VIEW mart.external_weather_daily AS
SELECT w.snapshot_id AS external_snapshot_id, l.location_name, dt.full_date AS weather_date,
       w.temp_max_c,w.temp_min_c,w.precipitation_mm,w.wind_speed_max_kmh
FROM dwh.fact_weather_daily w
JOIN audit.active_snapshot a ON a.source_name='external' AND a.snapshot_id=w.snapshot_id
JOIN dwh.dim_location l USING(location_key) JOIN dwh.dim_date dt USING(date_key);

CREATE OR REPLACE VIEW mart.external_holidays AS
SELECT h.snapshot_id,h.holiday_number,h.date_key,h.country_code,h.holiday_name,h.local_name,
       h.is_global,h.is_fixed,h.holiday_types,h.subdivision_codes,h.source_year,
       dt.full_date AS holiday_date,h.quality_flags
FROM dwh.calendar_holiday h
JOIN audit.active_snapshot a ON a.source_name='external' AND a.snapshot_id=h.snapshot_id
JOIN dwh.dim_date dt USING(date_key);

CREATE OR REPLACE VIEW mart.tourism_monthly AS
SELECT t.snapshot_id AS external_snapshot_id,p.period_start AS market_month,
       i.indicator_code,t.region_code,t.accommodation_category,t.source_value_thousands,
       t.observation_value,t.source_archive,t.source_table,t.source_section
FROM dwh.fact_tourism t
JOIN audit.active_snapshot a ON a.source_name='external' AND a.snapshot_id=t.snapshot_id
JOIN dwh.dim_period p USING(period_key) JOIN dwh.dim_tourism_indicator i USING(indicator_key);

CREATE TABLE IF NOT EXISTS dwh.ine_regional_stay_annual (
    snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    raw_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    source_year integer NOT NULL,
    region_name text NOT NULL CHECK (region_name IN ('Lisboa','Algarve')),
    nights_per_guest numeric NOT NULL CHECK (nights_per_guest > 0),
    source_table text NOT NULL,
    source_row_number integer NOT NULL CHECK (source_row_number > 0),
    PRIMARY KEY (snapshot_id,source_year,region_name)
);

CREATE OR REPLACE VIEW mart.ine_regional_stay_annual AS
SELECT t.source_year,t.region_name,t.nights_per_guest,t.source_table,t.source_row_number
FROM dwh.ine_regional_stay_annual t
JOIN audit.active_snapshot a ON a.source_name='external' AND a.snapshot_id=t.snapshot_id;
GRANT SELECT ON mart.ine_regional_stay_annual TO nhg_reader;

CREATE OR REPLACE VIEW mart.booking_context AS
WITH holiday_dates AS (
    SELECT snapshot_id,holiday_date,
           bool_or(is_global AND 'Public'=ANY(holiday_types)) AS national_public,
           bool_or(is_global AND 'Optional'=ANY(holiday_types)) AS national_optional
    FROM mart.external_holidays GROUP BY snapshot_id,holiday_date
)
SELECT b.*, a.snapshot_id AS external_snapshot_id,
       b.arrival_date BETWEEN bundle.calendar_start AND bundle.calendar_end AS arrival_calendar_covered,
       CASE WHEN b.arrival_date BETWEEN bundle.calendar_start AND bundle.calendar_end
            THEN coalesce(h.national_public,false) END AS arrival_is_national_public_holiday,
       CASE WHEN b.arrival_date BETWEEN bundle.calendar_start AND bundle.calendar_end
            THEN coalesce(h.national_optional,false) END AS arrival_is_national_optional_holiday,
       b.arrival_date >= bundle.calendar_start AND
           (b.arrival_date + greatest(b.total_nights-1,0)) <= bundle.calendar_end AS stay_calendar_covered,
       CASE WHEN b.arrival_date >= bundle.calendar_start AND
           (b.arrival_date + greatest(b.total_nights-1,0)) <= bundle.calendar_end
            THEN hs.public_holiday_dates END AS stay_national_public_holiday_dates,
       (w.weather_date IS NOT NULL) AS arrival_weather_available,
       w.temp_max_c AS arrival_temp_max_c,w.temp_min_c AS arrival_temp_min_c,
       w.precipitation_mm AS arrival_precipitation_mm,w.wind_speed_max_kmh AS arrival_wind_speed_max_kmh,
       CASE WHEN b.is_cancellation THEN cw.weather_date IS NOT NULL END AS cancellation_day_weather_available,
       cw.precipitation_mm AS cancellation_day_precipitation_mm,
       cw.wind_speed_max_kmh AS cancellation_day_wind_speed_max_kmh
FROM mart.booking_detail b
LEFT JOIN audit.active_snapshot a ON a.source_name='external'
LEFT JOIN audit.external_bundle bundle ON bundle.snapshot_id=a.snapshot_id
LEFT JOIN holiday_dates h ON h.snapshot_id=a.snapshot_id AND h.holiday_date=b.arrival_date
LEFT JOIN LATERAL (
    SELECT count(*) AS public_holiday_dates FROM holiday_dates days
    WHERE days.snapshot_id=a.snapshot_id AND days.national_public
      AND days.holiday_date >= b.arrival_date AND days.holiday_date < b.arrival_date+b.total_nights
) hs ON true
LEFT JOIN mart.external_weather_daily w
  ON w.weather_date=b.arrival_date AND w.location_name=
     CASE b.hotel_name WHEN 'City Hotel' THEN 'Lisboa' WHEN 'Resort Hotel' THEN 'Algarve' END
LEFT JOIN mart.external_weather_daily cw
  ON b.is_cancellation AND cw.weather_date=b.status_date AND cw.location_name=
     CASE b.hotel_name WHEN 'City Hotel' THEN 'Lisboa' WHEN 'Resort Hotel' THEN 'Algarve' END;

CREATE OR REPLACE VIEW mart.hotel_market_monthly AS
WITH hotel AS (
    SELECT snapshot_id,hotel_name,arrival_month,sum(reservations) AS reservations,
           sum(cancellations) AS cancellations,sum(no_shows) AS no_shows,
           sum(check_outs) AS realized_bookings,sum(booked_nights) AS booked_nights,
           sum(released_booking_nights) AS released_booking_nights
    FROM mart.booking_monthly GROUP BY snapshot_id,hotel_name,arrival_month
), market AS (
    SELECT external_snapshot_id,market_month,
           max(observation_value) FILTER (WHERE indicator_code='guests') AS market_guests,
           max(observation_value) FILTER (WHERE indicator_code='nights') AS market_nights
    FROM mart.tourism_monthly GROUP BY external_snapshot_id,market_month
)
SELECT h.*,m.external_snapshot_id,m.market_guests,m.market_nights,
       'Portugal national; Total da hotelaria'::text AS market_scope,
       h.cancellations::numeric/nullif(h.reservations,0) AS cancellation_rate,
       100*h.realized_bookings::numeric/nullif(first_value(h.realized_bookings)
         OVER (PARTITION BY h.hotel_name ORDER BY h.arrival_month),0) AS realized_bookings_index,
       100*m.market_guests/nullif(first_value(m.market_guests)
         OVER (PARTITION BY h.hotel_name ORDER BY h.arrival_month),0) AS market_guests_index
FROM hotel h LEFT JOIN market m ON m.market_month=h.arrival_month;

GRANT SELECT ON ALL TABLES IN SCHEMA mart TO nhg_reader;
