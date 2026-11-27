"""Entry points yang digunakan task Airflow tanpa menggandakan logika ETL."""

import argparse
import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

<<<<<<< HEAD
from src.booking_pipeline import archive, connect, load as load_booking, mart_controls, verify
from src.external_pipeline import controls, load as load_external
from src.external_sources import CSV_SOURCES, INE_SOURCES, archive_external, fetch_json, read_external

HOTEL_INPUT = Path("data/input/hotel.csv")
EXTERNAL_INPUT = Path("data/input/external")
=======
from src.booking_pipeline import connect, file_hash, load as load_booking, mart_controls, verify
from src.external_pipeline import controls, load as load_external
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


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
<<<<<<< HEAD
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    temporary.replace(target)
    print(json.dumps(report, indent=2, default=str))


def source_report():
    report = json.loads((run_directory() / "sources.json").read_text(encoding="utf-8"))
    if any(not source.get("raw_path", "").startswith("s3://") for source in report["sources"]):
        raise ValueError("Run ini masih menunjuk arsip lokal. Buat DAG run baru dengan MinIO aktif.")
    return report


def fetch_for_run(url, run_id, source_name, filename, params, timeout, attempts):
    report_name = f"api-{Path(filename).stem}"
    report_path = run_directory() / f"{report_name}.json"
    if report_path.exists():
        manifest = json.loads(report_path.read_text(encoding="utf-8"))["manifest"]
        if manifest["endpoint"] != url or manifest["parameters"] != (params or {}):
            raise ValueError("Parameter API berubah. Buat run baru untuk memperoleh snapshot baru.")
        return json.loads(read_external(manifest)), manifest

    payload, manifest = fetch_json(url, run_id, source_name, filename, params, timeout, attempts)
    save(report_name, {"manifest":manifest})
    return payload, manifest


=======
    target.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(json.dumps(report, indent=2, default=str))


>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
def check_sources():
    if os.environ.get("NHG_SIMULATE_FAILURE") == "true":
        raise RuntimeError("SIMULATED persistent source failure for Airflow acceptance test")
    if os.environ.get("NHG_SIMULATE_RETRY") == "true" and int(os.environ["NHG_TASK_TRY_NUMBER"]) == 1:
        raise ConnectionError("SIMULATED transient source failure; the next retry may proceed")
<<<<<<< HEAD
    if not os.environ.get("NHG_MINIO_ENDPOINT"):
        raise RuntimeError("MinIO belum dikonfigurasi pada scheduler Airflow. Bangun dan buat ulang container scheduler.")
    with connect() as conn:
        conn.execute("SELECT 1")
    mode = os.environ["NHG_EXTERNAL_MODE"]
    fallback = os.environ.get("NHG_ALLOW_SNAPSHOT_FALLBACK") == "true"
    if (run_directory() / "sources.json").exists():
        previous = source_report()
        if (previous.get("external_mode"), previous.get("allow_snapshot_fallback")) != (mode, fallback):
            raise ValueError("Mode sumber pada run ini sudah ditetapkan. Buat run baru untuk menggantinya.")
        save("sources", previous)
        return

    run_id = os.environ["NHG_AIRFLOW_RUN_ID"]
    sources = [archive(HOTEL_INPUT, run_id)]
    sources.extend(archive_external(f"ine_{year}", EXTERNAL_INPUT / filename, run_id, "INE ZIP/CSV")
                   for year, filename in INE_SOURCES)
    if mode == "snapshot" or fallback:
        sources.extend(archive_external(source, EXTERNAL_INPUT / filename, run_id, "CSV extracted by user")
                       for source, filename, _ in CSV_SOURCES)
    save("sources", {"status":"ready", "external_mode":mode, "allow_snapshot_fallback":fallback, "sources":sources})
=======
    folder = Path("data/input/external")
    paths = [Path("data/input/hotel.csv"), *[folder/name for name in ["ET2015_b.zip","ET_2016.zip","ET_2017.zip"]]]
    if os.environ["NHG_EXTERNAL_MODE"] == "snapshot":
        paths.extend(folder/name for name in ["open_meteo_weather.csv","nager_date_holidays_pt.csv"])
    sources = [{"path":str(path),"bytes":path.stat().st_size,"sha256":file_hash(path)} for path in paths]
    with connect() as conn:
        conn.execute("SELECT 1")
    save("sources", {"status":"ready", "sources":sources})
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),logging.FileHandler("logs/orchestration.log")])
    parser = argparse.ArgumentParser()
    parser.add_argument("task", choices=["check_sources","booking_load","booking_verify","external_load","integrated_verify","ml_experiments"])
    args = parser.parse_args()
    if args.task == "check_sources":
        check_sources()
<<<<<<< HEAD
    elif args.task in {"booking_load", "booking_verify", "external_load"}:
        inputs = source_report()
        archived = {source["source_name"]: source for source in inputs["sources"]}
        if args.task == "booking_load":
            save("booking", load_booking(HOTEL_INPUT, archived=archived["hotel"]))
        elif args.task == "booking_verify":
            verify(HOTEL_INPUT, archived=archived["hotel"])
        else:
            save("external", load_external(EXTERNAL_INPUT, mode=inputs["external_mode"],
                  allow_snapshot_fallback=inputs["allow_snapshot_fallback"], fetcher=fetch_for_run, archived=archived))
    elif args.task == "ml_experiments":
        if os.environ.get("NHG_INGESTION_ONLY") == "true":
            raise SystemExit(99)
        from src.classification_run import run
        verified = json.loads((run_directory() / "summary.json").read_text(encoding="utf-8"))
        save("ml", run(verified["active_snapshots"]))
=======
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
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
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
<<<<<<< HEAD
              "staging_rows":{"booking":booking.get("staging_rows"),"external":external.get("staging_rows")},
=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
              "active_snapshots":active,"booking_controls":booking_controls,"integrated_controls":integrated_controls})


if __name__ == "__main__":
    main()
