"""Compare the three deployed models and persistence on all complete windows.

Use a separate Compose project: each run writes 795 forecasts to its database.
The evaluation targets are read locally from the CSV, never sent to a model.
"""
import argparse
import csv
from datetime import datetime
from hashlib import sha256
from math import fsum, sqrt
import json
from pathlib import Path
from verify import Gateway, request_body, SENSOR_IDS, MODELS, require, at, FIVE_MINUTES, numeric

CSV = Path(__file__).resolve().parents[1] / "demo" / "observations.csv"


def errors_summary(values):
    return {"n": len(values),
            "mae": fsum(abs(e) for e in values) / len(values),
            "rmse": sqrt(fsum(e * e for e in values) / len(values))}


def evaluate(gateway):
    with CSV.open() as src:
        reader = csv.DictReader(src)
        require(reader.fieldnames == ["ts"] + list(map(str, SENSOR_IDS)), "Unexpected sensor order")
        rows = list(reader)
    stamps = [datetime.fromisoformat(row["ts"]) for row in rows]
    require(len(rows) == 288 and all(b - a == FIVE_MINUTES for a, b in zip(stamps, stamps[1:])),
            "A complete day is required")
    values = [{sensor: float(row[str(sensor)]) for sensor in SENSOR_IDS} for row in rows]
    versions = {m["model"]: m["version"] for m in gateway.get("/api/models")}
    report = {"csvSha256": sha256(CSV.read_bytes()).hexdigest(), "sensorCount": len(SENSOR_IDS),
              "firstOrigin": str(stamps[11]), "lastOrigin": str(stamps[-13]),
              "windows": len(rows) - 23, "models": {}}
    for model in ("persistence",) + MODELS:
        errors = [[] for _ in range(12)]
        for i in range(11, len(rows)-12):
            if model == "persistence":
                predicted = {(sensor, h): values[i][sensor] for sensor in SENSOR_IDS for h in range(1, 13)}
            else:
                forecast, _ = gateway.request("/api/predictions", expected=201,
                                             payload=request_body(model, SENSOR_IDS, 12, stamps[i]))
                require(forecast["model"] == model and forecast["modelVersion"] == versions[model]
                        and at(forecast["issuedAt"]) == stamps[i], "Model or origin mismatch")
                points = forecast["points"]
                predicted = {(p["sensorId"], p["stepAhead"]): p["predictedMph"] for p in points}
                require(len(points) == len(predicted) == len(SENSOR_IDS) * 12, "Invalid forecast dimensions")
                require(all(at(p["targetTime"]) == stamps[i + p["stepAhead"]] and numeric(p["predictedMph"])
                            for p in points), "Invalid forecast value or timestamp")
            for h in range(1, 13):
                errors[h-1].extend(predicted[s, h]-values[i+h][s] for s in SENSOR_IDS)
        metrics = errors_summary([value for step in errors for value in step])
        report["models"][model] = {"version": versions.get(model), **metrics,
                                   "byMinute": {5*h: errors_summary(step) for h, step in enumerate(errors, 1)}}
        print(model, metrics, flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18081")
    parser.add_argument("--out", type=Path, default=Path("mesures/journee.json"))
    args = parser.parse_args()
    result = evaluate(Gateway(args.base_url))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
