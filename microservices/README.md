# UrbanFlow Smart • Projet de microservices (v1.1)

**SAI-7, groupe 2, sujet 2.8 · EMSI Marrakech · 2026–2027**  
Imrane Lakniti, Soufiane Fijaoui et Aymen El-Byazi

UrbanFlow compare les heures de départ, les durées et les arrivées sur une carte interactive. **Los Angeles** rejoue neuf jours de mesures sur 228 capteurs. **Marrakech** expérimente le transfert d’un LSTM entraîné à Los Angeles, avec des vitesses simulées ou fournies par CSV. Les cartes et les modèles fonctionnent localement, sans compte, GPU, Drive ni Colab.

Le rapport final, [en français](rapport/UrbanFlow_Smart_Rapport_Final_FR.pdf) et [en anglais](rapport/UrbanFlow_Smart_Rapport_Final_EN.pdf), présente l’architecture, la précision mesurée à travers l’API, la charge et les pannes. Sa source LaTeX est dans [rapport/](rapport/).

## Lancer la démo

1. Décompressez l'archive et ouvrez Docker Desktop avec Docker Compose v2. Le premier démarrage télécharge les images et les dépendances depuis les registres de logiciels. Les données et les calculs de la démo restent sur votre poste.
2. Sur macOS, double-cliquez sur **Demarrer.command**. Vous pouvez aussi ouvrir un terminal dans le dossier qui contient ce guide et exécuter `sh start.sh` sous macOS, Linux ou WSL avec Docker.
3. Ouvrez [la démo locale](http://127.0.0.1:8080) dès que les huit conteneurs sont prêts. Au premier affichage, la carte présente le trafic de la ville sans itinéraire présélectionné. Seul l’espace Analyse archive ses calculs.

Si 8080 est occupé, lancez `PORT=8090 sh start.sh` puis ouvrez [le port 8090](http://127.0.0.1:8090). Utilisez le même port dans les exemples. Pour reprendre une démo déjà installée, ouvrez le même dossier et relancez le script. Il crée une fois le fichier local privé `.env`. Gardez ce fichier avec votre installation et utilisez l'archive sans secrets pour transmettre le projet.

```sh
docker compose ps
docker compose logs --tail 60 traffic-forecast-service alert-service ai-inference
docker compose down
```

La dernière commande arrête les services en conservant les volumes de données. Pour mettre à jour une installation plus ancienne, remplacez les fichiers puis relancez `sh start.sh` : le script garde vos prévisions et ajoute au fichier `.env` les mots de passe qui manquent. Ne lancez pas cette commande pendant la présentation. Les données et les poids sont montés en lecture seule. Les prévisions et les imports de l’espace Analyse sont enregistrés dans PostgreSQL.

## Choisir un itinéraire

1. Ouvrez la carte de [Los Angeles](http://127.0.0.1:8080/) ou de [Marrakech](http://127.0.0.1:8080/?city=marrakech). Les deux champs sont vides au départ. Chaque utilisateur choisit ses lieux, son heure et sa marge d’attente.
2. Saisissez une rue, un quartier ou un lieu dans **Départ** et **Arrivée**, puis sélectionnez une suggestion. Les flèches du clavier et Entrée fonctionnent aussi. Pour préciser une rue, cherchez son intersection avec une autre en séparant les deux noms par une barre oblique. Vous pouvez également saisir une latitude et une longitude séparées par une virgule. Le catalogue local ne connaît pas tous les numéros de rue.
3. Vous pouvez aussi placer les deux points sur la carte. **Ma position** demande l’autorisation du navigateur uniquement après un clic. La carte accepte le zoom à deux doigts et à la molette. Pour déplacer un repère, activez le champ correspondant puis touchez la carte. La double flèche inverse le sens du trajet. **Effacer** enlève les deux points.
4. Le tracé apparaît automatiquement. Cliquez sur la ligne sous les champs pour voir le détail des rues, les distances et les portions couvertes. Le bleu signale les portions où seule une durée indicative est disponible. Sur les axes colorés, cliquez pour examiner les vitesses aux repères voisins après avoir sélectionné le trajet.
5. Lorsque le trajet emprunte une portion couverte, **Comparer les départs** permet de privilégier **Arriver plus tôt** ou **Moins conduire**. Le curseur et le bouton de lecture parcourent une heure de prévision par pas de cinq minutes. Sans couverture, l’application indique uniquement la durée approximative et l’heure d’arrivée correspondante.
6. **Ajouter aux favoris** conserve uniquement sur cet appareil les lieux, l’heure, la marge et la priorité. Dans **Favoris**, l’horloge permet de suivre certains jours à Los Angeles. Le compteur signale les favoris dont au moins un point couvert passe sous 40 mph à l’heure initiale. Le suivi fonctionne pendant la relecture de l’historique dans la page ouverte.

![Carte de départ et champs vides](figures/trajet.png)

### Recherche et calcul routier

Les [réseaux de circulation](tools/DRIVE_GRAPH.md) contiennent des voies et des lieux issus d’OpenStreetMap. La recherche et le calcul sont réalisés dans le navigateur. Les termes saisis et les coordonnées des points restent locaux. Le service de prévision reçoit la ville, la journée et l’heure demandées. Les CSV de Marrakech sont traités séparément sur demande.

Le calcul utilise l’algorithme A* sur des rues connectées dans leur sens de circulation. Un point de carte est projeté sur une voie accessible située à moins de 450 m. Pour un lieu du catalogue, la recherche accepte jusqu’à 1 200 m. Le détail signale les écarts à partir de 50 m. La sélection d’une rue seule correspond à un point de cette rue. Zoomez et placez un repère pour affiner le départ ou l’arrivée.

La pondération du graphe utilise des vitesses hypothétiques selon la catégorie de voie. Les différentes heures de départ sont ensuite comparées sur le même tracé. La recherche fonctionne à l’intérieur des zones cartographiées et peut traverser plusieurs rues ou autoroutes. Les bases routières locales sont distribuées sous [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), © [les contributeurs d’OpenStreetMap](https://www.openstreetmap.org/copyright).

### Los Angeles

Le [réseau routier de Los Angeles](tools/LA_DRIVE.md) permet de sélectionner des points dans la zone cartographiée. Les prévisions de vitesse couvrent [18 axes orientés](tools/LA_ROADS.md). Utilisez **Historique** pour changer le jour rejoué. Le modèle GCN-LSTM `pems228-distance-0.pt` utilise les **228 colonnes** dans leur ordre d’entraînement, le graphe enregistré et les statistiques d’entraînement. Pour la carte, les 17 paires de capteurs au même emplacement et dans le même sens sont moyennées, soit 211 positions. Le rouge correspond à moins de 25 mph, l’orange à moins de 40 mph et le vert à 40 mph ou plus.

Les neuf dates du test PeMSD7-M sont les 19, 20, 21, 22, 25, 26, 27, 28 et 29 juin 2012. Le service de trafic lit les lignes d’indices 10 080 à 12 671 de la série d’origine, regroupées par jour. Il communique au service de prévision uniquement les 12 observations jusqu’à l’heure choisie incluse. Les valeurs futures restent réservées à l’évaluation. Le [fond de carte hors ligne](tools/ROUTES.md) utilise les données [TIGER/Line 2025](https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html) du Census Bureau. Les noms de rue situent les relevés historiques.

### Marrakech

![Exemple de trajet calculé entre deux lieux à Marrakech](figures/marrakech.png)

Le réseau routier de Marrakech relie les points de la carte. Les prévisions expérimentales couvrent **51 carrefours virtuels** répartis sur [neuf axes](tools/MARRAKECH_ROADS.md). Les couleurs en km/h utilisent des seuils illustratifs de 18 et 28 km/h.

Le [jeu de données local et le protocole de transfert](demo/marrakech/README.md) distinguent trois éléments.

- Les vitesses moyennes de **26 trajets d’un même scooter** ont été publiées par Goucheg, Tajer et Boulghasoul. Les heures exactes ont été retirées.
- Le profil horaire de la carte est **simulé** à partir de ces moyennes. Il ne décrit aucune journée réelle. Chaque localisation est un point de calcul, sans capteur installé.
- Le **LSTM partagé** `pems228-shared-0.pt`, entraîné sur Los Angeles, applique ses poids à chaque série locale normalisée. La précision à Marrakech reste inconnue. L’interface signale ce transfert expérimental lors de la simulation et des imports.

Pour essayer des vitesses locales, choisissez d’abord un itinéraire passant sur une voie colorée, puis **Vitesses simulées → Utiliser mes vitesses locales → Télécharger le modèle CSV**. Les numéros de colonnes correspondent aux points de prévision du trajet. Complétez les 12 lignes en km/h et adaptez les heures locales. L’application masque les autres axes pendant le calcul. **CSV local → Revenir à la simulation** restaure la carte complète. Aucune donnée importée dans ce mode n’est archivée.

### Durées et limites

La passerelle transmet la demande à `traffic-forecast-service`, qui récupère la fenêtre auprès de `traffic-data-service` puis appelle `ai-inference`. Le navigateur reçoit une ligne initiale et 12 lignes prévues. La date et l’heure sont locales à la ville. L’heure de départ initiale doit être comprise entre 00 h 55 et 22 h 55, par pas de 5 minutes. Changer d’itinéraire, de priorité, de curseur ou de marge réutilise les résultats chargés.

La distance suit la géométrie des rues. Le milieu de chaque segment du trajet est rapproché des axes modélisés en contrôlant la proximité et le sens de circulation. Sur les autoroutes californiennes, le numéro de route est aussi vérifié quand il est disponible. La part de distance couverte est donc une estimation. Sur ces portions, le point de prévision le plus proche sur le tracé fournit la vitesse, avec conversion des mph en km/h à Los Angeles. Les autres portions conservent la vitesse indicative de la catégorie de voie. La durée additionne les temps obtenus en supposant que les vitesses au départ restent constantes en chemin. L’estimation est arrondie à la minute, avec un minimum d’une minute. Les départs avec une vitesse nulle ou une durée supérieure ou égale à 24 h sont exclus du conseil. À égalité, le premier départ est retenu.

Les durées excluent les accès, les feux et les évolutions de circulation pendant le trajet. Le graphe simplifié ne connaît pas toutes les restrictions de virage, les fermetures et les restrictions horaires. Les deux cartes sont hors ligne et ne fournissent aucun guidage en direct. La police DM Sans est fournie sous [licence SIL OFL](gateway/src/main/resources/static/fonts/OFL.txt).

## Démo de l’espace Analyse

Ouvrez [Analyse](http://127.0.0.1:8080/analyse.html) pour reproduire les exemples du rapport et du TP.

- Gardez **capteur 15, 07 h 30, GCN-LSTM, 60 min**. Le graphe situe la station PeMS 718335. Son numéro dans le corridor est 15, sa colonne d'origine dans PeMSD7-M est 126. Utilisez 126 dans l'API.
- Ouvrez les mesures. À 07 h 35, le GCN-LSTM prévoit 22,18 mph et la vitesse observée est de 24,30 mph. Les vitesses sont exprimées en miles par heure. Les données après 07 h 30 servent à vérifier la prévision.
- Passez au **LSTM**. La RMSE sur les douze échéances de cette station passe de 3,43 à 1,47 mph. Le classement change lorsque l'on compare toutes les stations et toute la journée.
- Cliquez sur un autre point du graphe, puis ouvrez **Historique** et relisez une prévision. L'identifiant et la version du modèle restent associés au résultat. La page montre les 50 dernières requêtes réussies. L'API peut demander plusieurs capteurs. L'interface affiche alors le premier et fournit un lien JSON vers tous les résultats.
- Pour illustrer une panne, suivez la [fiche de cours et TP](COURS-ET-TP.md). La consultation d'une prévision archivée continue de fonctionner si le calcul IA est indisponible.

![Interface locale de la démo](figures/interface.png)

## Services et contrats

| Composant Docker | Technologie et port interne | Rôle et données |
| --- | --- | --- |
| api-gateway | Spring Cloud Gateway MVC 4.2.1, 8080 | Assistant de trajet avec carte Canvas, espace Analyse avec SVG et routage REST |
| road-network-service | Spring Boot 3.4.3, 8081 | Réseau Analyse de 26 capteurs et 75 liens, schéma network |
| traffic-data-service | Spring Boot 3.4.3, 8082 | Historique conducteur en lecture seule, observations et imports Analyse dans le schéma traffic |
| traffic-forecast-service | Spring Boot 3.4.3, 8083 | Contrôles, orchestration, archivage, calcul des erreurs et publication des événements, schéma forecast |
| alert-service | Spring Boot 3.4.3, 8084 | Réception des événements, alertes avec niveau et échéance, schéma alerts |
| rabbitmq | RabbitMQ 4, 5672 | Bus d’événements, files durables |
| ai-inference | Python 3.12, FastAPI et PyTorch CPU, 8000 | Deux modèles pour les trajets et trois pour Analyse, sans base de données |
| postgres | PostgreSQL 16, 5432 | Quatre schémas et quatre rôles applicatifs sur une instance persistante |

Les ports de la table sont internes au réseau Compose. Seule la passerelle est publiée sur la boucle locale. Le dossier [figures](figures/) contient le [schéma d'architecture](figures/architecture.pdf) et le [diagramme de séquence](figures/sequence.pdf) en PDF, SVG et PNG. Le script [generer_schemas.py](figures/generer_schemas.py) les produit avec Google Chrome.

![Architecture d’UrbanFlow Smart](figures/architecture.png)

### Événements et alertes

Le service de prévision enregistre la prévision et son événement `forecast.created` dans la même transaction SQL (modèle *transactional outbox*). Un relais publie ensuite l’événement sur l’échange `urbanflow.events` et ne le marque comme envoyé qu’après la confirmation de RabbitMQ. `alert-service` le reçoit dans la file `alerts.forecast-created` et le traite une seule fois grâce à son identifiant. Après cinq échecs, un message passe dans la file `alerts.dead`.

- Si `alert-service` s’arrête, les prévisions continuent et les événements attendent dans la file.
- Si RabbitMQ s’arrête, les prévisions continuent et les événements attendent dans la table `forecast.outbox`. Les alertes déjà stockées restent lisibles.
- Si `ai-inference` s’arrête, seules les nouvelles prévisions échouent (503).

Les trajets (`/api/commute`) ne sont pas archivés et ne publient aucun événement.

Le rapport et le TP portent sur le parcours Analyse à 26 capteurs. Le navigateur envoie une requête HTTP et attend une réponse. La prévision demande le catalogue, l'adjacence et la fenêtre de vitesses, puis appelle l'inférence et archive la réponse. La lecture des observations futures pour l'évaluation est distincte. Compose attend les contrôles de disponibilité des dépendances au démarrage. Voir la [documentation de Docker sur les dépendances](https://docs.docker.com/compose/how-tos/startup-order/).

| Méthode et chemin sur la passerelle | Opération |
| --- | --- |
| `GET /health` | État du processus de la passerelle |
| `GET /api/commute/la?day=2012-06-19&time=19:00` | Une mesure et 12 prévisions GCN-LSTM pour 228 capteurs en mph |
| `GET /api/commute/marrakech?day=simulation&time=19:00` | Une ligne simulée et 12 prévisions LSTM pour 51 points en km/h |
| `POST /api/commute/marrakech` | Prévision expérimentale sur une fenêtre JSON de 12 relevés locaux, sans archivage |
| `GET /api/network/graphs/1` et `GET /api/network/graphs/1/adjacency` | Sommets, arêtes et matrice ordonnée |
| `GET /api/network/sensors` et `GET /api/network/sensors/126/neighbours` | Capteurs et voisinage direct du capteur source 126 |
| `GET /api/observations/window?at=2012-06-19T07:30&steps=12` | 12 lignes et 26 colonnes jusqu'à l'heure choisie incluse |
| `GET /api/observations/126?from=2012-06-19T07:35&to=2012-06-19T08:30` | Mesures d'une station, bornes incluses |
| `POST /api/data/import` et `GET /api/data/import/{jobId}` | Insertion transactionnelle de nouveaux créneaux CSV et état de l'import |
| `GET /api/models` | Noms, versions et métadonnées des trois modèles |
| `POST /api/predictions` | Création d'une prévision avec 1 à 12 échéances, HTTP 201 |
| `GET /api/predictions` et `GET /api/predictions/{id}` | Liste des prévisions récentes et lecture par identifiant |
| `GET /api/predictions/{id}/evaluation` | MAE et RMSE sur les observations disponibles, nombre de points appariés, détail par échéance |
| `GET /api/alerts?predictionId=…&limit=50` | Dernières alertes reçues, avec niveau, échéance et délai de livraison |
| `GET /api/alerts/summary` | Nombre d’événements et d’alertes |

```sh
curl -fsS http://127.0.0.1:8080/api/predictions \
  -H 'Content-Type: application/json' \
  -d '{"graphId":1,"sensorIds":[126],"model":"gcn_lstm","horizonSteps":12,"issuedAt":"2012-06-19T07:30:00"}'
```

Les heures sont locales et sans fuseau dans l'API. La passerelle ne publie pas directement `POST /predict`. Les erreurs de paramètres renvoient 400, un historique incomplet renvoie 409, une dépendance arrêtée renvoie 503. Dans Analyse, l'import accepte le corps CSV brut en `text/csv`, avec l'en-tête de [demo/observations.csv](demo/observations.csv), 26 vitesses entre 0 et 90 mph et des créneaux consécutifs espacés de cinq minutes. Un créneau déjà présent entraîne 409. Le formulaire Analyse reste centré sur le 19 juin, même après un import par API.

## Vérification et résultats reproductibles

Pour vérifier le routage entre points libres, les sens uniques, la recherche, les axes de prévision, les horaires et la règle de conseil, lancez `node --test tests/*.test.mjs` avec Node.js 22 depuis ce dossier. Cette vérification hors ligne ne demande ni service actif ni installation de paquet JavaScript.

Avec PyTorch installé, `python3 tests/verify_commute.py` compare 36 prévisions de Los Angeles, quatre simulations de Marrakech et un import de test aux sorties directes des poids fournis. Ce test ne modifie pas l’historique. Les vérifications suivantes concernent Analyse.

Les images Java exécutent les tests Maven pendant la construction. Les tests couvrent les services de réseau, d'observations et de prévision. Les scripts ci-dessous utilisent Python 3 et sa bibliothèque standard. Le premier crée quatre prévisions, vérifie les heures, l'ordre des capteurs, les alertes, l'archivage et recalcule les deux erreurs indépendamment.

```sh
python3 tests/verify.py --base-url http://127.0.0.1:8080
```

Pour les mesures de performance et de précision, utilisez une seconde instance. Elle évite d'ajouter des milliers de requêtes de test dans votre historique de démonstration. Exécutez les commandes depuis le dossier où `start.sh` a déjà créé `.env`. Cette seconde instance utilise son propre volume. La dernière commande l'arrête en conservant ce volume.

```sh
PORT=18081 docker compose -p urbanflow-mesures up -d --build --wait
python3 tests/latency.py --out essais/latence.json
python3 tests/evaluate_day.py --out essais/journee.json
python3 tests/evaluate_test_set.py --base-url http://127.0.0.1:18081 --out essais/test_neuf_jours.json
python3 tests/resilience.py --project urbanflow-mesures --base-url http://127.0.0.1:18081 --out essais/pannes.json
python3 tests/load.py --project urbanflow-mesures --base-url http://127.0.0.1:18081 --out essais/charge.json
PORT=18081 docker compose -p urbanflow-mesures down
```

Le dossier [mesures](mesures/) contient les résultats de référence. `test_neuf_jours.json`, `charge_1` à `charge_3`, `pannes.json` et `demarrage.json` sont les chiffres du rapport final (v1.1). `journee.json`, `latence.json`, `disponibilite.json` et `verification.json` datent de la version 1.0, sans RabbitMQ. Les identifiants de prévisions sont propres à l'exécution qui a produit ces fichiers. Le test de latence mesure 100 appels successifs après 10 appels d'échauffement. Le temps d'inférence exclut les appels HTTP, les validations et PostgreSQL. Le test de journée demande les douze horizons des 26 capteurs à chaque départ complet, de 00 h 55 à 22 h 55. Il lit les cibles séparément dans le CSV. Chaque méthode est évaluée sur 82 680 valeurs avec fenêtres chevauchantes.

Résultats sur les neuf jours de test, 26 capteurs, 744 120 valeurs par méthode :

| Méthode | MAE (mph) | RMSE (mph) |
| --- | ---: | ---: |
| Dernière vitesse connue | 4,032 | 8,059 |
| LSTM partagé | 4,065 | 7,299 |
| GCN-LSTM | 4,050 | 7,009 |
| GCN-LSTM à porte | 4,307 | 7,632 |

Résultats sur la seule journée du 19 juin, utilisée dans le TP :

| Méthode | Poids déployés | MAE (mph) | RMSE (mph) |
| --- | --- | ---: | ---: |
| Dernière vitesse connue | Aucun | 3,984 | 7,835 |
| LSTM partagé | shared-0.pt | 4,042 | 7,028 |
| GCN-LSTM | distance-0.pt | 3,973 | 6,713 |
| GCN-LSTM à porte | gated_distance-0.pt | 4,281 | 7,498 |

Le GCN-LSTM réduit la RMSE de 14,3 % par rapport à la dernière mesure sur **cette journée**. La MAE baisse de 0,011 mph. Les jeux de poids individuels proviennent des expériences UrbanFlow `full-windows-26` pour les deux premiers réseaux et `pilot-26` pour la variante à porte. L'ensemble enrichi de variables calendaires évalué hors ligne dans le projet de modélisation n'est pas déployé.

## Périmètre pédagogique

- La règle métier retient par capteur la première vitesse prévue strictement sous **40 mph**. Le champ `threshold` du catalogue indique la calibration enregistrée avec les modèles, 42 mph. La règle du TP reste fixée à 40 mph. Une alerte peut donc signaler une congestion déjà en cours. Les métriques affichées portent sur la demande sélectionnée.
- La démo est locale, sans authentification ni gestion dynamique des poids. Les schémas PostgreSQL séparent les données sur une même instance. La vue du réseau dans Analyse est schématique. Aucune API cartographique externe n'est appelée. N'exposez pas la passerelle sur Internet.
- Les [données PeMSD7-M du dépôt STGCN](https://github.com/VeritasYin/STGCN_IJCAI-18/tree/4ab75ab69af354d6a0ab86aefa082d389b187127/dataset) proviennent du district 7 de Caltrans. L’extrait d’Analyse correspond aux lignes d'indices 10 080 à 10 367 de la matrice de 228 stations, première ligne numérotée zéro. Les coordonnées viennent de la table des stations. Voir [Yu, Yin et Zhu, IJCAI 2018](https://doi.org/10.24963/ijcai.2018/505). Aucune licence de diffusion n'a été définie pour le projet de cours. Vérifiez les conditions de réutilisation des données avant toute publication.
- Le rapport final suit le gabarit SoftwareX. Pour le recompiler, ouvrez `rapport/rapport_fr.tex` ou `rapport/rapport_en.tex` en conservant `rapport/figures/`. Utilisez pdfLaTeX ou XeLaTeX en deux passes, ou Tectonic. Les références sont incluses dans le fichier. L’article en français de la version 1.0 est conservé dans [article/](article/) avec ses figures. La version de cours ne contient ni dépôt GitHub public, ni licence choisie, ni adresse de support.

## Variante locale sans Docker

Avec Java 17, Maven et Python 3.12, vous pouvez démarrer les cinq processus sur la boucle locale avec des bases H2 temporaires. Les ports 8000 et 8080 à 8083 doivent être libres. Utilisez Ctrl+C pour quitter. Les données créées dans ce mode disparaissent à l'arrêt. Ce mode n’utilise ni RabbitMQ ni `alert-service` : `/api/alerts` répond alors à partir des archives du service de prévision.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r inference/requirements.txt
.venv/bin/python run_local.py
```
