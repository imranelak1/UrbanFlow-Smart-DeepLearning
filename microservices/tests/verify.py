#!/usr/bin/env python3
"""Exercise the running UrbanFlow demo through its public HTTP gateway."""

import argparse
from datetime import datetime, timedelta
from http import HTTPStatus
import json
import math
from pathlib import Path
import sys
from time import monotonic, perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


SENSOR_IDS = [0, 1, 4, 7, 8, 11, 15, 108, 109, 114, 115, 118, 120,
              123, 124, 126, 127, 129, 130, 132, 133, 136, 139, 144, 147, 216]
MODELS = ("gcn_lstm", "lstm", "gated_gcn_lstm")
ORIGIN = datetime.fromisoformat("2012-06-19T07:30")
FIVE_MINUTES = timedelta(minutes=5)


class VerificationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def at(value):
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo is None, f"Expected a local timestamp, received {value!r}")
    return stamp


def query_path(path, **parameters):
    return f"{path}?{urlencode(parameters)}"


class Gateway:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")

    def request(self, path, *, payload=None, expected=HTTPStatus.OK):
        method = "GET" if payload is None else "POST"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=body,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            method=method,
        )
        started = perf_counter()
        try:
            with urlopen(request, timeout=25) as response:
                status, raw = response.status, response.read()
        except HTTPError as error:
            with error:
                status, raw = error.code, error.read()
        except URLError as error:
            raise VerificationError(f"{method} {path}: {error.reason}") from error
        elapsed = (perf_counter() - started) * 1000
        require(status == expected, f"{method} {path}: expected {expected}, got {status}: {raw[:400].decode(errors='replace')}")
        if expected >= 400:
            return None, elapsed
        try:
            return json.loads(raw), elapsed
        except (ValueError, UnicodeDecodeError) as error:
            raise VerificationError(f"{method} {path}: response was not valid JSON") from error

    def get(self, path):
        return self.request(path)[0]


def check_catalog(gateway):
    require(gateway.get("/health")["status"] == "ok", "Gateway health is not OK")
    graph = gateway.get("/api/network/graphs/1/adjacency")
    require(graph["sensorIds"] == SENSOR_IDS, "Graph sensor order differs from the PeMSD7-M source order")
    adjacency = graph["adjacency"]
    require(len(adjacency) == 26 and all(len(row) == 26 for row in adjacency), "Expected a 26×26 adjacency matrix")
    require(all(numeric(weight) and weight >= 0 for row in adjacency for weight in row), "Invalid adjacency weight")
    require(all(adjacency[i][i] == 0 for i in range(26)), "Adjacency contains a self-loop")
    require(all(math.isclose(adjacency[i][j], adjacency[j][i], abs_tol=1e-7)
                for i in range(26) for j in range(i + 1, 26)), "Adjacency is asymmetric")
    edge_count = sum(adjacency[i][j] > 0 for i in range(26) for j in range(i + 1, 26))
    require(edge_count == 75, f"Expected 75 undirected road graph edges, received {edge_count}")

    history = gateway.get(query_path("/api/observations/window", at=ORIGIN.isoformat(), steps=12))
    require(history["sensorIds"] == SENSOR_IDS, "Observation window sensor order differs from the graph")
    window = history["window"]
    require(len(window) == 12 and all(len(row) == 26 for row in window), "Expected a 12×26 historical window")
    require(all(numeric(speed) and 0 <= speed <= 90 for row in window for speed in row), "Invalid historic speed")
    last_sensor_126 = window[-1][SENSOR_IDS.index(126)]
    require(math.isclose(last_sensor_126, 25.6, abs_tol=1e-5), "Source 126 at 07:30 should be 25.6 mph")

    catalog = gateway.get("/api/models")
    by_name = {entry["model"]: entry for entry in catalog}
    require(len(catalog) == len(by_name), "Duplicate model catalog entries")
    for name in MODELS:
        require(name in by_name, f"Model {name} unavailable in public catalog")
        entry = by_name[name]
        require(isinstance(entry["version"], str) and entry["version"], f"Model {name} has no version")
        require(entry["sensor_ids"] == SENSOR_IDS, f"Model {name} sensor order differs from the graph")
        require(entry["history_steps"] == 12, f"Model {name} requires a different history length")
    print(f"Health OK · {len(SENSOR_IDS)} ordered sensors · {edge_count} edges · 12×26 history through 07:30")
    print("Model catalog: " + ", ".join(f"{name} ({by_name[name]['version']})" for name in MODELS))
    return by_name, edge_count, last_sensor_126


def request_body(model, sensors, horizon, origin=ORIGIN):
    return {
        "graphId": 1, "sensorIds": sensors, "horizonSteps": horizon,
        "model": model, "issuedAt": origin.isoformat(),
    }


def verify_points(prediction, sensors, horizon):
    points = prediction["points"]
    keys = [(point["sensorId"], point["stepAhead"]) for point in points]
    expected_keys = {(sensor, step) for sensor in sensors for step in range(1, horizon + 1)}
    require(len(keys) == len(expected_keys) and set(keys) == expected_keys, "Incomplete or duplicate forecast points")
    expected_alerts = {}
    for point in sorted(points, key=lambda row: row["stepAhead"]):
        target = ORIGIN + point["stepAhead"] * FIVE_MINUTES
        require(at(point["targetTime"]) == target, f"Unexpected forecast target: {point['targetTime']}")
        speed = point["predictedMph"]
        require(numeric(speed), "Forecast speed must be finite")
        if speed < 40:
            expected_alerts.setdefault(point["sensorId"], (target, speed))

    actual_alerts = {}
    for alert in prediction["alerts"]:
        sensor = alert["sensorId"]
        require(sensor not in actual_alerts, f"Multiple alerts for sensor {sensor} in one forecast")
        actual_alerts[sensor] = (at(alert["expectedAt"]), alert["predictedMph"])
    require(actual_alerts == expected_alerts, "Alerts do not match the first strictly sub-40 mph forecast per sensor")


def observations_for(gateway, sensors):
    from_time = (ORIGIN + FIVE_MINUTES).isoformat()
    to_time = (ORIGIN + 12 * FIVE_MINUTES).isoformat()
    readings = {}
    for sensor in sensors:
        path = query_path(f"/api/observations/{sensor}", **{"from": from_time, "to": to_time})
        for item in gateway.get(path):
            require(item["sensorId"] == sensor, f"Observation returned for an incorrect sensor on {path}")
            key = (sensor, at(item["ts"]))
            require(numeric(item["speedMph"]), "Observed speed must be finite")
            require(key not in readings, f"Duplicate observation at {key}")
            readings[key] = item["speedMph"]
    require(len(readings) == 12 * len(sensors), "Evaluation observations are incomplete")
    return readings


def verify_evaluation(gateway, path, prediction, readings):
    evaluation = gateway.get(path + "/evaluation")
    originals = {(point["sensorId"], at(point["targetTime"])): point for point in prediction["points"]}
    errors = []
    seen = set()
    for point in evaluation["points"]:
        key = (point["sensorId"], at(point["targetTime"]))
        require(key in originals and key not in seen, f"Unexpected evaluation point {key}")
        seen.add(key)
        source = originals[key]
        require(point["stepAhead"] == source["stepAhead"], f"Evaluation changed step number at {key}")
        prediction_speed = point["predictedMph"]
        require(prediction_speed == source["predictedMph"], f"Evaluation changed archived forecast at {key}")
        require(numeric(point["observedMph"]) and math.isclose(point["observedMph"], readings[key], abs_tol=1e-6),
                f"Evaluation observation differs from observation service at {key}")
        errors.append(prediction_speed - readings[key])
    require(len(errors) == len(originals), "Evaluation point count differs from the forecast")
    require(evaluation.get("observedCount", len(errors)) == len(errors), "Evaluation observed count is incorrect")
    mae = math.fsum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(math.fsum(error * error for error in errors) / len(errors))
    for name, actual in (("mae", mae), ("rmse", rmse)):
        require(numeric(evaluation[name]) and math.isclose(evaluation[name], actual, abs_tol=1e-6),
                f"Published {name.upper()} differs from independently recomputed error at {path}")
    return {"mae": mae, "rmse": rmse, "observedCount": len(errors)}


def verify_forecast(gateway, catalog, readings, model, sensors, horizon):
    prediction, elapsed = gateway.request(
        "/api/predictions", payload=request_body(model, sensors, horizon), expected=HTTPStatus.CREATED
    )
    require(prediction["model"] == model, "Archived model name differs from the request")
    require(prediction["modelVersion"] == catalog[model]["version"], "Archived inference version differs from the catalog")
    require(at(prediction["issuedAt"]) == ORIGIN, "Archived issue time differs from the request")
    require(numeric(prediction["latencyMs"]) and prediction["latencyMs"] >= 0, "Invalid inference latency")
    require(isinstance(prediction["predictionId"], str) and prediction["predictionId"], "Missing forecast ID")
    verify_points(prediction, sensors, horizon)
    path = "/api/predictions/" + quote(prediction["predictionId"], safe="")
    require(gateway.get(path) == prediction, "Archived JSON differs from the original POST result")
    metrics = verify_evaluation(gateway, path, prediction, readings)
    print(f"{model}/{prediction['modelVersion']} · {len(prediction['points'])} points · "
          f"{len(prediction['alerts'])} alerts · inference {prediction['latencyMs']:.3f} ms · "
          f"HTTP {elapsed:.1f} ms · MAE {metrics['mae']:.3f} · RMSE {metrics['rmse']:.3f} mph")
    return {"forecast": prediction, "roundTripMs": elapsed, "evaluation": metrics}


def alert_key(alert):
    return alert["sensorId"], at(alert["expectedAt"]), alert["predictedMph"]


def check_errors(gateway):
    invalid_cases = [
        (request_body("gcn_lstm", [126], 13), HTTPStatus.BAD_REQUEST),
        (request_body("gcn_lstm", [126, 126], 12), HTTPStatus.BAD_REQUEST),
        (request_body("gcn_lstm", [126], 12, ORIGIN.replace(hour=0, minute=5)), HTTPStatus.CONFLICT),
    ]
    for body, expected in invalid_cases:
        gateway.request("/api/predictions", payload=body, expected=expected)
    gateway.request("/predict", payload={}, expected=HTTPStatus.NOT_FOUND)
    print("Verified HTTP 400 invalid inputs, 409 missing history and 404 for public POST /predict")


def exercise(gateway):
    catalog, edge_count, last_speed = check_catalog(gateway)
    readings = observations_for(gateway, [126, 0])
    forecasts = [verify_forecast(gateway, catalog, readings, model, [126], 12) for model in MODELS]
    forecasts.append(verify_forecast(gateway, catalog, readings, "gcn_lstm", [126, 0], 6))
    archived = gateway.get("/api/predictions")
    archived_ids = {prediction["predictionId"] for prediction in archived}
    require(all(row["forecast"]["predictionId"] in archived_ids for row in forecasts), "Forecast missing from recent archive")
    new_alerts = {alert_key(alert) for row in forecasts for alert in row["forecast"]["alerts"]}
    require(bool(new_alerts), "The congestion demo should emit at least one alert")
    # The alert service receives events from RabbitMQ shortly after the forecast response.
    deadline = monotonic() + 15
    while not new_alerts <= {alert_key(alert) for alert in gateway.get("/api/alerts")}:
        require(monotonic() < deadline, "An emitted congestion alert is missing from the public alert list")
        sleep(0.1)
    print(f"{len(new_alerts)} distinct alerts available from /api/alerts")
    check_errors(gateway)
    return {
        "baseUrl": gateway.base_url, "issuedAt": ORIGIN.isoformat(), "graphId": 1,
        "sensorIds": SENSOR_IDS, "graphEdges": edge_count, "historySteps": 12,
        "latestHistoryMphSensor126": last_speed, "forecastRuns": forecasts,
    }


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Start the UrbanFlow services and gateway with the demo CSVs loaded. This tool does not start any services.",
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8080", help="Public gateway URL (default: %(default)s)")
    parser.add_argument("--out", type=Path, help="Write measured values to a JSON file after a successful run")
    args = parser.parse_args()
    try:
        result = exercise(Gateway(args.base_url))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
            print(f"Wrote {args.out}")
    except (VerificationError, OSError, ValueError, KeyError, TypeError) as error:
        print(f"Verification failed: {error}", file=sys.stderr)
        return 1
    print("UrbanFlow end-to-end checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
