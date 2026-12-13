"""Publish out-of-time CatBoost scores for end-of-day reservation triage."""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd


def publish_scores(conn, run_id, report):
    start, end = report["test_booking_dates"]
    rows = conn.execute("""SELECT * FROM mart.booking_scoring_features
        WHERE booking_date_estimated<=%s AND arrival_date>%s AND status_date>%s
        ORDER BY source_row_number""", (end, start, start)).fetchall()
    frame = pd.DataFrame(rows)
    directory = Path(report["artifact_directory"]).resolve()
    if not directory.is_relative_to(Path("outputs/ml_algorithm_benchmark").resolve()):
        raise ValueError("Direktori artefak tidak sesuai.")
    artifact = joblib.load(directory / "catboost.joblib")
    features = report["features"]
    model = artifact["model"]
    if (not len(frame) or frame.source_row_number.duplicated().any()
            or model.__class__.__name__ != "CatBoostClassifier"
            or list(model.feature_names_) != features or artifact["features"] != features
            or set(features).intersection({"target", "reservation_status", "status_date", "reservation_status_date"})):
        raise ValueError("Identitas reservasi atau fitur CatBoost tidak sesuai.")
    frame["total_guests"] = frame[["adults", "children", "babies"]].sum(axis=1, min_count=3)
    frame["lead_time_group"] = pd.cut(frame.lead_time, [-np.inf, 7, 30, 90, 180, np.inf],
                                      labels=["0-7", "8-30", "31-90", "91-180", "181+"]).astype(object)
    X = frame[features].copy()
    cats = artifact["cat_features"]
    X[cats] = X[cats].astype("string").fillna("Unknown").astype(str)
    scores = model.predict_proba(X)[:, 1]
    threshold = report["models"]["catboost"]["thresholds"]["validation_f1"]
    if not 0 <= threshold <= 1 or not np.isfinite(scores).all():
        raise ValueError("Skor atau ambang CatBoost tidak valid.")
    with conn.cursor() as cursor, cursor.copy(
        "COPY analytics.catboost_booking_score (run_id,source_row_number,probability,at_risk) FROM STDIN"
    ) as stream:
        for row, score in zip(frame.source_row_number, scores, strict=True):
            stream.write_row((run_id, int(row), float(score), bool(score >= threshold)))
    return len(frame)
