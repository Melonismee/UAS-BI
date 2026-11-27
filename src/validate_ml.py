"""Rekonsiliasi model tersimpan, split temporal, prediksi mart, dan metrik bisnis."""

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

from src.booking_pipeline import connect,file_hash,mart_controls
from src.ml_experiments import FORBIDDEN,fetch_data,metrics,quota_metrics,ranking


def main():
    with connect() as conn:
        run = conn.execute("SELECT * FROM mart.ml_run").fetchone()
        if run is None or run["status"]!="completed" or not run["matches_current_sources"]:
            raise AssertionError("Run ML aktif belum cocok dengan sumber saat ini.")
        report = run["report"]
        rows = conn.execute("SELECT * FROM mart.ml_experiments").fetchall()
        if len(rows)!=3 or sum(row["is_selected"] for row in rows)!=1:
            raise AssertionError("Eksperimen atau pemilihan model tidak lengkap.")
        audit = conn.execute("""
            SELECT m.split,count(*) AS n,max(f.status_date) AS label_max,
                   min(f.booking_date_estimated) AS first_booking,max(f.booking_date_estimated) AS last_booking
            FROM analytics.ml_membership m JOIN mart.booking_ml_features f USING(source_row_number)
            WHERE m.run_id=%s GROUP BY m.split
        """,(run["run_id"],)).fetchall()
        for row in audit:
            if row["n"]!=report["split_audit"][row["split"]]["rows"]:
                raise AssertionError("Keanggotaan split tidak cocok.")
            if row["split"]=="train" and str(row["label_max"])>=report["config"]["splits"]["train_cutoff"]:
                raise AssertionError("Label train belum diketahui pada cutoff.")
            if row["split"] in ("refit","validation") and str(row["label_max"])>=report["config"]["splits"]["test_start"]:
                raise AssertionError("Label pemilihan/refit belum diketahui pada cutoff test.")
        data = fetch_data(conn)
        source_rows = conn.execute("SELECT source_row_number FROM analytics.ml_membership WHERE run_id=%s AND split='test'",(run["run_id"],)).fetchall()
        test = data[data.source_row_number.isin({row["source_row_number"] for row in source_rows})]
        diagnostics = {}
        for name,result in report["experiments"].items():
            path = Path(result["artifact_path"])
            if file_hash(path)!=result["artifact_sha256"]:
                raise AssertionError("Checksum model tidak cocok.")
            artifact = joblib.load(path)
            features = artifact["features"]
            if set(features)&FORBIDDEN:
                raise AssertionError("Prediktor terlarang ditemukan pada model tersimpan.")
            probability = artifact["pipeline"].predict_proba(test[features])[:,1]
            actual = metrics(test.target,probability,artifact["threshold"])
            for metric in ["accuracy","precision","recall","f1","roc_auc","average_precision","brier_score"]:
                if abs(actual[metric]-result["test"][metric])>1e-12:
                    raise AssertionError(f"Metrik model tersimpan berbeda: {name}/{metric}")
            persisted = conn.execute("""SELECT source_row_number,probability FROM mart.ml_predictions
                                     WHERE experiment=%s AND split='test' ORDER BY source_row_number""",(name,)).fetchall()
            if len(persisted)!=len(test) or not np.allclose([row["probability"] for row in persisted],probability,rtol=0,atol=1e-12):
                raise AssertionError("Prediksi mart berbeda dari artefak model.")
            novel = test[features].head(1).copy()
            novel["meal"] = "NHG_UNSEEN_CATEGORY"
            unknown_score = artifact["pipeline"].predict_proba(novel)[0,1]
            if not np.isfinite(unknown_score):
                raise AssertionError("Kategori baru tidak dapat diproses.")
            ranks = ranking(test,probability)
            weekly_differences = []
            monthly = []
            k = report["config"]["k"]
            for week,cohort in ranks.groupby("cohort_week"):
                quota = quota_metrics(cohort,k)
                weekly_differences.append(quota["model"]["cancellations_detected"]-quota["lead_time"]["cancellations_detected"])
            differences = np.asarray(weekly_differences)
            rng = np.random.default_rng(42)
            bootstrap = rng.choice(differences,size=(2000,len(differences)),replace=True).sum(axis=1)
            for month,cohort in test.groupby(test.booking_date_estimated.dt.to_period("M")):
                indices = test.index.get_indexer(cohort.index)
                monthly.append({"booking_month":str(month),**metrics(cohort.target,probability[indices],artifact["threshold"])})
            diagnostics[name] = {"metrics_reproduced":True,"mart_scores_match_artifact":True,"unseen_category":"pass",
                "monthly_test_metrics":monthly,"weekly_cancellation_gain_bootstrap":{
                    "unit":"booking week","weeks":len(differences),"resamples":2000,
                    "observed_gain":int(differences.sum()),"percentile_95_interval":np.quantile(bootstrap,[0.025,0.975]).tolist(),
                    "interpretation":"Descriptive paired-week bootstrap; no causal intervention effect is measured"}}
        if mart_controls(conn)["reservations"]!=119390:
            raise AssertionError("Jumlah reservasi berubah selama ML.")
    result = {"verified_at":datetime.now(timezone.utc).isoformat(),"run_id":str(run["run_id"]),
              "split_audit":audit,"experiments":diagnostics,"status":"verified"}
    Path("outputs/validation_ml.json").write_text(json.dumps(result,indent=2,default=str),encoding="utf-8")
    print(json.dumps(result,indent=2,default=str))


if __name__ == "__main__":
    main()
