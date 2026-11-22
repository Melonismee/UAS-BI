-- Jalankan sebagai nhg_reader untuk memverifikasi kontrak dashboard.
\set ON_ERROR_STOP on
SELECT run_id,status,selected_experiment,matches_current_sources
FROM mart.ml_run;

SELECT experiment,is_selected,test_metrics->>'f1' AS test_f1,
       test_metrics->>'roc_auc' AS test_roc_auc
FROM mart.ml_experiments ORDER BY experiment;

SELECT experiment,split,count(*) AS scores,
       count(*) FILTER (WHERE review_eligible) AS review_candidates,
       count(*) FILTER (WHERE review_rank<=100) AS prioritized,
       sum(target) FILTER (WHERE review_rank<=100) AS later_cancellations
FROM mart.ml_predictions GROUP BY experiment,split ORDER BY experiment,split;
