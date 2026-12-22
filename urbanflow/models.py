"""Direct multi-horizon speed forecasting models."""
import math

import torch
from torch import nn

STEPS = 12


class IndependentLSTMs(nn.Module):
    """One recurrent network per sensor, evaluated together with batched products."""

    def __init__(self, nodes, hidden, layers, dropout):
        super().__init__()
        self.hidden = hidden
        self.dropout = nn.Dropout(dropout)
        self.input_weights = nn.ParameterList()
        self.recurrent_weights = nn.ParameterList()
        self.input_biases = nn.ParameterList()
        self.recurrent_biases = nn.ParameterList()
        width = 1
        for _ in range(layers):
            self.input_weights.append(nn.Parameter(torch.empty(nodes, width, 4 * hidden)))
            self.recurrent_weights.append(nn.Parameter(torch.empty(nodes, hidden, 4 * hidden)))
            self.input_biases.append(nn.Parameter(torch.empty(nodes, 1, 4 * hidden)))
            self.recurrent_biases.append(nn.Parameter(torch.empty(nodes, 1, 4 * hidden)))
            width = hidden
        self.output_weight = nn.Parameter(torch.empty(nodes, hidden, STEPS))
        self.output_bias = nn.Parameter(torch.empty(nodes, 1, STEPS))
        for parameter in self.parameters():
            nn.init.uniform_(parameter, -1 / math.sqrt(hidden), 1 / math.sqrt(hidden))

    def forward(self, history):
        batch, steps, nodes = history.shape
        sequence = history.permute(2, 0, 1).unsqueeze(-1)
        for layer, weights in enumerate(self.input_weights):
            features = torch.baddbmm(
                self.input_biases[layer], sequence.flatten(1, 2), weights
            ).reshape(nodes, batch, steps, 4 * self.hidden)
            hidden = features.new_zeros(nodes, batch, self.hidden)
            cell = torch.zeros_like(hidden)
            outputs = []
            for step in features.unbind(2):
                gates = torch.baddbmm(
                    self.recurrent_biases[layer] + step, hidden, self.recurrent_weights[layer]
                )
                input_gate, forget_gate, candidate, output_gate = gates.chunk(4, dim=-1)
                cell = forget_gate.sigmoid() * cell + input_gate.sigmoid() * candidate.tanh()
                hidden = output_gate.sigmoid() * cell.tanh()
                outputs.append(hidden)
            if layer + 1 < len(self.input_weights):
                sequence = self.dropout(torch.stack(outputs, dim=2))
        return torch.baddbmm(self.output_bias, hidden, self.output_weight).permute(1, 2, 0)


class Forecaster(nn.Module):
    def __init__(
        self, kind, nodes, adjacency=None, *, hidden=64, layers=1,
        dropout=0.0, spatial_width=32, spatial_layers=1,
    ):
        super().__init__()
        if kind not in {"shared", "independent", "embedding", "regional", "gcn", "gated"}:
            raise ValueError(f"Unknown model kind {kind!r}")
        if kind == "regional" and nodes < 2:
            raise ValueError("A leave-one-out regional mean requires at least two sensors")
        self.nodes = nodes
        self.kind = kind
        self.independent = IndependentLSTMs(nodes, hidden, layers, dropout) if kind == "independent" else None
        if self.independent is not None:
            return
        width = 1
        self.graph_layers = nn.ModuleList()
        if kind in {"gcn", "gated"}:
            if adjacency is None or adjacency.shape != (nodes, nodes):
                raise ValueError("Graph models require an ordered normalized adjacency")
            self.register_buffer("adjacency", torch.as_tensor(adjacency, dtype=torch.float32))
            self.graph_layers.append(nn.Linear(1, spatial_width))
            for _ in range(spatial_layers - 1):
                self.graph_layers.append(nn.Linear(spatial_width, spatial_width))
            width += spatial_width
        self.gate = nn.Linear(spatial_width + 2, 1) if kind == "gated" else None
        self.embedding = nn.Embedding(nodes, 4) if kind == "embedding" else None
        if self.embedding is not None:
            width += 4
        if kind == "regional":
            width += 1
            self.register_buffer("speed_mean", torch.zeros(nodes))
            self.register_buffer("speed_std", torch.ones(nodes))
            self.register_buffer("regional_mean", torch.zeros(nodes))
            self.register_buffer("regional_std", torch.ones(nodes))
        self.dropout = nn.Dropout(dropout)
        self.temporal = nn.LSTM(
            width, hidden, layers, dropout=dropout if layers > 1 else 0, batch_first=True
        )
        self.head = nn.Linear(hidden, STEPS)

    def forward(self, history, *, return_gate=False):
        if self.independent is not None:
            return self.independent(history)
        batch, steps, nodes = history.shape
        local = history.unsqueeze(-1)
        features = local
        gate_values = None
        if self.graph_layers:
            spatial = local
            for graph_layer in self.graph_layers:
                spatial = graph_layer(self.adjacency @ spatial).relu()
            if self.gate is not None:
                velocity = torch.diff(history, dim=1, prepend=history[:, :1]).unsqueeze(-1)
                gate_values = self.gate(torch.cat((local, velocity, spatial), dim=-1)).sigmoid()
                spatial = gate_values * spatial
            features = torch.cat((local, spatial), dim=-1)
        elif self.embedding is not None:
            identity = self.embedding.weight[None, None].expand(batch, steps, -1, -1)
            features = torch.cat((local, identity), dim=-1)
        elif self.kind == "regional":
            speed = history * self.speed_std + self.speed_mean
            regional_mph = (speed.sum(dim=-1, keepdim=True) - speed) / (nodes - 1)
            regional = (regional_mph - self.regional_mean) / self.regional_std
            features = torch.stack((history, regional), dim=-1)
        sequence = features.transpose(1, 2).reshape(batch * nodes, steps, -1)
        states, _ = self.temporal(sequence)
        future = self.head(self.dropout(states[:, -1])).reshape(batch, nodes, STEPS).transpose(1, 2)
        if return_gate:
            return future, gate_values
        return future
