"""Uji ulang Random Forest bulanan dengan label yang tersedia sebelum tanggal prediksi."""

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix

from src.ml_experiments import SPLIT_CONFIG, connect, create_model, fetch_data, file_hash, split_data
from src.ml_forest_external import REFERENCE
from src.ml_priority import evaluate
from threadpoolctl import threadpool_limits


GUEST_FIELDS = ["adults", "children", "babies"]
NEW_NUMERIC = ["total_guests"]
NEW_CATEGORIES = ["lead_time_group"]


def fit(data, parameters, features):
    model = create_model(REFERENCE, parameters, extra_numeric=NEW_NUMERIC, extra_categories=NEW_CATEGORIES)
    with threadpool_limits(limits=2):
        return model.fit(data[features], data.target)


def score(model, frame, features):
    return model.predict_proba(frame[features])[:, 1]


def main():
    with connect() as conn, conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        data = fetch_data(conn)
        reference = conn.execute("SELECT report FROM mart.ml_run WHERE matches_current_sources").fetchone()["report"]
        combined = conn.execute("SELECT report FROM mart.cancellation_evaluation_2017").fetchone()["report"]
        deposits = pd.DataFrame(conn.execute("""
            SELECT source_row_number, source_attributes->>'deposit_type' AS deposit
            FROM mart.booking_detail WHERE snapshot_id=%s
        """, (reference["booking_snapshot_id"],)).fetchall())
    if combined["source_run"] != reference["run_id"]:
        raise ValueError("Hasil dashboard dan model acuan berbeda.")

    data["total_guests"] = data[GUEST_FIELDS].sum(axis=1, min_count=3)
    data["lead_time_group"] = pd.cut(data.lead_time, [-np.inf, 7, 30, 90, 180, np.inf],
                                    labels=["0–7", "8–30", "31–90", "91–180", "181+"]).astype(object)
    data = data.merge(deposits, on="source_row_number", how="left", validate="one_to_one")
    cutoff = pd.Timestamp(SPLIT_CONFIG["test_start"])
    splits, audit = split_data(data)
    start, end = combined["booking_dates"]
    test = data.loc[data.booking_date_estimated.between(start, end)]
    prior = splits["refit"].loc[~splits["refit"].total_guests.eq(0)]
    if set(prior.full_source_row_hash) & set(test.full_source_row_hash):
        raise ValueError("Baris latih dan uji bertumpang tindih.")
    entry = reference["experiments"][REFERENCE]
    base_features = entry["features"]
    features = base_features + NEW_NUMERIC + NEW_CATEGORIES
    parameters = entry["parameters"]
    threshold = combined["classification_f1"][REFERENCE]["threshold"]
    path = Path(entry["artifact_path"])
    if file_hash(path) != entry["artifact_sha256"]:
        raise ValueError("Checksum model acuan berbeda.")
    baseline = joblib.load(path)["pipeline"]
    fixed = fit(prior, parameters, features)
    predictions = {
        "dashboard": score(baseline, test, base_features),
        "fixed_added_features": score(fixed, test, features),
        "expanding_monthly_added_features": pd.Series(index=test.index, dtype=float),
    }
    training_months = []
    for month, frame in test.groupby(test.booking_date_estimated.dt.to_period("M")):
        issue = max(cutoff, month.start_time)
        eligible = data.loc[data.booking_date_estimated.lt(issue) & data.status_date.lt(issue) & ~data.total_guests.eq(0)]
        if set(eligible.full_source_row_hash) & set(frame.full_source_row_hash):
            raise ValueError(f"Baris latih dan uji bulan {month} bertumpang tindih.")
        model = fixed if issue == cutoff else fit(eligible, parameters, features)
        predictions["expanding_monthly_added_features"].loc[frame.index] = score(model, frame, features)
        training_months.append({"month": str(month), "issue": str(issue.date()), "trained_rows": len(eligible),
                                "status_last": str(eligible.status_date.max().date()), "tested_rows": len(frame)})
        print(f"{month}: {len(eligible)} latih, {len(frame)} uji", flush=True)

    results = {}
    for name, scores in predictions.items():
        scores = np.asarray(scores)
        if not np.isfinite(scores).all():
            raise ValueError("Prediksi belum lengkap.")
        result = evaluate(test, scores, threshold)
        result["deposit_diagnostic"] = {}
        for deposit, group in test.groupby("deposit", dropna=False):
            subset = test.index.get_indexer(group.index)
            result["deposit_diagnostic"][str(deposit)] = {
                "rows": len(group), "canceled": int(group.target.sum()),
                "confusion_matrix": confusion_matrix(group.target, scores[subset] >= threshold, labels=[0, 1]).tolist(),
            }
        results[name] = result
    if results["dashboard"]["classification"]["confusion_matrix"] != combined["classification_f1"][REFERENCE]["confusion_matrix"]:
        raise ValueError("Hasil acuan berbeda dari dashboard.")
    report = {
        "source_run": reference["run_id"], "features": features, "comparison_uses_same_threshold": threshold,
        "test_period": [start, end], "baseline_population": audit,
        "zero_guests_labeled_population": int(data.total_guests.eq(0).sum()),
        "zero_guests_test": int(test.total_guests.eq(0).sum()),
        "training_months": training_months, "results": results,
        "scope": "Retrospective 2017 comparison. Deposit is used for evaluation slices. Only labels dated before each issue enter training.",
    }
    out = Path("outputs/forest_expanding") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(out / "report.json", flush=True)


if __name__ == "__main__":
    main()
