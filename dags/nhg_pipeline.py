"""DAG NHG untuk snapshot historis dan pengambilan API yang eksplisit."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pendulum
from airflow.sdk import DAG, Param
from airflow.providers.standard.operators.bash import BashOperator


def record_event(context):
    task = context.get("task_instance")
    task_state = task.state if task else None
    event = {"timestamp":datetime.now(timezone.utc).isoformat(),
             "dag_id":context["dag"].dag_id,"run_id":context["dag_run"].run_id,
             "task_id":task.task_id if task else None,
             "state":str(task_state if task_state is not None else context["dag_run"].state),
             "dag_state":str(context["dag_run"].state),
             "try_number":task.try_number if task else None,
             "error":str(context.get("exception", ""))}
    with Path("/opt/airflow/logs/nhg_events.jsonl").open("a",encoding="utf-8") as stream:
        stream.write(json.dumps(event,default=str)+"\n")


with DAG(
    dag_id="nhg_pipeline",
    description="Hotel dan sumber eksternal hingga mart PostgreSQL dan eksperimen ML tervalidasi",
    start_date=pendulum.datetime(2026,11,16,tz="Asia/Singapore"),
    schedule="0 2 * * *",
    catchup=False,
    max_active_runs=1,
    max_active_tasks=2,
    dagrun_timeout=timedelta(hours=3),
    default_args={"owner":"nhg","retries":2,"retry_delay":timedelta(seconds=15),
                  "retry_exponential_backoff":True,"max_retry_delay":timedelta(minutes=2),
                  "execution_timeout":timedelta(minutes=10),
                  "on_retry_callback":record_event,"on_failure_callback":record_event},
    on_success_callback=record_event,
    on_failure_callback=record_event,
    tags=["nhg","etl","postgresql","ml"],
    params={
        "external_mode":Param("api",enum=["snapshot","api"],type="string"),
        "allow_snapshot_fallback":Param(False,type="boolean"),
        "ingestion_only":Param(False,type="boolean",description="Verifikasi ingestion dan mart tanpa melatih ulang model"),
        "simulate_retry":Param(False,type="boolean",description="Simulasi gangguan sementara pada pemeriksaan sumber"),
        "simulate_failure":Param(False,type="boolean",description="Simulasi kegagalan sumber untuk uji dependensi"),
        "simulate_ml_retry":Param(False,type="boolean",description="Uji rollback sebelum publikasi klasifikasi pertama"),
    },
) as dag:
    task_environment = {
        "NHG_AIRFLOW_RUN_ID":"{{ dag_run.run_id }}",
        "NHG_AIRFLOW_TASK_ID":"{{ task.task_id }}",
        "NHG_TASK_TRY_NUMBER":"{{ ti.try_number }}",
        "NHG_EXTERNAL_MODE":"{{ params.external_mode }}",
        "NHG_ALLOW_SNAPSHOT_FALLBACK":"{{ params.allow_snapshot_fallback | lower }}",
        "NHG_INGESTION_ONLY":"{{ params.ingestion_only | lower }}",
        "NHG_SIMULATE_RETRY":"{{ params.simulate_retry | lower }}",
        "NHG_SIMULATE_FAILURE":"{{ params.simulate_failure | lower }}",
        "NHG_SIMULATE_ML_RETRY":"{{ params.simulate_ml_retry | lower }}",
    }
    tasks = []
    for task_id in ["check_sources","booking_load","booking_verify","external_load","integrated_verify","ml_experiments"]:
        tasks.append(BashOperator(
            task_id=task_id,
            execution_timeout=timedelta(minutes=40 if task_id=="ml_experiments" else 10),
            bash_command=f"/opt/airflow/nhg-venv/bin/python -m src.orchestration {task_id}",
            cwd="/app",env=task_environment,append_env=True,
        ))
    for upstream, downstream in zip(tasks,tasks[1:]):
        upstream >> downstream
