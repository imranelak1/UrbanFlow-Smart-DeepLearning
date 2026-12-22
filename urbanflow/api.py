"""Serve one exported UrbanFlow checkpoint over the internal inference API."""

import os
from pathlib import Path
from time import perf_counter

import numpy as np
import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, FiniteFloat

from .context import forecast_checkpoint, restore_models
from .data import DAY_STEPS, normalize_adjacency
from .models import STEPS, Forecaster

CONGESTION_MPH = 40.0
MODEL_ALIASES = {"shared": "lstm", "gcn": "gcn_lstm", "gated": "gated_gcn_lstm"}


class PredictionRequest(BaseModel):
    model: str
    version: str
    sensor_ids: list[int]
    window: list[list[FiniteFloat]] = Field(min_length=1, max_length=DAY_STEPS)
    adjacency: list[list[FiniteFloat]] | None = None
    issue_slot: int | None = Field(default=None, ge=0, lt=DAY_STEPS)
    weekday: int | None = Field(default=None, ge=0, le=6)
    requested_sensor_ids: list[int] | None = Field(default=None, min_length=1)
    horizon_steps: int = Field(default=STEPS, ge=1, le=STEPS)


class Alert(BaseModel):
    sensor_id: int
    step_ahead: int
    predicted_mph: float


class PredictionResponse(BaseModel):
    speeds: list[list[float]]
    sensor_ids: list[int]
    latency_ms: float
    model_version: str
    gate_mean: float | None
    alert_threshold_mph: float
    alerts: list[Alert]


def create_app(checkpoint_path: str | Path) -> FastAPI:
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    sensor_ids = checkpoint["sensor_indices"]
    sensor_to_column = {sensor_id: column for column, sensor_id in enumerate(sensor_ids)}
    node_count = len(sensor_ids)
    if node_count == 0 or len(sensor_to_column) != node_count:
        raise ValueError("The checkpoint requires a nonempty, unique sensor order")

    model_kind = checkpoint["model"]
    history_steps = checkpoint["history_steps"] if model_kind == "context" else STEPS
    model_name = checkpoint.get("name", model_kind)
    model_version = checkpoint["version"]
    alert_threshold = float(checkpoint.get("threshold", CONGESTION_MPH))
    if not 0 < alert_threshold < 90:
        raise ValueError("The checkpoint alert threshold must be between 0 and 90 mph")
    accepted_names = {model_name.lower(), model_kind, MODEL_ALIASES.get(model_kind, model_kind)}
    mean = checkpoint["mean"].to(dtype=torch.float32)
    std = checkpoint["std"].to(dtype=torch.float32)
    if (
        mean.shape != (node_count,)
        or std.shape != (node_count,)
        or not mean.isfinite().all()
        or not std.isfinite().all()
        or (std <= 0).any()
    ):
        raise ValueError("Invalid checkpoint normalization statistics")

    adjacency = checkpoint["adjacency"]
    if model_kind == "context":
        context_models = restore_models(checkpoint)
    else:
        model_adjacency = adjacency.clone() if adjacency is not None else None
        model = Forecaster(model_kind, node_count, model_adjacency, **checkpoint["architecture"])
        model.load_state_dict(checkpoint["model_state"])
        model.eval()
        if model_kind in {"gcn", "gated"} and not torch.equal(model.adjacency, adjacency):
            raise ValueError("The checkpoint's graph metadata and network state disagree")

    app = FastAPI(title="UrbanFlow Smart inference")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/models")
    def models() -> list[dict]:
        return [{"model": model_name, "version": model_version, "sensor_ids": sensor_ids}]

    @app.post("/predict")
    def predict(request: PredictionRequest) -> PredictionResponse:
        if request.model.lower() not in accepted_names or request.version != model_version:
            raise HTTPException(404, "The requested model version is unavailable")
        if request.sensor_ids != sensor_ids:
            raise HTTPException(422, "sensor_ids must match the checkpoint's complete ordered sensor list")
        if len(request.window) != history_steps or any(len(row) != node_count for row in request.window):
            raise HTTPException(422, f"window must have {history_steps} rows and {node_count} sensor columns")
        if model_kind == "context" and (request.issue_slot is None or request.weekday is None):
            raise HTTPException(422, "issue_slot and weekday are required for the calendar-aware model")

        if request.adjacency is not None:
            if len(request.adjacency) != node_count or any(len(row) != node_count for row in request.adjacency):
                raise HTTPException(422, "adjacency must be square and aligned with the sensor order")
            supplied = torch.tensor(request.adjacency, dtype=torch.float32)
            if (
                not supplied.isfinite().all()
                or (supplied < 0).any()
                or supplied.diagonal().count_nonzero()
                or not torch.allclose(supplied, supplied.T)
            ):
                raise HTTPException(422, "adjacency must be undirected, nonnegative and without self-loops")
            if adjacency is not None:
                normalized = torch.from_numpy(normalize_adjacency(supplied.numpy()))
                if not torch.allclose(normalized, adjacency, rtol=1e-5, atol=1e-6):
                    raise HTTPException(422, "adjacency does not match the checkpoint's fixed graph")

        selected = request.requested_sensor_ids or sensor_ids
        if len(selected) != len(set(selected)) or any(sensor_id not in sensor_to_column for sensor_id in selected):
            raise HTTPException(422, "requested_sensor_ids must be unique sensors from the checkpoint")
        selected_columns = [sensor_to_column[sensor_id] for sensor_id in selected]
        window = torch.tensor(request.window, dtype=torch.float32)
        if not ((window >= 0) & (window <= 90)).all():
            raise HTTPException(422, "window speeds must be between 0 and 90 mph")

        start = perf_counter()
        gate_mean = None
        if model_kind == "context":
            forecast_mph = forecast_checkpoint(
                checkpoint, context_models, window.numpy()[None],
                np.array([request.issue_slot]), np.array([request.weekday]),
            )[0]
        else:
            with torch.inference_mode():
                history = ((window - mean) / std).unsqueeze(0)
                if model_kind == "gated":
                    forecast, gate = model(history, return_gate=True)
                    gate_mean = gate[:, :, selected_columns].mean().item()
                else:
                    forecast = model(history)
                forecast_mph = (forecast[0] * std + mean).numpy()
        selected_mph = forecast_mph[:request.horizon_steps, selected_columns].tolist()
        latency_ms = (perf_counter() - start) * 1000

        alerts = []
        for sensor_id, speeds in zip(selected, zip(*selected_mph)):
            for step, speed in enumerate(speeds, start=1):
                if speed < alert_threshold:
                    alerts.append(Alert(sensor_id=sensor_id, step_ahead=step, predicted_mph=speed))
                    break
        return PredictionResponse(
            speeds=selected_mph,
            sensor_ids=selected,
            latency_ms=latency_ms,
            model_version=model_version,
            gate_mean=gate_mean,
            alert_threshold_mph=alert_threshold,
            alerts=alerts,
        )

    return app


def app_from_env() -> FastAPI:
    return create_app(os.environ["URBANFLOW_CHECKPOINT"])
