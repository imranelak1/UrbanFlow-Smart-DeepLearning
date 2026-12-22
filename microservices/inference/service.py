"""Inference only. Checkpoint order and graph are an atomic part of every model."""
from pathlib import Path
from time import perf_counter
import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, FiniteFloat
from models import Forecaster
from commute import router as commute_router

app = FastAPI(title="UrbanFlow Smart | Inférence", version="1.0.0")
torch.set_num_threads(1)
app.include_router(commute_router)
files = {"gcn_lstm": "distance-0.pt", "lstm": "shared-0.pt", "gated_gcn_lstm": "gated_distance-0.pt"}
registry = {}
for name, filename in files.items():
    ck = torch.load(Path(__file__).parent / "checkpoints" / filename, map_location="cpu", weights_only=True)
    net = Forecaster(ck["model"], len(ck["sensor_indices"]), ck["adjacency"], **ck["architecture"])
    net.load_state_dict(ck["model_state"])
    if ck["adjacency"] is not None and not torch.equal(net.adjacency, ck["adjacency"]):
        raise ValueError("Graph metadata mismatch")
    registry[name] = (ck, net.eval())


class Prediction(BaseModel):
    model: str
    version: str
    sensor_ids: list[int] = Field(min_length=26, max_length=26)
    window: list[list[FiniteFloat]] = Field(min_length=12, max_length=12)
    adjacency: list[list[FiniteFloat]] = Field(min_length=26, max_length=26)
    requested_sensor_ids: list[int] = Field(min_length=1, max_length=26)
    horizon_steps: int = Field(ge=1, le=12)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/models")
def catalog():
    return [{"model": name, "version": ck["version"], "sensor_ids": ck["sensor_indices"],
             "history_steps": 12, "threshold": ck["threshold"]} for name, (ck, _) in registry.items()]


@app.post("/predict")
def predict(req: Prediction):
    if req.model not in registry:
        raise HTTPException(404, "Modèle inconnu")
    ck, net = registry[req.model]
    if ck["version"] != req.version:
        raise HTTPException(404, "Version inconnue")
    ids = req.sensor_ids
    subset = req.requested_sensor_ids
    if (ids != ck["sensor_indices"] or not set(subset).issubset(ids)
            or len(set(subset)) != len(subset)):
        raise HTTPException(422, "Identifiants ou ordre des capteurs incompatibles")
    if any(len(row) != len(ids) for row in req.adjacency + req.window):
        raise HTTPException(422, "Matrice incomplète")
    x = torch.tensor(req.window, dtype=torch.float32)
    if not ((x >= 0) & (x <= 90)).all():
        raise HTTPException(422, "Vitesse hors limites")
    a = torch.tensor(req.adjacency, dtype=torch.float32)
    if not torch.allclose(a, a.T) or a.diagonal().count_nonzero() or (a < 0).any() or not torch.isfinite(a).all():
        raise HTTPException(422, "Graphe invalide")
    if ck["adjacency"] is not None:
        a.fill_diagonal_(1)
        d = a.sum(1).rsqrt()
        if not torch.allclose(d[:, None] * a * d[None, :], ck["adjacency"], rtol=1e-5, atol=1e-6):
            raise HTTPException(422, "Graphe différent de celui de l’entraînement")
    indices = [ids.index(sensor) for sensor in subset]
    start = perf_counter()
    with torch.inference_mode():
        z = ((x - ck["mean"]) / ck["std"]).unsqueeze(0)
        y, gate = net(z, return_gate=True)
        mph = y[0] * ck["std"] + ck["mean"]
        speeds = mph[:req.horizon_steps, indices].tolist()
    return {"speeds": speeds, "sensor_ids": subset, "model_version": req.version,
            "latency_ms": (perf_counter() - start) * 1000,
            "gate_mean": None if gate is None else gate[:, :, indices].mean().item()}
