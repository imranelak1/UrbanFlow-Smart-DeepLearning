"""Reproduce the LA test replay and the illustrative Marrakech speed scenario."""
import argparse
import csv
import gzip
import hashlib
import json
import shutil
from datetime import date, timedelta
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parents[1]
RAW = BASE.parent / "data/raw"
MAPS = BASE / "gateway/src/main/resources/static/map"
WEIGHTS = BASE / "inference/checkpoints"
REPLAYS = BASE / "traffic/src/main/resources/commute"
INVENTORY = BASE / "demo/marrakech/ride_inventory.csv"
DIGEST = "2cf10873371382565abdb94e648604f00a7f420e9ed6281ae190262cc7f3f64a"


def write_days(city, days, data):
    if data.shape[:2] != (len(days), 288) or not np.isfinite(data).all():
        raise ValueError("Expected one complete set of five-minute samples per day")
    REPLAYS.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(filename=str(REPLAYS / f"{city}.csv.gz"), mode="wb", mtime=0) as file:
        def line(*values):
            file.write((",".join(map(str, values)) + "\n").encode("ascii"))
        line("day", "time", *range(data.shape[2]))
        for day, matrix in zip(days, data):
            for step, row in enumerate(matrix):
                line(day, f"{step//12:02}:{step%12*5:02}", *row)


def los_angeles():
    # Same weekday calendar, sensor order and 26/9/9 split as urbanflow.data.
    series = np.loadtxt(RAW / "PeMSD7_V_228.csv", delimiter=",", dtype=np.float32)
    if series.shape != (44 * 288, 228) or series.min() < 0 or series.max() > 90:
        raise ValueError("Unexpected PeMSD7-M data")
    calendar = [date(2012, 5, 1) + timedelta(days=i) for i in range(61)]
    dates = [str(day) for day in calendar if day.weekday() < 5][35:]
    write_days("la", dates, series.reshape(44, 288, 228)[35:])
    for model in ["distance", "shared"]:
        filename = f"{model}-0.pt"
        shutil.copyfile(BASE.parent / "results/pilot-228/checkpoints" / filename,
                        WEIGHTS / ("pems228-" + filename))
    (MAPS / "la-days.json").write_text(json.dumps(dates) + "\n")


def marrakech():
    # CC BY 4.0, Goucheg, Tajer & Boulghasoul, doi:10.17632/ydxdfm547d.1.
    # Ride summaries do not identify clock times, roads or simultaneous traffic.
    if hashlib.sha256(INVENTORY.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected inventory version")
    with INVENTORY.open(newline="") as file:
        rides = list(csv.DictReader(file))
    speeds = np.array([float(row["speed_mean_kmh"]) for row in rides])
    summaries = []
    pools = {}
    for period in ["morning", "midday", "afternoon"]:
        pool = speeds[[row["part_of_day"] == period for row in rides]]
        pools[period] = pool
        summaries.append(dict(period=period, count=len(pool), mean=round(pool.mean(), 2)))

    roads = json.loads((MAPS / "marrakech-roads.json").read_text())
    ids = [i for r in roads for i in r["sensorIds"]]
    if sorted(ids) != list(range(len(ids))):
        raise ValueError("Virtual site order must be contiguous")
    # Artificial clock. Every 20 min sample one common speed per road and one
    # local speed per point from the observed ride means. Interpolate in between.
    rng = np.random.default_rng(20261201)
    anchors = np.arange(0, 289, 4)
    samples = np.empty((288, len(ids)))
    for road in roads:
        road_ids = road["sensorIds"]
        levels = []
        for step in anchors:
            hour = step / 12
            period = "morning" if 6 <= hour < 11 else "midday" if 11 <= hour < 15 else "afternoon"
            pool = pools[period] if 6 <= hour < 20 else speeds
            levels.append(.7 * rng.choice(pool) + .3 * rng.choice(pool, size=len(road_ids)))
        for i, sensor in enumerate(road_ids):
            samples[:, sensor] = np.interp(np.arange(288), anchors, np.array(levels)[:, i])
    write_days("marrakech", ["simulation"], samples.round(2)[None, :, :])
    profile = dict(sites=len(ids), mean=speeds.mean(), std=speeds.std(), periods=summaries,
                   doi="10.17632/ydxdfm547d.1")
    (BASE / "inference/marrakech.json").write_text(json.dumps(profile, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=["la", "marrakech", "both"], default="both")
    city = parser.parse_args().city
    if city in ("la", "both"):
        los_angeles()
    if city in ("marrakech", "both"):
        marrakech()
