"""Calendar-aware residual forecasts for a fixed network of speed sensors."""

from datetime import date

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from .data import DAY_SPLITS, DAY_STEPS, FORECAST_STEPS


def daily_profile(dataset):
    """Smooth the mean standardized speed at each clock slot on training days."""
    start, stop = DAY_SPLITS["train"]
    train = (dataset.speeds[start:stop] - dataset.mean) / dataset.std
    profile = train.mean(axis=0)
    weights = (1, 2, 3, 2, 1)
    return sum(weight * np.roll(profile, shift, axis=0) for shift, weight in zip(range(-2, 3), weights)) / 9


def window_inputs(dataset, split, history_steps):
    """Retain the benchmark's issuances and use only the available same-day history."""
    window = dataset.splits[split]
    offsets = np.arange(1 - history_steps, 1)
    slots = np.maximum(window.starts[:, None] + offsets, 0)
    history = (dataset.speeds[window.days[:, None], slots] - dataset.mean) / dataset.std
    weekdays = np.array([date.fromisoformat(day).weekday() for day in dataset.day_dates])
    return history, window.starts, weekdays[window.days]


def features(history, starts, weekdays, adjacency, profile):
    """Combine local, adjacent and regional histories with optional known calendar inputs."""
    local = history.transpose(0, 2, 1)
    count, nodes, _ = local.shape
    nearby = np.einsum("ij,bjt->bit", adjacency, local, optimize=False)
    regional = (local.sum(axis=1, keepdims=True) - local) / (nodes - 1)
    parts = [local, nearby, regional]
    if profile is not None:
        phase = (2 * np.pi / DAY_STEPS) * starts[:, None] * np.arange(1, 5)
        weekday = np.eye(7, dtype=np.float32)[weekdays]
        clock = np.concatenate((np.sin(phase), np.cos(phase), weekday), axis=1)
        next_slots = (starts[:, None] + np.arange(FORECAST_STEPS + 1)) % DAY_STEPS
        expected = profile[next_slots].transpose(0, 2, 1)
        parts.extend((np.broadcast_to(clock[:, None], (count, nodes, clock.shape[-1])), expected))
    return np.ascontiguousarray(np.concatenate(parts, axis=-1), dtype=np.float32)


class ContextForecaster(nn.Module):
    """Predict a speed change from the last observed value at each sensor."""

    def __init__(self, nodes, input_width, hidden=64):
        super().__init__()
        self.sensor = nn.Parameter(torch.zeros(nodes, 8))
        self.input = nn.Linear(input_width + 8, hidden)
        self.block = nn.Sequential(nn.LayerNorm(hidden), nn.Linear(hidden, hidden), nn.GELU())
        self.head = nn.Linear(hidden, FORECAST_STEPS)
        nn.init.normal_(self.head.weight, std=0.01)
        nn.init.zeros_(self.head.bias)

    def forward(self, inputs, last_speed):
        sensor = self.sensor.unsqueeze(0).expand(inputs.shape[0], -1, -1)
        hidden = F.gelu(self.input(torch.cat((inputs, sensor), dim=-1)))
        changes = self.head(hidden + self.block(hidden)).transpose(1, 2)
        return last_speed[:, None] + changes


def predict(models, history, starts, weekdays, adjacency, profile, *, batch_size=256):
    """Predict standardized speeds with one trained model per seed."""
    inputs = torch.from_numpy(features(history, starts, weekdays, adjacency, profile))
    last = torch.from_numpy(np.ascontiguousarray(history[:, -1]))
    forecasts = []
    with torch.inference_mode():
        for batch, anchors in zip(inputs.split(batch_size), last.split(batch_size), strict=True):
            forecasts.append(torch.stack([model(batch, anchors) for model in models]).mean(dim=0).numpy())
    return np.concatenate(forecasts)


def restore_models(checkpoint):
    """Restore the validation-selected ensemble from a loaded checkpoint."""
    models = []
    for state in checkpoint["states"]:
        model = ContextForecaster(len(checkpoint["sensor_indices"]), checkpoint["input_width"], checkpoint["hidden"])
        model.load_state_dict(state)
        models.append(model.eval())
    return models


def load_checkpoint(path):
    """Load the ensemble and its training-only clock profile."""
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    return checkpoint, restore_models(checkpoint)


def forecast_checkpoint(checkpoint, models, history_mph, starts, weekdays):
    """Run the exported models on ordered input windows in mph and return mph."""
    history = np.asarray(history_mph, dtype=np.float32)
    mean, std = checkpoint["mean"].numpy(), checkpoint["std"].numpy()
    if history.ndim != 3 or history.shape[1:] != (checkpoint["history_steps"], len(mean)):
        raise ValueError("The history length or ordered sensor count does not match the checkpoint.")
    starts, weekdays = np.asarray(starts), np.asarray(weekdays)
    if starts.shape != (len(history),) or weekdays.shape != (len(history),):
        raise ValueError("Supply one issue clock slot and weekday per history window.")
    if not np.issubdtype(starts.dtype, np.integer) or np.any((starts < 0) | (starts >= DAY_STEPS)):
        raise ValueError("Issue clock slots must be integers between 0 and 287.")
    if not np.issubdtype(weekdays.dtype, np.integer) or np.any((weekdays < 0) | (weekdays > 6)):
        raise ValueError("Weekdays must be integers between 0 (Monday) and 6 (Sunday).")
    profile = checkpoint["profile"]
    forecast = predict(
        models, (history - mean) / std, starts, weekdays, checkpoint["adjacency"].numpy(),
        profile.numpy() if profile is not None else None,
    )
    return forecast * std + mean
