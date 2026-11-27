"""Temporal Random Forest grid and LightGBM benchmark for cancellation risk."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from itertools import product
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from threadpoolctl import threadpool_limits

from src.ml_experiments import CAT, FORBIDDEN, SEED, connect, create_model, feature_columns, fetch_data, file_hash, metrics, split_data
from src.ml_external_features import INE_LAG, WEATHER_LAG
from src.ml_forest_external import REFERENCE
from src.ml_point_in_time_features import (
    BASE_ADDITIONS, BOOKING_ADDITIONS, EXTERNAL_ADDITIONS, EXTRA_CATEGORIES,
    add_booking_features, add_ine_context, add_prior_history, add_stay_weather,
)
from src.ml_priority import K, evaluate, phone_list


PRECISION_FLOOR = 0.45
EARLY_STOP_ROUNDS = 50
RF_GRID = [dict(max_depth=depth, min_samples_leaf=leaf, min_samples_split=split, max_features=features)
           for depth, leaf, split, features in product((8, 10, 12), (10, 20, 30), (20, 40), ("sqrt", .5))]
LGB_GRID = [dict(max_depth=depth, learning_rate=rate, reg_alpha=l1, reg_lambda=l2)
            for depth, rate, (l1, l2) in product((6, 8), (.03, .05), ((.1, 3.), (.5, 8.)))]


def read_sources():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        reference = conn.execute("SELECT report FROM mart.ml_run WHERE matches_current_sources").fetchone()["report"]
        combined = conn.execute("SELECT report FROM mart.cancellation_evaluation_2017").fetchone()["report"]
        if combined["source_run"] != reference["run_id"]:
            raise ValueError("Hasil pembanding berasal dari run lain.")
        history = pd.DataFrame(conn.execute("""
            SELECT source_row_number, source_attributes->>'previous_cancellations' AS previous_cancellations,
                   source_attributes->>'previous_bookings_not_canceled' AS previous_bookings_not_canceled
            FROM mart.booking_detail WHERE snapshot_id=%s
        """, (reference["booking_snapshot_id"],)).fetchall())
        snapshot = (reference["external_snapshot_id"],)
        holidays = [row["holiday_date"] for row in conn.execute("""
            SELECT DISTINCT holiday_date FROM mart.external_holidays
            WHERE snapshot_id=%s AND country_code='PT' AND is_global AND 'Public'=ANY(holiday_types)
        """, snapshot)]
        weather = pd.DataFrame(conn.execute("""
            SELECT location_name, weather_date, temp_min_c, temp_max_c, precipitation_mm
            FROM mart.external_weather_daily WHERE external_snapshot_id=%s
        """, snapshot).fetchall())
        tourism = pd.DataFrame(conn.execute("""
            SELECT market_month, indicator_code, observation_value FROM mart.tourism_monthly
            WHERE external_snapshot_id=%s AND region_code='PT' AND accommodation_category='Total da hotelaria'
        """, snapshot).fetchall())
    frame = add_prior_history(add_booking_features(data), history, holidays)
    frame, ine = add_ine_context(frame, tourism)
    frame, weather_counts = add_stay_weather(frame, weather)
    if len(frame) != len(data) or not frame.source_row_number.equals(data.source_row_number):
        raise ValueError("Pengayaan mengubah urutan atau jumlah data reservasi.")
    return frame, reference, combined, {"ine": ine, "weather_analog_rows": weather_counts}


def split_for_optimization(data, combined):
    splits, audit = split_data(data)
    cutoff = pd.Timestamp(combined["booking_dates"][0])
    # One early model. Disjoint chronological slices for early stopping, calibration and thresholds.
    planned_end = data.arrival_date + pd.to_timedelta(data.total_nights, unit="D")
    periods = {"early_stop": ("2016-07-04", "2016-09-01"), "calibration": ("2016-09-01", "2016-11-01"),
               "selection": ("2016-11-01", str(cutoff.date()))}
    frames = {name: data.loc[data.booking_date_estimated.ge(start) & data.booking_date_estimated.lt(end)
                             & planned_end.lt(end) & data.status_date.lt(end)]
              for name, (start, end) in periods.items()}
    frames["train"] = splits["train"].loc[~splits["train"].total_guests.eq(0)]
    frames["refit"] = splits["refit"].loc[~splits["refit"].total_guests.eq(0)]
    frames["test"] = data.loc[data.booking_date_estimated.between(*combined["booking_dates"])]
    for name, frame in frames.items():
        if frame.target.nunique() != 2:
            raise ValueError(f"Data {name} tidak mencakup kedua kelas.")
    for parent, children in {"train": ("early_stop", "calibration", "selection", "test"),
                             "early_stop": ("calibration", "selection", "test"),
                             "calibration": ("selection", "test"), "selection": ("test",), "refit": ("test",)}.items():
        labels = set(frames[parent].full_source_row_hash)
        if any(labels.intersection(frames[child].full_source_row_hash) for child in children):
            raise ValueError(f"Duplikat melintasi pembagian {parent}.")
    if len(frames["test"]) != combined["rows"]:
        raise ValueError("Jumlah pesanan uji berubah.")
    return frames, audit, periods


def logits(probability):
    bounded = np.clip(probability, 1e-6, 1 - 1e-6)
    return np.log(bounded / (1 - bounded)).reshape(-1, 1)


def calibrated(probability, calibrator):
    return probability if calibrator is None else calibrator.predict_proba(logits(probability))[:, 1]


def precision_constrained_threshold(target, scores):
    order = np.argsort(-scores)
    ordered = scores[order]
    ends = np.r_[np.flatnonzero(np.diff(ordered)), len(ordered) - 1]
    detected = target.to_numpy()[order].cumsum()[ends]
    precision = detected / (ends + 1)
    f1 = 2 * detected / (ends + 1 + int(target.sum()))
    feasible = np.flatnonzero(precision > PRECISION_FLOOR)
    candidates = feasible if len(feasible) else range(len(ends))
    index = max(candidates, key=lambda i: (f1[i], precision[i]))
    return float(ordered[ends[index]]), bool(len(feasible))


def prepare(frame, features, levels):
    data = frame[features].copy()
    for name, values in levels.items():
        data[name] = pd.Categorical(data[name], categories=values)
    return data


def fit(algorithm, train, features, parameters, early=None, iterations=None):
    forbidden = FORBIDDEN | {"reservation_status_date", "is_different_room", "assigned_room_type"}
    if set(features).intersection(forbidden):
        raise ValueError("Ditemukan fitur yang dilarang.")
    if algorithm == "rf":
        base = feature_columns(REFERENCE) + EXTRA_CATEGORIES
        extra = [column for column in features if column not in base]
        model = create_model(REFERENCE, parameters, extra_numeric=extra, extra_categories=EXTRA_CATEGORIES)
        model.fit(train[features], train.target)
        return model, {}, None
    levels = {name: sorted(train[name].dropna().unique()) for name in CAT + EXTRA_CATEGORIES}
    model = lgb.LGBMClassifier(
        objective="binary", metric="auc", n_estimators=iterations or 1000, num_leaves=31,
        min_child_samples=20, subsample=.85, subsample_freq=1, colsample_bytree=.9,
        random_state=SEED, deterministic=True, force_col_wise=True, n_jobs=3, verbosity=-1, **parameters,
    )
    options = {} if early is None else {
        "eval_set": [(prepare(early, features, levels), early.target)],
        "callbacks": [lgb.early_stopping(EARLY_STOP_ROUNDS, first_metric_only=True, verbose=False)],
    }
    model.fit(prepare(train, features, levels), train.target, **options)
    return model, levels, int(model.n_estimators_)


def probabilities(model, frame, features, levels):
    return model.predict_proba(prepare(frame, features, levels))[:, 1]


def assess(algorithm, parameters, features, frames):
    model, levels, iterations = fit(algorithm, frames["train"], features, parameters, early=frames["early_stop"])
    scores = {name: probabilities(model, frame, features, levels) for name, frame in frames.items()
              if name in ("train", "early_stop", "calibration", "selection")}
    calibration = LogisticRegression().fit(logits(scores["calibration"]), frames["calibration"].target)
    # A decreasing calibration would invert the model's priority order.
    if calibration.coef_[0, 0] <= 0:
        calibration = None
    selected = calibrated(scores["selection"], calibration)
    threshold, meets = precision_constrained_threshold(frames["selection"].target, selected)
    evaluations = {name: metrics(frames[name].target, calibrated(score, calibration), threshold)
                   for name, score in scores.items()}
    valid = evaluations["selection"]
    gap = abs(evaluations["train"]["roc_auc"] - valid["roc_auc"])
    balance = np.mean([valid[name] for name in ("roc_auc", "accuracy", "precision", "recall", "f1")] + [1 - gap])
    row = {
        "algorithm": algorithm, "parameters": parameters, "features": features, "iterations": iterations,
        "threshold": threshold, "validation_precision_above_45": meets, "validation_balance": float(balance),
        "train_validation_auc_gap": gap, "evaluation": evaluations,
        "selection_brier_before_calibration": float(brier_score_loss(frames["selection"].target, scores["selection"])),
        "calibration_applied": calibration is not None,
        "calibration": {"intercept": float(calibration.intercept_[0]), "slope": float(calibration.coef_[0, 0])}
        if calibration is not None else None,
    }
    return row, calibration


def choose(candidates):
    return max(candidates, key=lambda result: (result[0]["validation_precision_above_45"], result[0]["validation_balance"]))


def final_evaluation(model, levels, calibration, plan, refit, test):
    scores = calibrated(probabilities(model, test, plan["features"], levels), calibration)
    result = evaluate(test, scores, plan["threshold"])
    train_score = calibrated(probabilities(model, refit, plan["features"], levels), calibration)
    result["refit"] = metrics(refit.target, train_score, plan["threshold"])
    result["validation"] = plan["evaluation"]["selection"]
    result["refit_test_auc_gap"] = result["refit"]["roc_auc"] - result["classification"]["roc_auc"]
    return result, scores


def auc_interval(test, baseline, scores):
    rng = np.random.default_rng(SEED)
    clusters = list(test.groupby("cohort_week").indices.values())
    labels = test.target.to_numpy()
    deltas = []
    for sample in rng.integers(0, len(clusters), size=(400, len(clusters))):
        rows = np.concatenate([clusters[i] for i in sample])
        deltas.append(roc_auc_score(labels[rows], scores[rows]) - roc_auc_score(labels[rows], baseline[rows]))
    return [float(value) for value in np.quantile(deltas, [.025, .975])]


def main(workers, previous_baseline):
    data, reference, combined, feature_audit = read_sources()
    frames, audit, periods = split_for_optimization(data, combined)
    base_params = reference["experiments"][REFERENCE]["parameters"]
    base = reference["experiments"][REFERENCE]["features"] + BASE_ADDITIONS + EXTRA_CATEGORIES
    full = base + BOOKING_ADDITIONS + EXTERNAL_ADDITIONS
    out = Path("outputs/ml_balanced_optimization") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    with (out / "validation.jsonl").open("w", encoding="utf-8") as log, threadpool_limits(limits=1):
        def run(algorithm, params, features):
            row, calibration = assess(algorithm, params, features, frames)
            return row, calibration

        def logged(label, result):
            row = result[0]
            log.write(json.dumps({"candidate": label, **row}, allow_nan=False) + "\n")
            log.flush()
            valid = row["evaluation"]["selection"]
            print(f'{label}: AUC={valid["roc_auc"]:.4f}, F1={valid["f1"]:.4f}, '
                  f'precision={valid["precision"]:.4f}, gap={row["train_validation_auc_gap"]:.4f}', flush=True)
            return result

        baseline = logged("baseline", run("rf", base_params, base))
        # A tree node needs at least 2 * min_samples_leaf to split. Collapse equivalent requests.
        unique = list(dict.fromkeys((params["max_depth"], params["min_samples_leaf"],
                                     max(params["min_samples_split"], 2 * params["min_samples_leaf"]), params["max_features"])
                                    for params in RF_GRID))
        kwargs = ("max_depth", "min_samples_leaf", "min_samples_split", "max_features")
        with ThreadPoolExecutor(max_workers=workers) as executor:
            def fit_grid(key):
                return run("rf", {**base_params, **dict(zip(kwargs, key))}, base)
            jobs = {key: executor.submit(fit_grid, key) for key in unique}
            grid_results = {key: logged(f"rf:{key}", pending.result()) for key, pending in jobs.items()}
        rf_grid = []
        for params in RF_GRID:
            key = tuple(params[name] if name != "min_samples_split" else max(params[name], 2 * params["min_samples_leaf"])
                        for name in kwargs)
            equivalent = grid_results[key][0]
            rf_grid.append({**equivalent, "parameters": {**base_params, **params},
                            "equivalent_effective_min_samples_split": equivalent["parameters"]["min_samples_split"]})
        best_rf = choose(list(grid_results.values()))
        booking_rf = logged("rf_booking_features", run("rf", best_rf[0]["parameters"], base + BOOKING_ADDITIONS))
        full_rf = logged("rf_all_features", run("rf", best_rf[0]["parameters"], full))
        lightgbm = [logged(f"lgbm:{params}", run("lgbm", params, full)) for params in LGB_GRID]
        finalists = {"baseline_comparable": baseline, "rf_tuned": best_rf, "rf_booking_features": booking_rf,
                     "rf_all_features": full_rf, "lightgbm": choose(lightgbm)}
        selected = max(finalists, key=lambda key: (finalists[key][0]["validation_precision_above_45"],
                                                  finalists[key][0]["validation_balance"]))
        train = frames["refit"]
        test = frames["test"]
        report = {
            "source_run": reference["run_id"], "snapshots": [reference["booking_snapshot_id"], reference["external_snapshot_id"]],
            "splits": audit, "validation_periods": periods, "test_dates": combined["booking_dates"],
            "rows": {name: len(frame) for name, frame in frames.items()},
            "validation_precision_floor_strict": PRECISION_FLOOR,
            "selection": "Highest mean of validation accuracy, precision, recall, F1, ROC-AUC and 1 minus absolute train-validation AUC gap, after feasibility.",
            "threshold": "Maximize F1 subject to precision > 45% on the final 2016 selection slice.",
            "calibration": "Positive slope sigmoid fit with disjoint earlier 2016 predictions; raw scores if slope is nonpositive.",
            "lightgbm": {"version": lgb.__version__, "early_stopping_rounds": EARLY_STOP_ROUNDS,
                         "early_stopping_metric": "ROC-AUC"},
            "external_timing": {"ine_delay_days_after_month_end": INE_LAG, "ine_vintage": "Annual archive with possible revisions",
                                "weather_lag_days": WEATHER_LAG, "weather": "Mean across an earlier same-season window of scheduled length",
                                "not_used": ["assigned_room_type", "deposit_type", "adr", "reservation_status", "reservation_status_date"]},
            "feature_audit": feature_audit,
            "feature_coverage": {name: {column: int(frame[column].notna().sum()) for column in full}
                                 for name, frame in frames.items()},
            "regularization_grid": rf_grid, "unique_rf_fits": len(unique), "lightgbm_grid": [r[0] for r in lightgbm],
            "finalists": {name: plan for name, (plan, _) in finalists.items()}, "selected_before_test": selected,
        }
        (out / "selection_before_test.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        results = {}
        for name, (plan, calibration) in finalists.items():
            model, levels, _ = fit(plan["algorithm"], train, plan["features"], plan["parameters"], iterations=plan["iterations"])
            result, scores = final_evaluation(model, levels, calibration, plan, train, test)
            results[name] = result
            if name == "baseline_comparable":
                base_scores = probabilities(model, test, base, levels)
                old_threshold = combined["classification_f1"][REFERENCE]["threshold"]
                original_plan = {**plan, "threshold": old_threshold}
                original, _ = final_evaluation(model, levels, None, original_plan, train, test)
                original["validation"] = None
                if previous_baseline:
                    previous = json.loads(previous_baseline.read_text(encoding="utf-8"))
                    expected = previous["results"]["fixed_added_features"]["classification"]
                    if (previous["source_run"] != reference["run_id"] or
                            original["classification"]["confusion_matrix"] != expected["confusion_matrix"]):
                        raise ValueError("Baseline lama tidak dapat direproduksi.")
                results["baseline_original"] = original
            else:
                result["auc_delta_vs_baseline_block_bootstrap_95"] = auc_interval(test, base_scores, scores)
            score_export = phone_list(test, scores)
            score_export.to_csv(out / f"{name}_test_scores.csv", index=False)
            artifact = out / f"{name}.joblib"
            joblib.dump({"model": model, "levels": levels, "features": plan["features"],
                         "threshold": plan["threshold"], "calibrator": calibration}, artifact, compress=3)
            restored = joblib.load(artifact)
            restored_scores = calibrated(probabilities(restored["model"], test, restored["features"], restored["levels"]),
                                         restored["calibrator"])
            np.testing.assert_allclose(restored_scores, scores, atol=1e-12, rtol=0)
            result["artifact"] = {"path": str(artifact), "sha256": file_hash(artifact)}
            print(f"Uji {name}: {result['classification']['f1']:.4f}, AUC {result['classification']['roc_auc']:.4f}", flush=True)
        report["results"] = results
        report["test_scope"] = "Retrospective reuse of 2017 test dates. Approximate paired weekly block bootstrap; not new prospective validation."
        plan = finalists[selected][0]
        config = {
            "candidate": selected, "selected_by": "2016 temporal validation", "source_run": reference["run_id"],
            "algorithm": plan["algorithm"], "parameters": plan["parameters"], "features": plan["features"],
            "n_estimators": plan["iterations"] if plan["algorithm"] == "lgbm" else 200, "random_state": SEED,
            "threshold": plan["threshold"], "validation_precision": plan["evaluation"]["selection"]["precision"],
            "calibration": plan["calibration"], "artifact": results[selected]["artifact"],
        }
        (out / "best_config.json").write_text(json.dumps(config, indent=2, allow_nan=False), encoding="utf-8")
        path = out / "report.json"
        path.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
        print("Laporan:", path, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument("--previous-baseline", type=Path, help="Laporan lama untuk memeriksa reproduksi baseline.")
    args = parser.parse_args()
    main(args.workers, args.previous_baseline)
