"""Per-sensor direct ridge forecasts from recent, spatial, and clock features."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .data import DAY_STEPS, FORECAST_STEPS, TrafficDataset, distance_graph


@dataclass
class SeasonalRidge:
    """Coefficients and training profiles for one seasonal autoregression."""

    history_steps: int
    spatial_mode: str
    sensor_indices: np.ndarray
    clock_profile: np.ndarray
    neighbor_weights: np.ndarray
    closest: np.ndarray
    location: np.ndarray
    scale: np.ndarray
    coefficients: np.ndarray
    intercept: np.ndarray


def weekdays(dates):
    """Return zero-based weekdays from ISO date strings."""
    return (np.asarray(dates, dtype="datetime64[D]").astype(np.int64) + 3) % 7


def _seasonal_profiles(speeds, day_types):
    """Smooth neighboring clock slots, then shrink weekday means toward all weekdays."""
    weights = np.array([1, 2, 3, 4, 5, 4, 3, 2, 1], dtype=np.float32)
    weights /= weights.sum()
    smooth = sum(
        weight * np.roll(speeds, i - len(weights) // 2, axis=1)
        for i, weight in enumerate(weights)
    )
    typical = smooth.mean(axis=0)
    profiles = np.stack(
        [(smooth[day_types == day].sum(axis=0) + 6 * typical) / (np.count_nonzero(day_types == day) + 6)
         for day in range(5)]
    )
    return profiles.astype(np.float32)


def _spatial_parameters(distances):
    weights = distance_graph(distances)
    totals = weights.sum(axis=1, keepdims=True)
    np.divide(weights, totals, out=weights, where=totals > 0)
    nearest_distances = distances.copy()
    np.fill_diagonal(nearest_distances, np.inf)
    return weights, np.argsort(nearest_distances, axis=1, kind="stable")[:, :4]


def _features(dataset, split, model, omitted_profiles=None):
    if not np.array_equal(dataset.sensor_indices, model.sensor_indices):
        raise ValueError("Dataset sensor order does not match the model.")
    windows = dataset.splits[split]
    anchor = windows.starts
    day_type = weekdays(dataset.day_dates)[windows.days]
    history_idx, expected_steps = _clock_indices(anchor, model.history_steps)
    history = dataset.speeds[windows.days[:, None], history_idx]
    if omitted_profiles is None:
        typical_history = model.clock_profile[day_type[:, None], history_idx]
        expected = model.clock_profile[day_type[:, None], expected_steps]
    else:
        train_days = np.searchsorted(np.unique(windows.days), windows.days)[:, None]
        typical_history = omitted_profiles[train_days, day_type[:, None], history_idx]
        expected = omitted_profiles[train_days, day_type[:, None], expected_steps]
    return _design_features(history, anchor, day_type, model, typical_history, expected)


def _clock_indices(anchor, history_steps):
    history_idx = np.maximum(anchor[:, None] + np.arange(1 - history_steps, 1), 0)
    expected_steps = np.minimum(anchor[:, None] + np.array([0, 3, 6, 12]), DAY_STEPS - 1)
    return history_idx, expected_steps


def _design_features(history, anchor, day_type, model, typical_history, expected):
    last = history[:, -1]
    anomalies = history - typical_history
    phase = 2.0 * np.pi * anchor / DAY_STEPS
    clock = np.column_stack([function(i * phase) for i in range(1, 7) for function in (np.sin, np.cos)])
    lag_steps = [1, 2, 3, 5, 8, 12]
    lag_steps += [step for step in (18, 24, 36) if step <= model.history_steps]
    local_lags = history[:, -np.array(lag_steps)]
    local_anomalies = anomalies[:, -np.array(lag_steps)]
    blocks = np.array([history[:, -size:].mean(axis=1) for size in (3, 6, 12)])
    variability = np.array([history[:, -size:].std(axis=1) for size in (3, 6, 12)])
    weighted = history[:, -np.array([1, 2, 3, 6, 12])] @ model.neighbor_weights.T
    weighted_anomaly = anomalies[:, -np.array([1, 3, 6, 12])] @ model.neighbor_weights.T
    regional = history[:, -np.array([1, 3, 6, 12])].sum(axis=2)
    spatial_snapshot = history[:, -np.array([1, 3, 6, 12])]
    weekday_effects = np.eye(5, dtype=np.float32)[day_type, 1:]
    design = []
    for sensor in range(last.shape[1]):
        level = last[:, sensor]
        local = local_lags[:, :, sensor]
        shock = (local[:, 0] - local[:, 2]) / 10
        slow = np.clip((55 - level) / 20, 0, 2.3)
        severe = np.clip((45 - level) / 20, 0, 2.0)
        below_typical = np.clip((expected[:, 0, sensor] - level) / 10, -1, 4)
        clock_subset = clock[:, :8]
        features = [
            clock,
            weekday_effects,
            level[:, None],
            local,
            local_anomalies[:, :, sensor],
            blocks[:, :, sensor].T,
            variability[:, :, sensor].T,
            expected[:, :, sensor],
            np.column_stack([shock, slow, severe, below_typical, slow**2, shock * slow]),
            clock_subset * slow[:, None],
            clock_subset * below_typical[:, None],
            clock_subset * shock[:, None],
            clock_subset * weekday_effects[:, :1],
        ]
        if model.spatial_mode != "local":
            count = last.shape[1] - 1
            other_mean = (regional - spatial_snapshot[:, :, sensor]) / count
            features.extend([
                other_mean,
                (other_mean[:, 0] - level)[:, None] * severe[:, None],
                weighted[:, :, sensor],
                weighted_anomaly[:, :, sensor],
            ])
        if model.spatial_mode == "neighbors":
            nearest = model.closest[sensor]
            nearest_speed = spatial_snapshot[:, :, nearest]
            nearest_outliers = nearest_speed[:, 0] - level[:, None]
            features.extend([
                nearest_speed.reshape(len(level), -1),
                np.minimum(nearest_outliers, 0),
                np.maximum(nearest_outliers, 0),
                nearest_outliers * slow[:, None],
            ])
        if model.spatial_mode == "network":
            other_sites = np.arange(last.shape[1]) != sensor
            nearest_speed = spatial_snapshot[:, ::2, other_sites]
            features.append(nearest_speed.reshape(len(level), -1))
        design.append(np.ascontiguousarray(np.column_stack(features), dtype=np.float32))
    return design, last


def fit_candidates(dataset: TrafficDataset, history_steps, spatial_mode, penalties):
    """Fit all candidate regularization strengths using chronological train days."""
    if history_steps not in (12, 24, 36):
        raise ValueError("history_steps must be 12, 24, or 36.")
    if spatial_mode not in {"local", "regional", "neighbors", "network"}:
        raise ValueError(f"Unsupported spatial mode {spatial_mode!r}.")
    training_days = np.unique(dataset.splits["train"].days)
    training_speeds = dataset.speeds[training_days]
    training_weekdays = weekdays(dataset.day_dates)[training_days]
    omitted = np.stack(
        [_seasonal_profiles(training_speeds[training_days != day], training_weekdays[training_days != day])
         for day in training_days]
    )
    typical = _seasonal_profiles(training_speeds, training_weekdays)
    weights, closest = _spatial_parameters(dataset.distances)
    model_args = (history_steps, spatial_mode, dataset.sensor_indices.copy(), typical, weights, closest)
    template = SeasonalRidge(*model_args, None, None, None, None)
    train_features, train_last = _features(dataset, "train", template, omitted)
    validation_features, validation_last = _features(dataset, "val", template)
    train = dataset.splits["train"].y * dataset.std + dataset.mean
    target = (train - train_last[:, None, :]).transpose(2, 0, 1)
    validation = dataset.splits["val"].y * dataset.std + dataset.mean

    locations = np.stack([features.mean(axis=0) for features in train_features])
    scales = np.maximum(np.stack([features.std(axis=0) for features in train_features]), 0.01)
    intercepts = target.mean(axis=1)
    centered = target - intercepts[:, None, :]
    matrices = []
    products = []
    for sensor, features in enumerate(train_features):
        standardized = ((features - locations[sensor]) / scales[sensor]).astype(np.float64)
        matrices.append(np.dot(standardized.T, standardized) / len(features))
        products.append(np.dot(standardized.T, centered[sensor]) / len(features))
    matrices = np.stack(matrices)
    products = np.stack(products)
    if not np.isfinite(matrices).all() or not np.isfinite(products).all():
        raise ValueError("Training features yielded nonfinite ridge products.")
    diagonal = np.eye(matrices.shape[-1])

    candidates = []
    for penalty in penalties:
        coefs = np.linalg.solve(matrices + penalty * diagonal, products).astype(np.float32)
        candidate = SeasonalRidge(*model_args, locations, scales, coefs, intercepts)
        forecast = _predict_features(candidate, validation_features, validation_last)
        rmse = float(np.sqrt(np.mean((forecast - validation) ** 2, dtype=np.float64)))
        candidates.append((penalty, rmse, candidate, forecast))
    return candidates


def _predict_features(model, features, last):
    residuals = [
        np.dot(((design - model.location[sensor]) / model.scale[sensor]).astype(np.float64), model.coefficients[sensor])
        + model.intercept[sensor]
        for sensor, design in enumerate(features)
    ]
    prediction = np.stack(residuals, axis=2) + last[:, None, :]
    if not np.isfinite(prediction).all():
        raise ValueError("The model produced nonfinite speeds.")
    return np.clip(prediction, 0.0, 90.0).astype(np.float32)


def predict_statistical(model: SeasonalRidge, dataset: TrafficDataset, split: str):
    """Predict from history at each issue time and the training-only clock profile."""
    return _predict_features(model, *_features(dataset, split, model))


def predict_statistical_window(model: SeasonalRidge, history_mph, weekday: int, origin_step: int):
    """Predict [12, sensors] in mph for one window in the checkpoint's sensor order.

    Weekdays use Monday=0 through Friday=4. The origin is the five-minute clock
    slot of the last measured speed. Supply history from oldest to newest.
    """
    history = np.asarray(history_mph, dtype=np.float32)
    shape = (model.history_steps, len(model.sensor_indices))
    if history.shape != shape or not np.isfinite(history).all() or np.any((history < 0) | (history > 90)):
        raise ValueError(f"History must contain finite speeds from 0 to 90 mph with shape {shape}.")
    if not isinstance(weekday, (int, np.integer)) or not 0 <= weekday < 5:
        raise ValueError("weekday must be Monday=0 through Friday=4.")
    if not isinstance(origin_step, (int, np.integer)) or not 11 <= origin_step < DAY_STEPS - FORECAST_STEPS:
        raise ValueError("The origin must contain at least one hour of measured history and have 12 future clock slots.")

    anchor = np.array([origin_step])
    day_type = np.array([weekday])
    history_idx, expected_steps = _clock_indices(anchor, model.history_steps)
    profile = model.clock_profile[weekday]
    design = _design_features(history[None], anchor, day_type, model, profile[history_idx], profile[expected_steps])
    return _predict_features(model, *design)[0]


def save_statistical(model: SeasonalRidge, path):
    """Save the numeric parameters without pickling Python objects."""
    path = Path(path)
    temporary = path.with_suffix(".tmp.npz")
    np.savez_compressed(temporary, **vars(model))
    temporary.replace(path)


def load_statistical(path):
    """Load numeric parameters for inference on the existing sensor order."""
    with np.load(path, allow_pickle=False) as artifact:
        parameters = dict(artifact.items())
    parameters["history_steps"] = int(parameters["history_steps"])
    parameters["spatial_mode"] = str(parameters["spatial_mode"])
    return SeasonalRidge(**parameters)
