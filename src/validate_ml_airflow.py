"""Uji integrasi ML melalui scheduler tanpa melatih ulang sumber yang sama."""

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from src.booking_pipeline import connect, file_hash
from src.validate_airflow import DAG_PATH, authenticate, request, run_case, wait_for_dag


def registry_state():
    with connect() as conn:
        runs = conn.execute("SELECT run_id,status FROM analytics.ml_run ORDER BY started_at,run_id").fetchall()
        active = conn.execute("SELECT run_id,status,matches_current_sources FROM mart.ml_run").fetchone()
    return {"runs": runs, "active": active}


def main():
    token = authenticate()
    wait_for_dag(token)
    deadline = time.monotonic() + 180
    while True:
        tasks = request(DAG_PATH + "/tasks", token=token)["tasks"]
        if {task["task_id"] for task in tasks} == {
            "check_sources", "booking_load", "booking_verify", "external_load",
            "integrated_verify", "ml_experiments",
        }:
            break
        if time.monotonic() > deadline:
            raise TimeoutError("DAG enam task belum terdaftar.")
        time.sleep(5)
    request(DAG_PATH, "PATCH", {"is_paused": False}, token)
    before = registry_state()
    if not before["active"] or not before["active"]["matches_current_sources"]:
        raise AssertionError("Eksperimen acuan belum tersedia untuk snapshot aktif.")
    report = json.loads(Path("outputs/latest_ml_run.json").read_text(encoding="utf-8"))
    artifacts = {result["artifact_path"]: file_hash(Path(result["artifact_path"]))
                 for result in report["experiments"].values()}
    case = run_case(token, "ml_integration", {
        "external_mode": "snapshot", "allow_snapshot_fallback": False,
        "simulate_retry": False, "simulate_failure": False,
    }, "success")
    after = registry_state()
    if before != after:
        raise AssertionError("Run identik seharusnya tidak menambahkan eksperimen baru.")
    if any(file_hash(Path(path)) != checksum for path, checksum in artifacts.items()):
        raise AssertionError("Artefak berubah pada pengujian no-op.")
    identifier = hashlib.sha256(case["run_id"].encode()).hexdigest()[:20]
    ml_summary = json.loads((Path("outputs/orchestration") / identifier / "ml.json").read_text(encoding="utf-8"))
    if (ml_summary["run_id"] != str(after["active"]["run_id"])
            or ml_summary["selected_experiment"] != report["selected_experiment"]
            or ml_summary["airflow_run_id"] != case["run_id"]
            or ml_summary["status"] != "completed"):
        raise AssertionError("Ringkasan ML tidak cocok dengan registry aktif.")
    result = {"verified_at": datetime.now(timezone.utc).isoformat(), "status": "verified",
              "case": case, "ml_summary": ml_summary,
              "same_source_no_retraining": True, "artifact_checksums_unchanged": True}
    Path("outputs/validation_ml_airflow.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
