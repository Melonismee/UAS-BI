"""Bandingkan regularisasi Random Forest pada validasi temporal."""

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from src.ml_experiments import SPLIT_CONFIG, connect, f1_threshold, fetch_data, file_hash, metrics, split_data
from src.ml_forest_external import REFERENCE, train_model
from src.ml_priority import evaluate, validation_periods


VARIANTS = {
    "acuan": {},
    "daun_10": {"min_samples_leaf": 10},
    "daun_20": {"min_samples_leaf": 20},
    "sampel_65": {"max_samples": .65},
    "daun_10_sampel_75": {"min_samples_leaf": 10, "max_samples": .75},
    "kedalaman_16_daun_15": {"max_depth": 16, "min_samples_leaf": 15},
}


def validate(folds, params, features):
    results, scores = {}, []
    for start, training, validation in folds:
        model = train_model(training, params, features, [])
        val_score = model.predict_proba(validation[features])[:, 1]
        scores.append(val_score)
        results[start] = {
            "train_rows": len(training), "validation_rows": len(validation),
            "train_auc": float(roc_auc_score(training.target, model.predict_proba(training[features])[:, 1])),
            "validation_auc": float(roc_auc_score(validation.target, val_score)),
        }
    targets = pd.concat([validation.target for _, _, validation in folds])
    scores = np.concatenate(scores)
    threshold = f1_threshold(targets, scores)
    return {
        "parameters": params, "folds": results, "threshold": threshold,
        "mean_train_auc": float(np.mean([row["train_auc"] for row in results.values()])),
        "mean_validation_auc": float(np.mean([row["validation_auc"] for row in results.values()])),
        "pooled_validation": metrics(targets, scores, threshold),
    }


def main():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        reference = conn.execute("SELECT report FROM mart.ml_run WHERE matches_current_sources").fetchone()["report"]
        combined = conn.execute("SELECT report FROM mart.cancellation_evaluation_2017").fetchone()["report"]
    if combined["source_run"] != reference["run_id"]:
        raise ValueError("Hasil uji dashboard merujuk model yang berbeda.")
    splits, audit = split_data(data)
    cutoff = pd.Timestamp(SPLIT_CONFIG["test_start"])
    folds = list(validation_periods(data, cutoff))
    start, end = combined["booking_dates"]
    test = data.loc[data.booking_date_estimated.between(start, end)]
    refit = splits["refit"]
    if set(refit.full_source_row_hash) & set(test.full_source_row_hash):
        raise ValueError("Baris latih dan uji bertumpang tindih.")
    entry = reference["experiments"][REFERENCE]
    features = entry["features"]
    validation = {}
    for name, changes in VARIANTS.items():
        result = validate(folds, {**entry["parameters"], **changes}, features)
        validation[name] = result
        print(f'{name}: latih AUC={result["mean_train_auc"]:.4f}, '
              f'validasi AUC={result["mean_validation_auc"]:.4f}', flush=True)

    improved = max((name for name in VARIANTS if name != "acuan"),
                   key=lambda name: (validation[name]["mean_validation_auc"], validation[name]["pooled_validation"]["f1"]))
    winner = max(("acuan", improved), key=lambda name: validation[name]["mean_validation_auc"])
    out = Path("outputs/forest_regularization") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    report = {"source_run": reference["run_id"], "features": features, "split_audit": audit,
              "selected_by_validation": winner, "best_regularized": improved, "validation": validation,
              "test_period": [start, end],
              "selection_rule": "Mean ROC-AUC across 2016 validation folds. Threshold maximizes pooled validation F1.",
              "test_scope": "Retrospective comparison on the same already evaluated period."}
    (out / "selection_before_test.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")

    path = Path(entry["artifact_path"])
    if file_hash(path) != entry["artifact_sha256"]:
        raise ValueError("Artefak acuan tidak cocok.")
    baseline = joblib.load(path)["pipeline"]
    original_scores = baseline.predict_proba(test[features])[:, 1]
    published = combined["classification_f1"][REFERENCE]
    results = {
        "dashboard": evaluate(test, original_scores, published["threshold"]),
        "acuan_ambang_validasi_baru": evaluate(test, original_scores, validation["acuan"]["threshold"]),
    }
    if results["dashboard"]["classification"]["confusion_matrix"] != published["confusion_matrix"]:
        raise ValueError("Metrik dashboard tidak cocok.")
    candidate = train_model(refit, validation[improved]["parameters"], features, [])
    scores = candidate.predict_proba(test[features])[:, 1]
    results[improved] = evaluate(test, scores, validation[improved]["threshold"])
    path = out / "candidate.joblib"
    joblib.dump({"pipeline": candidate, "features": features, "threshold": validation[improved]["threshold"]}, path, compress=3)
    restored = joblib.load(path)
    np.testing.assert_allclose(restored["pipeline"].predict_proba(test[features])[:, 1], scores, atol=1e-12, rtol=0)
    report.update(results=results, candidate_artifact=str(path), candidate_sha256=file_hash(path))
    destination = out / "report.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(destination, flush=True)


if __name__ == "__main__":
    main()
