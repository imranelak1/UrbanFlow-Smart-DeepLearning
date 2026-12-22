# Carte hors ligne de Marrakech

Les neuf axes couvrent environ 34,53 km de voirie. Les 51 points d’échantillonnage sont virtuels. Chaque point correspond à un carrefour réel sur la carte. Les fichiers décrivent la géographie et ne contiennent aucune mesure de circulation.

| Axe | Sens | Premier et dernier repères | Identifiants locaux | Longueur |
| --- | --- | --- | --- | ---: |
| Bd Mohammed VI | Nord | Route d’Amizmiz → Route de Targa | 0–7 | 4,76 km |
| Bd Mohammed V | Est | Route de Targa → Rue Ibn Khaldoun | 8–15 | 2,87 km |
| Av. Guemassa | Est | Av. Omar Khayyam → Bd El Yarmouk | 16–20 | 6,03 km |
| Bd Allal El Fassi | Sud | Bd Abdelkrim El Khattabi → Av. Yacoub El Mansour | 21–25 | 3,22 km |
| Av. Hassan II | Ouest | Bd Mohammed V → Av. Essaouira | 26–30 | 1,99 km |
| Bd El Yarmouk | Sud | Bd Mohammed V → Rue Oqba Ben Nafaa | 31–34 | 2,56 km |
| Route des Remparts | Sud | Bd Oued Issil → Route Darih | 35–38 | 2,84 km |
| Route de Targa | Ouest | Bd Mohammed V → Route de la Ferraille | 39–42 | 4,37 km |
| Bd Abdelkrim El Khattabi | Nord | Bd Mohammed VI → Av. Abdelkrim Al Khatib | 43–50 | 5,89 km |

## Source et licence

Données cartographiques © [les contributeurs d’OpenStreetMap](https://www.openstreetmap.org/copyright), disponibles sous [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). La même licence s’applique aux deux bases dérivées [marrakech.json](../gateway/src/main/resources/static/map/marrakech.json) et [marrakech-roads.json](../gateway/src/main/resources/static/map/marrakech-roads.json).

L’extraction utilise [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API/Overpass_QL#Date) avec la date historique du 1ᵉʳ janvier 2026 à 00 h 00 UTC. L’emprise couvre 8,12° à 7,87° ouest et 31,54° à 31,72° nord. Les coordonnées sont des paires `[longitude, latitude]` en degrés WGS 84.

## Construction

- [marrakech_roads.py](marrakech_roads.py) assemble un graphe orienté à partir des nœuds de voirie, des sens uniques et des giratoires. Deux chaussées ne sont reliées que si elles partagent un nœud. Le script vérifie les noms des deux voies à chaque intersection ou sur les branches du même giratoire. Certains libellés sont abrégés et quelques translittérations harmonisées.
- Le plus court chemin relie les extrémités de chaque axe. Sa longueur utilise les mêmes facteurs locaux que la carte, soit 94 880 m par degré de longitude et 110 880 m par degré de latitude. Le script vérifie que les carrefours sélectionnés se présentent dans l’ordre prévu. Le tracé sert à la visualisation et ne tient pas compte des interdictions de tourner.
- Dans `marrakech-roads.json`, les tableaux `stops`, `sensorIds` et `coords` partagent le même ordre. Chaque paire de `coords` figure dans `path`, à six décimales. Les identifiants de 0 à 50 ne valent que pour ce jeu de données. Le champ `freeway` vaut zéro pour tous les axes.
- Dans `marrakech.json`, les couches `streets`, `arterials` et `freeways` règlent l’épaisseur du trait. Cette dernière couche regroupe les grands axes classés `trunk` ou `primary` dans OpenStreetMap. Les contours de végétation et d’eau sont fermés. La carte contient aussi 40 noms de lieux et 26 points d’intérêt.

## Régénération facultative

Depuis le dossier `microservices`, la première commande reconstruit les deux fichiers et la seconde vérifie leur contenu sans les modifier.

```sh
uv run --python 3.12 tools/marrakech_roads.py
uv run --python 3.12 tools/marrakech_roads.py --check
```

Le navigateur lit uniquement les fichiers livrés. Seule la reconstruction initiale nécessite de télécharger quatre extraits. Le script vérifie leurs empreintes SHA-256 et les conserve dans `~/.cache/urbanflow/marrakech-20260101`. L’option `--cache` permet de réutiliser un autre dossier contenant `main.json`, `streets.json`, `areas.json` et `labels.json`. En cas de saturation du serveur public, une nouvelle exécution reprend les téléchargements manquants. Pour des reconstructions fréquentes, `--endpoint` accepte l’adresse d’une instance Overpass disposant des données historiques.
