"""Validate a seasonal ridge panel and score the selected model on PeMSD7-M."""

import argparse
import json
from pathlib import Path

import numpy as np

from urbanflow.data import load_pemsd7
from urbanflow.evaluation import evaluate, evaluate_alerts
from urbanflow.statistical import fit_candidates, predict_statistical, save_statistical


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("results/statistical-26"))
    parser.add_argument("--reference", type=Path, default=Path("results/full-windows-26/results.json"))
    args = parser.parse_args()

    dataset = load_pemsd7(args.data, n_sensors=26)
    validation = []
    best = (np.inf, None, None)
    for history in (12, 24, 36):
        for spatial_mode in ("local", "regional", "neighbors", "network"):
            trials = fit_candidates(dataset, history, spatial_mode, (0.001, 0.003, 0.01, 0.03, 0.1, 0.3))
            for penalty, rmse, model, forecast in trials:
                settings = {
                    "history_steps": history,
                    "spatial_mode": spatial_mode,
                    "ridge_penalty": penalty,
                    "validation_rmse_mph": rmse,
                }
                validation.append(settings)
                if rmse < best[0]:
                    best = rmse, model, forecast
                    selected = settings
            print(f"Validation {history} steps, {spatial_mode}: {min(row[1] for row in trials):.4f} mph", flush=True)

    args.output.mkdir(parents=True, exist_ok=True)
    rmse, model, val_predictions = best
    val = dataset.splits["val"]
    val_truth = val.y * dataset.std + dataset.mean
    alert_scores = {}
    for cutoff in (36, 38, 40, 42, 44):
        alert = evaluate_alerts(
            val_predictions, val_truth, val.days, horizons=(3,),
            alert_threshold=cutoff, window_starts=val.starts,
        )["3"]
        alert_scores[cutoff] = alert["f1"] or 0.0
    alert_threshold = max(alert_scores, key=lambda cutoff: (alert_scores[cutoff], -abs(cutoff - 40)))

    save_statistical(model, args.output / "model.npz")
    predictions = predict_statistical(model, dataset, "test")
    test = dataset.splits["test"]
    test_metrics = evaluate(
        predictions,
        test.y * dataset.std + dataset.mean,
        test.x * dataset.std + dataset.mean,
        test.days,
        alert_threshold=alert_threshold,
        window_starts=test.starts,
    )
    validation_report = {
        "metadata": {
            "sensor_indices": dataset.sensor_indices.tolist(),
            "dates": {
                name: [dataset.day_dates[day] for day in np.unique(split.days)]
                for name, split in dataset.splits.items()
            },
            "windows": {name: len(split.days) for name, split in dataset.splits.items()},
            "selection_metric": "validation RMSE in mph",
        },
        "selected": selected,
        "candidates": validation,
        "alert_validation_f1_at_15_min": alert_scores,
        "alert_threshold_mph": alert_threshold,
        "test": test_metrics,
    }
    if args.reference.is_file():
        reference = json.loads(args.reference.read_text())
        reference_summary = reference["summaries"]["distance"]["overall"]
        comparison = {}
        for key in ("mae_mph", "rmse_mph"):
            baseline = reference_summary[key]["mean"]
            new = test_metrics["overall"][key]
            comparison[key] = {
                "archived_gcn_lstm": baseline,
                "seasonal_ridge": new,
                "relative_reduction_percent": 100 * (baseline - new) / baseline,
            }
        validation_report["comparison"] = comparison
    (args.output / "results.json").write_text(json.dumps(validation_report, indent=2) + "\n")
    np.savez_compressed(args.output / "predictions.npz", validation=val_predictions, test=predictions)
    print(f"Selected validation RMSE {rmse:.4f} mph. Test {test_metrics['overall']['rmse_mph']:.4f} mph.")


if __name__ == "__main__":
    main()
