# UrbanFlow Smart · Benchmark révisé

Prévision supervisée de la vitesse à 12 horizons de cinq minutes sur PeMSD7-M. Ce dépôt reconstruit le protocole décrit dans les PDF fournis. [Révision de l’article](docs/article-revision.md) · [Données et provenance](data/README.md)

L’[assistant de trajet UrbanFlow](microservices/README.md) exploite les modèles entraînés sur Los Angeles. Le conducteur choisit librement son départ et sa destination dans les [réseaux routiers locaux](microservices/tools/DRIVE_GRAPH.md). La carte distingue les portions avec prévision de celles estimées selon le type de voie. À Los Angeles, les prévisions utilisent les 228 capteurs et les neuf jours de test. Le mode expérimental de Marrakech utilise un LSTM partagé avec des [vitesses simulées à partir de 26 trajets de scooter ou importées par CSV](microservices/demo/marrakech/README.md). Les deux modes comparent le temps au volant et l’heure d’arrivée. L’espace Analyse permet d’évaluer les prévisions.

## Notebook de démonstration

[UrbanFlow_Smart.ipynb](UrbanFlow_Smart.ipynb) présente les données, les implémentations, les résultats et une prédiction via FastAPI. L’exécution utilise les checkpoints sauvegardés. La cellule d’entraînement rapide est désactivée par défaut.

La combinaison améliorée atteint **5,622 mph de RMSE** sur les neuf jours de test du corridor à 26 capteurs, contre **6,977 mph** pour la moyenne des trois prévisions du GCN-LSTM de référence. Le notebook rejoue cette combinaison à partir des poids archivés. [Comparaison, alertes et reproduction](docs/accuracy-improvements.md)

Après l’installation des dépendances du projet, préparer JupyterLab et le noyau **Python (UrbanFlow)**.

```sh
uv pip install --python .venv/bin/python jupyterlab
.venv/bin/python -m ipykernel install --prefix .venv --name urbanflow --display-name 'Python (UrbanFlow)'
.venv/bin/jupyter lab UrbanFlow_Smart.ipynb
```

## Installation et données

```sh
uv venv --python 3.12 .venv
uv pip sync --python .venv/bin/python requirements.lock
```

Les trois CSV sont attendus dans `data/raw`. Leur acquisition depuis le commit STGCN épinglé et la vérification SHA-256 figurent dans [la documentation des données](data/README.md).

## Lancer les expériences

```sh
.venv/bin/python experiments.py --profile study --suite all --nodes 26 --output results/study-26
.venv/bin/python experiments.py --profile study --suite core --nodes 228 --output results/study-228
```

Le programme réutilise les essais et checkpoints déjà terminés quand on relance la même commande. Utiliser un dossier différent pour chaque protocole. `--suite all` exécute les références temporelles, les contrôles de graphe, les variantes à porte et les optimiseurs. `core` compare le LSTM partagé, le GCN-LSTM de distances et cinq graphes aléatoires. Les groupes `topology`, `transitions` et `optimizers` permettent de lancer un volet ciblé.

Le profil `study` utilise les 6 890 fenêtres d'entraînement, la même fonction de sélection (MSE normalisée sur validation) et jusqu’à dix essais par architecture. La grille fixe à l’avance tailles, taux, dropout, profondeur récurrente et, pour le GCN, largeur et profondeur spatiales. Chaque essai de calibration utilise la graine 0, 25 époques au maximum et un plafond de temps commun à une taille de réseau, vérifié en fin d’époque. Les modèles finaux utilisent les graines 0, 1 et 2, et jusqu'à 60 époques par essai. Le programme double le plafond si la meilleure validation survient dans les huit dernières époques. Les LSTM indépendants ont chacun leurs paramètres et gradients. La configuration et le critère de sélection sont communs à ces 26 réseaux, dont le coût est rapporté pour l’ensemble.

Les contrôles de structure réutilisent la configuration GCN à une couche sélectionnée sur validation. La moyenne régionale exclut le capteur dont on prédit la vitesse, puis est standardisée avec des statistiques du train. Pour comparer les pertes, l’architecture et le taux du modèle à porte restent fixes. Le poids de transition est choisi sur validation. Chaque optimiseur a trois couples de paramètres proposés et le même plafond de calibration. Les courbes de validation permettent aussi de comparer les optimiseurs à époque fixe.

Pour évaluer les optimiseurs au même plafond de 25 époques, lancer `--profile study --suite optimizers --epochs 25 --fixed-epoch-budget`. Pour le budget de convergence, lancer la même suite avec les réglages finaux de `study`, dans un autre dossier de sortie. La calibration et les graines restent identiques.

Le profil `pilot` utilise un pas de sous-échantillonnage de 8 sur l'entraînement, une grille de deux configurations pour les architectures principales, trois époques de calibration et six époques finales par défaut. La validation et le test utilisent toutes les fenêtres. On peut reproduire les exécutions pilotes à 26 et 228 capteurs avec les options ci-dessous.

```sh
.venv/bin/python experiments.py --profile pilot --suite all --nodes 26 --output results/pilot-26 --threads 4 --epochs 6 --tune-epochs 3
.venv/bin/python experiments.py --profile pilot --suite core --nodes 228 --output results/pilot-228 --threads 4 --epochs 6 --tune-epochs 3
.venv/bin/python experiments.py --profile pilot --suite core --nodes 26 --training-stride 1 --output results/full-windows-26 --threads 3 --epochs 18 --tune-epochs 8
```

### Lire les sorties

- `results.json` contient le protocole, les courbes de sélection, les scores de chaque graine, les écarts-types, les différences appariées par jour et graine, les intervalles bootstrap par jour et les diagnostics de graphe. Les écarts de MAE positifs favorisent le modèle après « minus » dans le nom de la comparaison.
- Les variantes d’un même ensemble de graphes sont moyennées à l’intérieur de chaque jour et graine. Le bootstrap rééchantillonne les neuf jours et conserve les mesures appariées.
- Le JSON donne aussi la variation de MAE entre le LSTM partagé et le GCN-LSTM physique par quartile de distance routière au capteur le plus proche.
- La MAE et le RMSE sont en mph. La MAPE exclut les observations sous 1 mph en valeur absolue et rapporte la couverture. Chaque horizon de classement des entrées en congestion utilise une seule prédiction par capteur et créneau.
- Chaque checkpoint contient le modèle et sa version, les poids, l’ordre des capteurs, les statistiques du train et, selon le modèle, l’adjacence. Le fichier JSON enregistre l’empreinte SHA-256.
- Pour les alertes, une détection appariée avec la vérité peut arriver après l’événement réel. Les métriques d’anticipation comptent uniquement les alertes confirmées avant l’entrée observée en congestion.

```sh
.venv/bin/python make_figures.py results/pilot-26/results.json
.venv/bin/python make_figures.py results/pilot-228/results.json
.venv/bin/python benchmark_latency.py --results results/pilot-26/results.json --output results/pilot-26/latency.json
.venv/bin/python benchmark_latency.py --results results/pilot-228/results.json --output results/pilot-228/latency.json
.venv/bin/python api_smoke.py results/pilot-26/checkpoints/distance-0.pt --require-alert
```

Le benchmark de latence mesure un calcul CPU par fenêtre complète après échauffement. Exécuter les mesures séquentiellement après arrêt des entraînements concurrents. Le [document de révision](docs/article-revision.md#vérification-de-lapi-dinférence) détaille le test FastAPI, les champs vérifiés et sa portée.
