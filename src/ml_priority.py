"""Evaluasi urutan telepon mingguan memakai model dan data mart pembatalan NHG."""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from threadpoolctl import threadpool_limits

from src.ml_experiments import (
    best_threshold, connect, create_model, feature_columns, fetch_data, metrics,
    quota_metrics, ranking, split_data,
)


K = 100
RATES = ["segment_rate_90d", "profile_rate_365d", "channel_room_rate_365d"]
PROFILE = "hotel_segment_lead_band"
BATCH = ["arrival_bookings_today", "segment_arrival_bookings_today", "matching_stays_today"]
GROUPS = [
    (["hotel_name", "market_segment_name"], 90),
    ([PROFILE], 365),
    (["hotel_name", "distribution_channel_name", "reserved_room_type"], 365),
]


def with_history(data):
    frame = data.copy()
    band = pd.cut(frame.lead_time, [-np.inf, 7, 30, 90, 180, np.inf], labels=False)
    frame[PROFILE] = frame.hotel_name + "|" + frame.market_segment_name + "|" + band.astype(str)
    for column, (keys, days) in zip(RATES, GROUPS):
        events = (frame.groupby(keys + ["status_date"], as_index=False)
                  .agg(canceled=("target", "sum"), settled=("target", "size"))
                  .sort_values("status_date"))
        totals = ["canceled", "settled"]
        events[totals] = events.groupby(keys)[totals].cumsum()
        queries = frame[keys + ["booking_date_estimated"]].rename(columns={"booking_date_estimated": "at"})
        def counts_before(offset):
            dated = queries.assign(at=queries["at"] - pd.Timedelta(days=offset)).sort_values("at")
            matched = pd.merge_asof(dated, events, left_on="at", right_on="status_date",
                                    by=keys, allow_exact_matches=False)
            matched.index = dated.index
            return matched[totals].reindex(frame.index).fillna(0)
        window = counts_before(0) - counts_before(days)
        # Ten pseudo-observations keep rare or new groups near a neutral score.
        frame[column] = (window.canceled + 5) / (window.settled + 10)
    return frame


def phone_list(frame, scores):
    # Source row order can reflect the original file layout. Break ties independently of it.
    order = frame.copy()
    order["source_row_number"] = pd.util.hash_pandas_object(frame.source_row_number, index=False).to_numpy()
    ranks = ranking(order, scores)
    ranks["source_row_number"] = frame.source_row_number
    return ranks


def evaluate(frame, scores, threshold):
    ranks = phone_list(frame, scores)
    return {
        "classification": metrics(frame.target, scores, threshold),
        "priority": quota_metrics(ranks, K),
        "weekly": {str(week.date()): quota_metrics(group, K) for week, group in ranks.groupby("cohort_week")},
    }


def export_phone_list(scored, bookings, path):
    listed = (scored.loc[scored.review_rank.le(K)]
              .merge(bookings[["source_row_number", "hotel_name", "arrival_date", "market_segment_name"]],
                     on="source_row_number", validate="one_to_one")
              .sort_values(["review_date", "review_rank"]))
    listed["review_rank"] = listed.review_rank.astype(int)
    listed["target"] = listed.target.map({1: "Batal", 0: "Menginap"})
    labels = {
        "review_date": "Tanggal tinjau", "review_rank": "Urutan telepon", "source_row_number": "Nomor baris reservasi",
        "hotel_name": "Hotel", "arrival_date": "Tanggal kedatangan", "market_segment_name": "Segmen",
        "total_nights": "Malam dipesan", "probability": "Skor risiko", "target": "Hasil historis",
    }
    listed[list(labels)].rename(columns=labels).to_csv(path, index=False, encoding="utf-8-sig")


def validation_periods(data, cutoff):
    departure = data.arrival_date + pd.to_timedelta(data.total_nights, unit="D")
    for first, last in [("2016-01-04", "2016-04-03"), ("2016-07-04", "2016-10-02")]:
        training = data.loc[(data.booking_date_estimated < first) & (data.status_date < first)]
        # Apply the same maturity rule regardless of eventual status.
        validation = data.loc[data.booking_date_estimated.between(first, last) & (departure < cutoff)]
        if (validation.status_date >= cutoff).any():
            raise ValueError("Hasil validasi belum diketahui sebelum periode uji.")
        if set(training.full_source_row_hash) & set(validation.full_source_row_hash):
            raise ValueError("Baris latih dan validasi bertumpang tindih.")
        yield first, training, validation


def main():
    with connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        raw = fetch_data(conn)
        current = conn.execute("SELECT report FROM mart.ml_run").fetchone()["report"]
        if raw.snapshot_id.iloc[0] != current["booking_snapshot_id"] or raw.external_snapshot_id.iloc[0] != current["external_snapshot_id"]:
            raise ValueError("Snapshot model pembanding berbeda dari data mart.")
        # Count the entire day's intake including no-shows, without reading outcomes.
        intake = pd.DataFrame(conn.execute("""
            SELECT source_row_number,
                   count(*) OVER (PARTITION BY hotel_name, booking_date_estimated, arrival_date) AS arrival_bookings_today,
                   count(*) OVER (PARTITION BY hotel_name, booking_date_estimated, arrival_date, market_segment_name)
                       AS segment_arrival_bookings_today,
                   count(*) OVER (PARTITION BY hotel_name, booking_date_estimated, arrival_date, market_segment_name,
                                               reserved_room_type_key, total_nights) AS matching_stays_today
            FROM mart.booking_context WHERE snapshot_id=%s AND external_snapshot_id=%s
        """, (raw.snapshot_id.iloc[0], raw.external_snapshot_id.iloc[0])).fetchall())
    data = with_history(raw)
    data = data.merge(intake, on="source_row_number", validate="one_to_one", how="left")
    if not data[BATCH].ge(1).all().all():
        raise ValueError("Hitungan pesanan akhir hari tidak lengkap.")
    data[BATCH] = np.log1p(data[BATCH])
    splits, audit = split_data(data)
    # Removing all later bookings and outcomes must preserve every earlier history feature.
    cutoff = pd.Timestamp("2017-01-02")
    prior = raw.loc[raw.booking_date_estimated < cutoff].copy()
    prior.loc[prior.status_date >= cutoff, "target"] = 0
    check = with_history(prior)
    np.testing.assert_allclose(check[RATES], data.loc[check.index, RATES])
    verification = data.loc[data.booking_date_estimated.between("2017-04-03", "2017-05-28")]
    if set(splits["refit"].full_source_row_hash) & set(verification.full_source_row_hash):
        raise ValueError("Baris latih dan periode konfirmasi bertumpang tindih.")
    incumbent = current["selected_experiment"]
    report = {
        "source_run": current["run_id"], "incumbent": incumbent, "quota": K, "splits": audit,
        "hotel_snapshot": str(data.snapshot_id.iloc[0]), "external_snapshot": str(data.external_snapshot_id.iloc[0]),
        "selection": "Pooled Precision@100 across two time-ordered validation periods, then mean average precision on eligible bookings. Scheduled departure before Jan 2 regardless of outcome.",
        "history": "Only settled outcomes strictly before booking day; group rates smoothed with 5/10 prior.",
        "batch": "Log1p of end-of-booking-day counts for the same hotel and arrival, then same segment, then room and nights as well. Includes all source statuses.",
        "confirmation_period": ["2017-04-03", "2017-05-28"], "validation": {},
    }
    candidates = {}
    for family in ("B_calendar_logistic", "C_calendar_forest"):
        params = current["experiments"][family]["parameters"]
        alternate = ({"C": 0.1, "class_weight": None} if family.endswith("logistic") else
                     {"max_depth": 18, "min_samples_leaf": 8, "max_features": "sqrt", "class_weight": None})
        candidates[family] = (family, params, [], [])
        candidates[family + "_history"] = (family, params, RATES, [PROFILE])
        candidates[family + "_history_tuned"] = (family, alternate, RATES, [PROFILE])
        candidates[family + "_intake"] = (family, params, BATCH, [])
        candidates[family + "_intake_history"] = (family, alternate, BATCH + RATES, [PROFILE])
    def fit(name, training):
        family, params, numeric, categorical = candidates[name]
        features = feature_columns(family) + numeric + categorical
        model = create_model(family, params, numeric, categorical)
        with threadpool_limits(limits=2):
            model.fit(training[features], training.target)
        return model, features
    if incumbent not in candidates:
        raise ValueError("Model aktif tidak termasuk kandidat pembanding.")
    folds = list(validation_periods(data, cutoff))
    for name in candidates:
        fold_results = {}
        for first, training, val in folds:
            model, features = fit(name, training)
            score = model.predict_proba(val[features])[:, 1]
            quota = quota_metrics(phone_list(val, score), K)["model"]
            mask = val.review_eligible
            fold_results[first] = {
                **quota, "rows": len(val), "trained_on": len(training),
                "average_precision": float(average_precision_score(val.target[mask], score[mask])),
            }
        # The classification threshold is independent of the phone ranking.
        threshold = best_threshold(val.target, score)
        reviewed = sum(f["reviewed"] for f in fold_results.values())
        hits = sum(f["cancellations_detected"] for f in fold_results.values())
        report["validation"][name] = {
            "folds": fold_results, "precision_at_k": hits / reviewed, "reviewed": reviewed,
            "cancellations_detected": hits, "average_precision": float(np.mean([f["average_precision"] for f in fold_results.values()])),
            "threshold": threshold, "parameters": candidates[name][1],
        }
        print(name, hits, "/", reviewed, flush=True)
    winner = max(candidates, key=lambda n: (report["validation"][n]["precision_at_k"],
                                           report["validation"][n]["average_precision"]))
    report["winner"] = winner
    out = Path("outputs/phone_priority") / str(current["run_id"]) / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out.mkdir(parents=True)
    (out / "selection_before_test.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    result = {}
    for name in dict.fromkeys([incumbent, "C_calendar_forest", winner]):
        model, features = fit(name, splits["refit"])
        threshold = (current["experiments"][name]["threshold"] if name in current["experiments"]
                     else report["validation"][name]["threshold"])
        if name == winner:
            path = out / "model.joblib"
            joblib.dump({"pipeline": model, "features": features, "threshold": threshold,
                         "name": name, "history_groups": GROUPS}, path, compress=3)
            loaded = joblib.load(path)["pipeline"]
            np.testing.assert_allclose(model.predict_proba(verification[features]),
                                       loaded.predict_proba(verification[features]), atol=1e-12, rtol=0)
            report["model_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        result[name] = {}
        for label, frame in [("test", splits["test"]), ("confirmation", verification)]:
            score = model.predict_proba(frame[features])[:, 1]
            result[name][label] = evaluate(frame, score, threshold)
            if name == winner:
                ranks = phone_list(frame, score)
                ranks.to_csv(out / f"{label}_scores.csv", index=False)
                export_phone_list(ranks, frame, out / f"{label}_phone_list.csv")
            if name == "C_calendar_forest":
                export_phone_list(phone_list(frame, score), frame, out / f"{label}_forest_reference.csv")
    report["results"] = result
    destination = out / "report.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print("Hasil tersimpan di", destination, flush=True)


if __name__ == "__main__":
    main()
