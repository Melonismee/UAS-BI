CREATE TABLE IF NOT EXISTS analytics.cancellation_benchmark (
    run_id uuid PRIMARY KEY REFERENCES analytics.ml_run(run_id),
    report jsonb NOT NULL
);

CREATE OR REPLACE VIEW mart.cancellation_benchmark AS
SELECT b.run_id, b.report
FROM analytics.cancellation_benchmark b
JOIN mart.ml_run r USING (run_id)
WHERE r.matches_current_sources;

GRANT SELECT ON mart.cancellation_benchmark TO nhg_reader;
