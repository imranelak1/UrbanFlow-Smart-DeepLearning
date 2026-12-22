"""Select a calendar-aware forecaster on validation, then evaluate the frozen ensemble."""

import argparse
import copy
import hashlib
import time
from pathlib import Path

import numpy as np
import torch

from experiments import save_results
from urbanflow.context import ContextForecaster, daily_profile, features, predict, window_inputs
from urbanflow.data import distance_graph, load_pemsd7, normalize_adjacency
from urbanflow.evaluation import evaluate, evaluate_alerts, paired_daily_differences
from urbanflow.models import Forecaster
from urbanflow.training import predict as predict_legacy


CANDIDATES = ((12, False), (6, True), (12, True), (24, True))
SEEDS = (0, 1, 2)
HIDDEN = 64
BATCH_SIZE = 256
LEARNING_RATE = 0.002


def prepare(dataset, history_steps, adjacency, profile):
    prepared = {}
    for split in ("train", "val"):
        history, starts, weekdays = window_inputs(dataset, split, history_steps)
        prepared[split] = (
            torch.from_numpy(features(history, starts, weekdays, adjacency, profile)),
            torch.from_numpy(np.ascontiguousarray(history[:, -1])),
            torch.from_numpy(dataset.splits[split].y),
        )
    return prepared


def fit(prepared, std, epochs, seed, label):
    torch.manual_seed(seed)
    order = torch.Generator().manual_seed(seed)
    train_x, train_last, train_y = prepared["train"]
    validation_x, validation_last, validation_y = prepared["val"]
    model = ContextForecaster(train_x.shape[1], train_x.shape[-1], HIDDEN)
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=0.001)
    schedule = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, factor=0.5, patience=4)
    weights = torch.from_numpy(std / std.mean())
    validation_scale = torch.from_numpy(std)
    started = time.perf_counter()
    best_score = float("inf")
    best_epoch = 0
    best_state = None
    curve = []
    for epoch in range(1, epochs + 1):
        model.train()
        for indices in torch.randperm(len(train_x), generator=order).split(BATCH_SIZE):
            optimizer.zero_grad(set_to_none=True)
            prediction = model(train_x[indices], train_last[indices])
            loss = (((prediction - train_y[indices]) * weights) ** 2).mean()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 5)
            optimizer.step()
        model.eval()
        with torch.inference_mode():
            squared_error = sum(
                ((model(batch, last) - target) * validation_scale).square().sum().item()
                for batch, last, target in zip(
                    validation_x.split(BATCH_SIZE), validation_last.split(BATCH_SIZE),
                    validation_y.split(BATCH_SIZE), strict=True,
                )
            )
        score = (squared_error / validation_y.numel()) ** 0.5
        curve.append(score)
        if score < best_score:
            best_score, best_epoch = score, epoch
            best_state = copy.deepcopy(model.state_dict())
        if epoch == 1 or epoch % 10 == 0:
            print(f"{label}, seed {seed}, epoch {epoch}: validation RMSE {score:.3f}", flush=True)
        schedule.step(score)
        if epoch - best_epoch >= 10:
            break
    model.load_state_dict(best_state)
    print(f"{label}, seed {seed}: best validation RMSE {best_score:.3f} at epoch {best_epoch}", flush=True)
    return model.eval(), {
        "seed": seed, "best_epoch": best_epoch, "best_validation_rmse_mph": best_score,
        "validation_rmse_mph_by_epoch": curve, "seconds": time.perf_counter() - started,
    }


def mph(prediction, dataset):
    return prediction * dataset.std + dataset.mean


def rmse(prediction, target):
    return float(np.sqrt(np.square(prediction - target).mean(dtype=np.float64)))


def fit_alert_threshold(forecasts, dataset):
    validation = dataset.splits["val"]
    thresholds = (36, 38, 40, 42, 44)
    scores = {
        threshold: evaluate_alerts(
            forecasts, mph(validation.y, dataset), validation.days, horizons=(3,),
            window_starts=validation.starts, alert_threshold=threshold,
        )["3"]["f1"] or 0
        for threshold in thresholds
    }
    return max(thresholds, key=lambda value: (scores[value], -abs(value - 40))), scores


def score(forecasts, dataset, split, threshold):
    window = dataset.splits[split]
    return evaluate(
        forecasts, mph(window.y, dataset), mph(window.x, dataset), window.days,
        window_starts=window.starts, alert_threshold=threshold,
    )


def load_reference(folder, sensor_indices):
    models = []
    for seed in SEEDS:
        checkpoint = torch.load(folder / f"distance-{seed}.pt", map_location="cpu", weights_only=True)
        if checkpoint["sensor_indices"] != sensor_indices:
            raise ValueError("Reference and candidate use different sensor orders")
        model = Forecaster("gcn", len(sensor_indices), checkpoint["adjacency"], **checkpoint["architecture"])
        model.load_state_dict(checkpoint["model_state"])
        models.append(model.eval())
    return models


def predict_reference(models, dataset, split):
    return mph(np.mean([predict_legacy(model, dataset.splits[split].x, 128)[0] for model in models], axis=0), dataset)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, default=Path("results/accuracy-26"))
    parser.add_argument("--reference", type=Path, default=Path("results/full-windows-26/checkpoints"))
    parser.add_argument("--epochs", type=int, default=45)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.epochs < 1 or args.threads < 1:
        parser.error("Epochs and threads must be positive")
    torch.set_num_threads(args.threads)
    torch.use_deterministic_algorithms(True)
    dataset = load_pemsd7(args.data, 26)
    adjacency = normalize_adjacency(distance_graph(dataset.distances))
    profile = daily_profile(dataset)
    folder = args.output / "checkpoints"
    folder.mkdir(parents=True, exist_ok=True)
    if (args.output / "results.json").exists():
        parser.error("Choose an output directory without a results.json file")

    trials = []
    best = None
    for history_steps, calendar in CANDIDATES:
        label = f"history={history_steps * 5} min, calendar={calendar}"
        prepared = prepare(dataset, history_steps, adjacency, profile if calendar else None)
        model, trial = fit(prepared, dataset.std, args.epochs, SEEDS[0], label)
        trial.update(history_steps=history_steps, calendar=calendar)
        trials.append(trial)
        if best is None or trial["best_validation_rmse_mph"] < best[0]["best_validation_rmse_mph"]:
            best = trial, model
        save_results(args.output / "calibration.json", {"validation_only": trials})

    chosen, one_model = best
    history_steps = chosen["history_steps"]
    selected_profile = profile if chosen["calendar"] else None
    prepared = prepare(dataset, history_steps, adjacency, selected_profile)
    models, training = [one_model], [chosen]
    for seed in SEEDS[1:]:
        model, trial = fit(prepared, dataset.std, args.epochs, seed, "selected configuration")
        models.append(model)
        training.append(trial)

    reference = load_reference(args.reference, dataset.sensor_indices.tolist())
    validation = mph(predict(models, *window_inputs(dataset, "val", history_steps), adjacency, selected_profile), dataset)
    reference_validation = predict_reference(reference, dataset, "val")
    threshold, alert_validation = fit_alert_threshold(validation, dataset)
    reference_threshold, _ = fit_alert_threshold(reference_validation, dataset)

    filename = folder / "calendar_ensemble.pt"
    temporary = filename.with_suffix(".pt.tmp")
    torch.save({
        "name": "calendar_ensemble", "model": "context", "version": "calendar-ensemble-26-v1",
        "states": [model.state_dict() for model in models], "hidden": HIDDEN,
        "input_width": prepared["train"][0].shape[-1], "history_steps": history_steps,
        "mean": torch.from_numpy(dataset.mean), "std": torch.from_numpy(dataset.std),
        "sensor_indices": dataset.sensor_indices.tolist(), "adjacency": torch.from_numpy(adjacency),
        "profile": torch.from_numpy(selected_profile) if selected_profile is not None else None,
        "threshold": threshold, "seeds": list(SEEDS),
    }, temporary)
    temporary.replace(filename)

    testing = mph(predict(models, *window_inputs(dataset, "test", history_steps), adjacency, selected_profile), dataset)
    evaluation = score(testing, dataset, "test", threshold)
    baseline = score(predict_reference(reference, dataset, "test"), dataset, "test", reference_threshold)
    results = {
        "metadata": {"nodes": 26, "train_windows": len(dataset.splits["train"].x), "seeds": list(SEEDS),
                     "epoch_cap": args.epochs, "batch_size": BATCH_SIZE, "threads": args.threads,
                     "hidden": HIDDEN, "learning_rate": LEARNING_RATE, "torch": str(torch.__version__),
                     "candidate_selection": "minimum validation RMSE on seed 0",
                     "initial_history": "repeat the first available same-day observation"},
        "candidate": {
            "history_steps": history_steps, "calendar": chosen["calendar"], "training": training,
            "validation_rmse_mph": rmse(validation, mph(dataset.splits["val"].y, dataset)),
            "validation_alert_f1": alert_validation, "evaluation": evaluation,
            "checkpoint": {"path": str(filename.relative_to(args.output)),
                           "sha256": hashlib.sha256(filename.read_bytes()).hexdigest()},
        },
        "reference": {"checkpoint_folder": str(args.reference),
                      "validation_rmse_mph": rmse(reference_validation, mph(dataset.splits["val"].y, dataset)),
                      "evaluation": baseline},
        "paired_test_day_error": paired_daily_differences({0: baseline}, {0: evaluation}),
    }
    save_results(args.output / "results.json", results)
    print(f"Held-out test RMSE: {baseline['overall']['rmse_mph']:.3f} -> {evaluation['overall']['rmse_mph']:.3f} mph")


if __name__ == "__main__":
    main()
