"""Stop one component at a time and check what keeps working. Run it on a separate Compose project only.

Example: python3 tests/resilience.py --project urbanflow-mesures --base-url http://127.0.0.1:18090
"""
import argparse
import json
from pathlib import Path
import subprocess
from time import perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from verify import request_body, require

ROOT = Path(__file__).resolve().parents[1]


class Stack:
    def __init__(self, project, base_url):
        self.project, self.base_url = project, base_url

    def compose(self, *command):
        return subprocess.run(["docker", "compose", "-p", self.project, *command], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout.strip()

    def sql(self, query):
        return self.compose("exec", "-T", "postgres", "psql", "-U", "postgres", "-d", "urbanflow", "-Atc", query)

    def call(self, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode()
        try:
            with urlopen(Request(self.base_url + path, body, {"Content-Type": "application/json"}), timeout=30) as r:
                return r.status, json.loads(r.read())
        except HTTPError as error:
            with error: return error.code, None
        except (URLError, OSError): return 0, None

    def forecast(self): return self.call("/api/predictions", request_body("gcn_lstm", [126], 12))

    def events(self): return int(self.sql("SELECT count(*) FROM alerts.event"))
    def forecasts(self): return int(self.sql("SELECT count(*) FROM forecast.prediction"))
    def pending(self): return int(self.sql("SELECT count(*) FROM forecast.outbox WHERE published_at IS NULL"))

    def queued(self):
        rows = self.compose("exec", "-T", "rabbitmq", "rabbitmqctl", "-q", "list_queues", "name", "messages", "--no-table-headers")
        return {name: int(count) for name, count in (line.split() for line in rows.splitlines())}


def until(condition, limit=90):
    start = perf_counter()
    while not condition():
        require(perf_counter() - start < limit, "The expected state was not reached")
        sleep(0.1)
    return round(perf_counter() - start, 2)


def run(stack, count):
    report = {}
    consistent = lambda: stack.pending() == 0 and stack.events() == stack.forecasts()
    until(consistent)

    def burst():
        answers = [stack.forecast()[0] for _ in range(count)]
        return {"requests": count, "created": answers.count(201)}

    stack.compose("stop", "alert-service")
    case = burst()
    until(lambda: stack.pending() == 0)
    case["queued"] = stack.queued()["alerts.forecast-created"]
    case["alertsHttp"] = stack.call("/api/alerts")[0]
    stack.compose("start", "alert-service")
    case["secondsToCatchUp"] = until(consistent)
    report["alertServiceStopped"] = case
    require(case["created"] == case["queued"] == count and case["alertsHttp"] == 503,
            f"Forecasts must continue while alerts wait in the queue: {case}")

    stack.compose("stop", "rabbitmq")
    case = burst()
    case["pendingInOutbox"] = stack.pending()
    case["alertsHttp"] = stack.call("/api/alerts")[0]
    stack.compose("start", "rabbitmq")
    case["secondsToCatchUp"] = until(consistent)
    report["rabbitmqStopped"] = case
    require(case["created"] == case["pendingInOutbox"] == count and case["alertsHttp"] == 200,
            f"Forecasts and stored alerts must stay available without the broker: {case}")

    identifier = stack.forecast()[1]["predictionId"]
    before = stack.forecasts()
    stack.compose("stop", "ai-inference")
    report["inferenceStopped"] = {
        "newForecastHttp": stack.forecast()[0], "archiveHttp": stack.call("/api/predictions/" + identifier)[0],
        "evaluationHttp": stack.call(f"/api/predictions/{identifier}/evaluation")[0],
        "alertsHttp": stack.call("/api/alerts")[0], "archivedRowsAdded": stack.forecasts() - before}
    case = report["inferenceStopped"]
    require((case["newForecastHttp"], case["archiveHttp"], case["evaluationHttp"], case["alertsHttp"],
             case["archivedRowsAdded"]) == (503, 200, 200, 200, 0), f"Unexpected behaviour without inference: {case}")
    stack.compose("start", "ai-inference")
    report["inferenceStopped"]["secondsToFirstForecast"] = until(lambda: stack.forecast()[0] == 201)
    until(consistent)

    report["final"] = {"forecasts": stack.forecasts(), "events": stack.events(),
                       "distinctForecastsInAlerts": int(stack.sql("SELECT count(DISTINCT prediction_id) FROM alerts.event")),
                       "deadLetters": stack.queued()["alerts.dead"]}
    final = report["final"]
    require(final["forecasts"] == final["events"] == final["distinctForecastsInAlerts"] and final["deadLetters"] == 0,
            f"Each forecast must reach the alert service once: {final}")
    denied = subprocess.run(["docker", "compose", "-p", stack.project, "exec", "-T", "postgres", "psql", "-U", "postgres",
                             "-d", "urbanflow", "-c", "SET ROLE alert_app; SELECT count(*) FROM forecast.prediction"],
                            cwd=ROOT, capture_output=True, text=True)
    require(denied.returncode != 0 and "permission denied" in denied.stderr, "A service can read another schema")
    report["crossSchemaRead"] = "denied"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:18090")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = run(Stack(args.project, args.base_url), args.count)
    print(json.dumps(result, indent=2))
    if args.out: args.out.write_text(json.dumps(result, indent=2) + "\n")
