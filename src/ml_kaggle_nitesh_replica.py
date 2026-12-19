"""Reproduce the published Nitesh Yadav CatBoost experiment for comparison."""

import argparse
import psycopg
import json
from datetime import datetime, timezone
from pathlib import Path

import catboost
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


NOTEBOOK_URL = "https://www.kaggle.com/code/niteshyadav3103/hotel-booking-prediction-99-5-acc"
STATUS_DATE_FEATURES = ["year", "month", "day"]
DROPPED = [
    "days_in_waiting_list", "arrival_date_year", "assigned_room_type",
    "booking_changes", "reservation_status", "country",
]
LOG_FEATURES = ["lead_time", "arrival_date_week_number", "arrival_date_day_of_month", "agent", "company", "adr"]
CATEGORY_CODES = {
    "hotel": {"Resort Hotel": 0, "City Hotel": 1},
    "meal": {"BB": 0, "FB": 1, "HB": 2, "SC": 3, "Undefined": 4},
    "market_segment": {
        "Direct": 0, "Corporate": 1, "Online TA": 2, "Offline TA/TO": 3,
        "Complementary": 4, "Groups": 5, "Undefined": 6, "Aviation": 7,
    },
    "distribution_channel": {"Direct": 0, "Corporate": 1, "TA/TO": 2, "Undefined": 3, "GDS": 4},
    "reserved_room_type": {"C": 0, "A": 1, "D": 2, "E": 3, "G": 4, "F": 5, "H": 6, "L": 7, "B": 8},
    "deposit_type": {"No Deposit": 0, "Refundable": 1, "Non Refund": 3},
    "customer_type": {"Transient": 0, "Contract": 1, "Transient-Party": 2, "Group": 3},
    "year": {2015: 0, 2014: 1, 2016: 2, 2017: 3},
}


def prepare(raw):
    filled = raw.fillna(0)
    zero_guests = filled[["children", "adults", "babies"]].eq(0).all(axis=1)
    cleaned = filled.loc[~zero_guests].drop(columns=DROPPED, errors="ignore")
    categorical_columns = cleaned.select_dtypes(include="object").columns
    categorical = cleaned[categorical_columns].copy()
    status_date = pd.to_datetime(categorical.pop("reservation_status_date"), format="%Y-%m-%d")
    categorical = categorical.drop(columns="arrival_date_month", errors="ignore")
    categorical["year"] = status_date.dt.year
    categorical["month"] = status_date.dt.month
    categorical["day"] = status_date.dt.day
    for column, codes in CATEGORY_CODES.items():
        categorical[column] = categorical[column].map(codes)

    numeric = cleaned.drop(columns=[*categorical_columns, "is_canceled"])
    # Retain the notebook's order, including whole-cohort imputation after the log transform.
    with np.errstate(invalid="ignore", divide="ignore"):
        numeric[LOG_FEATURES] = np.log(numeric[LOG_FEATURES] + 1)
    numeric["adr"] = numeric["adr"].fillna(numeric["adr"].mean())
    return pd.concat([categorical, numeric], axis=1), cleaned["is_canceled"]


SOURCE = "mart.booking_context"


def load_mart(conn):
    # One ordered statement keeps both experiments on the same database snapshot.
    cursor = conn.execute("""
        SELECT snapshot_id, external_snapshot_id, source_row_number,
               hotel_name AS hotel, is_canceled_source::int AS is_canceled, lead_time,
               (source_attributes->>'arrival_date_week_number')::int AS arrival_date_week_number,
               extract(day FROM arrival_date)::int AS arrival_date_day_of_month,
               (source_attributes->>'stays_in_weekend_nights')::int AS stays_in_weekend_nights,
               (source_attributes->>'stays_in_week_nights')::int AS stays_in_week_nights,
               adults, children, babies, source_attributes->>'meal' AS meal,
               market_segment_name AS market_segment, distribution_channel_name AS distribution_channel,
               (source_attributes->>'is_repeated_guest')::int AS is_repeated_guest,
               (source_attributes->>'previous_cancellations')::int AS previous_cancellations,
               (source_attributes->>'previous_bookings_not_canceled')::int AS previous_bookings_not_canceled,
               source_attributes->>'reserved_room_type' AS reserved_room_type,
               source_attributes->>'deposit_type' AS deposit_type,
               NULLIF(source_attributes->>'agent','NULL')::float8 AS agent,
               NULLIF(source_attributes->>'company','NULL')::float8 AS company,
               source_attributes->>'customer_type' AS customer_type, adr::float8 AS adr,
               (source_attributes->>'required_car_parking_spaces')::int AS required_car_parking_spaces,
               (source_attributes->>'total_of_special_requests')::int AS total_of_special_requests,
               to_char(status_date,'YYYY-MM-DD') AS reservation_status_date
        FROM mart.booking_context ORDER BY source_row_number
    """)
    frame = pd.DataFrame.from_records(cursor.fetchall(), columns=[col.name for col in cursor.description])
    snapshots = {}
    for key in ("snapshot_id", "external_snapshot_id"):
        ids = frame.pop(key)
        if ids.isna().any() or ids.nunique() != 1:
            raise ValueError("Data Mart kosong atau versi data tidak konsisten.")
        snapshots[key] = ids.iloc[0]
    rows = frame.pop("source_row_number")
    if rows.isna().any() or not rows.is_unique or set(frame.is_canceled) != {0, 1}:
        raise ValueError("Periksa keunikan reservasi dan label pembatalan di Data Mart.")
    return frame, snapshots


def run(seed=42):
    with psycopg.connect() as conn:
        raw, snapshots = load_mart(conn)
    features, target = prepare(raw)
    if features.shape[1] != 26 or target.nunique() != 2:
        raise ValueError("Dimensi fitur atau kelas target tidak sesuai.")
    x_train, x_test, y_train, y_test = train_test_split(features, target, test_size=0.30, random_state=seed)
    report = {
        "notebook_url": NOTEBOOK_URL,
        "notebook_reported_accuracy": 0.9955820261163772,
        "scope": "Retrospective Data Mart comparison. The 26-feature version includes final-status date features.",
        "source": SOURCE,
        "snapshots": snapshots,
        "raw_rows": len(raw),
        "zero_guest_rows_removed": len(raw) - len(features),
        "prepared_rows": len(features),
        "target": "is_canceled",
        "target_includes_no_show": True,
        "split": {"test_fraction": 0.30, "shuffle": True, "stratified": False, "random_state": seed,
                  "train_rows": len(x_train), "test_rows": len(x_test),
                  "test_positives": int(y_test.sum()), "notebook_random_state": None},
        "versions": {"catboost": catboost.__version__, "pandas": pd.__version__, "scikit_learn": sklearn.__version__},
        "catboost_iterations": 100,
        "final_status_date_features": STATUS_DATE_FEATURES,
        "results": {},
    }
    out = Path("outputs/ml_kaggle_nitesh_replica") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    report["adr_log_mean"] = float(features["adr"].mean())
    cols_23 = features.columns.drop(STATUS_DATE_FEATURES).to_list()
    cols_26 = features.columns.to_list()
    experiments = [
        (
            "logistic_regression_23f",
            cols_23,
            make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, random_state=seed)),
            "Baseline sederhana (Regresi Logistik · 23 fitur)",
        ),
        (
            "random_forest_23f",
            cols_23,
            RandomForestClassifier(
                n_estimators=100, max_depth=12, min_samples_leaf=5, random_state=seed, n_jobs=4
            ),
            "Pembanding ensemble (Random Forest max_depth=12 · 23 fitur)",
        ),
        (
            "without_final_status_date",
            cols_23,
            catboost.CatBoostClassifier(iterations=100, thread_count=4, allow_writing_files=False, verbose=False),
            "Model terpilih (CatBoost · 23 fitur tanpa tanggal status akhir)",
        ),
        (
            "notebook_replica",
            cols_26,
            catboost.CatBoostClassifier(iterations=100, thread_count=4, allow_writing_files=False, verbose=False),
            "Uji kebocoran target (CatBoost · 26 fitur dengan tanggal status akhir)",
        ),
    ]
    for name, columns, model, role in experiments:
        model.fit(x_train[columns], y_train)
        predicted = model.predict(x_test[columns])
        probabilities = model.predict_proba(x_test[columns])[:, 1]
        if hasattr(model, "feature_importances_"):
            weights = model.feature_importances_.tolist()
        elif hasattr(model, "named_steps") and "logisticregression" in model.named_steps:
            weights = np.abs(model.named_steps["logisticregression"].coef_[0]).tolist()
        else:
            weights = [0.0] * len(columns)
        entry = {
            "role": role,
            "features": columns,
            "accuracy": accuracy_score(y_test, predicted),
            "roc_auc": roc_auc_score(y_test, probabilities),
            "classification_report": classification_report(y_test, predicted, output_dict=True, zero_division=0),
            "confusion_matrix": confusion_matrix(y_test, predicted, labels=[0, 1]).tolist(),
            "feature_importance": dict(zip(columns, weights)),
        }
        if name == "without_final_status_date":
            model_file = "without_final_status_date.cbm"
            model.save_model(str(out / model_file))
            entry["model_file"] = model_file
        report["results"][name] = entry
        print(
            f"{name}: accuracy={entry['accuracy']:.6f} "
            f"f1={entry['classification_report']['1']['f1-score']:.6f} "
            f"roc_auc={entry['roc_auc']:.6f}",
            flush=True,
        )

    path = out / "report.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Laporan {path}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42, help="Fixed seed for a reproducible 70/30 split.")
    args = parser.parse_args()
    run(args.seed)
