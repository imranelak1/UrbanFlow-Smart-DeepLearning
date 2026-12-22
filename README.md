# UrbanFlow Smart

**EMSI Marrakech · SAI-7 · Groupe 2 · Sujet 2.8**  
Imrane Lakniti, Soufiane Fijaoui et Aymen El-Byazi

UrbanFlow Smart prévoit la vitesse du trafic par pas de cinq minutes sur une heure. Le conducteur compare plusieurs heures de départ sur un même itinéraire pour arriver plus tôt ou passer moins de temps au volant.

## Application et microservices v1.1

**Los Angeles** rejoue neuf jours de données historiques provenant de 228 capteurs. **Marrakech** utilise des vitesses simulées ou importées par CSV. Le transfert du modèle à Marrakech reste expérimental.

Pour lancer l’application depuis la racine du dépôt, démarrez Docker avec Compose v2, puis exécutez ces commandes.

```sh
cd microservices
sh start.sh
```

Ouvrez la [carte](http://127.0.0.1:8080/) ou l’[espace Analyse](http://127.0.0.1:8080/analyse.html). Le script crée un fichier local `.env` au premier démarrage. Les cartes et les cinq modèles nécessaires sont inclus dans le dépôt.

| Ressource | Liens |
| --- | --- |
| Application | [Code et guide](microservices/) · [Configuration Docker](microservices/compose.yaml) |
| Conception | [Architecture](microservices/figures/architecture.pdf) · [Diagramme de séquence](microservices/figures/sequence.pdf) |
| Rapport final | [Français](microservices/rapport/UrbanFlow_Smart_Rapport_Final_FR.pdf) · [English](microservices/rapport/UrbanFlow_Smart_Rapport_Final_EN.pdf) · [Sources LaTeX](microservices/rapport/) |
| Vérification | [Tests](microservices/tests/) · [Mesures](microservices/mesures/) · [Travaux pratiques](microservices/COURS-ET-TP.md) |

## Étude de deep learning

L’étude compare les modèles LSTM et GCN-LSTM sur un corridor de 26 capteurs de Los Angeles. La combinaison finale exploite aussi le calendrier et le régime de vitesse. Elle est évaluée hors ligne. Les [résultats de l’application](microservices/mesures/test_neuf_jours.json) portent sur les modèles servis par l’API.

- [Télécharger le ZIP du notebook et de l’article](UrbanFlow_Smart_SAI7_G2_Livrable_DeepLearning.zip?raw=true)
- [Consulter le notebook avec les résultats et les graphiques](UrbanFlow_Smart_Colab.ipynb)
- [Lire l’article scientifique révisé](UrbanFlow_Smart_SAI7_G2_article_revise.pdf)
- [Télécharger le supplément avec les scripts, les poids et les résultats](UrbanFlow_Smart_SAI7_G2_Supplement.zip?raw=true)
- [Consulter les modèles PyTorch](urbanflow/models.py) et le [protocole expérimental](docs/article-revision.md)

## Exécuter le notebook dans Google Colab

1. Téléchargez le ZIP et décompressez-le.
2. Dans [Google Colab](https://colab.research.google.com/), ouvrez le menu **Fichier**, puis importez le fichier `UrbanFlow_Smart_Colab.ipynb` depuis votre ordinateur.
3. Choisissez **Exécution → Tout exécuter**. Un environnement CPU suffit pour rejouer les prévisions.

Le notebook contient les scripts et les poids entraînés. La première exécution télécharge les [données PeMSD7-M](https://github.com/VeritasYin/STGCN_IJCAI-18/tree/4ab75ab69af354d6a0ab86aefa082d389b187127/dataset) et vérifie leurs empreintes SHA-256. L’entraînement de démonstration est facultatif et désactivé par défaut.

## Vérifier les résultats en local

Depuis la racine du dépôt, utilisez Python 3.12 et un terminal macOS ou Linux. Le script `fetch_data.py` télécharge les [trois fichiers PeMSD7-M](data/README.md) et vérifie leurs empreintes. Les commandes suivantes extraient les poids du supplément et rejouent les prévisions sans réentraînement.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python fetch_data.py
unzip -q UrbanFlow_Smart_SAI7_G2_Supplement.zip '*/results/*/checkpoints/*.pt' '*/results/statistical-26/model.npz'
cp -R UrbanFlow_Smart_SAI7_G2_Supplement/results/. results/
python verify_replay.py
```

Le [notebook local](UrbanFlow_Smart.ipynb) utilise les mêmes fichiers. Le [guide des expériences](BENCHMARK.md) explique comment entraîner et comparer les modèles.

## Résultats de l’étude sur les neuf jours de test

Les erreurs portent sur les 26 capteurs et les douze horizons. Les vitesses sont exprimées en miles par heure (mph).

| Méthode | MAE (mph) | RMSE (mph) |
| --- | ---: | ---: |
| GCN-LSTM de référence, moyenne de trois modèles | 3,973 | 6,977 |
| Combinaison finale | 3,085 | 5,622 |

La RMSE diminue de 19,4 %. À l’horizon de 15 minutes, la combinaison anticipe 93 débuts de congestion sur 401, contre 52 pour la référence. Le nombre de fausses alertes passe de 58 à 75.
