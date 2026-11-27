"""Pengujian melalui scheduler dan REST API Airflow, termasuk retry nyata."""

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path

from src.booking_pipeline import connect, mart_controls
from src.external_pipeline import controls

BASE = "http://airflow-api-server:8080"
DAG_PATH = "/api/v2/dags/nhg_pipeline"


def request(path, method="GET", body=None, token=None):
    headers = {"Content-Type":"application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE+path,data=data,headers=headers,method=method)
    try:
        with urllib.request.urlopen(req,timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Airflow API {method} {path}: HTTP {exc.code}") from exc


def authenticate():
    passwords = json.loads(Path("/opt/airflow/config/passwords.json").read_text(encoding="utf-8"))
    return request("/auth/token","POST",{"username":"nhg","password":passwords["nhg"]})["access_token"]


def wait_for_dag(token):
    deadline = time.monotonic()+300
    while time.monotonic() < deadline:
        try:
            return request(DAG_PATH,token=token)
        except RuntimeError as exc:
            if "HTTP 404" not in str(exc):
                raise
            time.sleep(5)
    raise TimeoutError("DAG NHG belum terdaftar setelah 5 menit.")


def run_case(token, name, conf, expected):
    run_id = f"acceptance_{name}_{uuid.uuid4().hex[:10]}"
    created = request(DAG_PATH+"/dagRuns","POST",{
        "dag_run_id":run_id,"logical_date":datetime.now(timezone.utc).isoformat(),"conf":conf,
    },token)
    path = DAG_PATH+"/dagRuns/"+urllib.parse.quote(run_id,safe="")
    deadline = time.monotonic()+600
    previous_state = None
    while time.monotonic() < deadline:
        run = request(path,token=token)
        if run["state"] != previous_state:
            print(f"{name}: {run['state']}",flush=True)
            previous_state = run["state"]
        if run["state"] in ["success","failed"]:
            tasks = request(path+"/taskInstances",token=token)["task_instances"]
            result = {"case":name,"run_id":run_id,"conf":conf,"state":run["state"],
                      "start_date":run.get("start_date"),"end_date":run.get("end_date"),
                      "tasks":[{key:task.get(key) for key in ["task_id","state","try_number","start_date","end_date"]} for task in tasks]}
            if run["state"] != expected:
                print(json.dumps(result,indent=2),flush=True)
                raise AssertionError(f"Kasus {name}: {run['state']} != {expected}")
            if expected == "success" and (len(tasks)!=6 or any(task["state"]!="success" for task in tasks)):
                raise AssertionError("Keenam task harus sukses.")
            if name == "retry":
                source = next(task for task in tasks if task["task_id"]=="check_sources")
                if source["try_number"] < 2:
                    raise AssertionError("Scheduler belum membuktikan retry nyata.")
            if name == "failure":
                if any(task["state"]=="success" for task in tasks):
                    raise AssertionError("Task downstream tidak boleh berjalan setelah sumber gagal.")
            if expected == "success":
                identifier = hashlib.sha256(run_id.encode()).hexdigest()[:20]
                summary_path = Path("outputs/orchestration")/identifier/"summary.json"
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                if summary["status"]!="verified" or summary["airflow_run_id"]!=run_id:
                    raise AssertionError("Ringkasan run tidak cocok.")
                result["summary_path"] = str(summary_path)
            return result
        time.sleep(5)
    raise TimeoutError(f"Run {run_id} belum selesai dalam 10 menit.")


def main():
    token = authenticate()
    dag = wait_for_dag(token)
    request(DAG_PATH,"PATCH",{"is_paused":False},token)
    with connect() as conn:
        before = {"booking":mart_controls(conn),"external":controls(conn)}
    base_conf = {"external_mode":"snapshot","allow_snapshot_fallback":False,
                 "simulate_retry":False,"simulate_failure":False}
    cases = []
    for name,conf,expected in [
        ("normal",base_conf,"success"),
        ("retry",{**base_conf,"simulate_retry":True},"success"),
        ("failure",{**base_conf,"simulate_failure":True},"failed"),
        ("final",base_conf,"success"),
    ]:
        cases.append(run_case(token,name,conf,expected))
        with connect() as conn:
            current = {"booking":mart_controls(conn),"external":controls(conn)}
        if before != current:
            raise AssertionError("Pengujian scheduler mengubah KPI acuan.")
        Path("outputs/validation_airflow_progress.json").write_text(json.dumps(cases,indent=2),encoding="utf-8")
    health = request("/api/v2/monitor/health")
    events_path = Path("/opt/airflow/logs/nhg_events.jsonl")
    events = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines()]
    if not any(event["run_id"]==cases[1]["run_id"] for event in events):
        raise AssertionError("Callback retry belum tercatat.")
    dag = request(DAG_PATH,token=token)
    report = {"verified_at":datetime.now(timezone.utc).isoformat(),"dag_id":"nhg_pipeline",
              "is_paused":dag["is_paused"],"health":health,"cases":cases,
              "controls":before,"callback_events_recorded":len(events),
              "ui_url":"http://localhost:8080"}
    Path("outputs/validation_airflow.json").write_text(json.dumps(report,indent=2,default=str),encoding="utf-8")
    print(json.dumps(report,indent=2,default=str),flush=True)


if __name__ == "__main__":
    main()
