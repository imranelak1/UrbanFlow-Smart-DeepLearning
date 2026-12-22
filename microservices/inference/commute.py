"""Model-only endpoint for the driver application. No graph interchange between cities."""
import json
from datetime import date
from pathlib import Path
from typing import Literal

import torch
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StrictInt

from models import Forecaster

router = APIRouter()
ROOT = Path(__file__).resolve().parent
profile = json.loads((ROOT / "marrakech.json").read_text())
la_ids = list(range(228))


def load(name, kind):
    checkpoint = torch.load(ROOT / "checkpoints" / f"pems228-{name}-0.pt",
                            map_location="cpu", weights_only=True)
    if checkpoint["sensor_indices"] != la_ids or checkpoint["model"] != kind:
        raise ValueError("Wrong 228-site model or sensor order")
    graph = checkpoint["adjacency"]
    if (kind == "shared") != (graph is None):
        raise ValueError("Unexpected graph")
    net = Forecaster(kind, len(la_ids), graph, **checkpoint["architecture"])
    net.load_state_dict(checkpoint["model_state"])
    if graph is not None and not torch.equal(net.adjacency, graph):
        raise ValueError("Model graph mismatch")
    return net.eval(), checkpoint


gcn, la = load("distance", "gcn")
lstm, shared = load("shared", "shared")


class Commute(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: Literal["la", "marrakech"]
    day: str = Field(max_length=10)
    time: str = Field(pattern=r"^([01][0-9]|2[0-2]):[0-5][05]$")
    sensorIds: list[StrictInt] = Field(min_length=1, max_length=228)
    window: list[list[FiniteFloat]] = Field(min_length=12, max_length=12)


@router.post("/commute")
def commute(req: Commute):
    ids = req.sensorIds
    if req.time < "00:55" or any(len(row) != len(ids) for row in req.window):
        raise HTTPException(422, "Fenêtre incomplète")
    if req.day != "simulation":
        try:
            if date.fromisoformat(req.day).isoformat() != req.day:
                raise ValueError
        except ValueError:
            raise HTTPException(422, "Date incorrecte") from None
    x = torch.tensor(req.window, dtype=torch.float32)
    if req.city == "la":
        if ids != la_ids or req.day == "simulation":
            raise HTTPException(422, "Ordre PeMS incompatible")
        net, ck = gcn, la
        mean, std = ck["mean"], ck["std"]
        source, unit, limit = "pems", "mph", 90
    else:
        sites = range(profile["sites"])
        if (len(set(ids)) != len(ids) or not set(ids).issubset(sites)
                or (req.day == "simulation" and ids != list(sites))):
            raise HTTPException(422, "Points de Marrakech incompatibles")
        # Shared LSTM applies one temporal model to each standardized series.
        # Scale both inputs and outputs using the Marrakech ride inventory.
        # No LA station index, PeMS mean or road graph is used for this transfer.
        net, ck = lstm, shared
        mean, std = profile["mean"], profile["std"]
        source = "simulation" if req.day == "simulation" else "import"
        unit, limit = "km/h", 150
    if not ((x >= 0) & (x <= limit)).all():
        raise HTTPException(422, "Vitesse hors limites")
    with torch.inference_mode():
        predicted = net(((x - mean) / std).unsqueeze(0))[0] * std + mean
    if not torch.isfinite(predicted).all():
        raise HTTPException(503, "Prévision non finie")
    return {"city": req.city, "day": req.day, "time": req.time, "sensorIds": ids,
            "unit": unit, "source": source, "model": "pems228-" + ck["version"],
            "experimental": req.city == "marrakech",
            "profile": profile if req.city == "marrakech" else None,
            "speeds": [req.window[-1], *predicted.clamp(0, limit).tolist()]}
