-- Presentation contracts expose only mart objects to the dashboard reader.
CREATE OR REPLACE VIEW mart.dashboard_booking AS
WITH holidays AS (
    SELECT holiday_date,bool_or(is_global AND 'Public'=ANY(holiday_types)) AS national_public
    FROM mart.external_holidays GROUP BY holiday_date
)
SELECT b.snapshot_id,b.source_row_number,b.hotel_name,b.market_segment_name,
       b.distribution_channel_name,b.arrival_date,b.booking_date_estimated,b.status_date,
       b.reservation_status,b.lead_time,b.total_nights,b.adr,b.is_cancellation,b.is_no_show,
       b.is_late_cancellation,b.released_booking_nights,b.quality_flags,
       coalesce(h.national_public,false) AS arrival_public_holiday,
       w.precipitation_mm AS arrival_precipitation_mm,w.temp_max_c AS arrival_temp_max_c,
       b.guest_country_code,room.room_type_code AS reserved_room_type,
       coalesce(nullif(b.source_attributes->>'customer_type',''),'Unknown') AS customer_type,
       prior_weather.precipitation_mm AS lead_weather_mm,
       CASE WHEN b.reservation_status='Check-Out' AND b.adr>=0
            THEN b.adr*b.total_nights END AS room_value_proxy,
       b.adults + coalesce(b.children,0) + b.babies AS total_guests
FROM mart.booking_detail b
JOIN dwh.dim_room_type room ON room.room_type_key=b.reserved_room_type_key
LEFT JOIN holidays h ON h.holiday_date=b.arrival_date
LEFT JOIN mart.external_weather_daily w ON w.weather_date=b.arrival_date
 AND w.location_name=CASE b.hotel_name WHEN 'City Hotel' THEN 'Lisboa' WHEN 'Resort Hotel' THEN 'Algarve' END
LEFT JOIN mart.external_weather_daily prior_weather ON prior_weather.location_name=w.location_name
 AND prior_weather.weather_date=b.arrival_date-8;

CREATE OR REPLACE VIEW mart.dashboard_sources AS
SELECT s.source_name,s.snapshot_id,s.byte_size,s.parser_version,s.ingested_at,a.published_at,
       b.mode AS external_mode,
       CASE WHEN s.source_name='hotel' THEN 'Hotel Booking Demand CSV'
            ELSE 'Open-Meteo, Nager.Date, INE Portugal' END AS source_description
FROM audit.active_snapshot a JOIN audit.source_snapshot s USING(snapshot_id)
LEFT JOIN audit.external_bundle b USING(snapshot_id);

CREATE OR REPLACE VIEW mart.dashboard_runs AS
SELECT run_id,source_name,status,started_at,finished_at,input_rows,accepted_rows,quarantined_rows
FROM audit.pipeline_run;

CREATE OR REPLACE VIEW mart.dashboard_quality AS
SELECT q.check_name,q.issue_count,q.severity,r.source_name,r.run_id
FROM audit.quality_result q JOIN audit.pipeline_run r USING(run_id)
JOIN audit.active_snapshot a ON a.snapshot_id=r.snapshot_id
WHERE r.status='published' AND NOT EXISTS (
    SELECT 1 FROM audit.pipeline_run newer WHERE newer.snapshot_id=r.snapshot_id
      AND newer.status='published' AND newer.started_at>r.started_at
);
GRANT SELECT ON mart.dashboard_booking,mart.dashboard_sources,mart.dashboard_runs,mart.dashboard_quality TO nhg_reader;
