# Vitesses de Marrakech et transfert du LSTM

## Provenance

Le fichier [ride_inventory.csv](ride_inventory.csv) est la copie intégrale de l’inventaire publié par Abderrazak Goucheg, Abdelouahed Tajer et Zakaria Boulghasoul (2026), [Smartphone IMU/GNSS dataset of urban 50 cc scooter riding in Marrakech, Morocco](https://data.mendeley.com/datasets/ydxdfm547d/1), Mendeley Data, version 1, [DOI 10.17632/ydxdfm547d.1](https://doi.org/10.17632/ydxdfm547d.1). Licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). L’empreinte SHA-256 du fichier correspond à celle du catalogue Mendeley. Les traces GPS individuelles sont absentes du projet.

L’inventaire couvre 26 trajets anonymisés d’un même conducteur de scooter à Marrakech, en octobre et novembre 2026. Les horaires absolus sont absents. Il ne permet pas d’estimer le trafic automobile simultané aux 51 carrefours. Les moyennes suivantes sont calculées sur les vitesses moyennes de chaque trajet, sans pondération par la durée.

| Période fournie | Trajets | Vitesse moyenne (km/h) |
|---|---:|---:|
| Matin | 7 | 26,40 |
| Midi | 10 | 30,46 |
| Après-midi | 9 | 30,18 |

## Transformation et simulation

[prepare_commutes.py](../../tools/prepare_commutes.py) utilise uniquement les champs `speed_mean_kmh` et `part_of_day`. Il vérifie l’empreinte du fichier, lit les [axes OpenStreetMap](../../tools/MARRAKECH_ROADS.md) et crée une journée fictive. La graine est 20261201. À chaque pas de 20 minutes, le script tire une moyenne commune à l’axe et une moyenne propre à chaque point. Le mélange arbitraire 70 % et 30 % crée une corrélation visuelle. Les pas de 5 minutes sont interpolés linéairement. Les tranches 6–11 h, 11–15 h et 15–20 h utilisent respectivement les groupes matin, midi et après-midi. Les autres créneaux utilisent l’ensemble des 26 valeurs. Les tranches, les poids et les affectations aux rues sont des hypothèses de simulation.

Depuis le dossier `microservices`, `python3 tools/prepare_commutes.py --city marrakech` avec NumPy reproduit le CSV compressé dans `traffic/src/main/resources/commute/` et les statistiques dans `inference/marrakech.json`. Pour Los Angeles, `--city la` demande le dépôt complet avec `../data/raw/` et `../results/pilot-228/checkpoints/`. Les données et les poids nécessaires à l’exécution sont déjà fournis.

## Modèle

Le modèle temporel partagé du projet `pilot-228/shared-0.pt` applique les mêmes poids à toutes les séries indépendamment. Le service centre et réduit chaque entrée en km/h par la moyenne des 26 trajets (29,2692) et leur écart-type population (6,1568), puis inverse cette transformation sur les 12 sorties. Il borne les vitesses prévues entre 0 et 150 km/h. Aucun graphe californien ni poids propre à une station de Los Angeles n’intervient à Marrakech.

Le modèle n’a été ni réentraîné ni évalué localement. Le transfert repose sur l’hypothèse que les variations normalisées peuvent se ressembler. Les vitesses de scooter et celles d’un flux automobile peuvent différer. Pour mesurer l’erreur par horizon, il faudrait des séries horodatées sur chaque axe, avec des relevés futurs réservés au test.

## Import CSV local

Le modèle téléchargeable contient les points de prévision traversés par l’itinéraire choisi. Le bouton d’import est disponible uniquement pour un trajet qui en comporte. Son en-tête contient `timestamp` puis les identifiants locaux dans l’ordre du trajet. Le séparateur est la virgule, le séparateur décimal le point et le format horaire `AAAA-MM-JJTHH:mm`. Il faut 12 lignes de la même date, à 5 minutes d’intervalle, avec des vitesses de 0 à 150 km/h. Le dernier relevé est compris entre 00 h 55 et 22 h 55.

Le navigateur vérifie le fichier et envoie à `POST /api/commute/marrakech` les champs `day`, `time`, `sensorIds` et `window` (12 lignes × nombre de points). Seuls les points transmis reçoivent une prévision. L’API renvoie `source=import` et `experimental=true`. Le profil de référence du scooter reste utilisé pour la normalisation. Le service de prévision traite les valeurs en mémoire, sans écriture en base ni sauvegarde dans les favoris.
