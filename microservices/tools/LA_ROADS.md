# Les 228 stations de Los Angeles

[la-roads.json](../gateway/src/main/resources/static/map/la-roads.json) situe les 228 stations PeMSD7-M sur neuf autoroutes, dans les deux sens. Les 18 tronçons continus couvrent 211 lieux de mesure distincts. Ils permettent de choisir parmi 1 686 couples départ–arrivée, en suivant un seul sens sur une seule autoroute.

| Route | Sens | Lieux | Premier et dernier repères | Longueur approximative |
| --- | --- | ---: | --- | ---: |
| I-10 | Est | 14 | 20th St → Olympic Blvd | 23,03 km |
| I-10 | Ouest | 5 | Magnolia Ave → 18th St | 18,00 km |
| I-5 | Sud | 11 | State St → Firestone Blvd | 27,02 km |
| I-5 | Nord | 5 | Glenworth St → Telegraph Rd | 8,78 km |
| CA-60 | Est | 7 | Indiana St → Fairview Dr | 17,87 km |
| CA-60 | Ouest | 7 | Famosa St → Camulos St | 17,26 km |
| I-710 | Sud | 5 | Ford Blvd → Olanda St | 15,47 km |
| I-710 | Nord | 3 | Rosecrans Ave → Firestone Blvd | 5,44 km |
| I-405 | Sud | 29 | Olympic Blvd → Woodruff Ave | 45,75 km |
| I-405 | Nord | 31 | Clark Ave → Cotner Ave | 44,29 km |
| I-605 | Sud | 14 | Peck Rd → Carson St | 24,01 km |
| I-605 | Nord | 16 | Del Amo Blvd → Kaydel Rd | 22,79 km |
| I-105 | Est | 14 | Inglewood Ave → Laurelwood Ln | 23,78 km |
| I-105 | Ouest | 7 | Adoree St → Lemoli Ave | 19,74 km |
| CA-91 | Est | 20 | Hoover St → Andy St | 23,43 km |
| CA-91 | Ouest | 10 | Darvalle St → Paramount Blvd | 11,56 km |
| I-110 | Sud | 6 | Exposition Blvd → Hamilton Ave | 18,25 km |
| I-110 | Nord | 7 | 235th St → Slauson Ave | 19,94 km |

Les six trajets de la démo à 26 stations restent disponibles avec les mêmes repères. Par exemple, sur l’I-10 est, le trajet de Cimarron St à Olympic Blvd correspond aux indices 7 à 13 du tronçon étendu, soit les identifiants source `118, 114, 126, 109, 120, 115, 123`.

## Sources et interprétation

Le [fichier d’origine PeMSD7-M](https://github.com/VeritasYin/STGCN_IJCAI-18/blob/4ab75ab69af354d6a0ab86aefa082d389b187127/dataset/PeMSD7_M_Station_Info_228.csv) donne les coordonnées, l’autoroute et le sens en 2012. Les tracés et noms de rues proviennent de l’[U.S. Census Bureau, TIGER/Line 2025, Los Angeles County, All Roads](https://catalog.data.gov/dataset/tiger-line-shapefile-current-county-los-angeles-county-ca-all-roads). La voirie a pu changer depuis les mesures.

- Le script suit la chaussée correspondant au sens des stations. Il assemble uniquement les lignes dont les extrémités coïncident. Il vérifie la continuité du tracé et conserve les virages entre les stations.
- `coords` contient les points projetés sur la chaussée dans l’ordre de circulation. Tous figurent tels quels dans `path` en degrés, longitude puis latitude. La plus grande distance entre une station et sa projection est de 16,5 m environ.
- `stops` indique des rues ou autoroutes à moins de 250 m des points projetés. Ces noms permettent de reconnaître le secteur sans garantir l’existence d’une entrée ou d’une sortie. Les distances sont estimées dans un repère local en mètres, identique à celui de la carte.
- Dix-sept paires de stations partagent exactement la même position, le même sens et la même autoroute. Pour chaque lieu, `sensorGroups` conserve les identifiants source de toutes ses stations, et `sensorIds` retient le plus petit identifiant comme représentant. Les identifiants vont de 0 à 227 et correspondent aux colonnes des vitesses PeMSD7-M.
- La distance entre deux points de mesure consécutifs varie de 16 m à environ 7,68 km. Le tracé continu montre la chaussée. Seules les stations disposent d’une mesure ou d’une prévision. Le fichier ne définit aucune correspondance entre autoroutes et ne permet pas d’estimer une heure d’arrivée à une adresse.

## Régénération facultative

Depuis le dossier `microservices`, exécutez la commande suivante. Le script lit les stations dans `../data/raw` ou télécharge le fichier d’origine s’il est absent. Il télécharge également l’[archive des routes du comté](https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_06037_roads.zip) et vérifie les deux empreintes SHA-256. Le lancement de l’application utilise directement le fichier JSON fourni.

```sh
uv run --python 3.12 tools/la_roads.py
```

Pour utiliser des fichiers locaux, fournissez l’archive avec `--roads` et la table des 228 stations avec `--sensors`. Le script accepte également un CSV comportant les colonnes `sensorId,freeway,direction,latitude,longitude`. La table réduite à 26 stations ne suffit pas.

```sh
uv run --python 3.12 tools/la_roads.py --sensors ../data/raw/PeMSD7_M_Station_Info_228.csv \
  --roads tl_2025_06037_roads.zip --output /tmp/la-roads.json
cmp /tmp/la-roads.json gateway/src/main/resources/static/map/la-roads.json
```
