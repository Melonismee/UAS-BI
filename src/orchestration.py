"""Entry points yang digunakan task Airflow tanpa menggandakan logika ETL."""

import argparse
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from src.booking_pipeline import connect, file_hash, load as load_booking, mart_controls, verify
from src.external_pipeline import controls, load as load_external


def run_directory():
    run_id = os.environ["NHG_AIRFLOW_RUN_ID"]
    identifier = hashlib.sha256(run_id.encode()).hexdigest()[:20]
    folder = Path("outputs/orchestration") / identifier
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def save(name, report):
    report["airflow_run_id"] = os.environ["NHG_AIRFLOW_RUN_ID"]
    report["airflow_task_id"] = os.environ["NHG_AIRFLOW_TASK_ID"]
    report["task_try_number"] = int(os.environ["NHG_TASK_TRY_NUMBER"])
    target = run_directory() / f"{name}.json"
    target.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


def check_sources():
    if os.environ.get("NHG_SIMULATE_FAILURE") == "true":
        raise RuntimeError("SIMULATED persistent source failure for Airflow acceptance test")
    if os.environ.get("NHG_SIMULATE_RETRY") == "true" and int(os.environ["NHG_TASK_TRY_NUMBER"]) == 1:
        raise ConnectionError("SIMULATED transient source failure; the next retry may proceed")
    folder = Path("data/input/external")
    paths = [Path("data/input/hotel.csv"), *[folder/name for name in ["ET2015_b.zip","ET_2016.zip","ET_2017.zip"]]]
    if os.environ["NHG_EXTERNAL_MODE"] == "snapshot":
        paths.extend(folder/name for name in ["open_meteo_weather.csv","nager_date_holidays_pt.csv"])
    sources = [{"path":str(path),"bytes":path.stat().st_size,"sha256":file_hash(path)} for path in paths]
    with connect() as conn:
        conn.execute("SELECT 1")
    save("sources", {"status":"ready", "sources":sources})


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),logging.FileHandler("logs/orchestration.log")])
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["check_sources","booking_load","booking_verify","external_load","integrated_verify","ml_experiments"])
    args = parser.parse_args()
    if args.task == "check_sources":
        check_sources()
    elif args.task == "booking_load":
        save("booking", load_booking(Path("data/input/hotel.csv")))
    elif args.task == "booking_verify":
        verify(Path("data/input/hotel.csv"))
    elif args.task == "external_load":
        save("external", load_external(Path("data/input/external"), mode=os.environ["NHG_EXTERNAL_MODE"],
              allow_snapshot_fallback=os.environ.get("NHG_ALLOW_SNAPSHOT_FALLBACK") == "true"))
    elif args.task == "ml_experiments":
        from src.ml_experiments import run
        report = run(k=100)
        save("ml", {"status":report["status"],"run_id":report["run_id"],
                    "selected_experiment":report["selected_experiment"],
                    "booking_snapshot_id":report["booking_snapshot_id"],
                    "external_snapshot_id":report["external_snapshot_id"]})
    else:
        folder = run_directory()
        booking = json.loads((folder/"booking.json").read_text(encoding="utf-8"))
        external = json.loads((folder/"external.json").read_text(encoding="utf-8"))
        with connect() as conn:
            active = {row["source_name"]:row["snapshot_id"] for row in conn.execute("SELECT * FROM audit.active_snapshot")}
            if active.get("hotel") != booking["snapshot_id"] or active.get("external") != external["snapshot_id"]:
                raise ValueError("Snapshot aktif berubah selama run Airflow. Jalankan ulang verifikasi.")
            booking_controls = mart_controls(conn)
            integrated_controls = controls(conn)
            if booking_controls["reservations"] != integrated_controls["reservations"]:
                raise ValueError("Jumlah reservasi pada mart terintegrasi berbeda.")
            if integrated_controls["reservations"] != integrated_controls["unique_reservations"]:
                raise ValueError("Integrasi menggandakan reservasi.")
        save("summary", {"status":"verified","verified_at":datetime.now(timezone.utc).isoformat(),
              "pipeline_run_ids":{"booking":booking["run_id"],"external":external["run_id"]},
              "active_snapshots":active,"booking_controls":booking_controls,"integrated_controls":integrated_controls})


if __name__ == "__main__":
    main()
