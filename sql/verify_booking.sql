-- Jalankan sebagai nhg_reader. Tanggal mengikuti kedatangan.
SELECT count(*) AS reservations,
       count(*) FILTER (WHERE is_cancellation) AS cancellations,
       count(*) FILTER (WHERE is_no_show) AS no_shows,
       count(*) FILTER (WHERE reservation_status = 'Check-Out') AS check_outs,
       min(arrival_date) AS first_arrival, max(arrival_date) AS last_arrival
FROM mart.booking_detail;

SELECT count(*) AS late_cancellations, sum(total_nights) AS released_booking_nights,
       sum(total_nights) FILTER (WHERE market_segment_name = 'Online TA') AS online_ta_nights
FROM mart.booking_detail
WHERE hotel_name = 'City Hotel'
  AND arrival_date >= '2016-01-01' AND arrival_date < '2017-01-01'
  AND is_late_cancellation;

-- Tingkat pembatalan dihitung ulang dari pembilang dan penyebut.
SELECT hotel_name, sum(cancellations)::numeric / sum(reservations) AS cancellation_rate,
       sum(reservations) AS reservations, sum(no_shows) AS no_shows
FROM mart.booking_monthly GROUP BY hotel_name;
