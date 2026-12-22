# UrbanFlow Smart — Révision de l’article

Imrane Lakniti, Soufiane Fijaoui et Aymen El-Byazi · École Marocaine des Sciences de l’Ingénieur, Marrakech

**Question de recherche.** Quand le voisinage aide-t-il à prévoir la vitesse du trafic, et le graphe de distances apporte-t-il davantage que la simple mise en commun des observations ? UrbanFlow Smart étudie cette question sur PeMSD7-M, qui couvre 44 jours ouvrés de mai et juin 2012 dans le district de Los Angeles. Le benchmark initial porte sur 26 capteurs. Les essais révisés s’étendent aux 228 capteurs du même jeu, aux mêmes dates. [Yu et al., IJCAI 2018](https://www.ijcai.org/proceedings/2018/505)

## Résultats de l’article initial

Le tableau reprend les scores publiés aux tableaux 3 et 4. La MAE et le RMSE globaux couvrent les 12 horizons. Les écarts-types sont ceux de trois graines. La persistance est déterministe et les 26 LSTM indépendants ont été évalués sur une seule graine.

| Modèle | MAE globale (mph) | RMSE global (mph) | RMSE à 30 min (mph) | RMSE à 60 min (mph) | MAPE à 15 / 30 / 60 min (%) |
| --- | ---: | ---: | ---: | ---: | --- |
| Persistance | 4,03 | 8,06 | 7,71 | 11,19 | 6,71 / 10,16 / 15,60 |
| LSTM partagé | 4,01 ± 0,02 | 7,19 ± 0,03 | 7,02 ± 0,02 | 9,67 ± 0,05 | 6,80 / 10,64 / 16,60 |
| 26 LSTM indépendants | 3,92 | 6,95 | 6,83 | 9,27 | 6,86 / 10,41 / 15,52 |
| GCN-LSTM de distances | 3,92 ± 0,05 | 6,99 ± 0,03 | 6,87 ± 0,01 | 9,31 ± 0,07 | 6,84 / 10,53 / 15,92 |
| GCN-LSTM sans arêtes | 3,92 ± 0,06 | 7,13 ± 0,01 | 6,99 ± 0,01 | 9,58 ± 0,01 | 6,63 / 10,42 / 16,27 |
| GCN-LSTM aléatoire | 3,90 ± 0,01 | 6,92 ± 0,02 | 6,78 ± 0,02 | 9,24 ± 0,04 | 6,77 / 10,39 / 16,16 |
| GCN-LSTM de distances, 2 couches | 3,94 ± 0,04 | 6,89 ± 0,04 | 6,81 ± 0,03 | 9,13 ± 0,07 | 6,81 / 10,60 / 15,83 |

- Le minimum de RMSE revient au graphe aléatoire à 30 min et au graphe de distances à deux couches à 60 min. La page 4 de l’article fourni présente déjà cette distinction. La comparaison 6,99 contre 7,19 mph porte sur l’ensemble des horizons, dont le dernier est à une heure.
- Face au LSTM partagé, le graphe de distances réduit le RMSE global de 0,20 mph. Pour la graine 0, la MAE diminue sur sept des neuf jours du test, avec un gain moyen de 0,103 mph (IC bootstrap par jour à 95 % de 0,047 à 0,159). Le graphe aléatoire et les LSTM indépendants ont un RMSE global légèrement inférieur. Les écarts de MAE par jour avec ces deux références restent incertains.
- À 15 min, le modèle sans arêtes a la meilleure MAE, à 2,67 mph contre 2,72 pour le graphe de distances. Pour les vitesses observées sous 40 mph, la persistance atteint 7,04 mph de MAE contre 7,61 pour ce graphe. La MAPE figure au tableau 4. La plus petite vitesse du test initial était de 4,9 mph, ce qui a permis de calculer la MAPE sur tous les points sans correction de dénominateur.
- Le coût initial du GCN-LSTM de distances est de 26 188 paramètres et 103 s d’entraînement en moyenne, contre 466 232 paramètres et 178 s cumulées pour les 26 LSTM indépendants. Les 0,42 ms rapportées pour le GCN-LSTM concernent le calcul d’une fenêtre sur CPU. La latence du service nécessite une mesure qui inclut la requête et le traitement côté API.

La figure 1 reprend les coordonnées de `PeMSD7_M_Station_Info_228.csv`. Les vitesses proviennent de `PeMSD7_V_228.csv` et les distances routières, en mètres, de `PeMSD7_W_228.csv`. Les distances sont divisées par 10 000 avant application du noyau gaussien. Les indices de colonnes, à partir de zéro, sont `0, 1, 4, 7, 8, 11, 15, 108, 109, 114, 115, 118, 120, 123, 124, 126, 127, 129, 130, 132, 133, 136, 139, 144, 147, 216`. Le contrôle aléatoire initial a 75 arêtes non orientées de poids unitaire, tandis que les poids du graphe de distances suivent le noyau gaussien seuillé. [Dépôt STGCN](https://github.com/VeritasYin/STGCN_IJCAI-18) · [Exemple Keras](https://keras.io/examples/timeseries/timeseries_traffic_forecasting/)

## Protocole pour évaluer la topologie et les transitions

Les comparaisons conservent 12 observations à cinq minutes et 12 horizons, un découpage chronologique par jours entiers de 26/9/9 et une normalisation estimée sur le train. Chaque architecture sélectionne ses hyperparamètres et son checkpoint par validation. Les scores sur test doivent donner les écarts entre modèles par jour et par graine, avec le coût cumulé des 26 réseaux indépendants. Les fenêtres se recouvrent et les capteurs sont corrélés. Le Wilcoxon historique par capteur (`p = 0,015`, graine 0) reste descriptif. Le jour de test sert d’unité pour quantifier l’incertitude.

Le calcul révisé de la MAPE exclut les observations de valeur absolue inférieure à 1 mph et rapporte le nombre de points retenus. La MAE et le RMSE utilisent toutes les observations évaluables. Le seuil de 1 mph est un paramètre de la métrique.

Les graphes de distances pondéré et binaire, ainsi que plusieurs graphes aléatoires, servent à contrôler respectivement les poids et l’organisation des arêtes. Les réarrangements à degrés préservés contrôlent la distribution des degrés en plus de la densité. La moyenne régionale, le LSTM avec représentation apprise du capteur et la persistance saisonnière à la même heure du jour ouvré précédent distinguent signal régional, spécialisation et saisonnalité. Dans l’article initial, une fois le profil horaire d’entraînement soustrait, la corrélation des résidus atteint 0,32 pour les voisins et 0,21 pour les autres paires, contre 0,466 et 0,449 sur les vitesses brutes. Un avantage reproductible du graphe de distances sur les graphes de contrôle et la moyenne régionale est le critère d’un apport de la topologie à la prévision.

Le GCN-LSTM avec porte concatène la vitesse locale et le signal spatial modulé, `z = concat(v, g × GCN(X))`, où `g ∈ (0, 1)` est calculée à partir des seules observations passées. L’évaluation compare la variante sans porte à la variante avec porte sous la même perte, puis compare les pertes à architecture identique. Les écarts globaux complètent des mesures sur les entrées en congestion, les congestions stables et les retours à la circulation fluide. La précision, le rappel et le retard de détection des entrées complètent la MAE et le RMSE. Le seuil de congestion, la durée minimale et le poids de la perte sont figés avant le test. Les valeurs de `g` par régime décrivent le comportement interne du modèle. Leur interprétation dépend des gains observés dans les ablations.

La règle de détection confirme un changement d’état lorsque deux mesures consécutives, espacées de cinq minutes, se trouvent du même côté du seuil après un état antérieur confirmé. Le seuil observé reste fixé à 40 mph pour les comparaisons. Le seuil appliqué aux prévisions est choisi parmi 36, 38, 40, 42 et 44 mph selon le meilleur F1 à 15 min sur validation. À chaque horizon, l’appariement entre entrées prévues et observées se fait par capteur et par jour, avec une tolérance de ±15 min. Le retard de datation d’une entrée et le délai de disponibilité de l’alerte sont rapportés séparément. La précision et le rappel anticipés ne comptent comme succès que les alertes confirmées avant le début de la congestion observée.

## Résultats des nouvelles exécutions

### Corridor à 26 capteurs

Le pilote compare les modèles sur les mêmes jours avec une fenêtre d’entraînement sur huit et six époques finales. Les variantes apprises sont répétées sur les graines 0, 1 et 2. Pour une famille de graphes, l’écart-type résume la dispersion des moyennes entre les cinq graphes. [Résultats par jour, graine et graphe](../results/pilot-26/results.json)

| Modèle ou contrôle | MAE globale (mph) | RMSE global (mph) |
| --- | ---: | ---: |
| LSTM partagé | 4,407 ± 0,111 | 7,761 ± 0,008 |
| 26 LSTM indépendants | 4,412 ± 0,084 | 7,695 ± 0,017 |
| LSTM partagé avec représentation du capteur | 4,401 ± 0,114 | 7,730 ± 0,009 |
| LSTM avec moyenne régionale | 4,290 ± 0,061 | 7,514 ± 0,030 |
| GCN-LSTM de distances | 4,392 ± 0,093 | 7,623 ± 0,014 |
| Graphe de distances binaire | 4,399 ± 0,094 | 7,626 ± 0,016 |
| GCN-LSTM sans arêtes | 4,272 ± 0,029 | 7,589 ± 0,017 |
| Cinq graphes aléatoires de même densité | 4,384 ± 0,017 | 7,589 ± 0,013 |
| Cinq graphes aléatoires à poids appariés | 4,382 ± 0,016 | 7,583 ± 0,011 |
| Cinq graphes réarrangés à degrés conservés | 4,380 ± 0,013 | 7,572 ± 0,029 |
| Graphe physique, poids permutés | 4,395 ± 0,004 | 7,623 ± 0,008 |

La moyenne régionale réduit le RMSE davantage que le graphe de distances. Le contrôle sans arêtes réduit la MAE de 0,120 mph face au GCN-LSTM de distances, avec un IC bootstrap par jour à 95 % de 0,097 à 0,143 mph. Le classement de ces références est propre au pilote. Les contrôles à même densité, à poids appariés et à degrés conservés obtiennent tous un RMSE moyen inférieur au graphe physique dans cette exécution. [Comparaison des graphes et références](../results/pilot-26/figures/overall_rmse.png)

### Porte et pertes de transition

La comparaison sans porte reprend la configuration temporelle et spatiale du modèle avec porte. La pondération des transitions est sélectionnée sur validation. Le tableau donne les moyennes sur les trois graines du pilote. Le rappel en avance à 15 min exige que l’alerte soit confirmée avant l’entrée observée.

| Configuration | MAE globale (mph) | MAE à l’entrée (mph) | MAE à la sortie (mph) | Rappel en avance à 15 min |
| --- | ---: | ---: | ---: | ---: |
| Sans porte, MSE | 4,392 | 16,035 | 12,545 | 15,5 % |
| Porte, MSE | 4,323 | 16,384 | 12,440 | 13,4 % |
| Sans porte, MSE pondérée | 4,496 | 15,752 | 12,285 | 11,1 % |
| Porte, MSE pondérée | 4,434 | 16,056 | 12,148 | 14,5 % |
| Porte, MAE | 4,036 | 17,599 | 13,559 | 13,6 % |
| Porte, Huber | 4,050 | 17,053 | 13,803 | 14,5 % |

Avec la MSE, la porte réduit la MAE globale de 0,069 mph (IC bootstrap par jour à 95 % de 0,061 à 0,075). La MAE à l’entrée augmente et le rappel en avance baisse. La perte pondérée améliore les erreurs de transition par rapport à la porte avec MSE et dégrade la MAE globale. Pour la porte avec MSE, la médiane est d’environ 0,53 en circulation fluide, 0,57 à l’entrée et 0,65 en congestion stable (moyenne des médianes par graine). La porte sans arêtes varie elle aussi selon le régime. Cette observation limite l’interprétation de la valeur de la porte comme mesure de l’utilité des voisins. [Distribution de la porte par régime](../results/pilot-26/figures/gate_by_regime.png)

L’étude des optimiseurs complète l’analyse. À six époques, Adagrad et RMSprop obtiennent ici un RMSE de 7,528 et 7,538 mph, contre 7,623 pour Adam. Ce classement correspond au budget commun du pilote. [Courbes de validation](../results/pilot-26/figures/learning_curves.png)

### Corridor à 26 capteurs avec toutes les fenêtres

Une seconde exécution utilise les 6 890 fenêtres d’entraînement, les trois mêmes graines, deux configurations de calibration sur huit époques et un plafond final de 18 époques. Elle compare le LSTM partagé et les graphes de distances ou aléatoires de même densité. [Résultats par jour, graine et graphe](../results/full-windows-26/results.json)

| Modèle | MAE globale (mph) | RMSE global (mph) |
| --- | ---: | ---: |
| Persistance | 4,032 | 8,059 |
| LSTM partagé | 4,071 ± 0,046 | 7,294 ± 0,009 |
| GCN-LSTM de distances | 4,006 ± 0,039 | 7,023 ± 0,027 |
| Cinq graphes aléatoires de même densité | 3,991 ± 0,016 | 7,032 ± 0,019 |

Le GCN-LSTM de distances réduit le RMSE de 0,271 mph face au LSTM partagé. Il réduit la MAE moyenne de 0,065 mph (IC bootstrap par jour à 95 % de 0,012 à 0,116). Son RMSE est proche de la moyenne des graphes aléatoires. La MAE appariée des contrôles aléatoires est inférieure de 0,015 mph en moyenne, avec un intervalle qui couvre les deux sens d’effet (−0,045 à 0,015 mph pour aléatoire moins distance). Les deux budgets d’entraînement donnent des classements différents en RMSE. Le plus proche capteur se trouve à une distance variable dans le corridor. Les quatre quartiles de cette distance montrent un gain de MAE du GCN-LSTM face au LSTM partagé compris entre 0,85 % et 2,59 %, avec le plus grand gain dans le troisième quartile. [Comparaison du RMSE](../results/full-windows-26/figures/overall_rmse.png)

### Réseau à 228 capteurs

Ce pilote utilise une fenêtre d’entraînement sur huit, une grille de deux configurations par architecture principale et six époques finales. La validation et le test couvrent chacun 2 385 fenêtres. Les écarts-types des modèles appris portent sur trois graines. La ligne des graphes aléatoires présente la moyenne des cinq graphes et l’écart-type entre leurs moyennes sur trois graines. [Résultats par jour, graine et graphe](../results/pilot-228/results.json)

| Modèle | MAE globale (mph) | RMSE global (mph) |
| --- | ---: | ---: |
| Persistance | 3,598 | 7,160 |
| Persistance du jour ouvré précédent | 4,574 | 8,830 |
| LSTM partagé | 3,847 ± 0,059 | 6,866 ± 0,006 |
| GCN-LSTM de distances | 3,777 ± 0,017 | 6,740 ± 0,014 |
| Cinq graphes aléatoires de même densité | 3,779 ± 0,005 | 6,704 ± 0,003 |

Le graphe de distances gagne en MAE face au LSTM partagé sur les neuf jours de test (gain moyen de 0,070 mph, IC bootstrap par jour à 95 % de 0,056 à 0,082). Les cinq graphes aléatoires obtiennent chacun un RMSE inférieur. En MAE, l’écart moyen entre le graphe de distances et la moyenne aléatoire vaut 0,001 mph, avec un intervalle de −0,003 à 0,006. L’expérience à 228 capteurs porte sur les contrôles de densité. Les contrôles qui gardent les degrés ou les poids sont évalués sur le corridor à 26 capteurs.

Sur le réseau complet, la corrélation des résidus d’entraînement est de 0,340 entre stations reliées et de 0,182 entre les autres stations. Le graphe comporte 832 arêtes réparties en onze composantes, dont trois stations isolées. À 15 min, le GCN-LSTM de distances apparie 83,1 % des entrées en congestion avec une précision de 77,0 %. Il en détecte 16,1 % strictement avant l’entrée observée et le retard médian parmi les événements appariés est de cinq minutes. La persistance apparie 99,6 % des entrées dans la tolérance de ±15 min, avec un rappel en avance de 0 %. [Courbes par horizon](../results/pilot-228/figures/horizon_accuracy.png) · [Détection des entrées](../results/pilot-228/figures/onset_detection.png)

### Latence du calcul du modèle

Les mesures CPU ont été effectuées après les entraînements, sur Apple M4 avec quatre threads PyTorch, une fenêtre complète par appel, 30 échauffements et 200 répétitions chronométrées par checkpoint. Le tableau donne la moyenne des médianes et des p95 des trois graines. La mesure couvre le calcul du modèle sur la fenêtre déjà standardisée.

| Modèle | Capteurs | Médiane moyenne (ms) | p95 moyen (ms) |
| --- | ---: | ---: | ---: |
| GCN-LSTM de distances, toutes les fenêtres | 26 | 0,178 | 0,192 |
| LSTM indépendants, pilote | 26 | 0,394 | 0,444 |
| GCN-LSTM à porte, pilote | 26 | 0,195 | 0,211 |
| GCN-LSTM de distances, pilote | 228 | 0,869 | 0,952 |

[Mesures à 26 capteurs](../results/pilot-26/latency.json) · [Mesures du corridor avec toutes les fenêtres](../results/full-windows-26/latency.json) · [Mesures à 228 capteurs](../results/pilot-228/latency.json)

## Travaux proches et portée de la contribution

- **AGCRN** apprend une représentation propre à chaque capteur et une adjacence issue des données. C’est un précédent pour l’adaptation par capteur et un point de comparaison pour le contrôle par représentation apprise. [Bai et al., NeurIPS 2020](https://papers.neurips.cc/paper_files/paper/2020/hash/ce1aad92b939420fc17005e5461e6f48-Abstract.html)
- **D²STGNN** estime par une porte la part du signal à transmettre à son module de diffusion. La porte utilise des représentations du capteur et du calendrier, et le modèle apprend aussi un graphe dynamique. [Shao et al., PVLDB 2022, § 4.2](https://www.vldb.org/pvldb/vol15/p2733-shao.pdf)
- **Frigate** attribue à chaque arête un poids sigmoïde calculé à partir de sa représentation positionnelle, au sein d’un modèle combinant GNN et LSTM. [Gupta et al., KDD 2023, § 3.1](https://arxiv.org/html/2306.08277)
- **CD-MRFG** utilise le calendrier pour pondérer plusieurs ordres de propagation dans ASTGCN et examine les poids par période de trafic. [Zhang et al., Modelling 2026, § 4.3 et § 5.6](https://doi.org/10.3390/modelling7040157)

La contribution proposée est l’évaluation contrôlée de l’utilité du voisinage pendant les entrées et sorties de congestion, avec une porte simple sur un graphe de distances fixe et des contrôles spatiaux de structure connue. Les variantes à porte et sans porte comparent l’intérêt de cette modulation. Les comparaisons avec les graphes réarrangés et la moyenne régionale répondent séparément à la question de la topologie.

Les exécutions restent limitées à neuf jours de test issus d’un seul réseau californien. La calibration à dix essais et les ablations complètes sur toutes les fenêtres sont disponibles dans le profil `study`. Le pilote à 228 capteurs et l’essai de toutes les fenêtres à 26 capteurs couvrent le noyau de la comparaison avec les contrôles de même densité. Ils laissent ouverte la question d’un avantage reproductible de la topologie physique sur l’ensemble des contrôles après convergence.

## Vérification de l’API d’inférence

FastAPI charge le checkpoint CPU sélectionné. `POST /predict` reçoit `model`, `version`, `sensor_ids` dans l’ordre du checkpoint et `window` de taille `12 × N` en mph. Le champ facultatif `adjacency` contient les poids bruts symétriques du graphe sans boucles. Le service valide la matrice et vérifie sa cohérence avec le graphe du checkpoint lorsque le modèle utilise le voisinage. Les champs `requested_sensor_ids` et `horizon_steps` limitent la réponse après le calcul sur la fenêtre complète. Le service renvoie `speeds` en mph, les identifiants des colonnes retournées, la version, `latency_ms`, `gate_mean` pour le modèle à porte et la première échéance inférieure au seuil d’alerte du checkpoint par capteur sélectionné. Le seuil par défaut vaut 40 mph.

```sh
# Test en mémoire
.venv/bin/python api_smoke.py results/pilot-26/checkpoints/distance-0.pt --require-alert

# Serveur local dans un premier terminal
URBANFLOW_CHECKPOINT=results/pilot-26/checkpoints/distance-0.pt \
  .venv/bin/python -m uvicorn urbanflow.api:app_from_env --factory --host 127.0.0.1 --port 8765

# Test HTTP dans un second terminal
.venv/bin/python api_smoke.py results/pilot-26/checkpoints/distance-0.pt \
  --base-url http://127.0.0.1:8765 --require-alert
```

Le test utilise une fenêtre PeMSD7 de la partition de test. Il compare la prévision JSON au calcul direct de PyTorch, contrôle le filtrage par capteur et horizon, vérifie l’alerte et soumet une version, un ordre des capteurs et un graphe incompatibles. Avec `--base-url`, les requêtes passent par le serveur HTTP local. Ce parcours couvre le service d’inférence à partir du checkpoint exporté. La mesure des délais avec Spring Boot, PostgreSQL et le client web correspond à un parcours de déploiement distinct.

Le test en mémoire a réussi avec le LSTM partagé et le GCN-LSTM à porte à 26 capteurs, ainsi qu’avec le GCN-LSTM à 228 capteurs. Le test HTTP sur Uvicorn a réussi avec le GCN-LSTM pilote `results/pilot-26/checkpoints/distance-0.pt`. Chaque réponse filtrée à six horizons a comporté deux alertes. Les tests du GCN-LSTM à 26 et 228 capteurs ont également validé le rejet d’une adjacence incompatible.
