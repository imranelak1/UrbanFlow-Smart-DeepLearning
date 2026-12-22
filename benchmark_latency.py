"""Measure warmed, serial CPU latency for checkpoints listed in an experiment result."""

import argparse
import json
import platform
import subprocess
from pathlib import Path
from statistics import mean, stdev

import torch

from urbanflow.evaluation import benchmark_latency
from urbanflow.models import STEPS, Forecaster


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--warmup", type=int, default=30)
    parser.add_argument("--repetitions", type=int, default=200)
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    if args.warmup < 0 or min(args.repetitions, args.threads) < 1:
        parser.error("Warmup must be nonnegative. Repetitions and threads must be positive.")
    if args.results.resolve() == args.output.resolve():
        parser.error("Use a separate output file for latency results.")
    return args


def cpu_name():
    if platform.system() == "Darwin":
        try:
            return subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=5
            ).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return platform.processor() or platform.machine()


@torch.inference_mode()
def measure_checkpoint(path, warmup, repetitions):
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    nodes = len(checkpoint["sensor_indices"])
    model = Forecaster(
        checkpoint["model"], nodes, checkpoint["adjacency"], **checkpoint["architecture"]
    )
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    window = torch.linspace(-1, 1, STEPS * nodes, dtype=torch.float32).reshape(1, STEPS, nodes)
    latency = benchmark_latency(lambda: model(window), warmup=warmup, repetitions=repetitions)
    return {"sensor_count": nodes, **latency}


def summarize(seeds):
    summary = {"seed_count": len(seeds)}
    for name in ("median_ms", "p95_ms"):
        values = [seed[name] for seed in seeds.values()]
        summary[f"mean_seed_{name}"] = mean(values)
        summary[f"sd_seed_{name}"] = stdev(values) if len(values) > 1 else None
    return summary


def main():
    args = arguments()
    source = json.loads(args.results.read_text(encoding="utf-8"))
    torch.set_num_threads(args.threads)
    torch.set_num_interop_threads(1)
    output = {
        "metadata": {
            "results_path": str(args.results),
            "cpu": cpu_name(),
            "platform": platform.platform(),
            "torch": str(torch.__version__),
            "threads": torch.get_num_threads(),
            "interop_threads": torch.get_num_interop_threads(),
            "batch_size": 1,
            "history_steps": STEPS,
            "warmup": args.warmup,
            "repetitions": args.repetitions,
            "timed_scope": "CPU model forward on a preallocated standardized float32 window",
            "window": "equally spaced values from -1 to 1",
        },
        "models": {},
    }
    for name, runs in source["runs"].items():
        seeds = {}
        for seed, run in runs.items():
            if "checkpoint" not in run:
                continue
            checkpoint = run["checkpoint"]
            path = args.results.parent / checkpoint["path"]
            seeds[seed] = {
                "checkpoint": checkpoint,
                **measure_checkpoint(path, args.warmup, args.repetitions),
            }
        if seeds:
            output["models"][name] = {"seeds": seeds, "aggregate": summarize(seeds)}
            print(f"Measured {name} on {len(seeds)} seeds", flush=True)
    if not output["models"]:
        raise ValueError("No trained checkpoints were found in the results.")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
