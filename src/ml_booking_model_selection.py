"""Compare booking-time classifiers with a stratified, grouped holdout."""

import argparse
from datetime import datetime, timezone
from pathlib import Path

import catboost
import joblib
import lightgbm
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.model_selection import StratifiedGroupKFold
from threadpoolctl import threadpool_limits

from src.ml_algorithm_benchmark import write_json
from src.ml_experiments import CAT, FORBIDDEN, SEED, connect, create_model, f1_threshold, feature_columns, fetch_data, metrics
from src.ml_forest_external import REFERENCE
from src.ml_point_in_time_features import BASE_ADDITIONS, EXTRA_CATEGORIES, add_booking_features


PROFILE_NUMERIC = ["arrival_iso_week", "arrival_day_of_month", "weekend_nights", "child_guests"]
PROFILE_CATEGORIES = ["stay_pattern"]
BASE = feature_columns(REFERENCE) + BASE_ADDITIONS + EXTRA_CATEGORIES
RF = {"max_depth": 12, "min_samples_leaf": 5, "max_features": "sqrt", "class_weight": None}
CATBOOST = {"iterations": 450, "depth": 7, "learning_rate": 0.06, "l2_leaf_reg": 5}
CANDIDATES = {
    "rf_baseline": ("rf", "base", RF),
    "rf_profile": ("rf", "profile", RF),
    "rf_agency": ("rf", "agency", RF),
    "extra_trees": ("extra_trees", "agency", {"n_estimators": 200, "max_depth": 22, "min_samples_leaf": 4}),
    "catboost_base": ("catboost", "base", CATBOOST),
    "catboost_profile": ("catboost", "profile", CATBOOST),
    "catboost_agency": ("catboost", "agency", CATBOOST),
    "lightgbm": ("lightgbm", "agency", {"n_estimators": 350, "max_depth": 7, "learning_rate": 0.05,
                                      "min_child_samples": 25, "reg_lambda": 2}),
}


def with_stay_profile(data):
    frame = data.copy()
    frame["arrival_iso_week"] = frame.arrival_date.dt.isocalendar().week.astype(int)
    frame["arrival_day_of_month"] = frame.arrival_date.dt.day
    frame["child_guests"] = frame.children + frame.babies
    nights = frame.total_nights.to_numpy(dtype=int)
    weekday = frame.arrival_date.dt.weekday.to_numpy()
    offsets = np.arange(6)
    weekends = nights // 7 * 2
    weekends += ((offsets < nights[:, None] % 7) & ((weekday[:, None] + offsets) % 7 >= 5)).sum(axis=1)
    frame["weekend_nights"] = weekends
    frame["stay_pattern"] = np.select(
        [nights == 0, weekends == 0, weekends == nights],
        ["zero_nights", "weekday_only", "weekend_only"],
        default="weekday_and_weekend",
    )
    return frame


def read_data():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        agency = pd.DataFrame(conn.execute("""
            SELECT source_row_number, source_attributes->>'agent' AS booking_agent
            FROM mart.booking_detail WHERE snapshot_id=%s
        """, (data.snapshot_id.iloc[0],)).fetchall())
    data = data.merge(agency, on="source_row_number", how="left", validate="one_to_one", indicator=True)
    if not data["_merge"].eq("both").all():
        raise ValueError("Some ML rows have no matching booking detail.")
    # Agent is the agency that made the booking. Treat a missing or zero code as no agency recorded.
    ids = pd.to_numeric(data.booking_agent, errors="coerce").astype("Int64")
    data["booking_agent"] = ids.mask(ids.eq(0)).astype("string").fillna("Unknown").astype(object)
    return with_stay_profile(add_booking_features(data.drop(columns="_merge")))


def model_plan(algorithm, profile, parameters):
    numeric = BASE_ADDITIONS + (PROFILE_NUMERIC if profile != "base" else [])
    extra_categories = EXTRA_CATEGORIES + (PROFILE_CATEGORIES if profile != "base" else [])
    if profile == "agency":
        extra_categories = extra_categories + ["booking_agent"]
    features = BASE + [name for name in numeric + extra_categories if name not in BASE]
    if set(features) & FORBIDDEN:
        raise ValueError("A feature unavailable for this experiment entered the model.")
    return {"algorithm": algorithm, "profile": profile, "parameters": parameters, "features": features,
            "extra_numeric": numeric, "extra_categories": extra_categories}


def model_input(frame, plan):
    inputs = frame[plan["features"]].copy()
    if plan["algorithm"] == "catboost":
        categories = CAT + plan["extra_categories"]
        inputs[categories] = inputs[categories].astype("string").fillna("Unknown").astype(str)
    return inputs


def fit(plan, train):
    algorithm, params = plan["algorithm"], plan["parameters"]
    if algorithm == "catboost":
        estimator = catboost.CatBoostClassifier(
            **params, cat_features=CAT + plan["extra_categories"], random_seed=SEED,
            thread_count=3, allow_writing_files=False, verbose=False,
        )
    else:
        estimator = create_model(REFERENCE, params if algorithm == "rf" else RF,
                                 plan["extra_numeric"], plan["extra_categories"])
        if algorithm == "extra_trees":
            estimator.set_params(model=ExtraTreesClassifier(**params, random_state=SEED, n_jobs=3))
        if algorithm == "lightgbm":
            estimator.set_params(model=lightgbm.LGBMClassifier(
                **params, random_state=SEED, n_jobs=3, force_col_wise=True, deterministic=True, verbosity=-1,
            ))
    return estimator.fit(model_input(train, plan), train.target)


def score(model, frame, plan):
    return model.predict_proba(model_input(frame, plan))[:, 1]


def assert_disjoint(first, second):
    if set(first.full_source_row_hash) & set(second.full_source_row_hash):
        raise ValueError("An identical booking row crossed the split.")
    if first.target.nunique() != 2 or second.target.nunique() != 2:
        raise ValueError("Both splits must contain both outcomes.")


def run():
    data = read_data()
    dev_rows, test_rows = next(StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
                               .split(data, data.target, data.full_source_row_hash))
    dev, test = data.iloc[dev_rows], data.iloc[test_rows]
    assert_disjoint(dev, test)
    folds = list(StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=SEED)
                 .split(dev, dev.target, dev.full_source_row_hash))
    for fit_rows, val_rows in folds:
        assert_disjoint(dev.iloc[fit_rows], dev.iloc[val_rows])

    out = Path("outputs/ml_booking_model_selection") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    report = {
        "source": "mart.booking_ml_features and mart.booking_detail", "target": "Canceled versus Check-Out",
        "snapshots": {"hotel": str(data.snapshot_id.iloc[0]), "external": str(data.external_snapshot_id.iloc[0])},
        "split": {"method": "StratifiedGroupKFold", "group": "full_source_row_hash",
                  "holdout_splits": 5, "validation_folds": 3, "seed": SEED,
                  "identical_source_rows_crossing_splits": 0,
                  "development_rows": len(dev), "test_rows": len(test),
                  "development_positive_rate": float(dev.target.mean()), "test_positive_rate": float(test.target.mean()),
                  "test_booking_dates": [str(test.booking_date_estimated.min().date()),
                                         str(test.booking_date_estimated.max().date())]},
        "selection": "Highest pooled cancellation F1 from three validation folds, then average precision.",
        "threshold": "Each model maximizes cancellation F1 on development out-of-fold scores.",
        "test_scope": "Internal grouped random holdout across historical periods, not an evaluation on a future period.",
        "candidate_plans": {},
        "versions": {"scikit_learn": sklearn.__version__, "catboost": catboost.__version__,
                     "lightgbm": lightgbm.__version__},
    }
    plans = report["candidate_plans"]
    with threadpool_limits(limits=1):
        for name, spec in CANDIDATES.items():
            plan = model_plan(*spec)
            scores = np.full(len(dev), np.nan)
            for fit_rows, val_rows in folds:
                train, validation = dev.iloc[fit_rows], dev.iloc[val_rows]
                scores[val_rows] = score(fit(plan, train), validation, plan)
            if not np.isfinite(scores).all():
                raise ValueError("Missing or invalid out-of-fold scores.")
            threshold = f1_threshold(dev.target, scores)
            validation = metrics(dev.target, scores, threshold)
            plans[name] = {**plan, "threshold": threshold, "validation": validation}
            print(f"Validasi {name}: F1={validation['f1']:.4f}", flush=True)

        selected = max(plans, key=lambda name: (plans[name]["validation"]["f1"],
                                                plans[name]["validation"]["average_precision"]))
        report["selected_before_test"] = selected
        write_json(out / "selection_before_test.json", report)
        results = {}
        for name, plan in plans.items():
            model = fit(plan, dev)
            scores = score(model, test, plan)
            results[name] = metrics(test.target, scores, plan["threshold"])
            print(f"Uji {name}: F1={results[name]['f1']:.4f}, AUC={results[name]['roc_auc']:.4f}", flush=True)
            if name == selected:
                artifact = out / "selected_model.joblib"
                joblib.dump({"model": model, "plan": plan}, artifact, compress=3)
                loaded = joblib.load(artifact)
                np.testing.assert_allclose(score(loaded["model"], test, loaded["plan"]), scores, atol=1e-12, rtol=0)
                report["selected_by_hotel"] = {
                    hotel: metrics(test.target.iloc[rows], scores[rows], plan["threshold"])
                    for hotel, rows in test.groupby("hotel_name").indices.items()
                }

    report["test"] = results
    write_json(out / "report.json", report)
    print(f"Laporan {out / 'report.json'}", flush=True)


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()
