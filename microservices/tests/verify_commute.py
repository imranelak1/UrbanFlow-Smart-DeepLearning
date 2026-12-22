"""Compare public commute responses to the packaged PyTorch weights. No archive writes."""
import argparse
import csv
import gzip
import json
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "inference"))
from models import Forecaster

torch.set_num_threads(1)


def request(path, body=None, status=200):
    query = Request(base + path, data=None if body is None else json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"})
    try:
        with urlopen(query, timeout=15) as response:
            assert response.status == status, response.status
            return json.load(response)
    except HTTPError as error:
        if error.code != status:
            raise


def model(kind):
    checkpoint = torch.load(ROOT / f"inference/checkpoints/pems228-{kind}-0.pt",
                            map_location="cpu", weights_only=True)
    assert checkpoint["sensor_indices"] == list(range(228))
    net = Forecaster(checkpoint["model"], 228, checkpoint["adjacency"], **checkpoint["architecture"])
    net.load_state_dict(checkpoint["model_state"])
    return net.eval(), checkpoint


def verify(response, history, ids, source, net, mean, std, limit):
    assert response["source"] == source and response["sensorIds"] == ids
    assert response["unit"] == ("mph" if source == "pems" else "km/h")
    assert response["experimental"] == (source != "pems")
    assert response["model"] == ("pems228-distance-0" if source == "pems" else "pems228-shared-0")
    actual = torch.tensor(response["speeds"])
    assert torch.equal(actual[0], history[-1])
    with torch.inference_mode():
        expected = net(((history - mean) / std).unsqueeze(0))[0] * std + mean
    torch.testing.assert_close(actual[1:], expected.clamp(0, limit), rtol=1e-5, atol=3e-5)


def replay(city, net, mean, std):
    folder = ROOT / "traffic/src/main/resources/commute"
    with gzip.open(folder / f"{city}.csv.gz", "rt") as file:
        header, *records = csv.reader(file)
    ids = list(map(int, header[2:]))
    assert ids == list(range(228 if city == "la" else 51))
    assert len(records) == 288 * (9 if city == "la" else 1)
    for start in range(0, len(records), 288):
        for slot in [11, 90, 228, 275]:
            end = start + slot
            day, time = records[end][:2]
            history = torch.tensor([list(map(float, r[2:])) for r in records[end-11:end+1]])
            response = request("/api/commute/" + city + "?" + urlencode(dict(day=day, time=time)))
            assert (response["day"], response["time"], response["city"]) == (day, time, city)
            verify(response, history, ids, "pems" if city == "la" else "simulation",
                   net, mean, std, 90 if city == "la" else 150)
    print(f"{city}: {len(records)//288*4} replay forecasts match direct inference")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    base = parser.parse_args().base_url.rstrip("/")
    gcn, ck = model("distance")
    replay("la", gcn, ck["mean"], ck["std"])
    shared, ck = model("shared")
    assert ck["model"] == "shared" and ck["adjacency"] is None
    with (ROOT / "demo/marrakech/ride_inventory.csv").open() as file:
        inventory = torch.tensor([float(row["speed_mean_kmh"]) for row in csv.DictReader(file)])
    assert len(inventory) == 26
    mean, std = inventory.mean(), inventory.std(correction=0)
    replay("marrakech", shared, mean, std)
    local = "/api/commute/marrakech"
    history = torch.tensor([[10.+i, 18., 37.-i] for i in range(12)])
    payload = dict(day="2026-09-07", time="12:00", sensorIds=[12, 3, 4], window=history.tolist())
    verify(request(local, payload), history, payload["sensorIds"], "import", shared, mean, std, 150)
    for invalid in [dict(day="simulation"), dict(sensorIds=[1, 1, 2]), dict(sensorIds=[0, 1, 51]),
                    dict(time="06:37"), dict(window=history[:-1].tolist()), dict(window=[[-1, 8, 5]]*12)]:
        request(local, {**payload, **invalid}, 400)
    request("/api/commute/la?day=2012-06-23&time=08:00", status=400)
    request(local + "?day=simulation&time=23:00", status=400)
    request("/internal/commute/la?day=2012-06-19&time=08:00", status=404)
    print("Import, invalid inputs and isolation checks passed")
