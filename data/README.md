# Données PeMSD7-M

Les données proviennent de Caltrans PeMS, district 7 de Los Angeles. Le dépôt des auteurs de STGCN fournit les vitesses à cinq minutes et les distances routières des 228 stations pour les 44 jours de semaine de mai et juin 2012. L’archive et les métadonnées sont épinglées au même commit. [Dépôt STGCN](https://github.com/VeritasYin/STGCN_IJCAI-18) · [Article IJCAI](https://www.ijcai.org/proceedings/2018/505)

| Fichier dans `data/raw` | Contenu | Dimensions |
| --- | --- | --- |
| `PeMSD7_V_228.csv` | Vitesses en mph, rangées par date et créneau, sans en-tête | 12 672 × 228 |
| `PeMSD7_W_228.csv` | Distances routières symétriques en mètres, sans en-tête | 228 × 228 |
| `PeMSD7_M_Station_Info_228.csv` | Index source, identifiant de station, autoroute, sens et coordonnées géographiques | 228 lignes de données + en-tête |

Le dépôt STGCN indique une licence BSD 2-Clause pour son projet. La documentation consultée ne précise pas de licence distincte pour les données Caltrans. [Licence du dépôt](https://github.com/VeritasYin/STGCN_IJCAI-18/blob/4ab75ab69af354d6a0ab86aefa082d389b187127/LICENSE)

## Acquisition reproductible

Depuis la racine du projet, exécuter ce bloc dans un shell compatible Bash. Il vérifie les trois empreintes avant de copier les fichiers et signale tout fichier existant qui diffère de la source.

```bash
(
  set -eu
  stage=$(mktemp -d)
  trap 'rm -rf "$stage"' EXIT
  source_url=https://raw.githubusercontent.com/VeritasYin/STGCN_IJCAI-18/4ab75ab69af354d6a0ab86aefa082d389b187127/dataset
  curl -fsSL "$source_url/PeMSD7_Full.zip" -o "$stage/PeMSD7_Full.zip"
  curl -fsSL "$source_url/PeMSD7_M_Station_Info_228.csv" -o "$stage/PeMSD7_M_Station_Info_228.csv"
  unzip -q "$stage/PeMSD7_Full.zip" PeMSD7_V_228.csv PeMSD7_W_228.csv -d "$stage"

  (
    cd "$stage"
    shasum -a 256 -c <<'SHA256'
9731c9874a05b5ca88f482062760efb0cbf38816721969a072907fe381d6adb7  PeMSD7_V_228.csv
c558c602b7937fb3ecb3835938fe8f61a34efa4c51e0ae3f61ed93ecc680060e  PeMSD7_W_228.csv
5a9744215880f2ec1a5b3efdbd6ee662eb1533b9b3d68924d85f5e45c28a02fe  PeMSD7_M_Station_Info_228.csv
SHA256
  )

  mkdir -p data/raw
  for file in PeMSD7_V_228.csv PeMSD7_W_228.csv PeMSD7_M_Station_Info_228.csv; do
    if [ -e "data/raw/$file" ]; then
      cmp "$stage/$file" "data/raw/$file"
    else
      cp "$stage/$file" "data/raw/$file"
    fi
  done
)
```

## Ordre des stations et partition temporelle

Le réseau complet suit l’ordre des 228 colonnes du fichier de vitesses. Le corridor utilise les colonnes d’origine suivantes, indexées à partir de zéro et conservées dans cet ordre. Les lignes et colonnes de la matrice des distances et les coordonnées suivent la même sélection. Le champ `ID` du fichier de métadonnées correspond à l’identifiant Caltrans. [Sélection du tutoriel Keras](https://keras.io/examples/timeseries/timeseries_traffic_forecasting/#sub-sampling-roads)

```text
0, 1, 4, 7, 8, 11, 15, 108, 109, 114, 115, 118, 120,
123, 124, 126, 127, 129, 130, 132, 133, 136, 139, 144, 147, 216
```

| Partition | Dates de 2012 | Jours | Fenêtres |
| --- | --- | --- | --- |
| Entraînement | 1er mai au 5 juin | 26 | 6 890 |
| Validation | 6 au 18 juin | 9 | 2 385 |
| Test | 19 au 29 juin | 9 | 2 385 |

Chaque fenêtre contient 12 pas observés et 12 pas cibles au sein du même jour. Les moyennes et écarts-types par station sont estimés sur l’entraînement. La persistance saisonnière reprend les 12 créneaux cibles à la même heure du précédent jour disponible, toujours antérieur à l’émission de la prévision. Le premier jour n’a pas de valeur saisonnière. Toutes les fenêtres de validation et de test en ont une.

## Construction et contrôles des graphes

Le graphe physique associe à chaque paire la pondération `exp(-(distance_m / 10000)^2 / 0.1)` lorsqu’elle atteint au moins `0.5`. Le corridor forme une seule composante de 26 stations avec 75 arêtes. Le réseau à 228 stations contient 832 arêtes et 11 composantes de tailles 83, 69, 46, 16, 4, 3, 2, 2, 1, 1 et 1. Les graphes réarrangés conservent les degrés individuels et peuvent modifier la répartition des composantes.

| Configuration | Contrôle effectué |
| --- | --- |
| `binary` | Topologie physique avec poids unitaires |
| `no_edges` | Aucune arête entre stations |
| `random_*` | Tirage uniforme du même nombre d’arêtes, avec poids unitaires |
| `random_weighted_*` | Mêmes tirages que `random_*`, avec la distribution exacte des poids physiques |
| `degree_*` | Réarrangements par doubles échanges qui conservent le degré de chaque station et la distribution exacte des poids |
| `weight_*` | Topologie physique conservée, poids permutés entre les arêtes |

Les graines `0` à `4` fixent les tirages par défaut. Toutes les matrices utilisées par les modèles reçoivent une boucle sur chaque station et la même normalisation symétrique. Les corrélations descriptives sont calculées sur l’entraînement. Les résidus retirent le profil moyen par station et créneau. Les comparaisons décalées utilisent les deux orientations, sans relier la fin d’un jour au début d’un autre.
