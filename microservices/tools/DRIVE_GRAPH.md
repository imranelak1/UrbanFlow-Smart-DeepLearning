# Calcul d’itinéraires hors ligne

Le navigateur peut relier deux points du réseau routier de Marrakech ou de Los Angeles. Il cherche les rues et les destinations dans le fichier local de la ville. Un clic sur la carte permet de choisir un autre point. Le calcul reste dans l’emprise de la ville sélectionnée.

Les fichiers [marrakech-drive.json.gz](../gateway/src/main/resources/static/map/marrakech-drive.json.gz) et [la-drive.json.gz](../gateway/src/main/resources/static/map/la-drive.json.gz) contiennent des données cartographiques © [les contributeurs d’OpenStreetMap](https://www.openstreetmap.org/copyright). Ces bases dérivées sont disponibles sous [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Construction du graphe

[drive_graph.py](drive_graph.py) relie les sommets consécutifs de chaque voie selon leurs identifiants OpenStreetMap. Un pont et la route qui passe en dessous restent distincts. Les intersections reposent sur des nœuds partagés. Les sens uniques sont respectés, y compris les voies inversées et les giratoires. Le script conserve la plus grande composante fortement connexe, où chaque nœud est accessible depuis tous les autres.

Le filtrage prend en compte les restrictions explicites pour les voitures, les véhicules motorisés et l’accès général. Les chemins piétons, les accès privés, les allées de stationnement et les voies à sens alterné sont écartés. Une barrière bloquante coupe la voie au lieu de raccorder artificiellement ses deux côtés. À Marrakech, les ruelles et les voies de service en pavés sans autorisation automobile explicite sont également écartées.

Ce graphe simplifié ne traite ni les relations d’interdiction de tourner ni les restrictions horaires. Il ne connaît pas les fermetures temporaires. Les vitesses par classe de route sont des hypothèses pour le calcul du trajet. Elles ne fournissent aucune information sur la limitation légale ou le trafic réel.

| Champ | Contenu après décompression du JSON |
| --- | --- |
| `nodes` | Paires `[longitude, latitude]` en degrés WGS 84 |
| `names` | Noms des voies, avec une chaîne vide à l’indice zéro |
| `ways` | Listes `[indice du nom, vitesse en km/h, sens unique, indices des nœuds, référence, classe OSM]` |
| `places` | Destinations `[nom, longitude, latitude, catégorie]` |

Tous les indices commencent à zéro. La valeur 1 dans le champ de sens unique impose l’ordre des nœuds. La valeur 0 permet les deux sens. Les destinations servent à la recherche. Plusieurs lieux peuvent partager le même accès routier, en particulier autour de la médina.

## Marrakech

Le graphe du 1ᵉʳ janvier 2026 couvre 8,12° à 7,87° ouest et 31,54° à 31,72° nord. Il contient 118 089 nœuds, 18 417 tracés et 241 604 arcs orientés. Le catalogue réunit 463 destinations, parmi lesquelles la gare, l’aéroport, la Koutoubia, le CHU Mohammed VI et l’université Cadi Ayyad.

Les coordonnées de plusieurs grandes destinations désignent une rue d’approche. Le point de l’aéroport correspond à la voie de dépose rapide. La place Jemaa el-Fna est desservie par la rue El Mouahidine. Pour les autres destinations, le générateur recherche une voie locale proche. Si le centre du lieu se trouve entre 100 et 350 m de la voirie, le générateur prend le point le plus proche sur la route. Il écarte les lieux plus éloignés. Les derniers mètres à pied ne sont pas inclus dans le trajet automobile.

Pour régénérer le fichier depuis le dossier `microservices`, lancer la commande suivante.

```sh
uv run --python 3.12 tools/marrakech_drive.py
```

[marrakech_drive.py](marrakech_drive.py) reprend les rues et les libellés du [fond de carte](MARRAKECH_ROADS.md). Il complète les voies du fond de carte avec les bretelles, les nœuds d’accès et des lieux extraits à la [même date historique](https://wiki.openstreetmap.org/wiki/Overpass_API/Overpass_QL#Date). Les requêtes sont enregistrées dans les scripts. Les données proviennent des instances [Overpass de FOSSGIS et de VK Maps](https://wiki.openstreetmap.org/wiki/Overpass_API#Instances_with_global_data_coverage).

Le premier lancement vérifie les empreintes SHA-256 et conserve les extraits dans `~/.cache/urbanflow/marrakech-20260101`. L’option `--cache` permet de désigner un dossier contenant `main.json`, `streets.json`, `links.json` et `small.json`. Avec ces fichiers, le fond de carte livré et les dépendances déjà installées, la reconstruction est hors ligne. Les options `--endpoint` et `--extra-endpoint` permettent d’utiliser ses propres instances Overpass dotées de l’historique. L’option `--out` écrit une copie de contrôle.

## Los Angeles

Voir [LA_DRIVE.md](LA_DRIVE.md) pour l’extraction de la voirie et des lieux de Los Angeles. Les deux villes utilisent le même format et le même constructeur de graphe.

Les voies à accès limité aux riverains et aux visiteurs sont généralement écartées. À l’aéroport de Los Angeles, la boucle de desserte des terminaux à sens unique porte l’attribut `access=destination`. Le constructeur conserve cette boucle pour les trajets vers et depuis LAX. Il lui attribue une vitesse de calcul de 14 km/h pour décourager le transit. Cette pénalité ne garantit pas l’exclusion absolue des trajets de passage.

## Autre extrait compatible

Le constructeur accepte directement les chemins OpenStreetMap au format JSON d’Overpass avec `out geom`. Chaque voie doit garder ses identifiants de nœuds, ses coordonnées et ses attributs. Les nœuds de barrières peuvent être fournis dans le même flux. Le fichier des destinations contient un objet avec le champ `places` décrit ci-dessus.

```sh
uv run --python 3.12 tools/drive_graph.py --city la \
  --ways ways.json --places places.json --out /tmp/la-drive.json.gz
```
