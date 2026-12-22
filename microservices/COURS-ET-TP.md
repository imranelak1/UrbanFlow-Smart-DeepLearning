# UrbanFlow Smart — Cours et TP sur les microservices

L’[assistant de trajet](http://127.0.0.1:8080/) et l’[espace Analyse](http://127.0.0.1:8080/analyse.html) utilisent les mêmes services. Le conducteur compare plusieurs départs sans lire les observations futures. Ce parcours utilise les 228 capteurs de Los Angeles ou le [transfert expérimental à Marrakech](demo/marrakech/README.md). Le TP conserve son réseau de 26 capteurs et ses archives. Pour reproduire le TP ci-dessous, ouvrez **Analyse**.

UrbanFlow Smart rejoue des mesures historiques de circulation PeMSD7-M. L’opérateur choisit une heure de départ et des capteurs. Le système prévoit leur vitesse par pas de cinq minutes, signale les vitesses sous un seuil et permet de comparer les prévisions aux mesures enregistrées. Le TP suit une requête de bout en bout pour comprendre le rôle de chaque service.

## 1. Lire l’architecture

Un **microservice** est un programme qui prend en charge une responsabilité et propose une API aux autres programmes. Le système est distribué parce que ces programmes s’exécutent dans des processus séparés et s’appellent par HTTP, même lorsqu’ils tournent sur le même ordinateur. Docker Compose lance les conteneurs et permet aux services de se joindre par leur nom. Seule la passerelle publie un port sur la machine locale.

| Composant | Rôle dans UrbanFlow |
| --- | --- |
| `api-gateway` | Sert l’interface web et dirige les appels REST vers le bon service. |
| `road-network-service` | Fournit l’identité, l’ordre et les liens entre les 26 capteurs du corridor. Le graphe comporte 75 liens non orientés. |
| `traffic-data-service` | Stocke les vitesses observées, fournit les fenêtres de mesures et accepte les imports CSV. |
| `traffic-forecast-service` | Valide la demande, assemble les entrées, appelle le service IA, produit les alertes et archive la réponse. |
| `ai-inference` | Charge des modèles PyTorch déjà entraînés et calcule les vitesses prévues. Le TP utilise ces modèles en inférence. |
| `rabbitmq` | Transporte les événements entre services, dans des files durables. |
| `alert-service` | Reçoit les événements et stocke les alertes de congestion. |

Les quatre services métier Java utilisent une instance PostgreSQL commune, avec un schéma et un rôle distincts pour le réseau, les observations, les prévisions et les alertes. Aucun service ne peut lire les tables d’un autre. Le volume de Compose conserve les données de PostgreSQL lors d’un redémarrage des conteneurs. [Configuration Compose](./compose.yaml)

![Architecture locale d’UrbanFlow Smart](./figures/architecture.png)

Dans l’exemple eShop du cours, le découpage suit les domaines du commerce, comme le catalogue et les commandes. RabbitMQ y transmet des messages entre services sans attendre que leur destinataire les traite. Keycloak y gère l’identité et l’authentification. UrbanFlow utilise les deux styles. La prévision passe par des appels REST synchrones, car l’utilisateur attend la courbe. Les alertes passent par RabbitMQ : le service de prévision publie un événement et n’attend pas le service d’alertes. Keycloak reste hors du périmètre de cette démo locale.

## 2. Suivre une demande de prévision

1. Le client envoie un `POST /api/predictions`. Après la passerelle, le service de prévision consulte le catalogue IA pour connaître la version du modèle et son historique requis.
2. Le service lit ensuite le graphe et les 12 mesures par capteur jusqu’à l’heure de départ incluse. L’ordre des 26 identifiants doit être identique dans le modèle, le graphe et les observations. Sinon, une colonne de vitesses pourrait correspondre au mauvais capteur.
3. L’IA calcule les résultats. Le service de prévision retient au maximum une alerte par capteur pour la première vitesse prévue strictement inférieure à 40 mph. Le service archive les résultats et l’événement `forecast.created` dans la même transaction, puis renvoie `201 Created` avec `predictionId`. Un relais publie ensuite l’événement dans RabbitMQ et `alert-service` enregistre l’alerte.
4. L’archive est consultable avec `GET /api/predictions/{id}`. Le suffixe `/evaluation` associe les prévisions aux mesures disponibles par capteur et par heure. La MAE est la moyenne des écarts absolus. La RMSE donne davantage de poids aux grands écarts. Les deux s’expriment en mph, ou miles par heure.

![Séquence d’une demande de prévision UrbanFlow Smart](./figures/sequence.png)

## 3. TP local — Prévoir et vérifier une heure de trafic

Placez-vous dans `microservices/` après le démarrage local avec `./start.sh`. Ce script construit les images et attend les contrôles de disponibilité de Compose. Les commandes utilisent le port par défaut `8080`, `curl` et Python 3.

```sh
docker compose ps
base=http://127.0.0.1:8080
curl -fsS "$base/health"
curl -fsS "$base/api/models" | python3 -m json.tool
```

La passerelle renvoie `{"status":"ok"}`. Le catalogue affiche `gcn_lstm`, `lstm` et `gated_gcn_lstm`. Demandez la prévision au 19 juin 2012 à 07 h 30 pour l’identifiant source **126**. Dans ce corridor, son indice est **15** en comptant à partir de zéro et sa station PeMS est **718335**. [Catalogue des capteurs](./demo/sensors.csv)

```sh
payload='{"graphId":1,"sensorIds":[126],"horizonSteps":12,"model":"gcn_lstm","issuedAt":"2012-06-19T07:30:00"}'
predict() {
  curl "$@" -H 'Content-Type: application/json' \
    --data "$payload" "$base/api/predictions"
}
prediction=$(predict -fsS)
printf '%s\n' "$prediction" | python3 -m json.tool
id=$(printf '%s\n' "$prediction" | python3 -c 'import json,sys; print(json.load(sys.stdin)["predictionId"])')
curl -fsS "$base/api/predictions/$id/evaluation" | python3 -m json.tool
```

Le dernier relevé à 07 h 30 est de **25,6 mph**. Voici trois des douze valeurs obtenues en exécution locale native avec `gcn_lstm` version `distance-0`. Les mesures des heures cibles proviennent du CSV et servent à l’évaluation. [Vitesses observées](./demo/observations.csv)

| Heure cible | Horizon | Prévue (mph) | Observée (mph) |
| --- | --- | ---: | ---: |
| 07 h 35 | +5 min | 22,18 | 24,3 |
| 08 h 00 | +30 min | 22,61 | 18,9 |
| 08 h 30 | +60 min | 24,03 | 18,5 |

Pour cette demande, attendez **12 points**, une première alerte à **07 h 35**, une **MAE d’environ 3,216 mph** et une **RMSE d’environ 3,429 mph**. L’alerte indique une vitesse prévue sous le seuil et peut survenir alors que la congestion a déjà commencé. Chaque demande réussie crée un nouvel identifiant. Les durées varient selon l’exécution. Ces erreurs décrivent les douze cibles de cette demande.

Lancez la vérification complète. Elle crée quatre prévisions et contrôle leur archive, leurs alertes, leurs métriques et les réponses aux requêtes invalides. Elle vérifie notamment les 75 liens du graphe et la symétrie de sa matrice à `1e-7` près. Elle utilise une tolérance absolue de `1e-5` mph pour le relevé de 07 h 30 et de `1e-6` mph pour les observations de l’évaluation et les métriques recalculées. Le message attendu est `UrbanFlow end-to-end checks passed.` [Vérificateur](./tests/verify.py)

```sh
python3 tests/verify.py --base-url "$base"
```

### Panne facultative — Arrêter uniquement l’inférence

Dans le même terminal, arrêtez le service IA et comparez une nouvelle demande à la lecture d’une prévision déjà créée.

```sh
docker compose stop ai-inference
predict -i
curl -i "$base/api/predictions/$id"
docker compose start ai-inference
```

Le nouveau `POST` doit échouer avant l’archivage et renvoyer `503 Service Unavailable`. Le `GET` de l’archive précédente doit rendre `200 OK`. Consultez `docker compose ps` jusqu’à voir `ai-inference` sain (`healthy`), puis relancez `predict -i`. Le nouveau `POST` doit rendre `201 Created`. Le `/health` de la passerelle vérifie seulement le processus de la passerelle. Le `POST` mobilise plusieurs services.

### Panne facultative — Arrêter le service d’alertes

```sh
curl -fsS "$base/api/alerts/summary"
docker compose stop alert-service
predict -i
docker compose exec rabbitmq rabbitmqctl -q list_queues name messages
docker compose start alert-service
```

Le `POST` rend toujours `201 Created` et la file `alerts.forecast-created` contient un message. Quelques secondes après le redémarrage, la file est vide et `GET /api/alerts/summary` compte un événement de plus. Recommencez avec `rabbitmq` à la place de `alert-service` : l’événement attend cette fois dans la table `forecast.outbox`.

## 4. Questions pour l’oral

- **Pourquoi passer par une passerelle ?** Le navigateur utilise une seule adresse. La passerelle choisit le service d’après le chemin de l’API.
- **Faut-il réentraîner le modèle pour la démonstration ?** Le service IA charge un jeu de poids déjà entraînés au démarrage. Chaque requête applique ces poids à une fenêtre de mesures.
- **Pourquoi les observations futures sont-elles consultables dans le TP ?** On rejoue une date historique. Les mesures jusqu’à 07 h 30 alimentent le modèle. Les mesures suivantes servent à l’évaluation après la prévision.
- **Pourquoi RabbitMQ pour les alertes et REST pour la prévision ?** L’utilisateur a besoin de la prévision tout de suite. L’alerte peut arriver un peu après, et le service de prévision ne doit pas dépendre du service d’alertes.
- **Pourquoi une table outbox ?** Écrire en base et publier un message sont deux opérations. Si le service s’arrête entre les deux, l’événement serait perdu. L’outbox écrit les deux dans la même transaction.
- **Que se passe-t-il si un message arrive deux fois ?** L’identifiant de l’événement est une clé primaire. La seconde livraison n’a aucun effet.
- **Que montre l’arrêt de l’inférence ?** Prévoir une nouvelle valeur dépend de l’IA. Lire une prévision archivée dépend de PostgreSQL et reste possible pendant l’arrêt de l’IA.
