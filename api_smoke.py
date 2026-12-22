"""Exercise the FastAPI contract with an exported checkpoint and a PeMSD7 test window."""

import argparse
from pathlib import Path

import httpx
import numpy as np
import torch
from fastapi.testclient import TestClient

from urbanflow.api import CONGESTION_MPH, create_app
from urbanflow.data import distance_graph, load_pemsd7
from urbanflow.models import STEPS, Forecaster


def smoke(checkpoint_path: Path, data_dir: Path, require_alert: bool, base_url: str | None = None) -> None:
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    sensor_ids = checkpoint["sensor_indices"]
    traffic = load_pemsd7(data_dir, sensor_indices=sensor_ids)
    test = traffic.splits["test"]
    history_slots = test.starts[:, None] + np.arange(1 - STEPS, 1)
    test_history = traffic.speeds[test.days[:, None], history_slots]
    candidate_positions = np.argsort(test_history.mean(axis=1).min(axis=1))[:32]
    candidates = test_history[candidate_positions]

    mean = checkpoint["mean"]
    std = checkpoint["std"]
    adjacency = checkpoint["adjacency"]
    alert_threshold = checkpoint.get("threshold", CONGESTION_MPH)
    kind = checkpoint["model"]
    model = Forecaster(kind, len(sensor_ids), adjacency, **checkpoint["architecture"])
    model.load_state_dict(checkpoint["model_state"])
    model.eval()
    horizon = 6
    with torch.inference_mode():
        forecasts = model((torch.from_numpy(candidates) - mean) / std) * std + mean
    congested = torch.argwhere(forecasts[:, :horizon] < alert_threshold)
    if require_alert:
        assert len(congested), "No candidate test window forecasts congestion"
    candidate, _, first_column = congested[0].tolist() if len(congested) else (0, 0, 0)
    selected_columns = [first_column]
    if len(sensor_ids) > 1:
        selected_columns.insert(0, (first_column + 1) % len(sensor_ids))
    selected_sensor_ids = [sensor_ids[column] for column in selected_columns]
    sample = candidates[candidate]
    with torch.inference_mode():
        expected = (model((torch.from_numpy(sample)[None] - mean) / std)[0] * std + mean).numpy()

    payload = {
        "model": checkpoint.get("name", kind),
        "version": checkpoint["version"],
        "sensor_ids": sensor_ids,
        "window": sample.tolist(),
    }
    if checkpoint.get("raw_adjacency") is not None:
        raw_adjacency = checkpoint["raw_adjacency"].numpy().copy()
    elif adjacency is not None:
        # The normalized diagonal is 1/degree because the added self-loop has weight 1.
        self_weights = adjacency.diagonal().sqrt().numpy()
        raw_adjacency = adjacency.numpy() / np.outer(self_weights, self_weights)
        np.fill_diagonal(raw_adjacency, 0)
    else:
        raw_adjacency = distance_graph(traffic.distances)
    payload["adjacency"] = raw_adjacency.tolist()

    client = (
        httpx.Client(base_url=base_url, trust_env=False)
        if base_url is not None
        else TestClient(create_app(checkpoint_path))
    )
    with client:
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/models").json() == [
            {"model": payload["model"], "version": payload["version"], "sensor_ids": sensor_ids}
        ]
        response = client.post("/predict", json=payload)
        assert response.status_code == 200, response.text
        np.testing.assert_allclose(response.json()["speeds"], expected, rtol=1e-5, atol=1e-4)

        response = client.post(
            "/predict",
            json={**payload, "requested_sensor_ids": selected_sensor_ids, "horizon_steps": horizon},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["sensor_ids"] == selected_sensor_ids
        assert result["model_version"] == payload["version"]
        assert result["latency_ms"] >= 0
        assert result["alert_threshold_mph"] == alert_threshold
        assert (result["gate_mean"] is not None) == (kind == "gated")
        selected_forecasts = expected[:horizon, selected_columns]
        np.testing.assert_allclose(result["speeds"], selected_forecasts, rtol=1e-5, atol=1e-4)

        expected_alerts = {}
        for sensor_id, speeds in zip(selected_sensor_ids, selected_forecasts.T):
            steps = np.flatnonzero(speeds < alert_threshold)
            if len(steps):
                expected_alerts[sensor_id] = int(steps[0]) + 1
        emitted = {item["sensor_id"]: item["step_ahead"] for item in result["alerts"]}
        assert emitted == expected_alerts
        assert len(result["alerts"]) == len(expected_alerts)
        for alert in result["alerts"]:
            column = selected_sensor_ids.index(alert["sensor_id"])
            expected_speed = selected_forecasts[alert["step_ahead"] - 1, column]
            np.testing.assert_allclose(alert["predicted_mph"], expected_speed, rtol=1e-5, atol=1e-4)
        assert not require_alert or emitted

        wrong_sensor_order = sensor_ids[::-1] if len(sensor_ids) > 1 else [-1]
        response = client.post("/predict", json={**payload, "sensor_ids": wrong_sensor_order})
        assert response.status_code == 422, response.text
        response = client.post("/predict", json={**payload, "version": "missing-version"})
        assert response.status_code == 404, response.text
        if adjacency is not None and len(sensor_ids) > 1:
            raw_adjacency[0, 1] += 0.5
            raw_adjacency[1, 0] += 0.5
            response = client.post("/predict", json={**payload, "adjacency": raw_adjacency.tolist()})
            assert response.status_code == 422, response.text

    transport = "HTTP" if base_url is not None else "in process"
    print(f"FastAPI smoke passed ({transport}) for {len(sensor_ids)} sensors, {horizon} steps, {len(emitted)} alerts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("--data-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--require-alert", action="store_true")
    parser.add_argument("--base-url", help="URL of a running service using the supplied checkpoint")
    args = parser.parse_args()
    torch.set_num_threads(1)
    smoke(args.checkpoint, args.data_dir, args.require_alert, args.base_url)
