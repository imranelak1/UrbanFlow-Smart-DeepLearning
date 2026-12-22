"""Score advance alerts for earlier completed runs using their frozen checkpoints."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch

from urbanflow.data import load_pemsd7
from urbanflow.evaluation import evaluate_alerts, summarize_runs
from urbanflow.models import Forecaster
from urbanflow.training import predict


def _forecast(name, record, dataset, test, result_folder, batch_size):
    if name == "persistence":
        return np.broadcast_to(test.x[:, -1:, :], test.y.shape)
    if name == "seasonal":
        return test.seasonal

    artifact = record["checkpoint"]
    path = result_folder / artifact["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != artifact["sha256"]:
        raise ValueError(f"Checkpoint fingerprint mismatch for {path}")
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if checkpoint["sensor_indices"] != dataset.sensor_indices.tolist():
        raise ValueError(f"Checkpoint sensor order mismatch for {path}")
    if not (
        np.array_equal(checkpoint["mean"].numpy(), dataset.mean)
        and np.array_equal(checkpoint["std"].numpy(), dataset.std)
    ):
        raise ValueError(f"Checkpoint normalization mismatch for {path}")
    model = Forecaster(
        checkpoint["model"], len(dataset.sensor_indices),
        checkpoint["adjacency"], **checkpoint["architecture"],
    )
    model.load_state_dict(checkpoint["model_state"])
    forecast, _ = predict(model.eval(), test.x, batch_size)
    return forecast


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path, help="A completed results JSON file.")
    parser.add_argument("--output", type=Path, required=True, help="Where to write the updated JSON.")
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    args = parser.parse_args()
    original = args.results.read_bytes()
    results = json.loads(original)
    metadata = results["metadata"]
    torch.set_num_threads(metadata["threads"])
    torch.use_deterministic_algorithms(True)
    dataset = load_pemsd7(args.data_dir, sensor_indices=metadata["sensor_indices"])
    test = dataset.splits["test"]
    target = test.y * dataset.std + dataset.mean
    refreshed = 0
    for name, runs in results["runs"].items():
        for seed, record in runs.items():
            evaluation = record["evaluation"]
            previous = evaluation["transitions"]
            if all("advance_recall" in metrics for metrics in previous.values()):
                continue
            settings = evaluation["settings"]
            forecast = _forecast(name, record, dataset, test, args.results.parent, metadata["batch_size"])
            current = evaluate_alerts(
                forecast * dataset.std + dataset.mean,
                target,
                test.days,
                window_starts=test.starts,
                horizons=tuple(int(h) for h in previous),
                threshold=settings["truth_threshold_mph"],
                alert_threshold=settings["alert_threshold_mph"],
                min_duration=settings["minimum_duration_steps"],
                event_tolerance=settings["event_tolerance_steps"],
                step_minutes=settings["step_minutes"],
            )
            for horizon, old in previous.items():
                for metric, value in old.items():
                    if current[horizon][metric] != value:
                        raise ValueError(f"Could not reproduce {name} seed {seed} step {horizon} {metric}")
            evaluation["transitions"] = current
            refreshed += 1

    results["summaries"] = {
        name: summarize_runs({seed: run["evaluation"] for seed, run in runs.items()})
        for name, runs in results["runs"].items() if runs
    }
    if args.output.resolve() == args.results.resolve() and args.results.read_bytes() != original:
        raise ValueError("The results file changed during scoring; wait for the experiment to finish.")
    temporary = args.output.with_name(f".{args.output.name}.refresh")
    temporary.write_text(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    temporary.replace(args.output)
    print(f"Refreshed {refreshed} runs. Wrote {args.output}.")


if __name__ == "__main__":
    main()
