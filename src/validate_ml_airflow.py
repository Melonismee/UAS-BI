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


if __name__ == "__main__":
    main()
