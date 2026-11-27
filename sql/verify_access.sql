SELECT current_user, count(*) AS reservations FROM mart.booking_detail GROUP BY current_user;
SELECT has_table_privilege(current_user, 'mart.booking_detail', 'SELECT') AS can_read_mart,
       has_schema_privilege(current_user, 'dwh', 'USAGE') AS can_access_dwh;
SELECT has_table_privilege(current_user, c.oid, 'INSERT') AS can_insert_fact
FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'dwh' AND c.relname = 'fact_booking';
