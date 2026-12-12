"""Train and atomically publish the historical classification comparison."""
import os
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb

import joblib
import pandas as pd
from src.booking_pipeline import connect, copy_rows
from src.ml_algorithm_benchmark import train_benchmark
from src.ml_balanced_optimization import REFERENCE
from src.ml_experiments import feature_columns, fetch_data
from src.ml_point_in_time_features import add_booking_features

PROTOCOL = "classification-2017-v1"
RF = {"max_depth": 12, "min_samples_leaf": 5, "max_features": "sqrt", "class_weight": None}
TEST_DATES = ["2017-01-02", "2017-08-31"]


def active(conn, lock=False):
    query = "SELECT source_name,snapshot_id FROM audit.active_snapshot ORDER BY source_name"
    rows = conn.execute(query + (" FOR SHARE" if lock else "")).fetchall()
    return {row["source_name"]: row["snapshot_id"] for row in rows}


def publish_scores(conn, run_id, report):
    start, end = report["test_booking_dates"]
    rows = conn.execute("""SELECT * FROM mart.booking_scoring_features
        WHERE booking_date_estimated<=%s AND arrival_date>%s AND status_date>%s
        ORDER BY source_row_number""", (end,start,start)).fetchall()
    data = add_booking_features(pd.DataFrame(rows))
    artifact = joblib.load(Path(report["artifact_directory"]) / "rf.joblib")
    if artifact["features"] != report["features"] or data.source_row_number.duplicated().any():
        raise ValueError("Identitas reservasi atau fitur model tidak sesuai.")
    probability = artifact["model"].predict_proba(data[report["features"]])[:,1]
    threshold = report["models"]["rf"]["thresholds"]["original"]
    copy_rows(conn, "analytics.rf_booking_score", ["run_id","source_row_number","probability","at_risk"],
              ((run_id,int(row),float(score),bool(score>=threshold)) for row,score in zip(data.source_row_number,probability,strict=True)))


def run(expected):
    with connect() as conn:
        # A session lock is released even if Airflow terminates the process.
        conn.execute("SELECT pg_advisory_lock(84102717)")
        if not conn.execute("SELECT to_regclass('mart.booking_scoring_features') AS view").fetchone()["view"]:
            conn.execute(Path("sql/003_ml.sql").read_text(encoding="utf-8"))
        conn.execute(Path("sql/008_classification.sql").read_text(encoding="utf-8"))
        conn.execute("""UPDATE analytics.classification_run SET status='failed',finished_at=now()
                        WHERE status='running'""")
        with conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            if active(conn, lock=True) != expected:
                raise ValueError("Snapshot berubah setelah verifikasi Data Mart.")
            previous = conn.execute("SELECT run_id,report FROM mart.current_classification WHERE status='completed'").fetchone()
            if previous:
                if not conn.execute("SELECT 1 FROM analytics.rf_booking_score WHERE run_id=%s LIMIT 1",(previous["run_id"],)).fetchone():
                    publish_scores(conn, previous["run_id"], previous["report"])
                return {"status":"completed","run_id":str(previous["run_id"]),"reused":True,"snapshots":expected}
            run_id = str(uuid4())
            conn.execute("""INSERT INTO analytics.classification_run
                (run_id,booking_snapshot_id,external_snapshot_id,protocol,status,airflow_run_id)
                VALUES (%s,%s,%s,%s,'running',%s)""",
                (run_id,expected["hotel"],expected["external"],PROTOCOL,os.environ["NHG_AIRFLOW_RUN_ID"]))
        try:
            data = add_booking_features(fetch_data(conn))
            if data.snapshot_id.iloc[0] != expected["hotel"] or data.external_snapshot_id.iloc[0] != expected["external"]:
                raise ValueError("Versi data fitur berubah sebelum pelatihan.")
            reference = dict(run_id=run_id, booking_snapshot_id=expected["hotel"], external_snapshot_id=expected["external"],
                             experiments={REFERENCE: dict(features=feature_columns(REFERENCE), parameters=RF)})
            cohort = dict(booking_dates=TEST_DATES, rows=int(data.booking_date_estimated.between(*TEST_DATES).sum()),
                          classification_f1={REFERENCE: {"threshold": 0.3363993670261683}})
            report = train_benchmark(data, reference, cohort)
            with conn.transaction():
                if active(conn, lock=True) != expected:
                    raise ValueError("Snapshot berubah saat model dilatih. Publikasi dibatalkan.")
                publish_scores(conn, run_id, report)
                conn.execute("""UPDATE analytics.classification_run SET report=%s,status='completed',finished_at=now()
                                WHERE run_id=%s""",(Jsonb(report),run_id))
                if os.environ.get("NHG_SIMULATE_ML_RETRY")=="true" and os.environ.get("NHG_TASK_TRY_NUMBER")=="1":
                    raise RuntimeError("Uji pemulihan sebelum publikasi klasifikasi.")
        except Exception:
            conn.execute("UPDATE analytics.classification_run SET status='failed',finished_at=now() WHERE run_id=%s",(run_id,))
            raise
    return {"status":"completed","run_id":run_id,"reused":False,"snapshots":expected,
            "validation_winner":report["selected_before_test"],"artifact_directory":report["artifact_directory"]}
