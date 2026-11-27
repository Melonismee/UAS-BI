"""Tune the existing cancellation models without publishing a new active run."""

import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from src.ml_experiments import (
    ACCURACY_TARGET, GRID, best_threshold, connect, create_model, feature_columns, fetch_data,
    metrics, selection_key, split_data,
)



def score(name, parameters, training, scoring):
    columns = feature_columns(name)
    model = create_model(name, {})
    model.set_params(**{f"model__{key}": value for key, value in parameters.items()})
    with threadpool_limits(limits=2):
        model.fit(training[columns], training.target)
        return model.predict_proba(scoring[columns])[:, 1]


def main():
    with connect() as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        data = fetch_data(conn)
    splits, audit = split_data(data)
    candidates, winners = [], {}
    for name, grid in GRID.items():
        print(f"Validasi {name} dengan {len(grid)} konfigurasi", flush=True)
        results = []
        for parameters in grid:
            probability = score(name, parameters, splits["train"], splits["validation"])
            target = splits["validation"].target
            threshold = best_threshold(target, probability)
            results.append({"parameters": parameters, "validation": metrics(target, probability, threshold)})
        winners[name] = max(results, key=selection_key)
        candidates.extend({"experiment": name, **result} for result in results)
    selected = max(winners, key=lambda name: selection_key(winners[name]))
    print(f"Pilihan validasi: {selected}. Evaluasi ulang pada periode uji yang sama.", flush=True)
    for name, candidate in winners.items():
        probability = score(name, candidate["parameters"], splits["refit"], splits["test"])
        candidate["test"] = metrics(splits["test"].target, probability, candidate["validation"]["threshold"])
    report = {
        "accuracy_target": ACCURACY_TARGET, "selected_by_validation": selected, "models": winners,
        "rows": audit, "validation_grid": candidates,
        "booking_snapshot": str(data.snapshot_id.iloc[0]), "external_snapshot": str(data.external_snapshot_id.iloc[0]),
        "evaluation_note": "Retrospective comparison on the same test period as the published experiment.",
    }
    destination = Path("outputs/ml_tuning.json")
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(destination)
    for name, candidate in winners.items():
        result = candidate["test"]
        print(f"{name}: akurasi={result['accuracy']:.2%}, F1={result['f1']:.2%}, "
              f"precision={result['precision']:.2%}, recall={result['recall']:.2%}", flush=True)


if __name__ == "__main__":
    main()
