"""Time local, sequential GCN-LSTM forecasts. Each POST creates an archive row."""
import argparse
from math import ceil
import json
from pathlib import Path
from verify import Gateway, request_body, require


def summarize(samples):
    values = sorted(samples)
    size = len(values)
    return {name: round(values[ceil(size * fraction) - 1], 4)
            for name, fraction in (("p50", 0.5), ("p95", 0.95), ("max", 1.0))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    service = Gateway(args.base_url)
    body = request_body("gcn_lstm", [126], 12)
    runs = []
    for iteration in range(110):
        result, http_ms = service.request("/api/predictions", payload=body, expected=201)
        require(result["modelVersion"] == "distance-0" and len(result["points"]) == 12, "Unexpected forecast")
        if iteration >= 10:
            runs.append({"inference": result["latencyMs"], "http": http_ms})
    summary = {key: summarize([row[key] for row in runs]) for key in ("inference", "http")}
    print(json.dumps(summary, indent=2))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"request": body, "warmup": 10, "sequential": len(runs),
                                        "summaryMs": summary, "samplesMs": runs}, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
