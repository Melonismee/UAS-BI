"""Reproduce the published Nitesh Yadav CatBoost experiment for comparison."""

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import catboost
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, roc_auc_score
from sklearn.model_selection import train_test_split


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
    cleaned = filled.loc[~zero_guests].drop(columns=DROPPED)
    categorical_columns = cleaned.select_dtypes(include="object").columns
    categorical = cleaned[categorical_columns].copy()
    status_date = pd.to_datetime(categorical.pop("reservation_status_date"), format="%Y-%m-%d")
    categorical = categorical.drop(columns="arrival_date_month")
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


def run(source, seed):
    raw = pd.read_csv(source)
    features, target = prepare(raw)
    if raw.shape != (119390, 32) or features.shape != (119210, 26) or target.nunique() != 2:
        raise ValueError("The local data does not match the notebook's input and prepared dimensions.")
    x_train, x_test, y_train, y_test = train_test_split(features, target, test_size=0.30, random_state=seed)
    with source.open("rb") as stream:
        source_sha256 = hashlib.file_digest(stream, "sha256").hexdigest()

    report = {
        "notebook_url": NOTEBOOK_URL,
        "notebook_reported_accuracy": 0.9955820261163772,
        "scope": "Isolated retrospective reproduction. The 26-feature version includes final-status date features.",
        "source": str(source),
        "source_sha256": source_sha256,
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
    for name, columns in (
        ("notebook_replica", features.columns.to_list()),
        ("without_final_status_date", features.columns.drop(STATUS_DATE_FEATURES).to_list()),
    ):
        model = catboost.CatBoostClassifier(iterations=100, thread_count=4, allow_writing_files=False, verbose=False)
        model.fit(x_train[columns], y_train)
        predicted = model.predict(x_test[columns])
        probabilities = model.predict_proba(x_test[columns])[:, 1]
        report["results"][name] = {
            "features": columns,
            "accuracy": accuracy_score(y_test, predicted),
            "roc_auc": roc_auc_score(y_test, probabilities),
            "classification_report": classification_report(y_test, predicted, output_dict=True, zero_division=0),
            "confusion_matrix": confusion_matrix(y_test, predicted, labels=[0, 1]).tolist(),
            "feature_importance": dict(zip(columns, model.feature_importances_.tolist())),
        }
        print(f"{name}: accuracy={report['results'][name]['accuracy']:.6f}", flush=True)

    out = Path("outputs/ml_kaggle_nitesh_replica") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    path = out / "report.json"
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(f"Laporan {path}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("data/input/hotel.csv"))
    parser.add_argument("--seed", type=int, default=42, help="Fixed seed for a reproducible 70/30 split.")
    args = parser.parse_args()
    run(args.source, args.seed)
