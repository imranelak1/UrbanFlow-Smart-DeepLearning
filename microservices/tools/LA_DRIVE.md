# Réseau routier de Los Angeles

Le [graphe livré](../gateway/src/main/resources/static/map/la-drive.json.gz) couvre la zone comprise entre 118,54° et 117,93° ouest, de 33,73° à 34,112° nord. Il contient 760 801 sommets, 205 485 tracés dont 55 553 à sens unique, 1 513 282 arcs orientés, 21 573 noms de voies distincts et 2 348 destinations. Le navigateur calcule chaque trajet à la demande. Les [capteurs de vitesse](LA_ROADS.md) ne couvrent qu’une partie des autoroutes.

La base routière est dérivée des données © [les contributeurs d’OpenStreetMap](https://www.openstreetmap.org/copyright) et distribuée sous [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/). La date de la voirie est le 19 décembre 2026 à 00 h UTC. Elle diffère de celle des observations historiques de trafic.

## Origine des données

[la_drive.py](la_drive.py) utilise le [fichier PBF de BBBike pour Los Angeles](https://download.bbbike.org/osm/bbbike/LosAngeles/). Son emprise va de 118,5° à 118° ouest. Le script complète les marges grâce à trois requêtes [Overpass](https://wiki.openstreetmap.org/wiki/Overpass_API#Instances_with_global_data_coverage) sur le serveur de VK Maps. Il demande la date inscrite dans l’en-tête du PBF et découpe la marge est à 33,915° nord pour limiter la taille des réponses. Les bandes se chevauchent légèrement avec le PBF. Pour un même identifiant OSM, le script conserve la géométrie complète fournie par Overpass.

Le [constructeur commun](DRIVE_GRAPH.md) vérifie l’accès automobile, les sens uniques et la connexité du réseau. Les rues sont reliées par leurs identifiants de nœuds. Les virages interdits, les restrictions horaires et les fermetures temporaires ne sont pas modélisés. La simulation ne remplace pas un guidage routier.

La recherche inclut les agglomérations, les quartiers et une sélection de lieux nommés dans le PBF. Dans les marges, les requêtes récupèrent les localités en complément de la voirie. Pour les surfaces, le point de référence se trouve au centre du rectangle englobant. Quelques lieux ont un accès plus pertinent. La recherche « LAX » vise le terminal Tom Bradley, « Dodger Stadium » la Sunset Gate et « Getty Center » la zone d’arrivée du tram. Les destinations retenues ont un sommet routier accessible à moins de 600 m, hors autoroutes et bretelles. Le trajet s’arrête sur la voirie proche et exclut le parcours à pied.

## Reconstruction

Depuis `microservices`, télécharger le PBF ou utiliser une copie locale, puis lancer le script.

```sh
mkdir -p "$HOME/.cache/urbanflow/la"
pbf="$HOME/.cache/urbanflow/la/LosAngeles.osm.pbf"
curl --fail --location --retry 3 --output "$pbf" \
  https://download.bbbike.org/osm/bbbike/LosAngeles/LosAngeles.osm.pbf
uv run --python 3.12 tools/la_drive.py --pbf "$pbf"
```

Les trois réponses sont mises en cache à côté du PBF, dans un dossier horodaté tel que `20261219T000000Z`. Les fichiers s’appellent `fringe-west.json`, `fringe-east-s.json` et `fringe-east-n.json`. Avec ces fichiers, le PBF et les dépendances installées, le calcul fonctionne hors ligne. Un PBF couvrant toute la zone permet aussi de se passer des requêtes Overpass.

L’option `--cache` déplace la racine du cache. L’option `--endpoint` permet de choisir un autre serveur Overpass disposant de l’historique. Utiliser `--out /tmp/la-drive.json.gz` pour vérifier le résultat sans remplacer le fichier livré.

BBBike renouvelle son extrait. Pour reproduire les mêmes données, conserver le PBF et les trois réponses originales. L’empreinte SHA-256 du PBF utilisé est `955c319d78bd46b57f2fd47560a6c450b4567bb5349333f3a587c8915250a0e7`.
