# Carte des trajets de Los Angeles

L’[inventaire des 228 stations](LA_ROADS.md) décrit les 18 tronçons orientés, leurs repères et la construction des tracés. Le fond de carte de 2025 sert à situer les observations PeMS de 2012. Les noms de rues identifient les points de mesure à proximité, sans garantir qu’une bretelle s’y trouve.

## Lecture des couleurs

La carte dessine chaque tronçon dans son sens de circulation. À petite échelle, les deux sens se superposeraient souvent. Le rendu les décale légèrement vers la droite dans chaque sens. La sélection suit les lignes affichées. La commande de vue d’ensemble ajuste le cadre à toutes les routes couvertes.

Une couleur représente la vitesse au point de mesure le plus proche en suivant la route. À mi-distance entre deux points, la couleur passe à celle du point suivant. Les stations situées exactement au même endroit et dans le même sens sont regroupées. Les courbes et les couleurs entre les points aident à lire la carte. Elles ne fournissent pas de nouvelles mesures.

## Fond de carte hors ligne

[la.json](../gateway/src/main/resources/static/map/la.json) regroupe les rues, les grandes artères, les autoroutes, les parcs et les plans d’eau. Le navigateur dessine la carte localement. Les principaux repères géographiques s’appuient sur le [répertoire géographique 2025 du Census Bureau](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2025.html).

Pour régénérer ce fichier depuis le dossier du projet de microservices, exécutez `uv run --python 3.12 tools/la_map.py`. Le script télécharge et vérifie cinq archives de l’[U.S. Census Bureau, TIGER/Line® 2025](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html). Il extrait les routes et les surfaces en eau des comtés de Los Angeles et d’Orange ainsi que les parcs de Californie. L’emprise s’étend de 118,54° à 117,93° ouest et de 33,73° à 34,112° nord. Cette étape est facultative. TIGER/Line® est une marque déposée de l’U.S. Census Bureau.
