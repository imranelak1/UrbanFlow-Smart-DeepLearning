"""Train UrbanFlow controls and export reproducible metrics and serving artifacts."""
import argparse
import fcntl
import hashlib
import json
import platform
from pathlib import Path

import numpy as np
import torch

from urbanflow import evaluation
from urbanflow import data
from urbanflow.training import architecture, fit, predict

MODEL_SEEDS = (0, 1, 2)
OPTIMIZERS = {
    "adam": ((0.001, {}), (0.003, {}), (0.006, {})),
    "adamw": ((0.001, {"weight_decay": 0.001}), (0.003, {"weight_decay": 0.01}), (0.006, {"weight_decay": 0.03})),
    "rmsprop": ((0.001, {"decay": 0.95}), (0.003, {"decay": 0.99}), (0.006, {"decay": 0.999})),
    "sgd": ((0.01, {"momentum": 0.8}), (0.03, {"momentum": 0.9}), (0.08, {"momentum": 0.95})),
    "adagrad": ((0.01, {"decay": 0.0}), (0.03, {"decay": 0.001}), (0.08, {"decay": 0.01})),
}
STUDY_CONFIGS = (
    (32, 1, 0.0, 16, 1, 0.001), (64, 1, 0.0, 32, 1, 0.003),
    (64, 1, 0.1, 16, 1, 0.001), (32, 2, 0.1, 32, 1, 0.003),
    (64, 2, 0.1, 16, 2, 0.003), (32, 1, 0.2, 32, 2, 0.001),
    (32, 2, 0.2, 16, 2, 0.001), (64, 2, 0.0, 32, 2, 0.003),
    (64, 1, 0.2, 16, 2, 0.006), (32, 1, 0.1, 32, 1, 0.006),
)
PILOT_CONFIGS = ((16, 1, 0.0, 8, 1, 0.003), (24, 1, 0.1, 12, 1, 0.006))


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data/raw"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nodes", type=int, choices=(26, 228), default=26)
    parser.add_argument("--profile", choices=("pilot", "study"), default="study")
    parser.add_argument("--suite", choices=("all", "core", "topology", "transitions", "optimizers"), default="all")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--epochs", type=int)
    parser.add_argument("--tune-epochs", type=int)
    parser.add_argument("--training-stride", type=int, help="Override training window stride (pilot: 8, study: 1)")
    parser.add_argument("--fixed-epoch-budget", action="store_true", help="Do not extend final runs that hit the epoch cap")
    args = parser.parse_args()
    counts = (args.threads, args.batch_size, args.epochs, args.tune_epochs, args.training_stride)
    if any(count is not None and count < 1 for count in counts):
        parser.error("Counts must be positive")
    return args


def configuration(values, *, loss="mse", **extra):
    fields = ("hidden", "layers", "dropout", "spatial_width", "spatial_layers", "learning_rate")
    return dict(zip(fields, values, strict=True), loss=loss, **extra)


def trials(pilot, loss):
    options = PILOT_CONFIGS if pilot else STUDY_CONFIGS
    for index, values in enumerate(options):
        if loss == "weighted":
            yield configuration(values, loss=loss, transition_weight=(2, 4)[index % 2])
        else:
            yield configuration(values, loss=loss)


def specifications(suite):
    specs = {
        "shared": ("shared", None, "shared", "mse"),
        "distance": ("gcn", "distance", "gcn", "mse"),
    }
    if suite in {"all", "core", "topology", "transitions"}:
        specs.update({f"random_{seed}": ("gcn", f"random_{seed}", "gcn", "mse") for seed in data.GRAPH_SEEDS})
    if suite in {"all", "topology", "transitions"}:
        specs.update({
            "independent": ("independent", None, "independent", "mse"),
            "embedding": ("embedding", None, "embedding", "mse"),
            "regional": ("regional", None, "regional", "mse"),
            "no_edges": ("gcn", "no_edges", "gcn", "mse"),
            "distance_two_layers": ("gcn", "distance", "depth_two", "mse"),
        })
    if suite in {"all", "topology"}:
        specs["binary"] = ("gcn", "binary", "gcn", "mse")
        for seed in data.GRAPH_SEEDS:
            for control in ("random_weighted", "degree", "weight"):
                name = f"{control}_{seed}"
                specs[name] = ("gcn", name, "gcn", "mse")
    if suite in {"all", "transitions"}:
        specs.update({
            "gated_distance": ("gated", "distance", "gated", "mse"),
            "gated_backbone": ("gcn", "distance", "gated", "mse"),
            "gated_random": ("gated", "random_0", "gated", "mse"),
            "gated_no_edges": ("gated", "no_edges", "gated", "mse"),
            "gated_mae": ("gated", "distance", "gated_mae", "mae"),
            "gated_huber": ("gated", "distance", "gated_huber", "huber"),
            "gated_weighted": ("gated", "distance", "gated_weighted", "weighted"),
            "gated_weighted_backbone": ("gcn", "distance", "gated_weighted", "weighted"),
            "distance_weighted": ("gcn", "distance", "distance_weighted", "weighted"),
        })
    if suite in {"all", "optimizers"}:
        for name in OPTIMIZERS:
            specs[f"optimizer_{name}"] = ("gcn", "distance", f"optimizer_{name}", "mse")
    return specs


def save_results(path, results):
    pending = path.with_suffix(".json.tmp")
    pending.write_text(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    pending.replace(path)


def select_config(
    group, kind, adjacency, dataset, loss, *, pilot, batch_size, candidate_epochs, result_path, results
):
    candidates = results["calibration"].setdefault(group, [])
    if group.startswith("optimizer_"):
        optimizer = group.removeprefix("optimizer_")
        best = min(results["calibration"]["gcn"], key=lambda row: row["best_validation_mse"])["config"]
        configs = [
            dict(best, learning_rate=lr, optimizer=optimizer, **extra) for lr, extra in OPTIMIZERS[optimizer]
        ]
    elif group in {"gated_mae", "gated_huber", "gated_weighted", "distance_weighted"}:
        source = "gated" if group.startswith("gated_") else "gcn"
        best = min(results["calibration"][source], key=lambda row: row["best_validation_mse"])["config"]
        configs = [dict(best, loss=loss)]
        if loss == "weighted":
            weights = (2, 4) if pilot else (2, 4, 6)
            configs = [dict(best, loss=loss, transition_weight=weight) for weight in weights]
    else:
        configs = list(trials(pilot, loss))
        if group == "depth_two":
            configs = [dict(config, spatial_layers=2) for config in configs]
        if group == "gcn":
            configs = [dict(config, spatial_layers=1) for config in configs]
    for index, config in enumerate(configs):
        if index < len(candidates):
            if candidates[index]["config"] != config:
                raise ValueError(f"Calibration for {group} used different candidates. Use a new output directory.")
            continue
        print(f"calibration {group} {index + 1}/{len(configs)}", flush=True)
        _, fit_info = fit(
            kind, adjacency, dataset, config, 0, epochs=candidate_epochs,
            stride=results["metadata"]["training_stride"], batch_size=batch_size,
            seconds=results["metadata"]["calibration_seconds_cap"],
        )
        candidates.append({"config": config, **fit_info})
        save_results(result_path, results)
    return min(candidates, key=lambda row: row["best_validation_mse"])["config"]


def _physical(windows, dataset):
    return windows.y * dataset.std + dataset.mean, windows.x * dataset.std + dataset.mean


def _calibrate_alert(model, dataset, batch_size):
    val = dataset.splits["val"]
    truth = val.y * dataset.std + dataset.mean
    normalized, _ = predict(model, val.x, batch_size)
    speeds = normalized * dataset.std + dataset.mean
    audit = {}
    for cutoff in (36.0, 38.0, 40.0, 42.0, 44.0):
        events = evaluation.evaluate_alerts(
            speeds, truth, val.days, horizons=(3,), window_starts=val.starts, alert_threshold=cutoff
        )["3"]
        audit[str(cutoff)] = events["f1"] or 0.0
    threshold = max((36.0, 38.0, 40.0, 42.0, 44.0), key=lambda x: (audit[str(x)], -abs(x - 40)))
    return threshold, audit


def save_checkpoint(output, name, kind, config, graph, raw_graph, dataset, seed, model, threshold):
    folder = output / "checkpoints"
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}-{seed}.pt"
    temporary = path.with_suffix(".pt.tmp")
    torch.save({
        "name": name, "model": kind, "architecture": architecture(config),
        "model_state": model.state_dict(), "adjacency": torch.tensor(graph) if graph is not None else None,
        "raw_adjacency": torch.tensor(raw_graph) if raw_graph is not None else None,
        "mean": torch.tensor(dataset.mean), "std": torch.tensor(dataset.std),
        "sensor_indices": dataset.sensor_indices.tolist(), "version": f"{name}-{seed}",
        "threshold": threshold,
    }, temporary)
    temporary.replace(path)
    return {"path": str(path.relative_to(output)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _finalize_results(results, dataset):
    all_runs = results["runs"]
    scores = {
        name: {seed: run["evaluation"] for seed, run in runs.items()}
        for name, runs in all_runs.items()
    }
    results["summaries"] = {name: evaluation.summarize_runs(runs) for name, runs in scores.items()}
    distance = scores["distance"]
    results["paired_daily_reference_minus_distance_mph"] = {
        name: evaluation.paired_daily_differences(
            {seed: runs.get(seed, runs.get("deterministic")) for seed in distance}, distance,
        )
        for name, runs in scores.items() if name != "distance"
    }
    family_results = {}
    for family in ("random", "random_weighted", "degree", "weight"):
        controls = [scores[f"{family}_{seed}"] for seed in data.GRAPH_SEEDS if f"{family}_{seed}" in scores]
        if not controls:
            continue
        averages = {}
        for seed in distance:
            by_day = {}
            for day in distance[seed]["per_day"]:
                values = [control[seed]["per_day"][day] for control in controls]
                by_day[day] = {
                    "count": values[0]["count"],
                    "mae_mph": float(np.mean([value["mae_mph"] for value in values])),
                }
            averages[seed] = {"per_day": by_day}
        graph_rmse = [
            float(np.mean([trial["overall"]["rmse_mph"] for trial in graph.values()]))
            for graph in controls
        ]
        family_results[family] = {
            "n_graphs": len(controls),
            "mean_global_rmse_mph": float(np.mean(graph_rmse)),
            "sd_between_graphs_global_rmse_mph": float(np.std(graph_rmse, ddof=1)) if len(controls) > 1 else None,
            "distance_vs_family": evaluation.paired_daily_differences(averages, distance),
        }
    results["graph_families"] = family_results
    comparisons = (
        ("gated_backbone", "gated_distance"), ("gated_weighted_backbone", "gated_weighted"),
        ("gated_distance", "gated_weighted"), ("gated_distance", "gated_huber"),
        ("gated_distance", "gated_mae"), ("distance_weighted", "gated_weighted"),
    )
    results["loss_and_gate_pairs"] = {
        f"{reference}_minus_{candidate}": evaluation.paired_daily_differences(scores[reference], scores[candidate])
        for reference, candidate in comparisons if reference in scores and candidate in scores
    }
    nearest = dataset.distances.copy()
    np.fill_diagonal(nearest, np.inf)
    nearest = nearest.min(axis=1)
    shared_mae = np.array([
        [sensor["mae_mph"] for sensor in scores["shared"][seed]["per_sensor"]] for seed in distance
    ])
    graph_mae = np.array([
        [sensor["mae_mph"] for sensor in distance[seed]["per_sensor"]] for seed in distance
    ])
    levels = np.array_split(np.argsort(nearest, kind="stable"), 4)
    results["shared_vs_distance_by_nearest_sensor"] = [
        {
            "n_sensors": len(level),
            "nearest_distance_range_meters": [float(nearest[level].min()), float(nearest[level].max())],
            "mean_shared_mae_mph": float(shared_mae[:, level].mean()),
            "mean_distance_mae_mph": float(graph_mae[:, level].mean()),
            "mae_reduction_pct": float(100 * (1 - graph_mae[:, level].mean() / shared_mae[:, level].mean())),
        }
        for level in levels
    ]


def run(args):
    torch.set_num_threads(args.threads)
    torch.use_deterministic_algorithms(True)
    args.output.mkdir(parents=True, exist_ok=True)
    result_path = args.output / "results.json"
    dataset = data.load_pemsd7(args.data, n_sensors=args.nodes)
    raw_graphs = data.raw_graph_controls(dataset.distances)
    graphs = {name: data.normalize_adjacency(graph) for name, graph in raw_graphs.items()}
    pilot = args.profile == "pilot"
    metadata = {
        "profile": args.profile, "suite": args.suite, "sensor_indices": dataset.sensor_indices.tolist(),
        "day_dates": list(dataset.day_dates), "split_counts": {key: len(value.days) for key, value in dataset.splits.items()},
        "seeds": list(MODEL_SEEDS), "graph_seeds": list(data.GRAPH_SEEDS),
        "dataset_source": data.DATA_SOURCE,
        "versions": {"python": platform.python_version(), "numpy": np.__version__, "torch": str(torch.__version__)},
        "device": f"CPU {platform.machine()}", "threads": args.threads, "batch_size": args.batch_size,
        "epochs": args.epochs or (6 if pilot else 60),
        "tune_epochs": args.tune_epochs or (3 if pilot else 25),
        "training_stride": args.training_stride or (8 if pilot else 1),
        "calibration_seconds_cap": 90 if pilot else (240 if args.nodes == 26 else 1200),
        "test_mape_min_speed_mph": 1.0, "truth_threshold_mph": 40.0,
    }
    if args.fixed_epoch_budget:
        metadata["fixed_epoch_budget"] = True
    if result_path.exists():
        results = json.loads(result_path.read_text())
        if results["metadata"] != metadata:
            raise ValueError("Use a new output folder for a different protocol")
    else:
        results = {"metadata": metadata, "runs": {}, "calibration": {}}
    results["data_sha256"] = {
        filename: hashlib.sha256((args.data / filename).read_bytes()).hexdigest()
        for filename in (data.SPEED_FILE, data.DISTANCE_FILE, data.STATIONS_FILE)
    }
    if "dataset_diagnostics" not in results:
        results["dataset_diagnostics"] = data.dataset_diagnostics(dataset)
    specs = specifications(args.suite)
    selected = {}
    for name, (kind, graph, group, loss) in specs.items():
        if group not in selected:
            selected[group] = select_config(
                group, kind, graphs.get(graph), dataset, loss,
                pilot=pilot, batch_size=args.batch_size, candidate_epochs=metadata["tune_epochs"],
                result_path=result_path, results=results,
            )
    test = dataset.splits["test"]
    target, history = _physical(test, dataset)
    for name, forecast in {
        "persistence": np.broadcast_to(history[:, -1:, :], target.shape),
        "seasonal": test.seasonal * dataset.std + dataset.mean,
    }.items():
        if name not in results["runs"]:
            scores = evaluation.evaluate(forecast, target, history, test.days, window_starts=test.starts)
            results["runs"][name] = {"deterministic": {"evaluation": scores}}
            save_results(result_path, results)
    for name, (kind, graph, group, _) in specs.items():
        group_runs = results["runs"].setdefault(name, {})
        for seed in MODEL_SEEDS:
            if str(seed) in group_runs:
                continue
            print(f"final {name}, seed {seed}", flush=True)
            config = selected[group]
            epochs = metadata["epochs"]
            model, training = fit(
                kind, graphs.get(graph), dataset, config, seed, epochs=epochs,
                stride=metadata["training_stride"], batch_size=args.batch_size,
            )
            if (
                not pilot and not args.fixed_epoch_budget and training["stop_reason"] == "epoch_cap"
                and training["best_epoch"] > epochs - 8
            ):
                previous_time = training["seconds"]
                model, training = fit(
                    kind, graphs.get(graph), dataset, config, seed, epochs=2 * epochs,
                    stride=metadata["training_stride"], batch_size=args.batch_size,
                )
                training["extended_from"] = epochs
                training["seconds_including_first_fit"] = previous_time + training["seconds"]
            threshold, alert_validation = _calibrate_alert(model, dataset, args.batch_size)
            checkpoint = save_checkpoint(
                args.output, name, kind, config, graphs.get(graph), raw_graphs.get(graph),
                dataset, seed, model, threshold,
            )
            speeds, gates = predict(model, test.x, args.batch_size, gates=kind == "gated")
            scores = evaluation.evaluate(
                speeds * dataset.std + dataset.mean, target, history, test.days, window_starts=test.starts,
                gates=gates, alert_threshold=threshold,
            )
            one_window = torch.from_numpy(test.x[:1])
            with torch.inference_mode():
                latency = evaluation.benchmark_latency(lambda: model(one_window), warmup=20, repetitions=100)
            group_runs[str(seed)] = {
                "config": config, "training": training, "evaluation": scores, "latency": latency,
                "parameters": sum(p.numel() for p in model.parameters()), "checkpoint": checkpoint,
                "alert_validation_f1_at_15_min": alert_validation, "alert_threshold_mph": threshold,
            }
            save_results(result_path, results)
            print(f"  MAE={scores['overall']['mae_mph']:.3f} RMSE={scores['overall']['rmse_mph']:.3f}", flush=True)
    _finalize_results(results, dataset)
    save_results(result_path, results)


def main():
    args = arguments()
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / ".experiment.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise SystemExit(f"An experiment is already writing to {args.output}") from error
        run(args)


if __name__ == "__main__":
    main()
