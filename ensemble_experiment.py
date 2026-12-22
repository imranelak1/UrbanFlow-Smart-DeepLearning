"""Fit a convex blend of archived UrbanFlow models on validation days."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import torch

from urbanflow import data, evaluation
from urbanflow.models import Forecaster
from urbanflow.training import predict

CHECKPOINT_FAMILIES = ("shared", "distance", "random_0", "random_1", "random_2", "random_3", "random_4")
CANDIDATES = (
    ("horizon", 0),
    ("regime", 300),
    ("regime", 1500),
    ("sensor", 48),
    ("sensor", 240),
    ("sensor_regime", 100),
    ("sensor_regime", 450),
)


def _history_mph(dataset, split):
    return split.x * dataset.std + dataset.mean


def _regimes(history):
    return np.digitize(history[:, -1], (40, 55))


def _climatology(dataset):
    """Learn a smoothed weekday profile from training days."""
    start, stop = data.DAY_SPLITS["train"]
    train = dataset.speeds[start:stop]
    weekdays = _weekdays(dataset)[start:stop]
    common = train.mean(axis=0)
    return np.stack([
        (train[weekdays == weekday].sum(axis=0) + 2 * common) / (np.sum(weekdays == weekday) + 2)
        for weekday in range(5)
    ])


def _weekdays(dataset):
    dates = np.asarray(dataset.day_dates, dtype="datetime64[D]")
    return ((dates - np.datetime64("1970-01-05")).astype(int)) % 7


def _checked_source(checkpoint_root, source):
    path = checkpoint_root / source["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
        raise ValueError(f"Model checksum mismatch: {path}")
    return path


def _source_predictions(dataset, split_name, sources, checkpoint_root, profiles):
    split = dataset.splits[split_name]
    history = _history_mph(dataset, split)
    count, _, sensors = history.shape
    horizons = data.FORECAST_STEPS
    results = []
    leads = np.arange(1, horizons + 1)
    for name, checkpoints in sources.items():
        if name == "persistence":
            result = np.broadcast_to(history[:, -1:], (count, horizons, sensors))
        elif name == "time_profile":
            weekday = _weekdays(dataset)[split.days]
            current = profiles[weekday, split.starts]
            future = profiles[weekday[:, None], split.starts[:, None] + leads]
            result = future + (history[:, -1] - current)[:, None] * np.exp(-leads[None, :, None] / 12)
        elif name == "statistical":
            from urbanflow.statistical import load_statistical, predict_statistical

            path = _checked_source(checkpoint_root, checkpoints[0])
            result = predict_statistical(load_statistical(path), dataset, split_name)
        elif name == "context":
            from urbanflow.context import forecast_checkpoint, load_checkpoint, window_inputs

            path = _checked_source(checkpoint_root, checkpoints[0])
            checkpoint, models = load_checkpoint(path)
            if checkpoint["sensor_indices"] != dataset.sensor_indices.tolist():
                raise ValueError(f"Sensor order mismatch: {path}")
            window, starts, weekdays = window_inputs(dataset, split_name, checkpoint["history_steps"])
            result = forecast_checkpoint(checkpoint, models, window * dataset.std + dataset.mean, starts, weekdays)
        else:
            result = np.zeros((count, horizons, sensors), dtype=np.float32)
            for source in checkpoints:
                path = _checked_source(checkpoint_root, source)
                checkpoint = torch.load(path, map_location="cpu", weights_only=True)
                if checkpoint["sensor_indices"] != dataset.sensor_indices.tolist():
                    raise ValueError(f"Sensor order mismatch: {path}")
                np.testing.assert_allclose(checkpoint["mean"].numpy(), dataset.mean, rtol=1e-6)
                np.testing.assert_allclose(checkpoint["std"].numpy(), dataset.std, rtol=1e-6)
                model = Forecaster(
                    checkpoint["model"], sensors, checkpoint["adjacency"], **checkpoint["architecture"]
                )
                model.load_state_dict(checkpoint["model_state"])
                forecast, _ = predict(model.eval(), split.x, batch_size=128)
                result += (forecast * dataset.std + dataset.mean) / len(checkpoints)
        results.append(result)
    return np.stack(results, axis=-1)


def _daily_moments(predictions, truth, regimes, days):
    """Store out-of-sample residual cross-products by day, horizon, sensor and regime."""
    errors = predictions - truth[..., None]
    moments = []
    counts = []
    for day in np.unique(days):
        day_errors = errors[days == day]
        day_regimes = regimes[days == day]
        day_moments = []
        day_counts = []
        for regime in range(3):
            mask = day_regimes == regime
            grouped = day_errors * mask[:, None, :, None]
            day_moments.append(np.einsum("whsm,whsn->hsmn", grouped, grouped, optimize=True))
            day_counts.append(np.broadcast_to(mask.sum(axis=0), grouped.shape[1:3]))
        moments.append(np.stack(day_moments, axis=2))
        counts.append(np.stack(day_counts, axis=2))
    return np.asarray(moments, dtype=np.float64), np.asarray(counts)


def _simplex(values):
    """Project the last axis onto nonnegative weights that sum to one."""
    ordered = np.flip(np.sort(values, axis=-1), axis=-1)
    shifted = (ordered.cumsum(axis=-1) - 1) / np.arange(1, ordered.shape[-1] + 1)
    boundary = np.sum(ordered > shifted, axis=-1, keepdims=True) - 1
    threshold = np.take_along_axis(shifted, boundary, axis=-1)
    return np.maximum(values - threshold, 0)


def _optimize_weights(covariance, initial):
    """Minimize the quadratic mean squared error on the simplex."""
    learning_rate = 1 / np.maximum(np.linalg.eigvalsh(covariance)[..., -1, None], 1e-9)
    weights = np.broadcast_to(initial, covariance.shape[:-1]).copy()
    accelerated = weights
    for iteration in range(1, 351):
        gradient = (covariance @ accelerated[..., None])[..., 0]
        updated = _simplex(accelerated - learning_rate * gradient)
        accelerated = updated + (iteration - 1) / (iteration + 2) * (updated - weights)
        if np.max(np.abs(updated - weights)) < 1e-7:
            return updated
        weights = updated
    return weights


def _fit_weights(moments, counts, mode, strength):
    horizon_moments = moments.sum(axis=(1, 2), keepdims=True)
    horizon_counts = counts.sum(axis=(1, 2), keepdims=True)
    common = horizon_moments / horizon_counts[..., None, None]
    weights = _optimize_weights(common, np.full(moments.shape[-1], 1 / moments.shape[-1]))
    if mode == "horizon":
        return weights

    axes = {"regime": 1, "sensor": 2}.get(mode)
    if axes is not None:
        moments = moments.sum(axis=axes, keepdims=True)
        counts = counts.sum(axis=axes, keepdims=True)
    shrunk = (moments + strength * common) / (counts + strength)[..., None, None]
    return _optimize_weights(shrunk, weights)


def _weighted_mse(moments, counts, weights):
    losses = (weights[..., None, :] @ moments @ weights[..., :, None])[..., 0, 0]
    return float(losses.sum() / counts.sum())


def _blend(predictions, regimes, weights):
    count, horizons, sensors, models = predictions.shape
    full_weights = np.broadcast_to(weights, (horizons, sensors, 3, models))
    gather = full_weights[
        np.arange(horizons)[None, :, None],
        np.arange(sensors)[None, None],
        regimes[:, None],
    ]
    return np.sum(predictions * gather, axis=-1, dtype=np.float64)


def predict_ensemble(config, dataset, split_name, checkpoint_root):
    """Replay the fitted model on a named split, returning speeds in mph."""
    if dataset.sensor_indices.tolist() != config["sensor_indices"]:
        raise ValueError("The ensemble requires its original sensor order.")
    split = dataset.splits[split_name]
    weights = np.asarray(config["weights"])
    sources = {name: config["sources"][name] for name in config["source_order"]}
    keep = np.any(weights != 0, axis=(0, 1, 2))
    sources = {name: checkpoints for (name, checkpoints), kept in zip(sources.items(), keep, strict=True) if kept}
    weights = weights[..., keep]
    predictions = _source_predictions(dataset, split_name, sources, Path(checkpoint_root), _climatology(dataset))
    return _blend(predictions, _regimes(_history_mph(dataset, split)), weights)


def _write_json(path, value):
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


def _select(moments, counts):
    total_moments = moments.sum(axis=0)
    total_counts = counts.sum(axis=0)
    trials = []
    for mode, strength in CANDIDATES:
        by_day = []
        for day_moments, day_counts in zip(moments, counts, strict=True):
            weights = _fit_weights(total_moments - day_moments, total_counts - day_counts, mode, strength)
            by_day.append(_weighted_mse(day_moments, day_counts, weights))
        trials.append({
            "mode": mode,
            "strength": strength,
            "leave_one_day_out_rmse_mph": float(np.sqrt(np.mean(by_day, dtype=np.float64))),
        })
    winner = min(trials, key=lambda trial: trial["leave_one_day_out_rmse_mph"])
    return winner, trials, _fit_weights(total_moments, total_counts, winner["mode"], winner["strength"])


def _calibrate_alert(prediction, truth, validation):
    scores = {}
    for cutoff in (36, 38, 40, 42, 44):
        measures = evaluation.evaluate_alerts(
            prediction, truth, validation.days, horizons=(3,), window_starts=validation.starts,
            alert_threshold=cutoff,
        )
        scores[cutoff] = measures["3"]["f1"] or 0
    return max(scores, key=lambda cutoff: (scores[cutoff], -abs(cutoff - 40))), scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/raw"))
    parser.add_argument("--reference", type=Path, default=Path("results/full-windows-26"))
    parser.add_argument("--output", type=Path, default=Path("results/ensemble-26"))
    parser.add_argument("--statistical", type=Path, help="Optional train-fitted seasonal ridge model.npz")
    parser.add_argument("--context", type=Path, help="Optional validation-selected calendar model checkpoint")
    parser.add_argument("--compare-ensemble", type=Path, help="Require better blocked validation RMSE than this results.json")
    args = parser.parse_args()
    if args.compare_ensemble and args.compare_ensemble.resolve() == (args.output / "results.json").resolve():
        parser.error("Use a different output directory when comparing an existing ensemble.")
    started = time.perf_counter()
    torch.set_num_threads(2)
    dataset = data.load_pemsd7(args.data, n_sensors=26)
    reference = json.loads((args.reference / "results.json").read_text())
    sources = {
        name: [run["checkpoint"] for run in reference["runs"][name].values()]
        for name in CHECKPOINT_FAMILIES
    }
    sources.update(persistence=[], time_profile=[])
    for name in ("statistical", "context"):
        additional = getattr(args, name)
        if additional:
            sources[name] = [{
                "path": os.path.relpath(additional, args.reference),
                "sha256": hashlib.sha256(additional.read_bytes()).hexdigest(),
            }]

    validation = dataset.splits["val"]
    truth = validation.y * dataset.std + dataset.mean
    print(f"Generating validation predictions from {len(sources)} forecast sources", flush=True)
    forecasts = _source_predictions(dataset, "val", sources, args.reference, _climatology(dataset))
    regimes = _regimes(_history_mph(dataset, validation))
    winner, trials, weights = _select(*_daily_moments(forecasts, truth, regimes, validation.days))
    print(f"Selected on blocked validation: {winner}", flush=True)
    source_rmse = dict(zip(
        sources, np.sqrt(np.mean((forecasts - truth[..., None]) ** 2, axis=(0, 1, 2))).tolist(), strict=True
    ))
    comparison = None
    if args.compare_ensemble:
        other = json.loads(args.compare_ensemble.read_text())
        comparison = other["validation"]["selection"]["leave_one_day_out_rmse_mph"]
        if winner["leave_one_day_out_rmse_mph"] >= comparison:
            print(f"Existing ensemble validated better ({comparison:.6f} mph); ending before test.")
            return
    best_source = min(source_rmse, key=source_rmse.get)
    if winner["leave_one_day_out_rmse_mph"] >= source_rmse[best_source]:
        print(f"Source {best_source} validated better ({source_rmse[best_source]:.6f} mph); ending before test.")
        return
    blend = _blend(forecasts, regimes, weights)
    cutoff, alert_search = _calibrate_alert(blend, truth, validation)
    config = {
        "source_order": list(sources),
        "sources": sources,
        "sensor_indices": dataset.sensor_indices.tolist(),
        "weights": weights.tolist(),
        "alert_threshold_mph": cutoff,
        "validation_selection": winner,
        "validation_trials": trials,
        "validation_days": np.unique(validation.days).tolist(),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    _write_json(args.output / "weights.json", config)
    forecast = predict_ensemble(config, dataset, "test", args.reference)
    test = dataset.splits["test"]
    metrics = evaluation.evaluate(
        forecast, test.y * dataset.std + dataset.mean, _history_mph(dataset, test), test.days,
        window_starts=test.starts, alert_threshold=cutoff,
    )
    archive = reference["summaries"]["distance"]
    reference_runs = {seed: run["evaluation"] for seed, run in reference["runs"]["distance"].items()}
    improvement = evaluation.paired_daily_differences(
        reference_runs, {seed: metrics for seed in reference_runs}
    )
    report = {
        "validation": {
            "selection": winner,
            "trials": trials,
            "fitted_rmse_mph": float(np.sqrt(np.mean((blend - truth) ** 2))),
            "reference_distance_seed_blend_rmse_mph": float(
                np.sqrt(np.mean((forecasts[..., list(sources).index("distance")] - truth) ** 2))
            ),
            "thresholds": alert_search,
            "compared_ensemble_rmse_mph": comparison,
            "source_rmse_mph": source_rmse,
        },
        "reference": {
            "kind": "archived mean of three distance models",
            "source": str(args.reference),
            "summary": archive,
        },
        "test": metrics,
        "paired_test_daily_mae": improvement,
        "runtime_seconds": time.perf_counter() - started,
    }
    _write_json(args.output / "results.json", report)
    print(f"Test MAE {metrics['overall']['mae_mph']:.4f} mph, RMSE {metrics['overall']['rmse_mph']:.4f} mph")


if __name__ == "__main__":
    main()
