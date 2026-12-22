"""Speed, traffic regime, and alert metrics for direct multi-step forecasts."""

from time import perf_counter_ns

import numpy as np


FREE_FLOW = 0
STABLE_CONGESTION = 1
ONSET = 2
EXIT = 3
UNCLASSIFIED = 4
REGIME_NAMES = (
    "free_flow",
    "stable_congestion",
    "onset",
    "exit",
    "unclassified",
)


def _as_speeds(values, name):
    values = np.asarray(values, dtype=np.float32)
    if values.ndim != 3 or 0 in values.shape or not np.isfinite(values).all():
        raise ValueError(f"{name} must be a finite, nonempty [windows, steps, sensors] array")
    return values


def _segments(days, window_starts, n_windows):
    day_ids = np.asarray(days, dtype=str)
    if day_ids.shape != (n_windows,):
        raise ValueError("days must contain one day ID per window")
    starts = None if window_starts is None else np.asarray(window_starts)
    if starts is not None:
        if starts.shape != day_ids.shape or not np.issubdtype(starts.dtype, np.integer):
            raise ValueError("window_starts must contain one integer time step per window")

    for day in dict.fromkeys(day_ids):
        indices = np.flatnonzero(day_ids == day)
        if starts is None:
            yield day, indices
            continue
        indices = indices[np.argsort(starts[indices], kind="stable")]
        gaps = np.diff(starts[indices].astype(np.int64))
        if (gaps == 0).any():
            raise ValueError(f"duplicate window start in day {day}")
        for segment in np.split(indices, np.flatnonzero(gaps != 1) + 1):
            yield day, segment


def _regime_trace(speeds, threshold, min_duration):
    """Labels for a contiguous [time, sensors] trace with no day boundary."""
    congested = speeds < threshold
    labels = np.full(congested.shape, UNCLASSIFIED, dtype=np.uint8)
    for sensor, series in enumerate(congested.T):
        boundaries = np.r_[0, np.flatnonzero(series[1:] != series[:-1]) + 1, len(series)]
        sustained_starts = boundaries[:-1][np.diff(boundaries) >= min_duration]
        if sustained_starts.size == 0:
            continue

        first = sustained_starts[0]
        state = series[first]
        labels[first:, sensor] = STABLE_CONGESTION if state else FREE_FLOW
        for start in sustained_starts[1:]:
            if series[start] == state:
                continue
            state = series[start]
            labels[start:, sensor] = STABLE_CONGESTION if state else FREE_FLOW
            labels[start : start + min_duration, sensor] = ONSET if state else EXIT
    return labels


def _regime_windows(targets, history, segments, threshold, min_duration):
    labels = np.empty(targets.shape, dtype=np.uint8)
    horizon_offsets = np.arange(targets.shape[1])
    history_steps = history.shape[1]
    for _, indices in segments:
        # Each observed clock step appears once in this trace. The final window
        # contributes the target tail unavailable as another window's first step.
        trace = np.concatenate(
            (history[indices[0]], targets[indices[:-1], 0], targets[indices[-1]])
        )
        trace_labels = _regime_trace(trace, threshold, min_duration)
        positions = history_steps + np.arange(len(indices))[:, None] + horizon_offsets
        labels[indices] = trace_labels[positions]
    return labels


def _validate_regime_definition(threshold, min_duration):
    if not np.isfinite(threshold) or threshold <= 0:
        raise ValueError("threshold must be positive and finite")
    if not isinstance(min_duration, (int, np.integer)) or min_duration < 1:
        raise ValueError("min_duration must be a positive integer number of steps")


def _validate_regime_inputs(targets, history, threshold, min_duration):
    if targets.shape[0] != history.shape[0] or targets.shape[2] != history.shape[2]:
        raise ValueError("targets and history must have identical windows and sensor axes")
    _validate_regime_definition(threshold, min_duration)


def traffic_regimes(
    targets, history, days, *, threshold=40.0, min_duration=2, window_starts=None
):
    """Return uint8 target labels in [windows, horizons, sensors] order.

    A state change starts at the first point of a run of at least min_duration
    points on the other side of the speed threshold. The first min_duration
    points of a confirmed change are onset/exit and later points are stable
    congestion/free flow. Brief reversals keep the prior confirmed state.
    Before the first sustained state the trace is unclassified. Observed future
    points confirm labels for offline scoring and training targets.

    Windows must overlap by one step within each day unless integer within-day
    window_starts are supplied. Gaps and day boundaries reset the regime trace.
    """
    targets = _as_speeds(targets, "targets")
    history = _as_speeds(history, "history")
    _validate_regime_inputs(targets, history, threshold, min_duration)
    segments = _segments(days, window_starts, targets.shape[0])
    return _regime_windows(targets, history, segments, threshold, min_duration)


def _speed_scores(errors, targets, mape_min_speed):
    if not errors.size:
        return {"count": 0, "mae_mph": None, "rmse_mph": None, "mape_pct": None, "mape_count": 0}

    absolute_targets = np.abs(targets)
    mape_mask = absolute_targets >= mape_min_speed
    mape_count = int(mape_mask.sum())
    percentage_error = None
    if mape_count:
        percentage_error = 100 * float(
            np.mean(np.abs(errors[mape_mask]) / absolute_targets[mape_mask], dtype=np.float64)
        )
    return {
        "count": int(errors.size),
        "mae_mph": float(np.mean(np.abs(errors), dtype=np.float64)),
        "rmse_mph": float(np.sqrt(np.mean(np.square(errors), dtype=np.float64))),
        "mape_pct": percentage_error,
        "mape_count": mape_count,
    }


def _onsets(labels):
    onset = labels == ONSET
    previous_onset = np.r_[False, onset[:-1]]
    return np.flatnonzero(onset & ~previous_onset)


def _matched_offsets(observed, predicted, tolerance):
    """Match events in order, maximizing matches then minimizing absolute error."""
    if not observed.size or not predicted.size:
        return []
    n_observed = len(observed)
    n_predicted = len(predicted)
    counts = np.zeros((n_observed + 1, n_predicted + 1), dtype=np.int32)
    costs = np.zeros_like(counts)
    actions = np.zeros_like(counts, dtype=np.uint8)
    for i, actual in enumerate(observed, 1):
        for j, forecast in enumerate(predicted, 1):
            options = [
                (counts[i - 1, j], -costs[i - 1, j], 1),
                (counts[i, j - 1], -costs[i, j - 1], 2),
            ]
            distance = abs(forecast - actual)
            if distance <= tolerance:
                options.append((counts[i - 1, j - 1] + 1, -costs[i - 1, j - 1] - distance, 3))
            count, negative_cost, action = max(options)
            counts[i, j] = count
            costs[i, j] = -negative_cost
            actions[i, j] = action

    offsets = []
    i, j = n_observed, n_predicted
    while i and j:
        action = actions[i, j]
        if action == 3:
            offsets.append(int(predicted[j - 1] - observed[i - 1]))
        if action in (1, 3):
            i -= 1
        if action in (2, 3):
            j -= 1
    return offsets


def _transition_scores(
    predictions,
    targets,
    segments,
    horizon,
    threshold,
    alert_threshold,
    min_duration,
    event_tolerance,
    step_minutes,
):
    observed_count = 0
    predicted_count = 0
    offsets = []
    for _, indices in segments:
        # At a fixed horizon each issue produces one prediction for a distinct
        # target minute. Both traces start and stop at their common coverage.
        observed_trace = _regime_trace(targets[indices, horizon - 1], threshold, min_duration)
        predicted_trace = _regime_trace(
            predictions[indices, horizon - 1], alert_threshold, min_duration
        )
        for observed_labels, predicted_labels in zip(observed_trace.T, predicted_trace.T):
            observed_onsets = _onsets(observed_labels)
            predicted_onsets = _onsets(predicted_labels)
            observed_count += len(observed_onsets)
            predicted_count += len(predicted_onsets)
            offsets.extend(_matched_offsets(observed_onsets, predicted_onsets, event_tolerance))

    matches = len(offsets)
    forecast_errors = np.asarray(offsets) * step_minutes
    # A predicted transition at target t is actionable when its final
    # confirmation point, target t + min_duration - 1, is first issued.
    alert_delays = forecast_errors + (min_duration - 1 - horizon) * step_minutes
    advance_count = int((alert_delays < 0).sum())
    all_events = observed_count + predicted_count
    return {
        "observed_onsets": observed_count,
        "predicted_onsets": predicted_count,
        "matched_onsets": matches,
        "false_positives": predicted_count - matches,
        "false_negatives": observed_count - matches,
        "precision": matches / predicted_count if predicted_count else None,
        "recall": matches / observed_count if observed_count else None,
        "f1": 2 * matches / all_events if all_events else None,
        "advance_true_positives": advance_count,
        "advance_precision": advance_count / predicted_count if predicted_count else None,
        "advance_recall": advance_count / observed_count if observed_count else None,
        "mean_onset_error_minutes": float(forecast_errors.mean()) if matches else None,
        "mae_onset_minutes": float(np.abs(forecast_errors).mean()) if matches else None,
        "median_alert_delay_minutes": float(np.median(alert_delays)) if matches else None,
        "mean_alert_delay_minutes": float(alert_delays.mean()) if matches else None,
    }


def _gate_scores(gates, labels):
    gates = np.asarray(gates, dtype=np.float32)
    if gates.shape == (labels.shape[0], labels.shape[2]):
        gates = np.broadcast_to(gates[:, None, :], labels.shape)
    if gates.shape != labels.shape or not np.isfinite(gates).all():
        raise ValueError("gates must be finite with shape [windows, sensors] or match targets")
    if (gates < 0).any() or (gates > 1).any():
        raise ValueError("gates must be in [0, 1]")

    stats = {}
    for code, name in enumerate(REGIME_NAMES):
        values = gates[labels == code]
        quartiles = np.percentile(values, [25, 50, 75]).tolist() if values.size else [None] * 3
        stats[name] = {
            "count": int(values.size),
            "mean": float(values.mean(dtype=np.float64)) if values.size else None,
            "std": float(values.std(dtype=np.float64)) if values.size else None,
            "p25": quartiles[0],
            "median": quartiles[1],
            "p75": quartiles[2],
        }
    return stats


def _valid_horizons(horizons, max_horizon):
    horizons = tuple(dict.fromkeys(horizons))
    if any(not isinstance(h, (int, np.integer)) or not 1 <= h <= max_horizon for h in horizons):
        raise ValueError("horizons must be valid one-based step indices")
    return horizons


def evaluate_alerts(
    predictions,
    targets,
    days,
    *,
    horizons=(3, 6, 12),
    threshold=40.0,
    alert_threshold=None,
    min_duration=2,
    event_tolerance=3,
    step_minutes=5,
    window_starts=None,
):
    """Calculate event metrics alone, for validation-time alert threshold calibration."""
    predictions = _as_speeds(predictions, "predictions")
    targets = _as_speeds(targets, "targets")
    if predictions.shape != targets.shape:
        raise ValueError("predictions and targets must have the same shape")
    alert_threshold = threshold if alert_threshold is None else alert_threshold
    _validate_regime_definition(threshold, min_duration)
    if not np.isfinite(alert_threshold) or alert_threshold <= 0:
        raise ValueError("alert_threshold must be positive and finite")
    if not np.isfinite(step_minutes) or step_minutes <= 0:
        raise ValueError("step_minutes must be positive and finite")
    if not isinstance(event_tolerance, (int, np.integer)) or event_tolerance < 0:
        raise ValueError("event_tolerance must be a nonnegative integer number of steps")
    horizons = _valid_horizons(horizons, targets.shape[1])
    segments = list(_segments(days, window_starts, targets.shape[0]))
    return {
        str(h): _transition_scores(
            predictions,
            targets,
            segments,
            h,
            threshold,
            alert_threshold,
            min_duration,
            event_tolerance,
            step_minutes,
        )
        for h in horizons
    }


def evaluate(
    predictions,
    targets,
    history,
    days,
    *,
    horizons=(3, 6, 12),
    threshold=40.0,
    alert_threshold=None,
    min_duration=2,
    mape_min_speed=1.0,
    event_tolerance=3,
    step_minutes=5,
    window_starts=None,
    gates=None,
):
    """Evaluate mph arrays [windows, steps, sensors] and return JSON-safe metrics.

    MAPE omits points with |observed mph| below mape_min_speed. Other metrics
    retain them. Reported forecast scores pool all windows and their specified
    horizons. Day-level comparisons treat overlapping windows within a day
    as one block.

    Onset metrics run independently at each requested horizon, so overlapping
    forecast windows cannot count a sensor/target time twice at the same lead.
    The observed and predicted traces must each establish their first state
    within the scoring interval. Events match within the same sensor, day and
    contiguous coverage using event_tolerance steps on either side. Negative
    alert delay means the confirmation was available before the observed onset.
    Advance precision and recall count only matched alerts confirmed strictly
    before onset, with the same denominators as ordinary precision and recall.
    Set alert_threshold using validation only, with threshold fixed for truth.
    """
    predictions = _as_speeds(predictions, "predictions")
    targets = _as_speeds(targets, "targets")
    history = _as_speeds(history, "history")
    if predictions.shape != targets.shape:
        raise ValueError("predictions and targets must have the same shape")
    _validate_regime_inputs(targets, history, threshold, min_duration)
    if not np.isfinite(mape_min_speed) or mape_min_speed <= 0:
        raise ValueError("mape_min_speed must be positive and finite")
    horizons = _valid_horizons(horizons, targets.shape[1])
    alert_threshold = threshold if alert_threshold is None else alert_threshold
    transitions = evaluate_alerts(
        predictions,
        targets,
        days,
        horizons=horizons,
        threshold=threshold,
        alert_threshold=alert_threshold,
        min_duration=min_duration,
        event_tolerance=event_tolerance,
        step_minutes=step_minutes,
        window_starts=window_starts,
    )
    segments = list(_segments(days, window_starts, targets.shape[0]))
    day_ids = np.asarray(days, dtype=str)
    errors = predictions - targets
    labels = _regime_windows(targets, history, segments, threshold, min_duration)
    metrics = {
        "settings": {
            "truth_threshold_mph": float(threshold),
            "alert_threshold_mph": float(alert_threshold),
            "minimum_duration_steps": int(min_duration),
            "mape_minimum_absolute_speed_mph": float(mape_min_speed),
            "event_tolerance_steps": int(event_tolerance),
            "step_minutes": float(step_minutes),
        },
        "overall": _speed_scores(errors, targets, mape_min_speed),
        "horizons": {
            str(h): _speed_scores(errors[:, h - 1], targets[:, h - 1], mape_min_speed)
            for h in horizons
        },
        "per_sensor": [
            _speed_scores(errors[..., sensor], targets[..., sensor], mape_min_speed)
            for sensor in range(targets.shape[2])
        ],
        "per_day": {},
        "regimes": {},
        "transitions": transitions,
    }
    for day in dict.fromkeys(day_ids):
        mask = day_ids == day
        metrics["per_day"][str(day)] = _speed_scores(errors[mask], targets[mask], mape_min_speed)
    for code, name in enumerate(REGIME_NAMES):
        mask = labels == code
        metrics["regimes"][name] = _speed_scores(errors[mask], targets[mask], mape_min_speed)
    if gates is not None:
        metrics["gates_by_regime"] = _gate_scores(gates, labels)
    return metrics


def _mean_std(values):
    values = np.array([value for value in values if value is not None], dtype=np.float64)
    return {
        "mean": float(values.mean()) if values.size else None,
        "std": float(values.std(ddof=1)) if values.size > 1 else None,
        "n_seeds": int(values.size),
    }


def _summarize_rows(rows):
    columns = dict.fromkeys(column for row in rows for column in row)
    return {column: _mean_std(row.get(column) for row in rows) for column in columns}


def summarize_runs(seed_to_evaluations):
    """Return mean and across-seed sample SD for overall, horizon and regime scores."""
    evaluations = list(seed_to_evaluations.values())
    if not evaluations:
        raise ValueError("summarize_runs requires at least one seed")
    summary = {"overall": _summarize_rows([item["overall"] for item in evaluations])}
    for section in ("horizons", "regimes", "transitions"):
        summary[section] = {
            key: _summarize_rows([item[section][key] for item in evaluations])
            for key in evaluations[0][section]
        }
    return summary


def paired_daily_differences(
    reference_by_seed, candidate_by_seed, *, bootstrap_samples=2_000, random_seed=0
):
    """Pair model MAE by the same day and seed, then bootstrap day blocks.

    Positive reference-minus-candidate differences favor the candidate. Each
    resampled day carries all matched seeds, so overlapping windows and seeds
    are not treated as extra independent days. A one-day pilot has no interval.
    """
    if not reference_by_seed or set(reference_by_seed) != set(candidate_by_seed):
        raise ValueError("paired results require identical, nonempty seed sets")
    if not isinstance(bootstrap_samples, (int, np.integer)) or bootstrap_samples < 1:
        raise ValueError("bootstrap_samples must be a positive integer")
    by_seed_day = {}
    days = list(next(iter(reference_by_seed.values()))["per_day"])
    if not days:
        raise ValueError("paired results require at least one test day")
    day_set = set(days)
    for seed, reference in reference_by_seed.items():
        reference = reference["per_day"]
        candidate = candidate_by_seed[seed]["per_day"]
        if set(reference) != day_set or set(candidate) != day_set:
            raise ValueError("paired results require identical test days for every seed")
        for day in days:
            if reference[day]["count"] != candidate[day]["count"]:
                raise ValueError(f"different numbers of scored forecasts for day {day}")
        by_seed_day[str(seed)] = {
            day: reference[day]["mae_mph"] - candidate[day]["mae_mph"] for day in days
        }

    day_seed_values = np.asarray([list(delta.values()) for delta in by_seed_day.values()])
    day_means = day_seed_values.mean(axis=0)
    interval = None
    if len(days) > 1:
        random = np.random.default_rng(random_seed)
        indices = random.integers(0, len(days), size=(bootstrap_samples, len(days)))
        interval = np.percentile(day_means[indices].mean(axis=1), [2.5, 97.5]).tolist()
    return {
        "by_seed_day_mae_delta_mph": by_seed_day,
        "by_seed_mean_mae_delta_mph": {
            seed: float(mean) for seed, mean in zip(by_seed_day, day_seed_values.mean(axis=1))
        },
        "by_day_mean_mae_delta_mph": dict(zip(days, day_means.tolist())),
        "mean_mae_delta_mph": float(day_means.mean()),
        "day_bootstrap_95_interval_mph": interval,
        "days_candidate_better": int((day_means > 0).sum()),
        "n_test_days": len(days),
        "n_seeds": len(by_seed_day),
    }


def benchmark_latency(predict_one, *, warmup=20, repetitions=100):
    """Measure a synchronous CPU forward call for one preallocated window."""
    if not isinstance(warmup, (int, np.integer)) or warmup < 0:
        raise ValueError("warmup must be a nonnegative integer")
    if not isinstance(repetitions, (int, np.integer)) or repetitions < 1:
        raise ValueError("repetitions must be a positive integer")
    for _ in range(warmup):
        predict_one()
    times_ms = np.empty(repetitions)
    for i in range(repetitions):
        start = perf_counter_ns()
        predict_one()
        times_ms[i] = (perf_counter_ns() - start) / 1_000_000
    return {
        "median_ms": float(np.median(times_ms)),
        "p95_ms": float(np.percentile(times_ms, 95)),
        "warmup": int(warmup),
        "repetitions": int(repetitions),
    }
