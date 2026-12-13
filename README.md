# UrbanFlow Smart · Deep Learning

**EMSI Marrakech · SAI-7 · Groupe 2 · Sujet 2.8**  
Imrane Lakniti, Soufiane Fijaoui et Aymen El-Byazi

UrbanFlow Smart utilise les vitesses mesurées par 26 capteurs de Los Angeles pour prévoir la circulation à des horizons de 5 à 60 minutes. Le projet compare les modèles LSTM et GCN-LSTM avec une combinaison qui exploite aussi le calendrier et le régime de vitesse.

## Livrable

- [Télécharger le ZIP du notebook et de l’article](UrbanFlow_Smart_SAI7_G2_Livrable_DeepLearning.zip?raw=true)
- [Consulter le notebook avec les résultats et les graphiques](UrbanFlow_Smart_Colab.ipynb)
- [Lire l’article scientifique révisé](UrbanFlow_Smart_SAI7_G2_article_revise.pdf)

## Exécuter le notebook dans Google Colab

1. Téléchargez le ZIP et décompressez-le.
2. Dans [Google Colab](https://colab.research.google.com/), ouvrez le menu **Fichier**, puis importez le fichier `UrbanFlow_Smart_Colab.ipynb` depuis votre ordinateur.
3. Choisissez **Exécution → Tout exécuter**. Un environnement CPU suffit pour rejouer les prévisions.

Le notebook contient les scripts et les poids entraînés. La première exécution télécharge les [données PeMSD7-M](https://github.com/VeritasYin/STGCN_IJCAI-18/tree/4ab75ab69af354d6a0ab86aefa082d389b187127/dataset) et vérifie leurs empreintes SHA-256. L’entraînement de démonstration est facultatif et désactivé par défaut.

## Résultats sur les neuf jours de test

Les erreurs portent sur les 26 capteurs et les douze horizons. Les vitesses sont exprimées en miles par heure (mph).

| Méthode | MAE (mph) | RMSE (mph) |
| --- | ---: | ---: |
| GCN-LSTM de référence, moyenne de trois modèles | 3,973 | 6,977 |
| Combinaison finale | 3,085 | 5,622 |

La RMSE diminue de 19,4 %. À l’horizon de 15 minutes, la combinaison anticipe 93 débuts de congestion sur 401, contre 52 pour la référence. Le nombre de fausses alertes passe de 58 à 75.
