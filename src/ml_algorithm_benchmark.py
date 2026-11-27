"""Compare three cancellation classifiers on the fixed 2017 cohort and baseline features."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import catboost
import lightgbm
import joblib
import numpy as np
import sklearn
from threadpoolctl import threadpool_limits

from src.ml_balanced_optimization import EARLY_STOP_ROUNDS, REFERENCE, fit, probabilities, split_for_optimization
from src.ml_experiments import CAT, SEED, connect, f1_threshold, feature_columns, fetch_data, metrics
from src.ml_point_in_time_features import BASE_ADDITIONS, EXTRA_CATEGORIES, add_booking_features
from src.ml_priority import K, evaluate


MAX_BOOST_ITERATIONS = 1000
CATEGORIES = CAT + EXTRA_CATEGORIES


def read_mart():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        reference = conn.execute("SELECT report FROM mart.ml_run WHERE matches_current_sources").fetchone()["report"]
        combined = conn.execute("SELECT report FROM mart.cancellation_evaluation_2017").fetchone()["report"]
    if combined["source_run"] != reference["run_id"]:
        raise ValueError("The 2017 benchmark is from a different mart run.")
    if combined["rows"] != 26_213 or combined["booking_dates"] != ["2017-01-02", "2017-08-31"]:
        raise ValueError("The expected 2017 booking cohort has changed.")
    return add_booking_features(data), reference, combined


def catboost_features(frame, features):
    data = frame[features].copy()
    data[CATEGORIES] = data[CATEGORIES].astype("string").fillna("Unknown").astype(str)
    return data


def fit_scoring_model(name, train, features, parameters, early=None, iterations=None, artifact=None):
    if name != "catboost":
        model, levels, rounds = fit(name, train, features, parameters, early=early, iterations=iterations)
        if artifact:
            joblib.dump(dict(model=model, levels=levels, features=features), artifact)
        return lambda frame: probabilities(model, frame, features, levels), rounds

    model = catboost.CatBoostClassifier(
        iterations=iterations or MAX_BOOST_ITERATIONS, cat_features=CATEGORIES,
        loss_function="Logloss", eval_metric="AUC", random_seed=SEED,
        thread_count=3, allow_writing_files=False, verbose=False, **parameters,
    )
    options = {} if early is None else {
        "eval_set": (catboost_features(early, features), early.target),
        "early_stopping_rounds": EARLY_STOP_ROUNDS,
        "use_best_model": True,
    }
    model.fit(catboost_features(train, features), train.target, **options)
    if artifact:
        joblib.dump(dict(model=model, features=features, cat_features=CATEGORIES), artifact)
    return lambda frame: model.predict_proba(catboost_features(frame, features))[:, 1], model.tree_count_


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def main(previous_report):
    data, reference, combined = read_mart()
    return train_benchmark(data, reference, combined, previous_report)


def train_benchmark(data, reference, combined, previous_report=None):
    original = reference["experiments"][REFERENCE]
    if original["features"] != feature_columns(REFERENCE) or original["parameters"]["max_depth"] != 12:
        raise ValueError("The original Random Forest configuration has changed.")
    features = original["features"] + BASE_ADDITIONS + EXTRA_CATEGORIES
    frames, audit, periods = split_for_optimization(data, combined)
    configurations = {
        "rf": (original["parameters"], combined["classification_f1"][REFERENCE]["threshold"]),
        "lgbm": (dict(max_depth=6, learning_rate=.03, reg_alpha=1., reg_lambda=1.), .5),
        "catboost": (dict(depth=6, learning_rate=.03, l2_leaf_reg=5), .5),
    }
    out = Path("outputs/ml_algorithm_benchmark") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    report = {
        "source_run": reference["run_id"],
        "snapshots": {key: reference[key] for key in ("booking_snapshot_id", "external_snapshot_id")},
        "features": features, "categorical_features": CATEGORIES, "seed": SEED,
        "versions": {"scikit_learn": sklearn.__version__, "lightgbm": lightgbm.__version__, "catboost": catboost.__version__},
        "test_booking_dates": combined["booking_dates"], "source_split_audit": audit,
        "splits": {name: {
            "rows": len(frame), "cancellations": int(frame.target.sum()),
            "last_booking_date": str(frame.booking_date_estimated.max().date()),
            "last_status_date": str(frame.status_date.max().date()),
        } for name, frame in frames.items() if name != "calibration"},
        "validation_windows_end_exclusive": {key: periods[key] for key in ("early_stop", "selection")},
        "early_stopping": {"max_iterations": MAX_BOOST_ITERATIONS, "patience": EARLY_STOP_ROUNDS, "metric": "ROC-AUC"},
        "threshold_rule": "Maximize F1 on the same 2016 selection slice. No precision constraint or calibration.",
        "priority_rule": {"max_per_booking_week": K, "eligibility": "Active and pre-arrival on review date", "ranking": "Descending raw cancellation score"},
        "test_scope": "Retrospective reuse of the fixed 2017 test cohort. No test score was used to select a threshold or the winning configuration for this run.",
    }
    plans = {}
    with threadpool_limits(limits=1):
        for name, (parameters, original_threshold) in configurations.items():
            use_early_stopping = frames["early_stop"] if name != "rf" else None
            score, rounds = fit_scoring_model(name, frames["train"], features, parameters, early=use_early_stopping)
            development_scores = {key: score(frames[key]) for key in ("train", "early_stop", "selection")}
            tuned_threshold = f1_threshold(frames["selection"].target, development_scores["selection"])
            plans[name] = {
                "parameters": parameters, "trees": 200 if name == "rf" else rounds,
                "thresholds": {"original": original_threshold, "validation_f1": tuned_threshold},
                "development": {
                    label: {key: metrics(frames[key].target, scores, threshold)
                            for key, scores in development_scores.items()}
                    for label, threshold in (("original", original_threshold), ("validation_f1", tuned_threshold))
                },
            }
            print(f"Validasi {name}, F1 {plans[name]['development']['validation_f1']['selection']['f1']:.4f}", flush=True)

        # Freeze the algorithm preference and thresholds before fitting and scoring the final test models.
        selected = max(plans, key=lambda name: (plans[name]["development"]["validation_f1"]["selection"]["f1"],
                                                plans[name]["development"]["validation_f1"]["selection"]["roc_auc"]))
        report["models"] = plans
        report["selected_before_test"] = selected
        report["selection_rule"] = "Highest validation F1 at the F1 threshold, with validation ROC-AUC as tiebreaker."
        write_json(out / "selection_before_test.json", report)

        train, test = frames["refit"], frames["test"]
        results = {}
        for name, plan in plans.items():
            score, rounds = fit_scoring_model(name, train, features, plan["parameters"], iterations=plan["trees"],
                                             artifact=out / f"{name}.joblib")
            if name != "rf" and rounds != plan["trees"]:
                raise ValueError(f"The frozen number of trees changed for {name}.")
            train_scores, test_scores = score(train), score(test)
            results[name] = {}
            for label, threshold in plan["thresholds"].items():
                result = evaluate(test, test_scores, threshold)
                result["train"] = metrics(train.target, train_scores, threshold)
                result["validation"] = plan["development"][label]["selection"]
                result["train_test_auc_gap"] = result["train"]["roc_auc"] - result["classification"]["roc_auc"]
                results[name][label] = result
                print(f"Uji {name}/{label}, AUC {result['classification']['roc_auc']:.4f}, "
                      f"F1 {result['classification']['f1']:.4f}", flush=True)
            if results[name]["original"]["priority"] != results[name]["validation_f1"]["priority"]:
                raise ValueError(f"Threshold selection changed the raw-score priority order for {name}.")

    counts = {row["priority"]["model"]["reviewed"] for model in results.values() for row in model.values()}
    if len(counts) != 1:
        raise ValueError(f"Different total priority quota than expected: {counts}.")
    if previous_report:
        previous = json.loads(previous_report.read_text(encoding="utf-8"))
        expected = previous["results"]["baseline_original"]
        actual = results["rf"]["original"]
        if (previous["source_run"] != reference["run_id"] or
                actual["classification"]["confusion_matrix"] != expected["classification"]["confusion_matrix"] or
                not np.isclose(actual["classification"]["roc_auc"], expected["classification"]["roc_auc"], atol=1e-12, rtol=0) or
                actual["priority"] != expected["priority"]):
            raise ValueError("The previous baseline could not be reproduced.")
        report["reproduced_original_baseline_from"] = str(previous_report)

    report["results"] = results
    report["artifact_directory"] = str(out)
    plan = plans[selected]
    write_json(out / "best_config.json", {
        "algorithm": selected, "selected_on": "2016 temporal validation", "parameters": plan["parameters"],
        "trees": plan["trees"], "threshold": plan["thresholds"]["validation_f1"], "features": features,
        "categorical_features": CATEGORIES, "seed": SEED, "source_run": reference["run_id"], "versions": report["versions"],
    })
    write_json(out / "report.json", report)
    print(f"Laporan {out / 'report.json'}", flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous-report", type=Path, help="Previous balanced-optimization JSON report for baseline verification.")
    main(parser.parse_args().previous_report)
