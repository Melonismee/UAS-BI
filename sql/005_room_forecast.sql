CREATE TABLE IF NOT EXISTS analytics.room_forecast (
    booking_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    external_snapshot_id text NOT NULL REFERENCES audit.source_snapshot,
    protocol text NOT NULL,
    run_id uuid NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now(),
    report jsonb NOT NULL,
    PRIMARY KEY (booking_snapshot_id,external_snapshot_id,protocol)
);
CREATE OR REPLACE VIEW mart.room_forecast AS
SELECT f.* FROM analytics.room_forecast f
JOIN audit.active_snapshot h ON h.source_name='hotel' AND h.snapshot_id=f.booking_snapshot_id
JOIN audit.active_snapshot e ON e.source_name='external' AND e.snapshot_id=f.external_snapshot_id;
GRANT SELECT ON mart.room_forecast TO nhg_reader;
