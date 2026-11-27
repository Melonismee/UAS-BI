"""Eksperimen CatBoost untuk klasifikasi dan prioritas telepon reservasi."""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import catboost
import joblib
import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb
from sklearn.metrics import average_precision_score

from src.booking_pipeline import copy_rows
from src.ml_experiments import (
<<<<<<< HEAD
    CAT, SEED, SPLIT_CONFIG, connect, f1_threshold, feature_columns, file_hash, metrics, quota_metrics, split_data,
=======
    CAT, SEED, SPLIT_CONFIG, connect, feature_columns, file_hash, metrics, quota_metrics, split_data,
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
)
from src.ml_external_features import INE, INE_LAG, RAIN, WEATHER_LAG, load_experiment_data, reference_scores
from src.ml_priority import K, evaluate, export_phone_list, phone_list, validation_periods


CALENDAR = feature_columns("C_calendar_forest")
FEATURE_SETS = {
    "internal": feature_columns("A_internal_logistic"), "calendar": CALENDAR,
    "calendar_rain": CALENDAR + RAIN, "calendar_ine": CALENDAR + INE,
    "calendar_rain_ine": CALENDAR + RAIN + INE,
}
DEPTHS = (4, 6, 8)
TREE_COUNTS = (180, 450)


<<<<<<< HEAD
=======
def f1_threshold(target, scores):
    # Compare every distinct cut point, keeping ties in the same class.
    order = np.argsort(-scores)
    scores = scores[order]
    labels = np.asarray(target)[order]
    ends = np.r_[np.flatnonzero(np.diff(scores)), len(scores) - 1]
    f1 = 2 * np.cumsum(labels)[ends] / (ends + 1 + labels.sum())
    return float(scores[ends[np.argmax(f1)]])


>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
def model_input(data, features):
    inputs = data[features].copy()
    inputs[CAT] = inputs[CAT].fillna("Unknown").astype(str)
    return inputs


def fit(training, features, depth, iterations):
    classifier = catboost.CatBoostClassifier(
        iterations=iterations, depth=depth, learning_rate=0.06, l2_leaf_reg=5,
        loss_function="Logloss", cat_features=CAT, random_seed=SEED,
        thread_count=3, verbose=False, allow_writing_files=False,
    )
    return classifier.fit(model_input(training, features), training.target)


def candidates(folds, features):
    results = []
    for depth in DEPTHS:
        scores = {count: [] for count in TREE_COUNTS}
        for _, training, validation in folds:
            model = fit(training, features, depth, max(TREE_COUNTS))
            inputs = model_input(validation, features)
            for count in TREE_COUNTS:
                scores[count].append(model.predict_proba(inputs, ntree_end=count, thread_count=3)[:, 1])
        for count, all_scores in scores.items():
            hit_count, reviewed = 0, 0
            by_period = {}
            for (start, _, frame), score in zip(folds, all_scores):
                quota = quota_metrics(phone_list(frame, score), K)["model"]
                hit_count += quota["cancellations_detected"]
                reviewed += quota["reviewed"]
                by_period[start] = quota
            pooled = pd.concat([validation for _, _, validation in folds])
            score = np.concatenate(all_scores)
            threshold = f1_threshold(pooled.target, score)
            eligible = pooled.review_eligible.to_numpy()
            results.append({
                "depth": depth, "iterations": count, "threshold": threshold,
                "reviewed": reviewed, "cancellations_detected": hit_count, "precision_at_k": hit_count / reviewed,
                "eligible_average_precision": float(average_precision_score(pooled.target[eligible], score[eligible])),
                "classification": metrics(pooled.target, score, threshold), "by_period": by_period,
            })
            print(f"depth={depth} trees={count} validated={hit_count}/{reviewed}", flush=True)
    return results


def choose(results):
    return max(results, key=lambda row: (row["precision_at_k"], row["eligible_average_precision"]))


def evaluate_with_calibration(frame, scores, threshold):
    result = evaluate(frame, scores, threshold)
    calibration = pd.DataFrame({"score": scores, "actual": frame.target.to_numpy()})
    calibration["band"] = pd.cut(calibration.score, bins=np.linspace(0, 1, 11), include_lowest=True)
    buckets = calibration.groupby("band", observed=True).agg(
        mean_score=("score", "mean"), actual_rate=("actual", "mean"), rows=("actual", "size"),
    )
    result["calibration"] = buckets.reset_index(drop=True).to_dict("records")
    return result


def publish_2017(report, rankings):
    with connect() as conn, conn.transaction():
        conn.execute(Path("sql/006_cancellation_evaluation.sql").read_text(encoding="utf-8"))
        active = conn.execute("""
            SELECT run_id FROM mart.ml_run
            WHERE matches_current_sources AND run_id=%s AND booking_snapshot_id=%s AND external_snapshot_id=%s
        """, (report["source_run"], report["booking_snapshot"], report["external_snapshot"])).fetchone()
        if not active:
            raise ValueError("Model aktif atau snapshot berubah selama pengujian.")
        conn.execute("""
            INSERT INTO analytics.cancellation_evaluation_2017 (run_id, report) VALUES (%s, %s)
            ON CONFLICT (run_id) DO UPDATE SET report=excluded.report
        """, (report["source_run"], Jsonb(report)))
        run_id = report["source_run"]
        conn.execute("DELETE FROM analytics.cancellation_priority_2017 WHERE run_id=%s", (run_id,))
        copy_rows(conn, "analytics.cancellation_priority_2017",
                  ["run_id", "experiment", "cohort_week", "source_row_number", "probability", "weekly_rank"],
                  ((run_id, name, row.cohort_week.date(), int(row.source_row_number), float(row.probability), int(row.review_rank))
                   for name, ranks in rankings.items() for row in ranks.loc[ranks.review_eligible].itertuples()))
        conn.execute("ANALYZE analytics.cancellation_priority_2017")


def extend_with_forests(year, reference, forest_path, classified, model_scores):
    forest = json.loads(forest_path.read_text(encoding="utf-8"))
    for name in ("booking_snapshot", "external_snapshot"):
        if forest[name] != reference[f"{name}_id"]:
            raise ValueError("Snapshot Random Forest berbeda dari data uji.")
    if forest["source_run"] != reference["run_id"]:
        raise ValueError("Run acuan Random Forest berbeda.")
    names = {"libur": "C_calendar_forest", "libur_hujan": "forest_calendar_rain",
             "libur_ine": "forest_calendar_ine", "libur_hujan_ine": "forest_calendar_rain_ine"}
    for name, model in forest["results"].items():
        code = names[name]
        if code not in classified:
            scores, threshold = reference_scores(model, year)
            model_scores[code] = scores
            classified[code] = evaluate_with_calibration(year, scores, threshold)
        expected = model["evaluation"]["uji_gabungan"]["classification"]
        if classified[code]["classification"]["confusion_matrix"] != expected["confusion_matrix"]:
            raise ValueError(f"Hasil Random Forest tidak cocok: {name}")
    threshold_report = json.loads(forest_path.with_name("threshold_comparison.json").read_text(encoding="utf-8"))
    if Path(threshold_report["source_report"]).resolve() != forest_path.resolve():
        raise ValueError("Eksperimen ambang merujuk laporan Random Forest berbeda.")
    alternative = {}
    for name, variant in threshold_report["results"].items():
        code = names[name]
        expected = variant["thresholds"]["f1_validasi"]["test"]
        result = metrics(year.target, model_scores[code], expected["threshold"])
        if result["confusion_matrix"] != expected["confusion_matrix"]:
            raise ValueError(f"Hasil ambang F1 tidak cocok: {name}")
        alternative[code] = result
    return {"forest_settings": forest["parameters"], "classification_f1": alternative}


def evaluate_2017(report_path, publish=False, forest_report=None):
    data, reference = load_experiment_data()
    report = json.loads(report_path.read_text(encoding="utf-8"))
    if (report["source_run"], report["booking_snapshot"], report["external_snapshot"]) != (
        reference["run_id"], reference["booking_snapshot_id"], reference["external_snapshot_id"],
    ):
        raise ValueError("Model tersimpan dan versi data mart tidak cocok.")
    start = pd.Timestamp(SPLIT_CONFIG["test_start"])
    year = data.loc[data.booking_date_estimated.ge(start) & data.booking_date_estimated.lt("2018-01-01")]
    refit = data.loc[data.booking_date_estimated.lt(start) & data.status_date.lt(start)]
    if set(refit.full_source_row_hash) & set(year.full_source_row_hash):
        raise ValueError("Baris latih dan uji 2017 bertumpang tindih.")
    classified = {}
    model_scores = {}
    for name, entry in report["results"].items():
        artifact = Path(entry["artifact"])
        if file_hash(artifact) != entry["sha256"]:
            raise ValueError(f"Checksum model tidak cocok: {artifact}")
        model = catboost.CatBoostClassifier().load_model(artifact)
        score = model.predict_proba(model_input(year, report["feature_sets"][name]), thread_count=3)[:, 1]
        code = f"catboost_{name}"
        classified[code] = evaluate_with_calibration(year, score, entry["threshold"])
        model_scores[code] = score
    for name, entry in reference["experiments"].items():
        scores, threshold = reference_scores(entry, year)
        classified[name] = evaluate_with_calibration(year, scores, threshold)
        model_scores[name] = scores

    output = {
        "source_report": str(report_path), "source_run": reference["run_id"],
        "booking_snapshot": report["booking_snapshot"], "external_snapshot": report["external_snapshot"],
        "booking_dates": [str(year.booking_date_estimated.min().date()), str(year.booking_date_estimated.max().date())],
        "arrival_dates": [str(year.arrival_date.min().date()), str(year.arrival_date.max().date())],
        "rows": len(year), "cancellations": int(year.target.sum()), "training_cutoff": str(start.date()),
        "excluded_2017_before_cutoff": int(data.booking_date_estimated.between("2017-01-01", start, inclusive="left").sum()),
        "quota_per_week": K, "refitted": False,
        "catboost_settings": {f"catboost_{name}": {key: settings[key] for key in ("depth", "iterations")}
                              for name, settings in report["selected"].items()},
        "coverage_limit": "Snapshot stops at August 2017 arrivals. Later booking weeks omit reservations arriving after August and have fewer eligible candidates.",
        "results": classified,
    }
    if forest_report is not None:
        output.update(extend_with_forests(year, reference, forest_report, classified, model_scores))
    destination = report_path.with_name("evaluation_2017.json")
    destination.write_text(json.dumps(output, indent=2, allow_nan=False), encoding="utf-8")
    if publish:
        rankings = {name: phone_list(year, scores) for name, scores in model_scores.items()}
        publish_2017(output, rankings)
    print("Hasil 2017 tersimpan di", destination, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluate-2017", type=Path, metavar="REPORT")
    parser.add_argument("--forest-report", type=Path, help="Tambahkan varian dan hasil ambang F1 Random Forest yang tersimpan.")
    parser.add_argument("--publish", action="store_true", help="Publikasikan hasil uji 2017 ke data mart.")
    args = parser.parse_args()
    if args.evaluate_2017 is not None:
        evaluate_2017(args.evaluate_2017, args.publish, args.forest_report)
        return
    if args.publish:
        parser.error("--publish memerlukan --evaluate-2017.")
    if args.forest_report is not None:
        parser.error("--forest-report memerlukan --evaluate-2017.")

    data, reference = load_experiment_data()
    splits, audit = split_data(data)
    folds = list(validation_periods(data, pd.Timestamp(SPLIT_CONFIG["test_start"])))
    confirmation = data.loc[data.booking_date_estimated.between("2017-04-03", "2017-05-28")]
    if set(splits["refit"].full_source_row_hash) & set(confirmation.full_source_row_hash):
        raise ValueError("Baris latih dan periode konfirmasi bertumpang tindih.")
    periods = {"test": splits["test"], "confirmation": confirmation}
    validation_grid = {}
    for name, features in FEATURE_SETS.items():
        print(f"Validasi CatBoost {name}", flush=True)
        validation_grid[name] = candidates(folds, features)
    selected = {name: choose(grid) for name, grid in validation_grid.items()}
    selected_features = max(selected, key=lambda name: (
        selected[name]["precision_at_k"], selected[name]["eligible_average_precision"],
    ))
    report = {
        "source_run": reference["run_id"], "catboost_version": catboost.__version__, "quota": K,
        "booking_snapshot": reference["booking_snapshot_id"], "external_snapshot": reference["external_snapshot_id"],
        "selection": "Maximize pooled validation Precision@100; break ties by average precision on eligible reservations.",
        "classification_threshold_rule": "Maximize pooled validation F1 for cancellations. Check test accuracy separately.",
        "selection_uses_test_data": False, "snapshot_limit": "Historical booking attributes may differ from their values at booking.",
        "split_audit": audit, "confirmation_period": ["2017-04-03", "2017-05-28"],
        "validation_sample_sizes": {start: {"train": len(train), "validation": len(val)} for start, train, val in folds},
        "feature_sets": FEATURE_SETS, "validation_grid": validation_grid, "selected": selected,
        "selected_features": selected_features,
        "external_timing": {
            "rain": f"ERA5 7- and 30-day windows through booking date minus {WEATHER_LAG} days. Wet days use at least 1 mm.",
            "ine": f"Latest national series month whose end plus {INE_LAG} days is strictly before booking. Annual archive values may be revised; release lag is a retrospective proxy.",
            "missing": "Keep unavailable numeric values missing for CatBoost. No backfill from later dates.",
        },
        "coverage": {name: {column: int(frame[column].notna().sum()) for column in RAIN + INE}
                     for name, frame in {"refit": splits["refit"], **periods}.items()},
    }
    out = Path("outputs/ml_catboost") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    (out / "selection_before_test.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    results = {}
    for name, features in FEATURE_SETS.items():
        settings = selected[name]
        model = fit(splits["refit"], features, settings["depth"], settings["iterations"])
        path = out / f"catboost_{name}.cbm"
        model.save_model(path)
        restored = catboost.CatBoostClassifier().load_model(path)
        results[name] = {"artifact": str(path), "sha256": file_hash(path), "threshold": settings["threshold"],
                         "feature_importance": dict(zip(features, map(float, model.feature_importances_))), "evaluation": {}}
        for label, frame in periods.items():
            inputs = model_input(frame, features)
            score = model.predict_proba(inputs, thread_count=3)[:, 1]
            np.testing.assert_allclose(restored.predict_proba(inputs, thread_count=3)[:, 1], score, atol=1e-12, rtol=0)
            results[name]["evaluation"][label] = evaluate(frame, score, settings["threshold"])
            if name == selected_features:
                ranks = phone_list(frame, score)
                ranks.to_csv(out / f"{label}_scores.csv", index=False)
                export_phone_list(ranks, frame, out / f"{label}_phone_list.csv")

    comparisons = {}
    for name in dict.fromkeys([reference["selected_experiment"], "C_calendar_forest"]):
        entry = reference["experiments"][name]
        if file_hash(Path(entry["artifact_path"])) != entry["artifact_sha256"]:
            raise ValueError(f"Checksum model pembanding {name} tidak cocok.")
        stored = joblib.load(entry["artifact_path"])
        comparisons[name] = {}
        for label, frame in periods.items():
            score = stored["pipeline"].predict_proba(frame[stored["features"]])[:, 1]
            comparisons[name][label] = evaluate(frame, score, stored["threshold"])
        np.testing.assert_allclose(comparisons[name]["test"]["classification"]["accuracy"],
                                   entry["test"]["accuracy"], atol=1e-12, rtol=0)
    report.update(results=results, comparisons=comparisons)
    destination = out / "report.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print("Hasil tersimpan di", destination, flush=True)


if __name__ == "__main__":
    main()
