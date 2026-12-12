"""Publish a completed grouped-holdout experiment to the dashboard's Data Mart."""

import argparse
import hashlib
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from psycopg.types.json import Jsonb

from src.booking_pipeline import connect


def publish(path):
    payload = path.read_bytes()
    report = json.loads(payload)
    if (report["split"]["method"] != "StratifiedGroupKFold"
            or report["split"]["identical_source_rows_crossing_splits"] != 0
            or report["candidate_plans"].keys() != report["test"].keys()
            or report["selected_before_test"] not in report["test"]
            or any(result["rows"] != report["split"]["test_rows"] for result in report["test"].values())):
        raise ValueError("Laporan eksperimen tidak sesuai dengan format evaluasi.")
    protocol = "booking-model-selection-v1/" + hashlib.sha256(payload).hexdigest()
    run_id = uuid5(NAMESPACE_URL, "nhg:" + protocol)
    snapshots = report["snapshots"]
    with connect() as conn, conn.transaction():
        conn.execute(Path("sql/008_classification.sql").read_text(encoding="utf-8"))
        active = {row["source_name"]: row["snapshot_id"] for row in conn.execute(
            "SELECT source_name,snapshot_id FROM audit.active_snapshot ORDER BY source_name FOR SHARE"
        )}
        if active != snapshots:
            raise ValueError("Snapshot laporan berbeda dari snapshot Data Mart yang aktif.")
        conn.execute("""
            INSERT INTO analytics.classification_run
                (run_id,booking_snapshot_id,external_snapshot_id,protocol,status,airflow_run_id,finished_at,report)
            VALUES (%s,%s,%s,%s,'completed','manual:booking-model-evaluation',now(),%s)
            ON CONFLICT (run_id) DO NOTHING
        """, (run_id, snapshots["hotel"], snapshots["external"], protocol, Jsonb(report)))
    print("Evaluasi Data Mart", run_id, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    publish(parser.parse_args().report)
