# UrbanFlow Smart · Amélioration des prévisions

Sur les mêmes neuf jours de test et les mêmes 26 capteurs, la combinaison retenue abaisse le **RMSE de 6,977 à 5,622 mph**, soit **19,4 %**. La **MAE passe de 3,973 à 3,085 mph**, soit **22,4 %**. La référence est la moyenne des prévisions des trois GCN-LSTM de distances déjà entraînés sur toutes les fenêtres. [Résultats de la combinaison](../results/ensemble-context-ridge-26/results.json) · [Évaluation de la référence](../results/accuracy-26/results.json)

| Horizon | RMSE du GCN-LSTM (mph) | RMSE de la combinaison (mph) |
| :--- | ---: | ---: |
| 15 minutes | 4,707 | 4,249 |
| 30 minutes | 6,856 | 5,758 |
| 60 minutes | 9,322 | 6,959 |
| Global · 12 horizons | 6,977 | 5,622 |

## Modèles évalués

- **Régression régularisée**. Elle combine vitesses récentes, heure, jour ouvré et vitesses régionales. Sa pénalisation et son historique sont choisis sur validation. Le RMSE de test est de **6,063 mph**. [Résultats](../results/statistical-26/results.json)
- **Réseau avec calendrier**. Il prévoit la variation à partir de la dernière vitesse observée. Il utilise les vitesses locales, voisines et régionales, le jour de la semaine et un profil horaire appris sur les jours d’entraînement. Sur la validation, la variante à 60 minutes passe de **6,545 à 5,923 mph** en ajoutant le calendrier. Parmi les durées essayées avec calendrier, 30 minutes donnent le meilleur score de validation. Avec trois graines, le RMSE de test est de **5,699 mph**. Pour les premiers créneaux de la journée, le code répète la première observation du jour si l’historique disponible est plus court que l’historique demandé. Toutes les variantes gardent les mêmes heures d’émission. [Calibration](../results/accuracy-26/calibration.json) · [Résultats](../results/accuracy-26/results.json)
- **Combinaison retenue**. Elle combine les prévisions du réseau avec calendrier, de la régression, d’un profil horaire ajusté et des modèles précédents. Les poids sont positifs ou nuls et totalisent un. La validation jour par jour favorise la combinaison, à **5,758 mph**, face au réseau avec calendrier à **5,827 mph**. Le test est calculé après la sélection. Les poids et les empreintes des modèles sont archivés. [Poids de la combinaison](../results/ensemble-context-ridge-26/weights.json)

## Alertes de congestion

À 15 minutes, la combinaison repère **93 des 401 entrées en congestion avant leur début**, contre **52** pour la référence. Le nombre de fausses alertes passe de **58 à 75**, et le F1 des alertes appariées passe de **0,887 à 0,820**. Les seuils des alertes sont ajustés sur validation. Le meilleur RMSE de vitesse s’accompagne donc d’un compromis sur les alertes. [Métriques du test](../results/ensemble-context-ridge-26/results.json) · [Métriques de la référence](../results/accuracy-26/results.json)

## Rejouer ou réentraîner

Le notebook rejoue la combinaison avec ses poids sauvegardés. Le modèle avec calendrier est également compatible avec `POST /predict` lorsque FastAPI charge `results/accuracy-26/checkpoints/calendar_ensemble.pt`. La requête fournit six relevés à cinq minutes d’intervalle, les capteurs dans l’ordre, `issue_slot` (créneau à cinq minutes dans le jour) et `weekday` (lundi = 0). L’évaluation de cette amélioration porte sur le corridor à 26 capteurs de PeMSD7-M.

Les commandes suivantes refont les ajustements et écrivent les résultats dans des dossiers distincts. La combinaison reprend les GCN-LSTM à trois graines de l’expérience `full-windows-26`.

```sh
.venv/bin/python statistical_experiment.py --output results/statistical-26-replay
.venv/bin/python accuracy_experiment.py --output results/accuracy-26-replay
.venv/bin/python ensemble_experiment.py \
  --statistical results/statistical-26-replay/model.npz \
  --context results/accuracy-26-replay/checkpoints/calendar_ensemble.pt \
  --output results/ensemble-context-ridge-26-replay
```
