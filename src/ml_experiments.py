"""Eksperimen temporal pembatalan dari mart NHG, dengan hasil dan artefak berversi."""

import argparse
import hashlib
import json
import logging
import os
import platform
import time
import uuid
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from psycopg.types.json import Jsonb
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.exceptions import ConvergenceWarning
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss,
                             confusion_matrix, f1_score,
                             precision_score, recall_score, roc_auc_score)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

from src.booking_pipeline import connect, copy_rows, file_hash, mart_controls

VERSION = "2.0.0"
SEED = 42
CAT = ["hotel_name","market_segment_name","distribution_channel_name","reserved_room_type","meal"]
NUM = ["lead_time","total_nights","adults","children","babies","arrival_month","arrival_weekday","booking_weekday"]
CALENDAR = ["arrival_public_holiday","arrival_optional_holiday","stay_public_holiday_dates"]
FORBIDDEN = {"reservation_status","target","status_date","booking_changes_for_audit","full_source_row_hash",
             "source_row_number","guest_country_code","adr","deposit_type","assigned_room_type",
             "arrival_temp_max_c","arrival_precipitation_mm","market_guests","market_nights"}
SPLIT_CONFIG = {"train_cutoff":"2016-07-04","validation_end":"2016-10-03",
                "test_start":"2017-01-02","test_end":"2017-04-03"}
ACCURACY_TARGET = 0.70
LOGISTIC_GRID = [
    {"C": strength, "class_weight": weight}
    for strength in (0.01, 0.1, 1.0, 10.0)
    for weight in (None, "balanced")
]
FOREST_GRID = [
    {"max_depth": depth, "min_samples_leaf": leaf, "max_features": features, "class_weight": weight}
    for depth, leaf, features in ((12, 5, "sqrt"), (18, 5, "sqrt"), (18, 2, 0.5), (None, 2, 0.5),
                                  (None, 1, "sqrt"), (24, 10, 0.5))
    for weight in (None, "balanced")
]
GRID = {
    "A_internal_logistic": LOGISTIC_GRID,
    "B_calendar_logistic": LOGISTIC_GRID,
    "C_calendar_forest": FOREST_GRID,
}


<<<<<<< HEAD
def f1_threshold(target, probability):
    order = np.argsort(-probability)
    sorted_scores = probability[order]
    labels = np.asarray(target)[order]
    ends = np.r_[np.flatnonzero(np.diff(sorted_scores)), len(sorted_scores) - 1]
    f1 = 2 * np.cumsum(labels)[ends] / (ends + 1 + labels.sum())
    return float(sorted_scores[ends[np.argmax(f1)]])


=======
>>>>>>> 03665915307e5d3cd7a208eac302cda8ce7ac935
def best_threshold(target, probability):
    order = np.argsort(-probability)
    scores = probability[order]
    actual = np.asarray(target, dtype=int)[order]
    # A tied score must receive the same predicted class.
    ends = np.r_[np.flatnonzero(np.diff(scores)), len(scores) - 1]
    positive_count = actual.sum()
    true_positive = np.r_[0, np.cumsum(actual)[ends]]
    predicted_count = np.r_[0, ends + 1]
    correct = len(scores) - positive_count - predicted_count + 2 * true_positive
    accuracy = correct / len(scores)
    f1 = 2 * true_positive / (predicted_count + positive_count)
    passing = np.flatnonzero(accuracy >= ACCURACY_TARGET)
    if passing.size:
        best = max(passing, key=lambda i: (f1[i], accuracy[i]))
    else:
        best = max(range(len(accuracy)), key=lambda i: (accuracy[i], f1[i]))
    thresholds = np.r_[np.nextafter(scores[0], np.inf), scores[ends]]
    return float(thresholds[best])
LOG = logging.getLogger("nhg.ml")


def serializable(value):
    return json.loads(json.dumps(value,default=str))


def feature_columns(experiment):
    columns = CAT + NUM + ([] if experiment.startswith("A_") else CALENDAR)
    if set(columns) & FORBIDDEN:
        raise AssertionError("Fitur yang dilarang masuk ke model.")
    return columns


def create_model(experiment, parameters, extra_numeric=(), extra_categories=()):
    numeric = [column for column in feature_columns(experiment) if column not in CAT] + list(extra_numeric)
    categories = CAT + list(extra_categories)
    preprocess = ColumnTransformer([
        ("numeric",Pipeline([("impute",SimpleImputer(strategy="median",add_indicator=True)),
                             ("scale",StandardScaler())]),numeric),
        ("category",Pipeline([("impute",SimpleImputer(strategy="constant",fill_value="Unknown")),
                              ("onehot",OneHotEncoder(handle_unknown="ignore",sparse_output=True))]),categories),
    ],sparse_threshold=1.0)
    if experiment.endswith("forest"):
        estimator = RandomForestClassifier(n_estimators=200,random_state=SEED,n_jobs=2,
                        **({"class_weight": "balanced", "max_features": "sqrt"} | parameters))
    else:
        estimator = LogisticRegression(solver="liblinear",max_iter=2000,random_state=SEED,
                                       **({"class_weight": "balanced"} | parameters))
    return Pipeline([("preprocess",preprocess),("model",estimator)])


def add_cohorts(frame):
    data = frame.copy()
    data["cohort_week"] = data.booking_date_estimated.dt.to_period("W-SUN").dt.start_time
    data["review_date"] = data.cohort_week+pd.Timedelta(days=7)
    data["review_eligible"] = (data.status_date>data.review_date) & (data.arrival_date>data.review_date)
    return data


def ranking(frame, probability):
    data = frame[["source_row_number","target","total_nights","lead_time","cohort_week","review_date","review_eligible"]].copy()
    data["probability"] = probability
    data["review_rank"] = np.nan
    data["lead_time_rank"] = np.nan
    eligible = data[data.review_eligible]
    model_order = eligible.sort_values(["cohort_week","probability","source_row_number"],ascending=[True,False,True])
    lead_order = eligible.sort_values(["cohort_week","lead_time","source_row_number"],ascending=[True,False,True])
    data.loc[model_order.index,"review_rank"] = model_order.groupby("cohort_week").cumcount()+1
    data.loc[lead_order.index,"lead_time_rank"] = lead_order.groupby("cohort_week").cumcount()+1
    return data


def quota_metrics(ranks, k):
    eligible = ranks[ranks.review_eligible]
    result = {"quota_per_week":k,"candidate_reservations":len(eligible),
              "candidate_cancellations":int(eligible.target.sum()),"cohorts":int(eligible.cohort_week.nunique())}
    for label,column in [("model","review_rank"),("lead_time","lead_time_rank")]:
        chosen = eligible[eligible[column]<=k]
        detected = chosen[chosen.target==1]
        result[label] = {"reviewed":len(chosen),"cancellations_detected":int(chosen.target.sum()),
                         "precision_at_k":float(chosen.target.mean()) if len(chosen) else 0.0,
                         "booking_nights_reviewed":int(chosen.total_nights.sum()),
                         "canceled_booking_nights_covered":int(detected.total_nights.sum())}
    if result["model"]["reviewed"] != result["lead_time"]["reviewed"]:
        raise AssertionError("Kuota perbandingan tidak sama.")
    return result



def metrics(y, probability, threshold):
    predicted = (probability>=threshold).astype(int)
    return {"rows":len(y),"positives":int(np.sum(y)),"threshold":threshold,
            "accuracy":float(accuracy_score(y,predicted)),"precision":float(precision_score(y,predicted,zero_division=0)),
            "recall":float(recall_score(y,predicted,zero_division=0)),"f1":float(f1_score(y,predicted,zero_division=0)),
            "roc_auc":float(roc_auc_score(y,probability)) if len(np.unique(y))==2 else None,
            "average_precision":float(average_precision_score(y,probability)),
            "brier_score":float(brier_score_loss(y,probability)),
            "confusion_matrix":confusion_matrix(y,predicted,labels=[0,1]).tolist()}


def split_data(data):
    cutoff = pd.Timestamp(SPLIT_CONFIG["train_cutoff"])
    validation_end = pd.Timestamp(SPLIT_CONFIG["validation_end"])
    test_start = pd.Timestamp(SPLIT_CONFIG["test_start"])
    test_end = pd.Timestamp(SPLIT_CONFIG["test_end"])
    splits = {
        "train":data[(data.booking_date_estimated<cutoff)&(data.status_date<cutoff)],
        "validation":data[(data.booking_date_estimated>=cutoff)&(data.booking_date_estimated<validation_end)&(data.status_date<test_start)],
        "refit":data[(data.booking_date_estimated<test_start)&(data.status_date<test_start)],
        "test":data[(data.booking_date_estimated>=test_start)&(data.booking_date_estimated<test_end)],
    }
    audit = {}
    for name,frame in splits.items():
        if frame.target.nunique()!=2:
            raise ValueError(f"Split {name} harus memiliki kedua kelas.")
        audit[name] = {"rows":len(frame),"canceled":int(frame.target.sum()),"check_out":int((frame.target==0).sum()),
                       "booking_min":str(frame.booking_date_estimated.min().date()),"booking_max":str(frame.booking_date_estimated.max().date()),
                       "label_max":str(frame.status_date.max().date()),"lead_time_min":int(frame.lead_time.min()),
                       "lead_time_max":int(frame.lead_time.max()),"arrival_max":str(frame.arrival_date.max().date())}
    for first,second in [("train","validation"),("train","test"),("validation","test"),("refit","test")]:
        overlap = set(splits[first].full_source_row_hash)&set(splits[second].full_source_row_hash)
        if overlap:
            raise AssertionError(f"Baris sumber identik melintasi split {first}/{second}.")
    audit["purged_unknown_labels_before_train_cutoff"] = int(((data.booking_date_estimated<cutoff)&(data.status_date>=cutoff)).sum())
    audit["purged_unknown_validation_labels_before_test"] = int(((data.booking_date_estimated>=cutoff)&(data.booking_date_estimated<validation_end)&(data.status_date>=test_start)).sum())
    audit["purged_unknown_labels_before_refit_cutoff"] = int(((data.booking_date_estimated<test_start)&(data.status_date>=test_start)).sum())
    audit["identical_source_rows_crossing_splits"] = 0
    return splits,audit


def fetch_data(conn):
    # One statement sees one consistent pair of source snapshots.
    rows = conn.execute("SELECT * FROM mart.booking_ml_features ORDER BY source_row_number").fetchall()
    data = pd.DataFrame(rows)
    for field in ["arrival_date","booking_date_estimated","status_date"]:
        data[field] = pd.to_datetime(data[field])
    for field in NUM+CALENDAR+["target","booking_changes_for_audit"]:
        data[field] = pd.to_numeric(data[field],errors="coerce")
    if data.snapshot_id.nunique()!=1 or data.external_snapshot_id.nunique()!=1:
        raise ValueError("Mart ML harus memiliki tepat satu snapshot hotel dan eksternal.")
    if not data.arrival_calendar_covered.all() or not data.stay_calendar_covered.all():
        raise ValueError("Kalender fitur tidak mencakup seluruh periode yang dibutuhkan.")
    if data.source_row_number.duplicated().any() or (data.status_date<data.booking_date_estimated).any():
        raise ValueError("Identitas atau tanggal mart tidak valid.")
    return add_cohorts(data)


def train_candidate(experiment,parameters,train,validation,k):
    model = create_model(experiment,parameters)
    columns = feature_columns(experiment)
    start = time.perf_counter()
    with warnings.catch_warnings():
        warnings.simplefilter("error",ConvergenceWarning)
        with threadpool_limits(limits=2):
            model.fit(train[columns],train.target)
    probability = model.predict_proba(validation[columns])[:,1]
    threshold = best_threshold(validation.target,probability)
    values = metrics(validation.target,probability,threshold)
    quota = quota_metrics(ranking(validation,probability),k)
    LOG.info("experiment=%s parameters=%s val_AP=%.4f val_precision@%s=%.4f seconds=%.1f",
             experiment,parameters,values["average_precision"],k,quota["model"]["precision_at_k"],time.perf_counter()-start)
    return {"model":model,"parameters":parameters,"threshold":threshold,"validation":values,
            "validation_quota":quota,"validation_probability":probability,
            "fit_seconds":round(time.perf_counter()-start,3)}


def selection_key(candidate):
    result = candidate["validation"]
    accuracy, f1 = result["accuracy"], result["f1"]
    if accuracy >= ACCURACY_TARGET:
        return (1, f1, accuracy)
    return (0, accuracy, f1)


def persist_results(conn,run_id,report,experiments,splits,predictions):
    with conn.transaction():
        active = {row["source_name"]:row["snapshot_id"] for row in conn.execute("SELECT * FROM audit.active_snapshot FOR SHARE")}
        if active["hotel"]!=report["booking_snapshot_id"] or active["external"]!=report["external_snapshot_id"]:
            raise ValueError("Sumber berubah selama eksperimen. Hasil belum dipublikasikan.")
        copy_rows(conn,"analytics.ml_membership",["run_id","split","source_row_number"],
                  ((run_id,name,int(row)) for name,frame in splits.items() for row in frame.source_row_number))
        for name,result in experiments.items():
            conn.execute("""INSERT INTO analytics.ml_experiment VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
                         (run_id,name,result["artifact_path"],result["artifact_sha256"],result["threshold"],
                          Jsonb(result["parameters"]),Jsonb(result["validation"]),Jsonb(result["test"])))
            for split_name in ["validation","test"]:
                ranks = predictions[(name,split_name)]
                copy_rows(conn,"analytics.ml_prediction",["run_id","experiment","split","source_row_number","probability","target",
                    "predicted","cohort_week","review_date","review_eligible","review_rank","lead_time_rank"],
                    ((run_id,name,split_name,int(r.source_row_number),float(r.probability),int(r.target),
                      int(r.probability>=result["threshold"]),r.cohort_week.date(),r.review_date.date(),bool(r.review_eligible),
                      None if pd.isna(r.review_rank) else int(r.review_rank),
                      None if pd.isna(r.lead_time_rank) else int(r.lead_time_rank)) for r in ranks.itertuples()))
        conn.execute("UPDATE analytics.ml_run SET status='completed',finished_at=now(),selected_experiment=%s,report=%s WHERE run_id=%s",
                     (report["selected_experiment"],Jsonb(serializable(report)),run_id))
        conn.execute("INSERT INTO analytics.active_ml_run VALUES (true,%s) ON CONFLICT(singleton) DO UPDATE SET run_id=excluded.run_id",(run_id,))
    for table in ["ml_run","ml_experiment","ml_membership","ml_prediction"]:
        conn.execute(f"ANALYZE analytics.{table}")


def cached_validation(data, audit):
    """Reuse a completed grid search for the same data and confirm the winner by refitting."""
    path = Path("outputs/ml_tuning.json")
    if not path.is_file():
        return {}
    report = json.loads(path.read_text(encoding="utf-8"))
    if (report["booking_snapshot"] != data.snapshot_id.iloc[0] or
        report["external_snapshot"] != data.external_snapshot_id.iloc[0] or
        report["rows"] != audit or report["accuracy_target"] != ACCURACY_TARGET):
        return {}
    cached = {}
    for name, parameters in GRID.items():
        grid = [result for result in report["validation_grid"] if result["experiment"] == name]
        if [result["parameters"] for result in grid] != parameters:
            return {}
        cached[name] = {**max(grid, key=selection_key), "grid": grid}
    return cached


def run(k=100):
    started = time.perf_counter()
    with connect() as conn:
        if not conn.execute("SELECT pg_try_advisory_lock(7492016) AS locked").fetchone()["locked"]:
            raise RuntimeError("Pipeline NHG sedang berjalan. Jalankan ML setelah pipeline selesai.")
        with conn.transaction():
            conn.execute(Path("sql/003_ml.sql").read_text(encoding="utf-8"))
        data = fetch_data(conn)
        config = {"version":VERSION,"accuracy_target":ACCURACY_TARGET,"splits":SPLIT_CONFIG,"k":k,"seed":SEED,"grid":GRID,
                  "features":{name:feature_columns(name) for name in GRID},"sklearn":sklearn.__version__,
                  "numpy":np.__version__,"pandas":pd.__version__,"joblib":joblib.__version__}
        identity = {"config":config,"booking":data.snapshot_id.iloc[0],"external":data.external_snapshot_id.iloc[0]}
        signature = hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
        existing = conn.execute("SELECT * FROM analytics.ml_run WHERE signature=%s AND status IN ('running','completed')",(signature,)).fetchone()
        if existing:
            if existing["status"]=="completed":
                for result in existing["report"]["experiments"].values():
                    if file_hash(Path(result["artifact_path"]))!=result["artifact_sha256"]:
                        raise ValueError("Artefak model berubah atau rusak.")
                conn.execute("INSERT INTO analytics.active_ml_run VALUES (true,%s) ON CONFLICT(singleton) DO UPDATE SET run_id=excluded.run_id",(existing["run_id"],))
                print(json.dumps({"status":"no_op","run_id":str(existing["run_id"]),"selected_experiment":existing["selected_experiment"]}),flush=True)
                return existing["report"]
            # Owning the advisory lock proves the former run no longer owns a live pipeline session.
            conn.execute("UPDATE analytics.ml_run SET status='failed',finished_at=now(),error='Previous process exited before publication' WHERE run_id=%s",(existing["run_id"],))
        run_id = uuid.uuid4()
        conn.execute("""INSERT INTO analytics.ml_run(run_id,signature,booking_snapshot_id,external_snapshot_id,status,config)
                     VALUES (%s,%s,%s,%s,'running',%s)""",
                     (run_id,signature,data.snapshot_id.iloc[0],data.external_snapshot_id.iloc[0],Jsonb(config)))
        output = Path("outputs/ml")/str(run_id)
        artifacts = Path("models")/str(run_id)
        output.mkdir(parents=True,exist_ok=True)
        artifacts.mkdir(parents=True,exist_ok=True)
        try:
            splits,audit = split_data(data)
            report = {"run_id":str(run_id),"signature":signature,"status":"running","created_at":datetime.now(timezone.utc).isoformat(),
                      "booking_snapshot_id":data.snapshot_id.iloc[0],"external_snapshot_id":data.external_snapshot_id.iloc[0],
                      "population":len(data),"split_audit":audit,"config":config,
                      "selection_rule":"Maximize validation F1 subject to 70% accuracy; otherwise maximize validation accuracy",
                      "evaluation_context":"Historical snapshot feasibility evaluation; booking-time feature values cannot be reconstructed with certainty",
                      "capacity_scenario":"K per complete booking week, both hotels combined; candidates active and not arrived at next Monday review",
                      "limitations":["Source attributes are relative to day before arrival and can differ from original booking values",
                        "Calendar snapshot has no historical publication/as-of dates",
                        "Arrival window ends 2017-08-31; later/long-lead demand is truncated",
                        "Purging unresolved labels can change class distribution",
                        "Source row identity does not establish unique customers or reservations"]}
            (output/"protocol.json").write_text(json.dumps(report,indent=2,default=str),encoding="utf-8")
            pd.concat([frame.assign(split=name) for name,frame in splits.items()])[
                ["split","source_row_number","booking_date_estimated","status_date","target","full_source_row_hash"]
            ].to_csv(output/"split_membership.csv",index=False)
            winners,grid_results = {},[]
            cached = cached_validation(data, audit)
            for experiment,parameters_list in GRID.items():
                if cached:
                    result = train_candidate(experiment, cached[experiment]["parameters"], splits["train"], splits["validation"], k)
                    expected = cached[experiment]["validation"]
                    if all(np.isclose(result["validation"][key], expected[key], rtol=0, atol=1e-10)
                           for key in ("accuracy", "f1", "threshold")):
                        winners[experiment] = result
                        grid_results.extend(cached[experiment]["grid"])
                        continue
                candidates = []
                for parameters in parameters_list:
                    result = train_candidate(experiment,parameters,splits["train"],splits["validation"],k)
                    candidates.append(result)
                    grid_results.append({"experiment":experiment,"parameters":parameters,"metrics":result["validation"],
                                         "quota":result["validation_quota"],"fit_seconds":result["fit_seconds"]})
                winners[experiment] = max(candidates,key=selection_key)
            selected = max(winners,key=lambda name:selection_key(winners[name]))
            # Freeze selection, hyperparameters and thresholds before any test prediction.
            selection = {"selected_experiment":selected,"selected_at":datetime.now(timezone.utc).isoformat(),
                         "candidates":{name:{key:value for key,value in result.items()
                          if key in ["parameters","threshold","validation","validation_quota"]} for name,result in winners.items()}}
            (output/"selection_before_test.json").write_text(json.dumps(selection,indent=2),encoding="utf-8")
            report.update(selected_experiment=selected,selection=selection,grid_results=grid_results)
            experiments,predictions = {},{}
            for name,result in winners.items():
                columns = feature_columns(name)
                fitted = create_model(name,result["parameters"])
                with warnings.catch_warnings():
                    warnings.simplefilter("error",ConvergenceWarning)
                    with threadpool_limits(limits=2):
                        fitted.fit(splits["refit"][columns],splits["refit"].target)
                probability = fitted.predict_proba(splits["test"][columns])[:,1]
                predictions[(name,"validation")] = ranking(splits["validation"],result["validation_probability"])
                predictions[(name,"test")] = ranking(splits["test"],probability)
                artifact = artifacts/f"{name}.joblib"
                joblib.dump({"pipeline":fitted,"features":columns,"threshold":result["threshold"],
                             "run_id":str(run_id),"config":config,"source_snapshots":identity},artifact,compress=3)
                restored = joblib.load(artifact)
                restored_probability = restored["pipeline"].predict_proba(splits["test"][columns])[:,1]
                if not np.allclose(restored_probability,probability,rtol=0,atol=1e-12):
                    raise AssertionError("Model tersimpan menghasilkan skor berbeda.")
                test_metrics = metrics(splits["test"].target,probability,result["threshold"])
                sensitivity = {}
                for label,mask in {
                    "exclude_august_2017_arrivals":splits["test"].arrival_date<pd.Timestamp("2017-08-01"),
                    "lead_time_at_most_90_days":splits["test"].lead_time<=90,
                    "no_recorded_booking_changes":splits["test"].booking_changes_for_audit==0,
                }.items():
                    sensitivity[label] = metrics(splits["test"].loc[mask,"target"],probability[mask.to_numpy()],result["threshold"])
                rank = predictions[(name,"test")]
                quotas = [quota_metrics(rank,quota) for quota in sorted({25,50,k,200})]
                rank.to_csv(output/f"{name}_test_predictions.csv",index=False)
                by_week = []
                for week,cohort in rank.groupby("cohort_week"):
                    by_week.append({"week":str(week.date()),**quota_metrics(cohort,k)})
                (output/f"{name}_weekly_priority.json").write_text(json.dumps(by_week,indent=2),encoding="utf-8")
                experiments[name] = {"parameters":result["parameters"],"threshold":result["threshold"],
                    "validation":result["validation"],"validation_quota":result["validation_quota"],
                    "test":test_metrics,"test_quota":quota_metrics(rank,k),"quota_sensitivity":quotas,
                    "sensitivity":sensitivity,"artifact_path":str(artifact),"artifact_sha256":file_hash(artifact),
                    "serialized_model_roundtrip":"pass","features":columns}
                importance = fitted.named_steps["preprocess"].get_feature_names_out()
                weights = fitted.named_steps["model"].feature_importances_ if name.endswith("forest") else fitted.named_steps["model"].coef_[0]
                pd.DataFrame({"feature":importance,"weight":weights}).sort_values("weight",key=abs,ascending=False).to_csv(output/f"{name}_feature_weights.csv",index=False)
                LOG.info("experiment=%s test_F1=%.4f test_AUC=%.4f precision@%s=%.4f",name,test_metrics["f1"],test_metrics["roc_auc"],k,experiments[name]["test_quota"]["model"]["precision_at_k"])
            prior = DummyClassifier(strategy="prior").fit(np.zeros((len(splits["refit"]),1)),splits["refit"].target)
            prior_scores = prior.predict_proba(np.zeros((len(splits["test"]),1)))[:,1]
            report.update(experiments=experiments,dummy_prior_test=metrics(splits["test"].target,prior_scores,0.5),
                          duration_seconds=round(time.perf_counter()-started,3),status="completed",
                          assertions={"no_target_or_post_outcome_features":True,"time_ordered_splits":True,
                            "training_labels_known_at_cutoff":True,"full_row_duplicate_overlap":0,
                            "same_population_for_A_B_C":True,"selection_frozen_before_test":True,
                            "equal_weekly_capacity":True,"model_roundtrip":True})
            persist_results(conn,run_id,report,experiments,splits,predictions)
            (output/"report.json").write_text(json.dumps(report,indent=2,default=str),encoding="utf-8")
            Path("outputs/latest_ml_run.json").write_text(json.dumps(report,indent=2,default=str),encoding="utf-8")
            print(json.dumps({"run_id":str(run_id),"selected_experiment":selected,"report_path":str(output/"report.json"),
                              "test_results":{name:result["test"] for name,result in experiments.items()}},indent=2),flush=True)
            return report
        except Exception as exc:
            conn.execute("UPDATE analytics.ml_run SET status='failed',finished_at=now(),error=%s WHERE run_id=%s",(str(exc),run_id))
            LOG.exception("ML run %s gagal",run_id)
            raise


def main():
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(),logging.FileHandler("logs/ml_experiments.log")])
    parser = argparse.ArgumentParser()
    parser.add_argument("--quota",type=int,default=100)
    args = parser.parse_args()
    if args.quota<1:
        parser.error("Kuota harus positif.")
    run(args.quota)


if __name__ == "__main__":
    main()
