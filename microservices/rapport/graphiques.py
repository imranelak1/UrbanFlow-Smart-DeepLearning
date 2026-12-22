"""Trace les figures 4 et 5 du rapport, en français et en anglais, à partir de ../mesures. Nécessite Matplotlib."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "mesures"
read = lambda name: json.loads((DATA / name).read_text())
GREY, BLUE, TEAL, ORANGE, INK = "#8796A0", "#2F6FB0", "#0E7C6B", "#D9541E", "#102A35"
plt.rcParams.update({"font.family": "sans-serif", "font.sans-serif": ["Helvetica Neue", "Arial", "DejaVu Sans"],
                     "font.size": 7.5, "axes.edgecolor": "#8796A0", "axes.linewidth": .7, "axes.spines.top": False,
                     "axes.spines.right": False, "xtick.color": INK, "ytick.color": INK, "pdf.fonttype": 42,
                     "axes.grid": True, "axes.grid.axis": "y", "grid.color": "#E3E9EC", "grid.linewidth": .6,
                     "axes.axisbelow": True, "xtick.major.size": 2.5, "ytick.major.size": 0})


TEXT = {
    "en": {"gate": "Gated GCN-LSTM", "persistence": "Persistence", "corridor": "26-sensor corridor", "network": "228-sensor network",
           "horizon": "Horizon (min)", "measured": "Measured speed", "issued": "Forecast issued at {}",
           "threshold": "alert threshold, 40 mph", "speed": "Speed (mph)", "time": "Local time"},
    "fr": {"gate": "GCN-LSTM à porte", "persistence": "Persistance", "corridor": "Corridor, 26 capteurs", "network": "Réseau, 228 capteurs",
           "horizon": "Horizon (min)", "measured": "Vitesse mesurée", "issued": "Prévision émise à {}",
           "threshold": "seuil d'alerte, 40 mph", "speed": "Vitesse (mph)", "time": "Heure locale"}}


def accuracy(scores, lang):
    t = TEXT[lang]
    fig, axes = plt.subplots(1, 2, figsize=(3.5, 2.05), sharey=True, layout="constrained")
    minutes = list(range(5, 61, 5))
    styles = {"persistence": (t["persistence"], GREY, "--", "o"), "lstm": ("LSTM", BLUE, "-", "s"),
              "gcn_lstm": ("GCN-LSTM", TEAL, "-", "o"), "gated_gcn_lstm": (t["gate"], ORANGE, ":", "^")}
    for ax, group, title in zip(axes, ("corridor26", "network228"), (t["corridor"], t["network"])):
        for name, (label, color, line, marker) in styles.items():
            if name in scores[group]:
                ax.plot(minutes, [scores[group][name]["byMinute"][str(m)]["rmse"] for m in minutes], line, color=color,
                        marker=marker, markersize=2.4, linewidth=1.25, label=label)
        ax.set(title=title, xlabel=t["horizon"], xticks=[5, 20, 40, 60], ylim=(0, 12), yticks=[0, 3, 6, 9, 12])
        ax.title.set_size(7.8)
    axes[0].set_ylabel("RMSE (mph)")
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=4, frameon=False, fontsize=6.6,
               handlelength=2, columnspacing=1, handletextpad=.5)
    fig.savefig(HERE / f"figures/accuracy-{lang}.pdf")


def case(example, lang):
    t = TEXT[lang]
    fig, ax = plt.subplots(figsize=(3.5, 2.15), layout="constrained")
    labels, speeds = example["times"], example["observed"]
    where = {label: i for i, label in enumerate(labels)}
    ax.plot(range(len(labels)), speeds, color=INK, linewidth=1.7, label=t["measured"])
    for run, color in zip(example["forecasts"], (BLUE, TEAL, ORANGE)):
        start = where[run["issued"]]
        ax.plot(range(start, start + 13), [speeds[start], *run["speeds"]], "--", color=color, linewidth=1.35,
                label=t["issued"].format(run["issued"]))
        ax.plot(start, speeds[start], "o", color=color, markersize=4)
    ax.axhline(40, color="#B23A2E", linewidth=.9, linestyle=(0, (1, 1.5)))
    ax.text(0, 41.5, t["threshold"], color="#B23A2E", fontsize=6.6)
    ticks = [i for i, label in enumerate(labels) if label.endswith((":00", ":30"))]
    ax.set(xticks=ticks, xticklabels=[labels[i] for i in ticks], ylim=(0, 80), ylabel=t["speed"], xlabel=t["time"])
    ax.legend(frameon=False, fontsize=6.6, loc="upper right", handlelength=2.2)
    fig.savefig(HERE / f"figures/case-{lang}.pdf")


if __name__ == "__main__":
    for lang in ("en", "fr"):
        accuracy(read("test_neuf_jours.json"), lang)
        case(read("exemple.json"), lang)
