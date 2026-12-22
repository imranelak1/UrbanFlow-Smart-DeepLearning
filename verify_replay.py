"""Replay the primary test comparisons using the archived fitted models."""

import json
from pathlib import Path

import numpy as np
import torch

from accuracy_experiment import load_reference, mph, predict_reference
from ensemble_experiment import predict_ensemble
from urbanflow.context import forecast_checkpoint, load_checkpoint, window_inputs
from urbanflow.data import load_pemsd7
from urbanflow.evaluation import evaluate, paired_daily_differences
from urbanflow.statistical import load_statistical, predict_statistical

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
METRICS = ("mae_mph", "rmse_mph", "mape_pct")
EVENTS = ("observed_onsets", "advance_true_positives", "false_positives", "f1")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check(name: str, forecasts: np.ndarray, dataset, expected: dict) -> dict:
    test = dataset.splits["test"]
    scored = evaluate(
        forecasts, mph(test.y, dataset), mph(test.x, dataset), test.days,
        window_starts=test.starts, alert_threshold=expected["settings"]["alert_threshold_mph"],
    )
    comparison = [("all horizons", scored["overall"], expected["overall"])]
    comparison.extend(
        (f"{int(step) * 5} min", scored["horizons"][step], expected["horizons"][step])
        for step in ("3", "6", "12")
    )
    for label, actual, archive in comparison:
        observed = [actual[key] for key in METRICS]
        np.testing.assert_allclose(observed, [archive[key] for key in METRICS], atol=1e-5, rtol=1e-6)
        print(f"{name} | {label}: MAE {observed[0]:.3f} mph, RMSE {observed[1]:.3f} mph, MAPE {observed[2]:.3f}%")
    alert = scored["transitions"]["3"]
    np.testing.assert_allclose(
        [alert[key] for key in EVENTS], [expected["transitions"]["3"][key] for key in EVENTS],
        atol=1e-6, rtol=0,
    )
    print(f"{name} | 15-minute alerts: {alert['advance_true_positives']} anticipated, {alert['false_positives']} false alerts")
    return scored


def main() -> None:
    torch.set_num_threads(2)
    dataset = load_pemsd7(ROOT / "data" / "raw")
    reference_folder = RESULTS / "full-windows-26"
    reference = load_reference(reference_folder / "checkpoints", dataset.sensor_indices.tolist())
    accuracy_folder = RESULTS / "accuracy-26"
    accuracy = read_json(accuracy_folder / "results.json")
    old_score = check("GCN-LSTM", predict_reference(reference, dataset, "test"), dataset, accuracy["reference"]["evaluation"])

    ridge_folder = RESULTS / "statistical-26"
    ridge = load_statistical(ridge_folder / "model.npz")
    check("Seasonal ridge", predict_statistical(ridge, dataset, "test"), dataset, read_json(ridge_folder / "results.json")["test"])

    context, context_models = load_checkpoint(accuracy_folder / "checkpoints" / "calendar_ensemble.pt")
    context_windows, slots, weekdays = window_inputs(dataset, "test", context["history_steps"])
    calendar = forecast_checkpoint(context, context_models, mph(context_windows, dataset), slots, weekdays)
    check("Calendar network", calendar, dataset, accuracy["candidate"]["evaluation"])

    ensemble_folder = RESULTS / "ensemble-context-ridge-26"
    weights = read_json(ensemble_folder / "weights.json")
    ensemble = predict_ensemble(weights, dataset, "test", reference_folder)
    new_score = check("Final ensemble", ensemble, dataset, read_json(ensemble_folder / "results.json")["test"])
    gain = paired_daily_differences({0: old_score}, {0: new_score})
    low, high = gain["day_bootstrap_95_interval_mph"]
    print(f"Paired daily MAE gain: {gain['mean_mae_delta_mph']:.3f} mph, 95% day-bootstrap interval [{low:.3f}, {high:.3f}].")


if __name__ == "__main__":
    main()
