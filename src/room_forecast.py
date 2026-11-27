"""Point-in-time historical seven-day forecasts of room value by arrival day."""

import json
import uuid
from pathlib import Path

import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from src.booking_pipeline import connect

PROTOCOL = "room-value-7day-v1"
VALIDATION = pd.Timestamp("2016-11-01")
TEST = pd.Timestamp("2017-04-01")
FEATURES = ["baseline", "active", "recent", "advance", "city", "week_sin", "week_cos", "year_sin", "year_cos"]
MODELS = {
    "A": [],
    "B": FEATURES,
    "C": [*FEATURES, "public_holiday"],
}


def examples(bookings, holidays):
    for col in ["arrival_date", "booking_date_estimated", "status_date"]:
        bookings[col] = pd.to_datetime(bookings[col])
    bookings["room_value_proxy"] = pd.to_numeric(bookings.room_value_proxy)
    known_holidays = set(pd.to_datetime(list(holidays)))
    dates = pd.date_range(bookings.arrival_date.min(), bookings.arrival_date.max())
    rows = []
    # Every origin predicts days 0–6. Same-day booking and status changes
    # are unknown at the start of the issue date.
    for hotel, hotel_rows in bookings.groupby("hotel_name"):
        groups = {day: frame for day, frame in hotel_rows.groupby("arrival_date")}
        realized = {day: (frame.dropna(subset=["room_value_proxy"])[["status_date", "room_value_proxy"]])
                    for day, frame in groups.items()}
        for target in dates[70:]:
            current = groups.get(target)
            actual = realized.get(target)
            value = float(actual.room_value_proxy.sum()) if actual is not None else 0.0
            # Wait for all recorded outcomes before using a day as a training label.
            ready = max(target, current.status_date.max()) if current is not None else target
            for advance in range(7):
                issue = target - pd.Timedelta(days=advance)
                historical = []
                for lag in (28, 35, 42, 49):
                    previous = target - pd.Timedelta(days=lag)
                    observed = realized.get(previous)
                    historical.append(float(observed.loc[observed.status_date < issue, "room_value_proxy"].sum())
                                      if observed is not None else 0.0)
                if current is None:
                    active, recent = 0, 0
                else:
                    visible = current[(current.booking_date_estimated < issue) & (current.status_date >= issue)]
                    active = len(visible)
                    recent = int((visible.booking_date_estimated >= issue - pd.Timedelta(days=7)).sum())
                weekday = 2*np.pi*target.dayofweek/7
                annual = 2*np.pi*(target.dayofyear-1)/365.25
                rows.append({
                    "hotel": hotel, "issue": issue, "target": target, "ready": ready, "actual": value,
                    "baseline": sum(historical)/len(historical), "active": active, "recent": recent,
                    "advance": advance, "city": int(hotel == "City Hotel"), "week_sin": np.sin(weekday),
                    "week_cos": np.cos(weekday), "year_sin": np.sin(annual), "year_cos": np.cos(annual),
                    "public_holiday": int(target in known_holidays),
                })
    return pd.DataFrame(rows)


def evaluate(train, scoring):
    predictions = {"A": scoring.baseline.to_numpy()}
    for model_name in ("B", "C"):
        columns = MODELS[model_name]
        model = make_pipeline(StandardScaler(), Ridge(alpha=10.0))
        model.fit(train[columns], train.actual)
        predictions[model_name] = np.maximum(0, model.predict(scoring[columns]))
    return predictions


def metrics(scoring, predictions):
    scores = {}
    for model_name, values in predictions.items():
        error = scoring.assign(error=abs(scoring.actual.to_numpy() - values))
        by_hotel = error.groupby("hotel").error.mean()
        scores[model_name] = {"mae": float(by_hotel.mean()), "hotels": by_hotel.to_dict()}
    return scores


def make_report(bookings, holidays):
    dataset = examples(bookings, holidays)
    end = dataset.target.max()
    valid = dataset[(dataset.issue >= VALIDATION) & (dataset.target < TEST) & (dataset.ready < TEST)]
    # Complete seven-day issues for the held-out test window.
    test = dataset[(dataset.issue >= TEST) & (dataset.issue <= end - pd.Timedelta(days=6))]
    train = dataset[(dataset.issue < VALIDATION) & (dataset.ready < VALIDATION)]
    refit = dataset[(dataset.issue < TEST) & (dataset.ready < TEST)]
    if any(frame.empty for frame in (train, valid, refit, test)):
        raise ValueError("Periode data belum cukup untuk protokol peramalan NHG.")
    validation = metrics(valid, evaluate(train, valid))
    winner = min(validation, key=lambda model: validation[model]["mae"])
    predictions = evaluate(refit, test)
    scoring = test[["hotel", "issue", "target", "advance", "actual"]].copy()
    scoring["issue"] = scoring.issue.dt.strftime("%Y-%m-%d")
    scoring["target"] = scoring.target.dt.strftime("%Y-%m-%d")
    for model, values in predictions.items():
        scoring[model] = values
    counts = scoring.groupby(["hotel", "issue"]).size()
    if not counts.eq(7).all():
        raise ValueError("Setiap hotel dan tanggal simulasi harus mencakup tujuh hari.")
    return {"selected": winner, "validation": validation, "test": metrics(test, predictions),
            "validation_start": str(VALIDATION.date()), "test_start": str(TEST.date()),
            "test_end": str(end.date()), "alpha": 10, "features": MODELS, "prediction_rows": len(scoring),
            "rows": json.loads(scoring.to_json(orient="records", double_precision=10))}


def main():
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(7492016) AS locked").fetchone()["locked"]:
            raise RuntimeError("Tunggu pipeline NHG selesai sebelum menjalankan peramalan.")
        with conn.transaction():
            conn.execute(Path("sql/004_dashboard.sql").read_text(encoding="utf-8"))
            conn.execute(Path("sql/005_room_forecast.sql").read_text(encoding="utf-8"))
        snapshots = {r["source_name"]: r["snapshot_id"] for r in conn.execute("SELECT source_name,snapshot_id FROM audit.active_snapshot")}
        identity = (snapshots["hotel"], snapshots["external"], PROTOCOL)
        existing = conn.execute("""SELECT run_id FROM analytics.room_forecast
            WHERE booking_snapshot_id=%s AND external_snapshot_id=%s AND protocol=%s""", identity).fetchone()
        if existing:
            print(f"Peramalan tersedia: {existing['run_id']}", flush=True)
            return
        bookings = pd.DataFrame(conn.execute("""SELECT hotel_name,arrival_date,status_date,booking_date_estimated,room_value_proxy
            FROM mart.dashboard_booking""").fetchall())
        holidays = [r["holiday_date"] for r in conn.execute("""SELECT DISTINCT holiday_date
            FROM mart.external_holidays WHERE is_global AND 'Public'=ANY(holiday_types)""")]
        report = make_report(bookings, holidays)
        run_id = uuid.uuid4()
        conn.execute("""INSERT INTO analytics.room_forecast
            (booking_snapshot_id,external_snapshot_id,protocol,run_id,report) VALUES (%s,%s,%s,%s,%s)""",
            (*identity, run_id, Jsonb(report)))
    print(json.dumps({"run_id": str(run_id), **{k: v for k, v in report.items() if k != "rows"}}, indent=2))


if __name__ == "__main__":
    main()
