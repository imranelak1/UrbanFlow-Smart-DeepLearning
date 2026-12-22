"""Closed-loop load on the public gateway. Each client waits for its answer before sending the next request.

Run it on a separate Compose project: the prediction scenario archives every forecast.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import http.client
import json
from math import ceil
from pathlib import Path
import subprocess
from time import perf_counter, sleep
from urllib.parse import urlsplit

from verify import Gateway, ORIGIN, request_body, require


def percentile(values, fraction):
    return round(sorted(values)[ceil(len(values) * fraction) - 1], 2)


def client(address, scenario, number, start, stop):
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=30)
    times, failures, turn = [], 0, number
    while (begin := perf_counter()) < stop:
        # 72 origins between 14:00 and 19:55, when station 126 is congested.
        if scenario == "forecast":
            origin = ORIGIN.replace(hour=14, minute=0) + timedelta(minutes=5 * (turn % 72))
            connection.request("POST", "/api/predictions", json.dumps(request_body("gcn_lstm", [126], 12, origin)),
                               {"Content-Type": "application/json"})
        else:
            connection.request("GET", f"/api/commute/la?day=2012-06-19&time={14 + turn % 6:02d}:{turn % 12 * 5:02d}")
        turn += 1
        response = connection.getresponse()
        response.read()
        if response.status not in (200, 201): failures += 1
        elif begin >= start: times.append((perf_counter() - begin) * 1000)
    connection.close()
    return times, failures


def level(address, scenario, clients, warmup, seconds, during=None):
    start = perf_counter() + warmup
    with ThreadPoolExecutor(clients + 1) as pool:
        runs = [pool.submit(client, address, scenario, 7 * i, start, start + seconds) for i in range(clients)]
        sample = pool.submit(during) if during else None
        parts = [run.result() for run in runs]
    times = [t for part, _ in parts for t in part]
    row = {"clients": clients, "requests": len(times), "failures": sum(f for _, f in parts),
           "perSecond": round(len(times) / seconds, 1), "p50": percentile(times, .5),
           "p95": percentile(times, .95), "p99": percentile(times, .99)}
    return (row, sample.result()) if during else row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18090")
    parser.add_argument("--clients", type=int, nargs="+", default=[1, 2, 4, 8, 16, 32])
    parser.add_argument("--warmup", type=float, default=4)
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--project", help="Also record container CPU and memory for this Compose project")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    address, gateway = urlsplit(args.base_url), Gateway(args.base_url)
    report = {"warmupSeconds": args.warmup, "measuredSeconds": args.seconds, "forecast": [], "commute": []}
    level(address, "forecast", 4, 0, 10)
    level(address, "commute", 4, 0, 10)
    for scenario in ("forecast", "commute"):
        for clients in args.clients:
            before = gateway.get("/api/alerts/summary")["events"]
            row = level(address, scenario, clients, args.warmup, args.seconds)
            if scenario == "forecast":
                begin = perf_counter()
                while gateway.get("/api/alerts/summary")["events"] < before + row["requests"]:
                    require(perf_counter() - begin < 120, "Events were not delivered")
                    sleep(0.05)
                delays = [a["deliveryMs"] for a in gateway.get("/api/alerts?limit=1000")][:row["requests"]]
                row["eventP50"], row["eventP95"] = percentile(delays, .5), percentile(delays, .95)
            report[scenario].append(row)
            print(scenario, row, flush=True)
    if args.project:
        def stats():
            sleep(args.warmup + 3)
            names = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={args.project}",
                                    "--format", "{{.Names}}"], capture_output=True, text=True, check=True).stdout.split()
            lines = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
                                    *names], capture_output=True, text=True, check=True).stdout.splitlines()
            return {name.removeprefix(args.project + "-").rsplit("-", 1)[0]: {"cpu": cpu, "memory": memory}
                    for name, cpu, memory, *_ in (line.split() for line in lines)}
        report["containersAt8Clients"] = level(address, "forecast", 8, args.warmup, args.seconds, stats)
        print(json.dumps(report["containersAt8Clients"], indent=1))
    if args.out: args.out.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
