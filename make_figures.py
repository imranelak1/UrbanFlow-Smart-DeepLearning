"""Render UrbanFlow Smart experiment figures from saved JSON metrics."""

import argparse
import json
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from matplotlib.ticker import MaxNLocator
import numpy as np

from urbanflow.data import DISTANCE_FILE, STATIONS_FILE, _read_stations, distance_graph


MAIN_MODELS = (
    "persistence",
    "seasonal",
    "shared",
    "independent",
    "embedding",
    "regional",
    "distance",
    "random_mean",
    "binary",
    "no_edges",
    "distance_two_layers",
    "gated_distance",
    "gated_weighted",
)
LABELS = {
    "persistence": "Persistence",
    "seasonal": "Prior weekday",
    "shared": "Shared LSTM",
    "independent": "Independent LSTMs",
    "embedding": "LSTM + sensor embedding",
    "regional": "LSTM + regional mean",
    "distance": "Distance GCN-LSTM",
    "random_mean": "Same-density random graphs (mean)",
    "binary": "Binary distance graph",
    "no_edges": "Edge-less GCN-LSTM",
    "distance_two_layers": "Two-layer GCN-LSTM",
    "gated_distance": "Gated distance GCN-LSTM",
    "gated_huber": "Gated + Huber",
    "gated_mae": "Gated + MAE",
    "gated_weighted": "Gated + transition loss",
    "distance_weighted": "Distance GCN-LSTM + transition loss",
    "gated_random": "Gated random GCN-LSTM",
    "gated_no_edges": "Gated GCN-LSTM without edges",
}
REGIMES = ("free_flow", "stable_congestion", "onset", "exit")
GRAPH_FAMILIES = {
    "random": "Same-density random graphs",
    "random_weighted": "Random graphs, matched weights",
    "degree": "Degree-preserving rewirings",
    "weight": "Physical graph, permuted weights",
}
DEMO_SENSOR_SOURCE_INDEX = 126


def _title(name):
    if name.startswith("optimizer_"):
        return name.removeprefix("optimizer_").upper()
    return LABELS.get(name, name.replace("_", " "))


def _save(figure, output, name):
    destination = output / f"{name}.png"
    figure.savefig(destination, dpi=180, bbox_inches="tight", facecolor="white")
    plt.close(figure)
    return destination


def _metric(runs, *path):
    values = []
    for run in runs.values():
        value = run
        for key in path:
            if value is None:
                break
            value = value[key] if isinstance(value, list) else value.get(key)
        if value is not None:
            values.append(value)
    return np.asarray(values, dtype=float)


def _horizon_accuracy(runs, output):
    first_run = next(iter(next(iter(runs.values())).values()))
    evaluation = first_run["evaluation"]
    horizons = sorted(evaluation["horizons"], key=int)
    minutes = [int(h) * evaluation["settings"]["step_minutes"] for h in horizons]
    random_runs = {
        f"{name}_{seed}": run
        for name, model_runs in runs.items()
        if name.removeprefix("random_").isdigit() and name.startswith("random_")
        for seed, run in model_runs.items()
    }
    plotted = {**runs, "random_mean": random_runs} if random_runs else runs
    figure, axes = plt.subplots(1, 2, figsize=(11, 5.3), sharex=True)
    for name in MAIN_MODELS:
        if name not in plotted:
            continue
        for axis, metric, label in zip(axes, ("mae_mph", "rmse_mph"), ("MAE", "RMSE")):
            samples = [_metric(plotted[name], "evaluation", "horizons", h, metric) for h in horizons]
            means = [sample.mean() if sample.size else np.nan for sample in samples]
            axis.plot(minutes, means, ".-", linewidth=1.4, label=_title(name))
            axis.set(xlabel="Lead time (minutes)", ylabel=f"{label} (mph)", xticks=minutes)
            axis.grid(alpha=0.2)
    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        figure.legend(handles, labels, loc="lower center", ncol=3, frameon=False)
        figure.subplots_adjust(bottom=0.24, wspace=0.26)
    figure.suptitle("Traffic speed forecast error by lead time")
    return _save(figure, output, "horizon_accuracy")


def _overall_comparison(runs, output):
    values = []
    families = {name: [] for name in GRAPH_FAMILIES}
    for name, model_runs in runs.items():
        if name.startswith("optimizer_") or name in {"gated_backbone", "gated_weighted_backbone"}:
            continue
        samples = _metric(model_runs, "evaluation", "overall", "rmse_mph")
        if not samples.size:
            continue
        prefix, _, index = name.rpartition("_")
        if prefix in families and index.isdigit():
            families[prefix].append(float(samples.mean()))
        else:
            deviation = samples.std(ddof=1) if samples.size > 1 else None
            values.append((float(samples.mean()), deviation, _title(name), name == "distance", False))
    for family, means in families.items():
        if means:
            deviation = np.std(means, ddof=1) if len(means) > 1 else None
            values.append((float(np.mean(means)), deviation, GRAPH_FAMILIES[family], False, True))
    if not values:
        return None
    values.sort(key=lambda row: row[0])
    figure, axis = plt.subplots(figsize=(8, max(3.5, len(values) * 0.32)))
    for y, (mean, deviation, _, physical, family) in enumerate(values):
        color = "#135c79" if physical else "#527368"
        axis.errorbar(mean, y, xerr=deviation, fmt="D" if family else "o", color=color, capsize=3)
        axis.annotate(f"{mean:.3f}", (mean + (deviation or 0), y), xytext=(5, 0),
                      textcoords="offset points", va="center", fontsize=8)
    axis.set_yticks(range(len(values)), [label for _, _, label, _, _ in values])
    axis.margins(x=0.13)
    axis.invert_yaxis()
    axis.set(xlabel="Test RMSE (mph)", title="Overall speed error across model and graph controls")
    axis.grid(axis="x", alpha=0.2)
    axis.text(
        1, -0.11, "Bars show sample SD across seeds (circles) or graph means (diamonds).",
        transform=axis.transAxes, fontsize=8, ha="right", color="#444444",
    )
    return _save(figure, output, "overall_rmse")


def _transition_comparison(runs, output):
    candidates = ("persistence", "shared", "regional", "distance", "gated_distance", "gated_weighted")
    horizon = "3"
    rows = []
    for name in candidates:
        if name not in runs:
            continue
        values = [
            _metric(runs[name], "evaluation", "transitions", horizon, metric)
            for metric in (
                "precision", "recall", "advance_recall", "median_alert_delay_minutes",
            )
        ]
        if any(sample.size for sample in values):
            rows.append((_title(name), [v.mean() if v.size else np.nan for v in values]))
    if not rows:
        return None

    figure, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=True)
    labels, values = zip(*rows)
    precision, recall, advance, delay = np.asarray(values).T
    positions = np.arange(len(labels))
    axes[0].scatter(precision, positions - 0.16, marker="o", label="Precision")
    axes[0].scatter(recall, positions, marker="s", label="Recall")
    if np.isfinite(advance).any():
        axes[0].scatter(advance, positions + 0.16, marker="^", label="Advance recall")
    axes[0].legend(frameon=False)
    axes[0].set(xlim=(-0.03, 1.03), xlabel="Fraction", yticks=positions, yticklabels=labels)
    axes[1].scatter(delay, positions, color="#135c79")
    axes[1].axvline(0, color="#777777", linestyle=":", linewidth=1)
    axes[1].set(xlabel="Median alert delay (minutes)")
    axes[0].invert_yaxis()
    for axis in axes:
        axis.grid(axis="x", alpha=0.2)
    figure.suptitle("Congestion onset alerts at a 15-minute forecast lead")
    return _save(figure, output, "onset_detection")


def _gate_distribution(runs, output):
    candidates = ("gated_distance", "gated_mae", "gated_huber", "gated_weighted")
    selected = [
        (name, seed, run["evaluation"]["gates_by_regime"])
        for name in candidates
        for seed, run in runs.get(name, {}).items()
        if "gates_by_regime" in run["evaluation"]
    ]
    if not selected:
        return None
    figure, axes = plt.subplots(
        1, len(REGIMES), figsize=(11, max(3.5, len(selected) * 0.35)), sharey=True,
    )
    for axis, regime in zip(axes, REGIMES):
        for y, (_, _, statistics) in enumerate(selected):
            sample = statistics[regime]
            median = sample["median"]
            if median is not None:
                axis.errorbar(
                    median, y, xerr=[[median - sample["p25"]], [sample["p75"] - median]],
                    fmt="o", color="#135c79", capsize=3,
                )
        axis.set(xlim=(-0.02, 1.02), xlabel="Gate value", title=regime.replace("_", " ").capitalize())
        axis.grid(axis="x", alpha=0.2)
    axes[0].set_yticks(range(len(selected)), [f"{_title(name)}, seed {seed}" for name, seed, _ in selected])
    axes[0].invert_yaxis()
    figure.subplots_adjust(top=0.80)
    figure.suptitle("Gate median and interquartile range by observed target regime")
    return _save(figure, output, "gate_by_regime")


def _learning_curves(runs, output):
    names = sorted(name for name in runs if name.startswith("optimizer_"))
    names = names or ["shared", "distance", "gated_distance"]
    figure, axis = plt.subplots(figsize=(8, 4))
    colors = plt.rcParams["axes.prop_cycle"].by_key()["color"]
    for index, name in enumerate(names):
        first = True
        for run in runs.get(name, {}).values():
            curve = run.get("training", {}).get("curves", [])
            if curve:
                axis.plot(
                    [point["epoch"] for point in curve],
                    [point["validation_mse"] for point in curve],
                    color=colors[index % len(colors)], alpha=0.65,
                    label=_title(name) if first else None,
                )
                first = False
    if not axis.lines:
        plt.close(figure)
        return None
    axis.set(xlabel="Epoch", ylabel="Validation MSE (standardized)", title="Validation learning curves")
    axis.grid(alpha=0.2)
    axis.legend(frameon=False)
    return _save(figure, output, "learning_curves")


def _network_map(runs, indices, data_dir, output):
    if not indices or not all((data_dir / name).is_file() for name in (DISTANCE_FILE, STATIONS_FILE)):
        return None
    stations = _read_stations(data_dir / STATIONS_FILE)
    points = np.asarray([(stations[i].longitude, stations[i].latitude) for i in indices])
    distances = np.loadtxt(data_dir / DISTANCE_FILE, delimiter=",")
    adjacency = distance_graph(distances[np.ix_(indices, indices)])
    edges = np.argwhere(np.triu(adjacency > 0, 1))
    figure, axis = plt.subplots(figsize=(8, 5.2))
    if edges.size:
        axis.add_collection(LineCollection(
            points[edges], colors="#819098", linewidths=1.2 * adjacency[edges[:, 0], edges[:, 1]], alpha=0.5,
        ))

    gains = []
    shared = runs.get("shared", {})
    distance = runs.get("distance", {})
    if shared and distance and shared.keys() == distance.keys():
        for i in range(len(indices)):
            local = _metric(shared, "evaluation", "per_sensor", i, "mae_mph").mean()
            graph = _metric(distance, "evaluation", "per_sensor", i, "mae_mph").mean()
            gains.append(100 * (local - graph) / local if local > 0 else 0)
    if gains:
        bound = max(abs(np.asarray(gains)).max(), 1)
        scatter = axis.scatter(*points.T, c=gains, cmap="RdBu", vmin=-bound, vmax=bound, s=25, zorder=2)
        figure.colorbar(scatter, ax=axis, shrink=0.66, label="MAE reduction vs. shared LSTM (%)")
    else:
        axis.scatter(*points.T, color="#135c79", s=18, zorder=2)
    axis.set(xlabel="Longitude (°)", ylabel="Latitude (°)", title=f"PeMSD7 distance graph · {len(indices)} sensors")
    axis.xaxis.set_major_locator(MaxNLocator(nbins=6))
    axis.set_aspect(1 / np.cos(np.deg2rad(points[:, 1].mean())))
    axis.margins(x=0.08, y=0.16)
    if len(indices) <= 50:
        _label_sensors(axis, indices, points)
    axis.grid(alpha=0.2)
    return _save(figure, output, "sensor_network")


def _label_sensors(axis, indices, points):
    axis.figure.canvas.draw()
    renderer = axis.figure.canvas.get_renderer()
    offsets = ((5, 5), (5, -10), (-16, 5), (-16, -10), (5, 14), (5, -19), (-16, 14), (-16, -19))
    occupied = []
    for index, point in zip(indices, points):
        for dx, dy in offsets:
            label = axis.annotate(
                str(index), point, xytext=(dx, dy), textcoords="offset points", fontsize=7,
            )
            extent = label.get_window_extent(renderer).expanded(1.16, 1.15)
            if all(not extent.overlaps(other) for other in occupied):
                occupied.append(extent)
                break
            label.remove()


def _forecast_example(runs, metadata, data_dir, result_folder, output):
    from urbanflow.data import SPEED_FILE

    indices = metadata["sensor_indices"]
    if DEMO_SENSOR_SOURCE_INDEX not in indices:
        return None
    if not all((data_dir / name).is_file() for name in (SPEED_FILE, DISTANCE_FILE, STATIONS_FILE)):
        return None

    records = {}
    for name in ("persistence", "shared", "distance", "gated_distance"):
        seed = "deterministic" if name == "persistence" else "0"
        record = runs.get(name, {}).get(seed)
        if record is None:
            continue
        if name == "persistence" or (result_folder / record["checkpoint"]["path"]).is_file():
            records[name] = record
    if not records:
        return None

    import torch

    from refresh_alert_metrics import _forecast
    from urbanflow.data import load_pemsd7

    torch.set_num_threads(metadata["threads"])
    torch.use_deterministic_algorithms(True)
    data = load_pemsd7(data_dir, sensor_indices=indices)
    test = data.splits["test"]
    day = test.days[0]
    first_day = test.days == day
    first = replace(
        test, x=test.x[first_day], y=test.y[first_day], days=test.days[first_day],
        starts=test.starts[first_day], seasonal=test.seasonal[first_day],
    )

    sensor = indices.index(DEMO_SENSOR_SOURCE_INDEX)
    lead = 3
    hours = (first.starts + lead) * 5 / 60
    observed = data.speeds[day, first.starts + lead, sensor]
    figure, axis = plt.subplots(figsize=(10, 4.5))
    axis.plot(hours, observed, color="#222222", linewidth=2, label="Observed")
    for name, record in records.items():
        normalized = _forecast(name, record, data, first, result_folder, metadata["batch_size"])
        forecast = normalized[:, lead - 1, sensor] * data.std[sensor] + data.mean[sensor]
        axis.plot(hours, forecast, linewidth=1.2, label=_title(name))
    axis.axhline(40, color="#9c4328", linestyle=":", linewidth=1, label="40 mph")
    axis.set(
        xlabel="Time of day in the dataset",
        ylabel="Speed (mph)",
        title=f"15-minute forecast · sensor column {DEMO_SENSOR_SOURCE_INDEX} · {data.day_dates[day]}",
        xlim=(0, 24),
    )
    clock_hours = range(0, 25, 3)
    axis.set_xticks(clock_hours, [f"{hour:02}:00" for hour in clock_hours])
    axis.grid(alpha=0.2)
    axis.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.20))
    return _save(figure, output, "observed_forecast_example")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", nargs="?", type=Path, default=Path("results/results.json"))
    parser.add_argument("--output", type=Path, help="Defaults to the figures folder beside the results file.")
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    payload = json.loads(args.results.read_text(encoding="utf-8"))
    runs = {name: values for name, values in payload["runs"].items() if values}
    if not runs:
        parser.error("the supplied results file has no completed runs")
    output = args.output or args.results.parent / "figures"
    output.mkdir(parents=True, exist_ok=True)
    metadata = payload["metadata"]
    indices = metadata.get("sensor_indices", [])
    for render, values in (
        (_horizon_accuracy, (runs, output)),
        (_overall_comparison, (runs, output)),
        (_transition_comparison, (runs, output)),
        (_gate_distribution, (runs, output)),
        (_learning_curves, (runs, output)),
        (_network_map, (runs, indices, args.data_dir, output)),
        (_forecast_example, (runs, metadata, args.data_dir, args.results.parent, output)),
    ):
        figure = render(*values)
        if figure is not None:
            print(figure)


if __name__ == "__main__":
    main()
