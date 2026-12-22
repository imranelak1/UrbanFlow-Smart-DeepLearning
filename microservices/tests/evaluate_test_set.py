"""Score every deployed model on the nine PeMSD7-M test days, through the public gateway.

Use a separate Compose project. The run imports eight days of observations and archives 7,155 forecasts.
Targets are read from the replay file and compared here. They are never sent to a model.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime
import gzip
from http import HTTPStatus
import io
import json
from math import sqrt
from pathlib import Path
from statistics import median
from urllib.request import Request, urlopen

from verify import Gateway, MODELS, SENSOR_IDS, request_body, require

REPLAY = Path(__file__).resolve().parents[1] / "traffic/src/main/resources/commute/la.csv.gz"
ORIGINS = range(11, 276)  # 00:55 to 22:55
LIMIT = 40
CHANGES = ("stays_free", "enters_congestion", "leaves_congestion", "stays_congested")


def read_days():
    days = {}
    with gzip.open(REPLAY, "rt") as source:
        rows = csv.reader(source)
        require(next(rows)[2:] == [str(i) for i in range(228)], "Unexpected station order")
        for day, time, *speeds in rows:
            days.setdefault(day, []).append((time, [float(v) for v in speeds]))
    require(len(days) == 9 and all(len(rows) == 288 for rows in days.values()), "Nine complete days are required")
    return days


class Score:
    """Errors by lead time and by change of state, plus the 40 mph rule for roads that are still free."""

    def __init__(self):
        self.lead = [[0, 0.0, 0.0] for _ in range(12)]
        self.change = {name: [0, 0.0, 0.0] for name in CHANGES}
        self.alerts = {"hit": 0, "false": 0, "missed": 0, "quiet": 0}
        self.timing = []

    def add(self, last, future, predicted):
        for node, now in enumerate(last):
            actual_at = predicted_at = None
            for step in range(12):
                target, guess = future[step][node], predicted[step][node]
                error = guess - target
                change = CHANGES[2 * (now < LIMIT) + (target < LIMIT)]
                for cell in (self.lead[step], self.change[change]):
                    cell[0] += 1
                    cell[1] += abs(error)
                    cell[2] += error * error
                if target < LIMIT and actual_at is None: actual_at = step
                if guess < LIMIT and predicted_at is None: predicted_at = step
            if now >= LIMIT:
                kind = ("quiet", "missed", "false", "hit")[2 * (predicted_at is not None) + (actual_at is not None)]
                self.alerts[kind] += 1
                if kind == "hit": self.timing.append(5 * (predicted_at - actual_at))

    def report(self):
        def errors(cells):
            n, absolute, squared = (sum(c[i] for c in cells) for i in range(3))
            return {"n": n, "mae": absolute / n, "rmse": sqrt(squared / n)}
        hit, false, missed = (self.alerts[k] for k in ("hit", "false", "missed"))
        precision = hit / (hit + false) if hit + false else None
        recall = hit / (hit + missed)
        return {**errors(self.lead), "byMinute": {5 * (i + 1): errors([c]) for i, c in enumerate(self.lead)},
                "byChange": {name: errors([c]) for name, c in self.change.items()},
                "newCongestionWithinOneHour": {
                    **self.alerts, "precision": precision, "recall": recall,
                    "f1": 2 * hit / (2 * hit + false + missed),
                    "medianTimingErrorMinutes": median(self.timing) if self.timing else None,
                    "within10Minutes": sum(abs(t) <= 10 for t in self.timing) / len(self.timing) if self.timing else None}}


def import_missing_days(gateway, days):
    for day, rows in days.items():
        with_data = gateway.request(f"/api/observations/126?from={day}T00:00&to={day}T23:55")[0]
        if with_data: continue
        text = io.StringIO()
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(["ts", *SENSOR_IDS])
        for time, speeds in rows: writer.writerow([f"{day}T{time}", *(speeds[i] for i in SENSOR_IDS)])
        request = Request(gateway.base_url + "/api/data/import", text.getvalue().encode(), {"Content-Type": "text/csv"})
        with urlopen(request, timeout=60) as response: require(response.status == 201, "Import refused")


def evaluate(gateway, workers):
    days = read_days()
    import_missing_days(gateway, days)
    tasks = [(day, slot) for day in days for slot in ORIGINS]
    truth = lambda day, slot, ids: ([days[day][slot][1][i] for i in ids],
                                    [[days[day][slot + h][1][i] for i in ids] for h in range(1, 13)])
    everyone = range(228)
    result = {"days": list(days), "origins": len(tasks), "network228": {}, "corridor26": {}}

    def commute(task):
        day, slot = task
        answer = gateway.get(f"/api/commute/la?day={day}&time={days[day][slot][0]}")
        require(answer["speeds"][0] == days[day][slot][1], "The replay returned another observation")
        result["network228"].setdefault("version", answer["model"])
        return answer["speeds"][1:]

    def corridor(model):
        def run(task):
            day, slot = task
            origin = datetime.fromisoformat(f"{day}T{days[day][slot][0]}")
            answer = gateway.request("/api/predictions", expected=HTTPStatus.CREATED,
                                     payload=request_body(model, SENSOR_IDS, 12, origin))[0]
            speeds = [[None] * 26 for _ in range(12)]
            for p in answer["points"]: speeds[p["stepAhead"] - 1][SENSOR_IDS.index(p["sensorId"])] = p["predictedMph"]
            return speeds
        return run

    with ThreadPoolExecutor(workers) as pool:
        for group, ids, sources in (("network228", everyone, {"gcn_lstm": commute}),
                                    ("corridor26", SENSOR_IDS, {m: corridor(m) for m in MODELS})):
            scores = {"persistence": Score()}
            for task in tasks:
                last, future = truth(*task, ids)
                scores["persistence"].add(last, future, [last] * 12)
            for name, source in sources.items():
                scores[name] = Score()
                for task, predicted in zip(tasks, pool.map(source, tasks)):
                    scores[name].add(*truth(*task, ids), predicted)
            for name, score in scores.items():
                result[group][name] = score.report()
                r = result[group][name]
                print(f"{group} {name}: MAE {r['mae']:.3f} RMSE {r['rmse']:.3f} F1 {r['newCongestionWithinOneHour']['f1']:.3f}", flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18090")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=Path("mesures/test_neuf_jours.json"))
    args = parser.parse_args()
    report = evaluate(Gateway(args.base_url), args.workers)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
