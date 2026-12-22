"""PeMSD7-M data, leakage-free forecast windows, and graph controls."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np


HISTORY_STEPS = 12
FORECAST_STEPS = 12
DAY_STEPS = 288
DAY_SPLITS = {"train": (0, 26), "val": (26, 35), "test": (35, 44)}
SENSOR_COUNT = 228
CORRIDOR_INDICES = (
    0, 1, 4, 7, 8, 11, 15, 108, 109, 114, 115, 118, 120,
    123, 124, 126, 127, 129, 130, 132, 133, 136, 139, 144, 147, 216,
)
GRAPH_SEEDS = (0, 1, 2, 3, 4)
SPEED_FILE = "PeMSD7_V_228.csv"
DISTANCE_FILE = "PeMSD7_W_228.csv"
STATIONS_FILE = "PeMSD7_M_Station_Info_228.csv"
UPSTREAM_COMMIT = "4ab75ab69af354d6a0ab86aefa082d389b187127"
DATA_SOURCE = f"https://github.com/VeritasYin/STGCN_IJCAI-18/tree/{UPSTREAM_COMMIT}/dataset"


@dataclass(frozen=True)
class Sensor:
    source_index: int
    station_id: int
    freeway: str
    direction: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Windows:
    """Standardized input/target windows with their forecast origin and comparison."""

    x: np.ndarray
    y: np.ndarray
    days: np.ndarray
    starts: np.ndarray  # Last observed step in the day (0-based).
    seasonal: np.ndarray  # Target clock slots from the previous available day.


@dataclass(frozen=True)
class TrafficDataset:
    speeds: np.ndarray  # Day × clock step × sensor, in mph.
    distances: np.ndarray  # Sensor × sensor, in metres.
    sensor_indices: np.ndarray  # Source columns in model order.
    stations: tuple[Sensor, ...]
    day_dates: tuple[str, ...]
    mean: np.ndarray
    std: np.ndarray
    splits: dict[str, Windows]


def _read_stations(path: Path) -> dict[int, Sensor]:
    with path.open(newline="", encoding="utf-8-sig") as file:
        stations = {
            int(row[""]): Sensor(
                source_index=int(row[""]),
                station_id=int(row["ID"]),
                freeway=row["Fwy"],
                direction=row["Dir"],
                latitude=float(row["Latitude"]),
                longitude=float(row["Longitude"]),
            )
            for row in csv.DictReader(file)
        }
    if set(stations) != set(range(SENSOR_COUNT)):
        raise ValueError("Station metadata must contain all 228 source indices.")
    return stations


def _split_windows(standardized: np.ndarray, first: int, end: int) -> Windows:
    origins = np.arange(HISTORY_STEPS - 1, DAY_STEPS - FORECAST_STEPS)
    days = np.repeat(np.arange(first, end), len(origins))
    starts = np.tile(origins, end - first)
    history = starts[:, None] + np.arange(1 - HISTORY_STEPS, 1)
    targets = starts[:, None] + np.arange(1, FORECAST_STEPS + 1)
    seasonal = standardized[np.maximum(days - 1, 0)[:, None], targets]
    seasonal[days == 0] = np.nan
    return Windows(
        x=standardized[days[:, None], history],
        y=standardized[days[:, None], targets],
        days=days,
        starts=starts,
        seasonal=seasonal,
    )


def load_pemsd7(
    data_dir: str | Path,
    n_sensors: int = 26,
    sensor_indices: Sequence[int] | None = None,
) -> TrafficDataset:
    """Load the published 26-road corridor, all 228 roads, or explicit source indices."""
    if sensor_indices is None:
        if n_sensors not in (len(CORRIDOR_INDICES), SENSOR_COUNT):
            raise ValueError("Supply explicit sensor_indices for subsets other than 26 or 228.")
        sensor_indices = CORRIDOR_INDICES if n_sensors == 26 else range(SENSOR_COUNT)
    indices = np.asarray(sensor_indices)
    if (
        indices.ndim != 1
        or indices.size == 0
        or not np.issubdtype(indices.dtype, np.integer)
        or np.any(indices < 0)
        or np.any(indices >= SENSOR_COUNT)
        or len(np.unique(indices)) != len(indices)
    ):
        raise ValueError("Sensor indices must be unique integers in 0–227.")

    folder = Path(data_dir)
    speed_table = np.loadtxt(folder / SPEED_FILE, delimiter=",", dtype=np.float32)
    distance_table = np.loadtxt(folder / DISTANCE_FILE, delimiter=",", dtype=np.float32)
    dates = np.arange(np.datetime64("2012-05-01"), np.datetime64("2012-07-01"))
    day_dates = tuple(dates[np.is_busday(dates)].astype(str).tolist())
    if speed_table.shape != (len(day_dates) * DAY_STEPS, SENSOR_COUNT):
        raise ValueError(f"Unexpected PeMSD7-M speed shape {speed_table.shape}.")
    if distance_table.shape != (SENSOR_COUNT, SENSOR_COUNT):
        raise ValueError(f"Unexpected PeMSD7-M distance shape {distance_table.shape}.")
    speeds = np.ascontiguousarray(speed_table[:, indices].reshape(-1, DAY_STEPS, len(indices)))
    if not np.isfinite(speeds).all() or np.any(speeds < 0) or np.any(speeds > 90):
        raise ValueError("The selected sensors must have finite speeds in 0–90 mph.")
    stations = _read_stations(folder / STATIONS_FILE)
    train_first, train_end = DAY_SPLITS["train"]
    train = speeds[train_first:train_end]
    mean = train.mean(axis=(0, 1), dtype=np.float64).astype(np.float32)
    std = train.std(axis=(0, 1), dtype=np.float64).astype(np.float32)
    std[std == 0] = 1
    standardized = (speeds - mean) / std
    return TrafficDataset(
        speeds=speeds,
        distances=distance_table[np.ix_(indices, indices)],
        sensor_indices=indices,
        stations=tuple(stations[index] for index in indices),
        day_dates=day_dates,
        mean=mean,
        std=std,
        splits={name: _split_windows(standardized, *bounds) for name, bounds in DAY_SPLITS.items()},
    )


def distance_graph(distances: np.ndarray) -> np.ndarray:
    """Construct the raw undirected Gaussian graph without self-loops."""
    distances = np.asarray(distances, dtype=np.float64)
    if (
        distances.ndim != 2
        or distances.shape[0] != distances.shape[1]
        or not np.isfinite(distances).all()
        or np.any(distances < 0)
        or not np.allclose(distances, distances.T)
    ):
        raise ValueError("Distances must be a finite, nonnegative, symmetric matrix in metres.")
    weights = np.exp(-np.square(distances / 10_000) / 0.1)
    weights[weights < 0.5] = 0
    np.fill_diagonal(weights, 0)
    return weights.astype(np.float32)


def normalize_adjacency(adjacency: np.ndarray) -> np.ndarray:
    """Add unit self-loops and apply symmetric degree normalization."""
    augmented = np.array(adjacency, dtype=np.float32, copy=True)
    np.fill_diagonal(augmented, 1)
    inverse_root_degree = augmented.sum(axis=1) ** -0.5
    return augmented * inverse_root_degree[:, None] * inverse_root_degree[None, :]


def _symmetric_graph(n_sensors: int, edges: np.ndarray, weights: np.ndarray | float) -> np.ndarray:
    adjacency = np.zeros((n_sensors, n_sensors), dtype=np.float32)
    source, target = edges.T
    adjacency[source, target] = weights
    adjacency[target, source] = weights
    return adjacency


def _rewire_degree(edges: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Run double-edge swaps on a simple undirected graph, preserving each node's degree."""
    rewired = [tuple(edge) for edge in edges.tolist()]
    present = set(rewired)
    if len(rewired) < 2:
        return edges.copy()

    target_swaps = len(rewired) * 5
    successful = 0
    for edge_a, edge_b, reverse in rng.integers(
        low=(0, 0, 0), high=(len(rewired), len(rewired), 2), size=(target_swaps * 12, 3)
    ).tolist():
        a, b = rewired[edge_a]
        c, d = rewired[edge_b]
        if len({a, b, c, d}) < 4:
            continue
        if reverse:
            c, d = d, c
        left = (min(a, d), max(a, d))
        right = (min(c, b), max(c, b))
        if left in present or right in present:
            continue
        present.difference_update((rewired[edge_a], rewired[edge_b]))
        present.update((left, right))
        rewired[edge_a], rewired[edge_b] = left, right
        successful += 1
        if successful == target_swaps:
            break
    return np.asarray(rewired)


def raw_graph_controls(
    distances: np.ndarray, seeds: Sequence[int] = GRAPH_SEEDS
) -> dict[str, np.ndarray]:
    """Build density, degree, and weight controls before self-loop normalization.

    Random and random_weighted share edge support. Degree variants retain
    every sensor's original degree. All weighted controls retain the exact
    multiset of physical weights. Weight variants retain physical edge support.
    """
    if len(set(seeds)) != len(seeds):
        raise ValueError("Provide distinct graph seeds.")
    physical = distance_graph(distances)
    size = len(physical)
    edges = np.argwhere(np.triu(physical > 0, k=1))
    possible = np.column_stack(np.triu_indices(size, k=1))
    weights = physical[edges[:, 0], edges[:, 1]]
    graphs = {
        "distance": physical,
        "binary": (physical > 0).astype(np.float32),
        "no_edges": np.zeros_like(physical),
    }
    for seed in seeds:
        topology_rng, degree_rng, weights_rng = (
            np.random.default_rng(child) for child in np.random.SeedSequence(seed).spawn(3)
        )
        random_edges = possible[topology_rng.choice(len(possible), len(edges), replace=False)]
        degree_edges = _rewire_degree(edges, degree_rng)
        graphs[f"random_{seed}"] = _symmetric_graph(size, random_edges, 1)
        for name, support in (
            ("random_weighted", random_edges), ("degree", degree_edges), ("weight", edges)
        ):
            graphs[f"{name}_{seed}"] = _symmetric_graph(size, support, weights_rng.permutation(weights))
    return graphs


def graph_controls(
    distances: np.ndarray, seeds: Sequence[int] = GRAPH_SEEDS
) -> dict[str, np.ndarray]:
    """Return the candidate adjacency matrices ready for graph convolution."""
    return {
        name: normalize_adjacency(matrix)
        for name, matrix in raw_graph_controls(distances, seeds).items()
    }


def _component_sizes(neighbours: np.ndarray) -> list[int]:
    unseen = set(range(len(neighbours)))
    sizes = []
    while unseen:
        frontier = [unseen.pop()]
        size = 0
        while frontier:
            node = frontier.pop()
            size += 1
            adjacent = unseen.intersection(np.flatnonzero(neighbours[node]))
            unseen.difference_update(adjacent)
            frontier.extend(adjacent)
        sizes.append(size)
    return sorted(sizes, reverse=True)


def _column_zscores(rows: np.ndarray) -> np.ndarray:
    centered = rows - rows.mean(axis=0, dtype=np.float64)
    scales = centered.std(axis=0)
    return np.divide(centered, scales, out=np.full_like(centered, np.nan), where=scales > 0)


def _average(values: np.ndarray) -> float | None:
    finite = values[np.isfinite(values)]
    return float(finite.mean()) if finite.size else None


def _correlation_by_adjacency(
    values: np.ndarray, lag: int, adjacency: np.ndarray
) -> dict[str, float | None]:
    sensor_count = values.shape[2]
    # Slicing inside each day prevents pairs from crossing overnight/weekend gaps.
    early = _column_zscores(values[:, : DAY_STEPS - lag].reshape(-1, sensor_count))
    late = early if lag == 0 else _column_zscores(values[:, lag:].reshape(-1, sensor_count))
    correlations = np.dot(early.T, late) / len(early)
    connected = adjacency.copy()
    unconnected = ~adjacency
    np.fill_diagonal(unconnected, False)
    if lag == 0:
        # Count each undirected pair once. At nonzero lag report both directions.
        connected = np.triu(connected, k=1)
        unconnected = np.triu(unconnected, k=1)
    return {
        "neighbors": _average(correlations[connected]),
        "non_neighbors": _average(correlations[unconnected]),
    }


def dataset_diagnostics(dataset: TrafficDataset) -> dict:
    """Describe the physical graph and train-only correlations before/after de-seasonalizing."""
    adjacency = distance_graph(dataset.distances) > 0
    degrees = adjacency.sum(axis=1)
    components = _component_sizes(adjacency)
    train_start, train_end = DAY_SPLITS["train"]
    speeds = dataset.speeds[train_start:train_end]
    clock_profile = speeds.mean(axis=0, dtype=np.float64)
    residuals = speeds - clock_profile
    lags = (0, 1, 3, 6, 12)
    return {
        "sensor_count": len(degrees),
        "edge_count": int(degrees.sum() // 2),
        "degree_counts": {str(degree): int(count) for degree, count in enumerate(np.bincount(degrees))},
        "component_sizes": components,
        "mean_distance_meters": {
            "neighbors": _average(dataset.distances[adjacency]),
            "non_neighbors": _average(dataset.distances[np.triu(~adjacency, k=1)]),
        },
        "correlation_train_days": [train_start, train_end - 1],
        "correlation_lags_minutes": [lag * 5 for lag in lags],
        "raw_correlation": {
            str(lag * 5): _correlation_by_adjacency(speeds, lag, adjacency) for lag in lags
        },
        "residual_correlation": {
            str(lag * 5): _correlation_by_adjacency(residuals, lag, adjacency) for lag in lags
        },
    }
