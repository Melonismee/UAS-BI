<<<<<<< HEAD
"""Verify the published Airflow run and replay classification on its exact snapshots."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from src.booking_pipeline import connect, file_hash
from src.classification_run import active, run
from src.validate_airflow import DAG_PATH, authenticate, request


def main():
    with connect() as conn:
        versions = active(conn)
        published = conn.execute("SELECT * FROM mart.current_classification WHERE status='completed'").fetchone()
        if not published:
            raise ValueError("Belum ada klasifikasi untuk snapshot aktif.")
        run_id = published["airflow_run_id"]
        attempts = conn.execute("""SELECT status,report IS NOT NULL AS published FROM analytics.classification_run
                                   WHERE airflow_run_id=%s ORDER BY started_at""", (run_id,)).fetchall()
    path = DAG_PATH + "/dagRuns/" + quote(run_id, safe="")
    token = authenticate()
    dag = request(path, token=token)
    tasks = request(path + "/taskInstances", token=token)["task_instances"]
    assert dag["state"] == "success" and len(tasks) == 6 and all(t["state"] == "success" for t in tasks)
    if dag["conf"].get("simulate_ml_retry"):
        assert any(a["status"]=="failed" and not a["published"] for a in attempts)
        assert next(t["try_number"] for t in tasks if t["task_id"]=="ml_experiments") >= 2
    folder = Path("outputs/orchestration") / hashlib.sha256(run_id.encode()).hexdigest()[:20]
    summary = json.loads((folder / "ml.json").read_text(encoding="utf-8"))
    assert summary["run_id"] == str(published["run_id"]) and summary["snapshots"] == versions
    report = published["report"]
    artifacts = {path:file_hash(path) for path in
                 (Path(report["artifact_directory"]) / f"{model}.joblib" for model in report["models"])}
    repeated = run(versions)
    assert repeated["reused"] and repeated["run_id"] == summary["run_id"]
    assert all(file_hash(path)==digest for path,digest in artifacts.items())
    result = dict(verified_at=datetime.now(timezone.utc).isoformat(), status="verified", airflow_run=run_id,
                  tasks=[{k:t[k] for k in ("task_id","state","try_number")} for t in tasks],
                  attempts=attempts,classification=summary,same_source_no_retraining=True,
                  artifact_sha256={str(path):digest for path,digest in artifacts.items()})
    Path("outputs/validation_ml_airflow.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(json.dumps(result,indent=2))
=======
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
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935


if __name__ == "__main__":
    main()
