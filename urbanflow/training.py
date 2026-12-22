"""Validation-only selection and deterministic CPU training."""
import copy
import random
import time

import numpy as np
import torch
from torch import nn

from .data import DAY_SPLITS
from .models import Forecaster

ARCHITECTURE = ("hidden", "layers", "dropout", "spatial_width", "spatial_layers")


def architecture(config):
    return {key: config[key] for key in ARCHITECTURE}


def _optimizer(model, config):
    functions = {
        "adam": (torch.optim.Adam, {}),
        "adamw": (torch.optim.AdamW, {"weight_decay": config.get("weight_decay", 0.01)}),
        "rmsprop": (torch.optim.RMSprop, {"alpha": config.get("decay", 0.99)}),
        "sgd": (torch.optim.SGD, {"momentum": config.get("momentum", 0.9), "nesterov": True}),
        "adagrad": (torch.optim.Adagrad, {"lr_decay": config.get("decay", 0.0)}),
    }
    optimizer, kwargs = functions[config.get("optimizer", "adam")]
    return optimizer(model.parameters(), lr=config["learning_rate"], **kwargs)


def _independent_clip(model, bound):
    # Independent models must not change one another's gradient scale.
    gradients = [p.grad for p in model.parameters() if p.grad is not None]
    squared_norm = sum(gradient.flatten(1).square().sum(dim=1) for gradient in gradients)
    factor = (bound / (squared_norm.sqrt() + 1e-12)).clamp(max=1)
    for gradient in gradients:
        gradient.mul_(factor.reshape(-1, *([1] * (gradient.ndim - 1))))


def fit(kind, adjacency, dataset, config, seed, *, epochs, stride, batch_size, seconds=None):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    train = dataset.splits["train"]
    validation = dataset.splits["val"]
    model = Forecaster(kind, train.x.shape[-1], adjacency, **architecture(config))
    if kind == "regional":
        first, last = DAY_SPLITS["train"]
        speeds = dataset.speeds[first:last]
        regional = (speeds.sum(axis=-1, keepdims=True) - speeds) / (speeds.shape[-1] - 1)
        model.speed_mean.copy_(torch.from_numpy(dataset.mean))
        model.speed_std.copy_(torch.from_numpy(dataset.std))
        model.regional_mean.copy_(torch.from_numpy(regional.mean(axis=(0, 1))))
        model.regional_std.copy_(torch.from_numpy(regional.std(axis=(0, 1)).clip(min=1e-6)))
    optimizer = _optimizer(model, config)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, factor=0.5, patience=3)
    train_x = torch.from_numpy(np.ascontiguousarray(train.x[::stride], dtype=np.float32))
    train_y = torch.from_numpy(np.ascontiguousarray(train.y[::stride], dtype=np.float32))
    validation_x = torch.from_numpy(np.ascontiguousarray(validation.x, dtype=np.float32))
    validation_y = torch.from_numpy(np.ascontiguousarray(validation.y, dtype=np.float32))
    loss_name = config.get("loss", "mse")
    train_loss = {
        "mse": nn.MSELoss(reduction="none"),
        "mae": nn.L1Loss(reduction="none"),
        "huber": nn.HuberLoss(delta=0.5, reduction="none"),
        "weighted": nn.MSELoss(reduction="none"),
    }[loss_name]
    weights = None
    if loss_name == "weighted":
        from .evaluation import EXIT, ONSET, traffic_regimes

        regimes = traffic_regimes(
            train.y * dataset.std + dataset.mean,
            train.x * dataset.std + dataset.mean,
            train.days, window_starts=train.starts,
        )[::stride]
        mask = (regimes == ONSET) | (regimes == EXIT)
        weights = torch.from_numpy(np.where(mask, config["transition_weight"], 1).astype(np.float32))
    generator = torch.Generator().manual_seed(seed)
    scores = []
    best_state = None
    best_epoch = 0
    best_mse = float("inf")
    started = time.perf_counter()
    ended_by = "epoch_cap"
    for epoch in range(1, epochs + 1):
        model.train()
        cumulative = 0.0
        for indices in torch.randperm(len(train_x), generator=generator).split(batch_size):
            prediction = model(train_x[indices])
            losses = train_loss(prediction, train_y[indices])
            if weights is not None:
                current = weights[indices]
                losses = losses * current / current.mean()
            loss = losses.mean()
            optimizer.zero_grad(set_to_none=True)
            if kind == "independent":
                (loss * prediction.shape[-1]).backward()
                _independent_clip(model, 5.0)
            else:
                loss.backward()
                nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimizer.step()
            cumulative += float(loss.detach()) * len(indices)

        model.eval()
        with torch.inference_mode():
            squared_sum = sum(
                (model(x) - y).square().sum().item()
                for x, y in zip(validation_x.split(batch_size), validation_y.split(batch_size), strict=True)
            )
        mse = squared_sum / validation_y.numel()
        scores.append({
            "epoch": epoch, "validation_mse": mse, "training_loss": cumulative / len(train_x),
            "elapsed_seconds": time.perf_counter() - started,
        })
        if mse < best_mse:
            best_state = copy.deepcopy(model.state_dict())
            best_mse = mse
            best_epoch = epoch
        scheduler.step(mse)
        if seconds is not None and time.perf_counter() - started >= seconds:
            ended_by = "time_cap_at_epoch_end"
            break
        if epoch - best_epoch >= 8:
            ended_by = "early_stopping"
            break
    if best_state is None:
        raise RuntimeError("Training produced no finite validation checkpoint")
    model.load_state_dict(best_state)
    return model.eval(), {
        "best_epoch": best_epoch,
        "best_validation_mse": best_mse,
        "epochs": len(scores),
        "stop_reason": ended_by,
        "seconds": time.perf_counter() - started,
        "curves": scores,
    }


def predict(model, inputs, batch_size, *, gates=False):
    samples = torch.from_numpy(np.ascontiguousarray(inputs, dtype=np.float32))
    forecasts = []
    gate_values = []
    with torch.inference_mode():
        for batch in samples.split(batch_size):
            output = model(batch, return_gate=gates)
            if gates:
                output, gate = output
                gate_values.append(gate[:, -1, :, 0].numpy())
            forecasts.append(output.numpy())
    return np.concatenate(forecasts), np.concatenate(gate_values) if gates else None
