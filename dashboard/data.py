"""Read-only PostgreSQL mart access and shared analytical definitions."""

import json
import os
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import psycopg
from psycopg.rows import dict_row
import streamlit as st


@contextmanager
def connection():
    conn = psycopg.connect(connect_timeout=8, row_factory=dict_row,
                           application_name="nhg_dashboard", options="-c statement_timeout=25000")
    try:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        if os.environ.get("PGUSER") != "nhg_reader":
            raise RuntimeError("Dashboard harus memakai akun nhg_reader.")
        yield conn
    finally:
        conn.close()


def frame(conn, sql):
    data = pd.DataFrame(conn.execute(sql).fetchall())
    if "run_id" in data:
        data["run_id"] = data.run_id.astype(str)
    return data


def check_revision(conn, revision):
    versions = {row["snapshot_id"] for row in conn.execute("SELECT * FROM mart.dashboard_sources")}
    if not all(version in revision for version in versions):
        raise RuntimeError("Snapshot berubah; muat ulang dashboard.")


def state():
    with connection() as conn:
        sources = conn.execute("SELECT * FROM mart.dashboard_sources ORDER BY source_name").fetchall()
        latest = conn.execute("SELECT max(finished_at) AS finished FROM mart.dashboard_runs").fetchone()["finished"]
    if len(sources) != 2:
        raise RuntimeError("Snapshot hotel dan eksternal belum lengkap.")
    revision = "|".join(row["snapshot_id"] for row in sources) + "|" + str(latest)
    return {"sources": sources, "revision": revision}


@st.cache_data(ttl=300, max_entries=3, show_spinner="Membaca data mart…")
def booking_data(revision):
    with connection() as conn:
        data = frame(conn, """
            SELECT b.*, d.source_attributes->>'deposit_type' AS deposit_type
            FROM mart.dashboard_booking b
            JOIN mart.booking_detail d USING(snapshot_id, source_row_number)
            ORDER BY b.source_row_number
        """)
        check_revision(conn, revision)
    for column in ["arrival_date", "booking_date_estimated", "status_date"]:
        data[column] = pd.to_datetime(data[column])
    for column in ["adr", "arrival_precipitation_mm", "arrival_temp_max_c", "lead_weather_mm", "room_value_proxy"]:
        data[column] = pd.to_numeric(data[column], errors="coerce")
    data["arrival_month"] = data.arrival_date.dt.to_period("M").dt.to_timestamp()
    return data


@st.cache_data(ttl=300, max_entries=3, show_spinner=False)
def market_data(revision):
    with connection() as conn:
        data = frame(conn, "SELECT * FROM mart.tourism_monthly ORDER BY market_month,indicator_code")
        check_revision(conn, revision)
    if data.empty:
        data = data.reindex(columns=["market_month", "indicator_code", "observation_value"])
    data["market_month"] = pd.to_datetime(data.market_month)
    data["observation_value"] = pd.to_numeric(data.observation_value)
    return data


@st.cache_data(ttl=300, max_entries=3, show_spinner=False)
def regional_stays(revision):
    with connection() as conn:
        rows = conn.execute("""
            SELECT source_year,region_name,nights_per_guest FROM mart.ine_regional_stay_annual
            ORDER BY source_year,region_name
        """).fetchall()
        check_revision(conn, revision)
    return pd.DataFrame(rows, columns=["source_year", "region_name", "nights_per_guest"])


@st.cache_data(ttl=300, max_entries=3, show_spinner=False)
def national_holiday_dates(revision):
    with connection() as conn:
        dates = conn.execute("""
            SELECT DISTINCT holiday_date FROM mart.external_holidays
            WHERE country_code = 'PT' AND is_global AND 'Public' = ANY(holiday_types)
        """).fetchall()
        check_revision(conn, revision)
    return pd.DatetimeIndex([row["holiday_date"] for row in dates])


@st.cache_data(ttl=300, max_entries=3, show_spinner=False)
def model_data(run_id):
    with connection() as conn:
        registry = conn.execute("SELECT * FROM mart.ml_run").fetchone()
        if not registry or str(registry["run_id"]) != run_id or not registry["matches_current_sources"]:
            raise RuntimeError("Hasil ML belum sesuai snapshot aktif.")
        experiments = frame(conn, "SELECT * FROM mart.ml_experiments ORDER BY experiment")
        predictions = frame(conn, """SELECT p.*, b.status_date
            FROM mart.ml_predictions p
            JOIN mart.booking_detail b ON b.snapshot_id=p.booking_snapshot_id AND b.source_row_number=p.source_row_number
            WHERE p.split='test' ORDER BY p.experiment,p.source_row_number""")
    for column in ["cohort_week", "review_date", "arrival_date", "booking_date_estimated", "status_date"]:
        predictions[column] = pd.to_datetime(predictions[column])
    predictions["probability"] = pd.to_numeric(predictions.probability)
    return registry, experiments, predictions


@st.cache_data(ttl=60, max_entries=3, show_spinner=False)
def cancellation_benchmark(run_id):
    with connection() as conn:
        available = conn.execute("SELECT to_regclass('mart.cancellation_benchmark') IS NOT NULL AS available").fetchone()
        if not available["available"]:
            return None
        row = conn.execute("SELECT report FROM mart.cancellation_benchmark WHERE run_id=%s", (run_id,)).fetchone()
    return row["report"] if row else None


@st.cache_data(ttl=60, max_entries=3, show_spinner=False)
def cancellation_evaluation(run_id):
    with connection() as conn:
        available = conn.execute("SELECT to_regclass('mart.cancellation_evaluation_2017') IS NOT NULL AS available").fetchone()
        if not available["available"]:
            return None
        result = conn.execute("SELECT report FROM mart.cancellation_evaluation_2017 WHERE run_id=%s", (run_id,)).fetchone()
    return result["report"] if result else None


@st.cache_data(ttl=60, max_entries=8, show_spinner=False)
def cancellation_priority(run_id, week):
    with connection() as conn:
        available = conn.execute("SELECT to_regclass('mart.cancellation_priority_2017') IS NOT NULL AS available").fetchone()
        if not available["available"]:
            return None
        rows = conn.execute("""
            SELECT experiment, source_row_number, weekly_rank, probability, hotel_name, arrival_date, canceled
            FROM mart.cancellation_priority_2017
            WHERE run_id=%s AND cohort_week=%s
            ORDER BY experiment, weekly_rank
        """, (run_id, week)).fetchall()
    return pd.DataFrame(rows)


@st.cache_data(ttl=60, max_entries=3, show_spinner=False)
def monthly_room_forecast(revision):
    with connection() as conn:
        check_revision(conn, revision)
        available = conn.execute("SELECT to_regclass('mart.room_forecast') IS NOT NULL AS available").fetchone()
        if not available["available"]:
            return None
        row = conn.execute("SELECT report FROM mart.room_forecast WHERE protocol='room-value-monthly-v2'").fetchone()
    return row["report"] if row else None


@st.cache_data(ttl=60, max_entries=3, show_spinner=False)
def quality_data(revision):
    with connection() as conn:
        check_revision(conn, revision)
        return (frame(conn, "SELECT * FROM mart.dashboard_quality ORDER BY source_name,check_name"),
                frame(conn, "SELECT * FROM mart.dashboard_runs ORDER BY started_at DESC LIMIT 12"))


def recovery_status():
    folder = Path(__file__).resolve().parents[1] / "outputs"
    reports = []
    for filename, date_key in (
        ("latest_disaster_backup.json", "created_at"),
        ("validation_disaster_recovery.json", "verified_at"),
    ):
        try:
            report = json.loads((folder / filename).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            report = {}
        if not isinstance(report, dict):
            report = {}
        timestamp = report.get(date_key)
        date = pd.to_datetime(timestamp, utc=True, errors="coerce") if isinstance(timestamp, str) else pd.NaT
        if pd.notna(date):
            report[date_key] = date.tz_convert("Asia/Singapore")
            reports.append(report)
        else:
            reports.append(None)
    return tuple(reports)


def filtered(data, start, end, hotels, segments, channels):
    return data[(data.arrival_date >= pd.Timestamp(start)) & (data.arrival_date <= pd.Timestamp(end))
                & data.hotel_name.isin(hotels) & data.market_segment_name.isin(segments)
                & data.distribution_channel_name.isin(channels)].copy()


def summary(data):
    n = len(data)
    return {"reservations": n, "cancellations": int(data.is_cancellation.sum()),
            "cancellation_rate": float(data.is_cancellation.mean()) if n else 0,
            "late_cancellations": int(data.is_late_cancellation.sum()),
            "released_nights": int(data.released_booking_nights.sum()),
            "late_released_nights": int(data.loc[data.is_late_cancellation, "total_nights"].sum()),
            "check_outs": int((data.reservation_status == "Check-Out").sum()),
            "no_shows": int(data.is_no_show.sum()),
            "mean_nights": float(data.total_nights.mean()) if n else 0,
            "mean_adr": float(data.adr.mean()) if n else 0}


def grouped(data, column):
    result = data.groupby(column, observed=True).agg(
        reservations=("source_row_number", "size"), cancellations=("is_cancellation", "sum"),
        late_cancellations=("is_late_cancellation", "sum"), released_nights=("released_booking_nights", "sum"))
    result["cancellation_rate"] = result.cancellations / result.reservations
    result["late_released_nights"] = data[data.is_late_cancellation].groupby(column).total_nights.sum().reindex(result.index, fill_value=0)
    return result.reset_index()


def priority(predictions, k, hotels, week=None):
    eligible = predictions[predictions.review_eligible & predictions.hotel_name.isin(hotels)].copy()
    if week is not None:
        eligible = eligible[eligible.cohort_week == pd.Timestamp(week)]
    model = eligible.sort_values(["cohort_week", "probability", "source_row_number"], ascending=[True, False, True]).groupby("cohort_week").head(k)
    lead = eligible.sort_values(["cohort_week", "lead_time", "source_row_number"], ascending=[True, False, True]).groupby("cohort_week").head(k)
    return eligible, model, lead

def classification_state():
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('mart.current_classification') AS name").fetchone()["name"]:
            return None, None
        latest = conn.execute("SELECT status FROM mart.current_classification ORDER BY started_at DESC LIMIT 1").fetchone()
        published = conn.execute("SELECT run_id,finished_at,report FROM mart.current_classification WHERE status='completed'").fetchone()
        return latest, published


def historical_catboost_by_hotel():
    with connection() as conn:
        return conn.execute("SELECT finished_at,hotels FROM mart.historical_catboost_by_hotel").fetchone()


def booking_model_evaluation():
    with connection() as conn:
        return conn.execute("SELECT finished_at,report FROM mart.latest_historical_booking_evaluation").fetchone()


def kaggle_replica_report():
    folder = Path(__file__).resolve().parents[1] / "outputs" / "ml_kaggle_nitesh_replica"
    for path in sorted(folder.glob("*/report.json"), reverse=True):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (isinstance(report, dict) and report.get("source") == "mart.booking_context"
                and "split" in report and "results" in report):
            return report
    return None


def kaggle_replica_model_artifact():
    folder = Path(__file__).resolve().parents[1] / "outputs" / "ml_kaggle_nitesh_replica"
    for path in sorted(folder.glob("*/report.json"), reverse=True):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (isinstance(report, dict) and report.get("source") == "mart.booking_context"
                and "results" in report):
            continue
        entry = report.get("results", {}).get("without_final_status_date", {})
        model_file = entry.get("model_file")
        if model_file:
            model_path = path.with_name(model_file)
            if model_path.is_file():
                return report, model_path
    return None, None


@st.cache_data(ttl=60, max_entries=16, show_spinner=False)
def daily_risk(run_id, day, hotel):
    with connection() as conn:
        if not conn.execute("SELECT to_regclass('mart.catboost_booking_risk') AS name").fetchone()["name"]:
            return None
        if not conn.execute("SELECT 1 FROM mart.catboost_booking_risk WHERE run_id=%s LIMIT 1",(run_id,)).fetchone():
            return None
        rows = conn.execute("""
            SELECT source_row_number, probability, at_risk, hotel_name,
                   market_segment_name AS segmen, arrival_date, total_nights
            FROM mart.catboost_booking_risk
            WHERE run_id=%s AND booking_date_estimated<=%s AND status_date>%s AND arrival_date>%s
              AND (%s='Kedua hotel' OR hotel_name=%s)
            ORDER BY probability DESC, arrival_date, source_row_number
        """, (run_id, day, day, day, hotel, hotel)).fetchall()
        return pd.DataFrame(rows, columns=["source_row_number", "probability", "at_risk", "hotel_name",
                                           "segmen", "arrival_date", "total_nights"])
