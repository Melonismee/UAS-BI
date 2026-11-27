"""Publish saved cancellation experiments to the dashboard mart."""

import argparse
import json
from pathlib import Path

from psycopg.types.json import Jsonb

from src.booking_pipeline import connect


def publish(benchmark, optimization, training_window):
    run = benchmark["source_run"]
    dates = benchmark["test_booking_dates"]
    if optimization["source_run"] != run or training_window["source_run"] != run:
        raise ValueError("Laporan eksperimen memakai run data mart yang berbeda.")
    if optimization["test_dates"] != dates or training_window["test_period"] != dates:
        raise ValueError("Periode uji laporan eksperimen berbeda.")
    if optimization["finalists"]["baseline_comparable"]["features"] != benchmark["features"] or training_window["features"] != benchmark["features"]:
        raise ValueError("Daftar fitur acuan laporan eksperimen berbeda.")
    baseline = benchmark["results"]["rf"]["original"]
    for previous in (optimization["results"]["baseline_original"], training_window["results"]["fixed_added_features"]):
        if previous["classification"] != baseline["classification"] or previous["priority"] != baseline["priority"]:
            raise ValueError("Hasil Random Forest acuan berbeda.")

    report = {
        "benchmark": benchmark,
        "optimization": {
            name: {key: result[key] for key in ("classification", "refit", "validation", "priority", "refit_test_auc_gap")}
            for name, result in optimization["results"].items() if name != "baseline_comparable"
        },
        "training_window": {name: {key: result[key] for key in ("classification", "priority")}
                            for name, result in training_window["results"].items()},
    }
    snapshots = benchmark["snapshots"]
    with connect() as conn, conn.transaction():
        if conn.execute("SELECT to_regclass('mart.current_classification') AS registry").fetchone()["registry"]:
            raise ValueError("Publikasi klasifikasi aktif dikelola oleh tugas ml_experiments di Airflow.")
        active = conn.execute("""
            SELECT run_id FROM mart.ml_run
            WHERE matches_current_sources AND run_id=%s AND booking_snapshot_id=%s AND external_snapshot_id=%s
        """, (run, snapshots["booking_snapshot_id"], snapshots["external_snapshot_id"])).fetchone()
        if not active:
            raise ValueError("Model aktif atau snapshot data mart berbeda dari hasil eksperimen.")
        conn.execute(Path("sql/007_cancellation_benchmark.sql").read_text(encoding="utf-8"))
        conn.execute("""
            INSERT INTO analytics.cancellation_benchmark (run_id, report) VALUES (%s, %s)
            ON CONFLICT (run_id) DO UPDATE SET report=excluded.report
        """, (run, Jsonb(report)))
    print(f"Hasil perbandingan pembatalan dipublikasikan untuk run {run}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("optimization", type=Path)
    parser.add_argument("training_window", type=Path)
    args = parser.parse_args()
    publish(*(json.loads(path.read_text(encoding="utf-8")) for path in vars(args).values()))
