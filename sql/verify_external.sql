SELECT count(*) AS reservations,count(DISTINCT booking_key) AS unique_reservations,
       count(*) FILTER (WHERE arrival_weather_available) AS weather_matches,
       count(*) FILTER (WHERE arrival_calendar_covered) AS calendar_matches
FROM mart.booking_context;

SELECT location_name,count(*) AS days,min(weather_date),max(weather_date)
FROM mart.external_weather_daily GROUP BY location_name;

SELECT source_year,is_global,holiday_types,count(*) AS holidays
FROM mart.external_holidays GROUP BY source_year,is_global,holiday_types ORDER BY source_year;

SELECT count(*) AS tourism_values,count(DISTINCT market_month) AS months
FROM mart.tourism_monthly;

SELECT market_month,observation_value,accommodation_category
FROM mart.tourism_monthly WHERE indicator_code='guests'
AND market_month IN ('2017-01-01','2017-08-01') ORDER BY market_month;

SELECT hotel_name,sum(reservations) AS reservations,count(*) AS months
FROM mart.hotel_market_monthly GROUP BY hotel_name;
