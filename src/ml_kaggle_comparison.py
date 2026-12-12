"""Compare XGBoost and Random Forest with and without additional arrival calendar features."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import sklearn
import xgboost
from threadpoolctl import threadpool_limits

from src.ml_algorithm_benchmark import write_json
from src.ml_balanced_optimization import EARLY_STOP_ROUNDS, REFERENCE, split_for_optimization
from src.ml_experiments import FORBIDDEN, SEED, connect, create_model, f1_threshold, feature_columns, fetch_data, metrics
from src.ml_point_in_time_features import BASE_ADDITIONS, EXTRA_CATEGORIES, add_booking_features
from src.ml_priority import K, evaluate


ARRIVAL_FEATURES = ["arrival_iso_week", "arrival_day_of_month"]
XGB_PARAMETERS = {
    "max_depth": 5, "learning_rate": 0.05, "min_child_weight": 5,
    "subsample": 0.85, "colsample_bytree": 0.9, "reg_alpha": 0.1, "reg_lambda": 2.0,
}


def fit_candidate(algorithm, train, features, rf_parameters, early=None, trees=None):
    numeric = BASE_ADDITIONS + [name for name in ARRIVAL_FEATURES if name in features]
    pipeline = create_model(REFERENCE, rf_parameters, extra_numeric=numeric, extra_categories=EXTRA_CATEGORIES)
    if algorithm == "rf":
        pipeline.fit(train[features], train.target)
        return pipeline, pipeline["model"].n_estimators

    # Keep real numeric zeros distinct from XGBoost's missing values.
    transform = pipeline["preprocess"].set_params(sparse_threshold=0)
    model = xgboost.XGBClassifier(
        **XGB_PARAMETERS, n_estimators=trees or 700, eval_metric="auc", tree_method="hist",
        random_state=SEED, n_jobs=3, early_stopping_rounds=EARLY_STOP_ROUNDS if early is not None else None,
    )
    inputs = transform.fit_transform(train[features])
    options = {} if early is None else {"eval_set": [(transform.transform(early[features]), early.target)]}
    model.fit(inputs, train.target, verbose=False, **options)
    pipeline.set_params(model=model)
    return pipeline, model.best_iteration + 1 if early is not None else trees


def run(reference_path):
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    with connect() as connection, connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = add_booking_features(fetch_data(connection))
    for column, expected in reference["snapshots"].items():
        source = "snapshot_id" if column == "booking_snapshot_id" else column
        if data[source].iloc[0] != expected:
            raise ValueError(f"Snapshot {column} differs from the archived benchmark.")

    baseline = reference["results"]["rf"]["original"]
    base_features = feature_columns(REFERENCE) + BASE_ADDITIONS + EXTRA_CATEGORIES
    if base_features != reference["features"] or set(base_features + ARRIVAL_FEATURES) & FORBIDDEN:
        raise ValueError("Unexpected or prohibited benchmark features.")

    data["arrival_iso_week"] = data.arrival_date.dt.isocalendar().week.astype(int)
    data["arrival_day_of_month"] = data.arrival_date.dt.day
    frames, audit, periods = split_for_optimization(data, {
        "booking_dates": reference["test_booking_dates"], "rows": baseline["classification"]["rows"],
    })
    for name in ("train", "early_stop", "selection", "refit", "test"):
        if len(frames[name]) != reference["splits"][name]["rows"]:
            raise ValueError(f"The archived {name} cohort no longer matches the mart.")

    out = Path("outputs/ml_kaggle_comparison") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    report = {
        "reference_report": str(reference_path), "source": "mart.booking_ml_features",
        "snapshots": reference["snapshots"], "source_split_audit": audit,
        "split_rows": {name: len(frame) for name, frame in frames.items()},
        "validation_periods": {name: periods[name] for name in ("early_stop", "selection")},
        "test_booking_dates": reference["test_booking_dates"], "priority_max_per_week": K,
        "test_scope": "Retrospective reuse of the same 2017 booking cohort.",
        "selection_rule": "Highest chronological validation F1, then validation ROC-AUC.",
        "seed": SEED, "versions": {"scikit_learn": sklearn.__version__, "xgboost": xgboost.__version__},
    }
    rf_parameters = reference["models"]["rf"]["parameters"]
    plans = {}
    results = {}
    with threadpool_limits(limits=1):
        for algorithm in ("rf", "xgb"):
            for calendar in (False, True):
                label = f"{algorithm}_{'calendar' if calendar else 'base'}"
                features = base_features + (ARRIVAL_FEATURES if calendar else [])
                pipeline, trees = fit_candidate(algorithm, frames["train"], features, rf_parameters,
                                                early=frames["early_stop"] if algorithm == "xgb" else None)
                validation = frames["selection"]
                scores = pipeline.predict_proba(validation[features])[:, 1]
                threshold = f1_threshold(validation.target, scores)
                plans[label] = {
                    "algorithm": algorithm, "features": features, "trees": trees, "threshold": threshold,
                    "parameters": rf_parameters if algorithm == "rf" else XGB_PARAMETERS,
                    "validation": metrics(validation.target, scores, threshold),
                }
                print(f"Validasi {label}: F1={plans[label]['validation']['f1']:.4f}", flush=True)

        selected = max(plans, key=lambda label: (plans[label]["validation"]["f1"], plans[label]["validation"]["roc_auc"]))
        report.update(models=plans, selected_before_test=selected)
        write_json(out / "selection_before_test.json", report)

        train, test = frames["refit"], frames["test"]
        for label, plan in plans.items():
            features = plan["features"]
            pipeline, _ = fit_candidate(plan["algorithm"], train, features, rf_parameters, trees=plan["trees"])
            train_scores = pipeline.predict_proba(train[features])[:, 1]
            test_scores = pipeline.predict_proba(test[features])[:, 1]
            threshold = plan["threshold"]
            result = evaluate(test, test_scores, threshold)
            result["train"] = metrics(train.target, train_scores, threshold)
            result["train_test_auc_gap"] = result["train"]["roc_auc"] - result["classification"]["roc_auc"]
            if result["priority"]["model"]["reviewed"] != baseline["priority"]["model"]["reviewed"]:
                raise ValueError(f"The weekly priority quota changed for {label}.")
            results[label] = result
            print(f"Uji {label}: AUC={result['classification']['roc_auc']:.4f}, F1={result['classification']['f1']:.4f}",
                  flush=True)
            if label == "rf_base":
                control = evaluate(test, test_scores, baseline["classification"]["threshold"])
                if (control["classification"]["confusion_matrix"] != baseline["classification"]["confusion_matrix"]
                        or not np.isclose(control["classification"]["roc_auc"], baseline["classification"]["roc_auc"],
                                          atol=1e-12, rtol=0)
                        or control["priority"] != baseline["priority"]):
                    raise ValueError("The archived Random Forest baseline could not be reproduced.")
                results["rf_original"] = {**control, "train": baseline["train"],
                                          "train_test_auc_gap": baseline["train_test_auc_gap"]}
            if label == selected:
                joblib.dump({"pipeline": pipeline, **plan}, out / "validation_selected.joblib", compress=3)

    report["results"] = results
    write_json(out / "report.json", report)
    print(f"Laporan {out / 'report.json'}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-report", required=True, type=Path)
    run(parser.parse_args().reference_report)
