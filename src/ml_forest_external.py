"""Uji perubahan fitur cuaca dan INE pada Random Forest pembatalan."""

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from src.ml_experiments import (
    SPLIT_CONFIG, best_threshold, create_model, feature_columns, file_hash, split_data,
)
from src.ml_external_features import INE, INE_LAG, RAIN, WEATHER_LAG, load_experiment_data, reference_scores
from src.ml_priority import K, evaluate


REFERENCE = "C_calendar_forest"
EXTERNAL_SETS = {
    "libur": [],
    "libur_hujan": RAIN,
    "libur_ine": INE,
    "libur_hujan_ine": RAIN + INE,
}


def train_model(frame, parameters, columns, added):
    model = create_model(REFERENCE, parameters, extra_numeric=added)
    with threadpool_limits(limits=2):
        return model.fit(frame[columns], frame.target)


def main():
    data, reference = load_experiment_data()
    splits, audit = split_data(data)
    cutoff = pd.Timestamp(SPLIT_CONFIG["test_start"])
    year = data.loc[data.booking_date_estimated.ge(cutoff) & data.booking_date_estimated.lt("2018-01-01")]
    if set(splits["refit"].full_source_row_hash) & set(year.full_source_row_hash):
        raise ValueError("Baris latih dan uji gabungan bertumpang tindih.")
    periods = {"uji_awal": splits["test"], "uji_gabungan": year}
    source = reference["experiments"][REFERENCE]
    parameters = source["parameters"]
    report = {
        "source_run": reference["run_id"],
        "booking_snapshot": reference["booking_snapshot_id"], "external_snapshot": reference["external_snapshot_id"],
        "parameters": {**parameters, "n_estimators": 200},
        "threshold_rule": reference["selection_rule"], "quota_per_week": K,
        "refit_cutoff": str(cutoff.date()), "split_audit": audit,
        "periods": {name: {"booking_start": str(frame.booking_date_estimated.min().date()),
                           "booking_end": str(frame.booking_date_estimated.max().date()),
                           "rows": len(frame)} for name, frame in periods.items()},
        "external_timing": {"weather_delay_days": WEATHER_LAG, "ine_delay_from_month_end_days": INE_LAG,
                            "ine_vintage": "Annual archives can contain revisions."},
    }
    results = {}
    out = Path("outputs/ml_forest_external") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    for name, added in EXTERNAL_SETS.items():
        print(f"Random Forest {name}", flush=True)
        features = feature_columns(REFERENCE) + added
        validation_model = train_model(splits["train"], parameters, features, added)
        validation = splits["validation"]
        validation_score = validation_model.predict_proba(validation[features])[:, 1]
        threshold = best_threshold(validation.target, validation_score)
        del validation_model
        result = {
            "features": features, "threshold": threshold, "evaluation": {},
            "validation": evaluate(validation, validation_score, threshold),
            "nonmissing_features": {period: {column: int(frame[column].notna().sum()) for column in added}
                                    for period, frame in {"refit": splits["refit"], **periods}.items()},
        }
        if not added:
            # Confirm the baseline before comparing extensions to the saved dashboard model.
            np.testing.assert_allclose(threshold, source["threshold"], rtol=0, atol=1e-12)
            for label, frame in periods.items():
                scores, _ = reference_scores(source, frame)
                result["evaluation"][label] = evaluate(frame, scores, threshold)
            assert result["evaluation"]["uji_awal"]["classification"]["confusion_matrix"] == source["test"]["confusion_matrix"]
        else:
            model = train_model(splits["refit"], parameters, features, added)
            path = out / f"{name}.joblib"
            joblib.dump({"pipeline": model, "features": features, "threshold": threshold}, path, compress=3)
            restored = joblib.load(path)["pipeline"]
            for label, frame in periods.items():
                scores = model.predict_proba(frame[features])[:, 1]
                np.testing.assert_allclose(restored.predict_proba(frame[features])[:, 1], scores, rtol=0, atol=1e-12)
                result["evaluation"][label] = evaluate(frame, scores, threshold)
            result["artifact_path"] = str(path)
            result["artifact_sha256"] = file_hash(path)
        results[name] = result
        combined = result["evaluation"]["uji_gabungan"]
        print(f"akurasi={combined['classification']['accuracy']:.2%}, F1={combined['classification']['f1']:.2%}, "
              f"Precision@{K}={combined['priority']['model']['precision_at_k']:.2%}", flush=True)
    report["results"] = results
    destination = out / "report.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print("Hasil tersimpan di", destination, flush=True)


if __name__ == "__main__":
    main()
