# UrbanFlow Smart

*Prévoir le trafic, anticiper la congestion, choisir la bonne heure de départ*

**EMSI Marrakech · SAI-7 · Groupe 2 · Sujet 2.8**

## Présentation

UrbanFlow Smart prévoit la vitesse du trafic par pas de cinq minutes sur une heure et signale les vitesses prévues sous 40 mph (64 km/h). Des modèles LSTM et GCN-LSTM sont servis par une architecture de microservices, avec une carte pour comparer les heures de départ.

L'application rejoue des mesures historiques de Los Angeles (PeMSD7-M, 2012). Elle n'est pas connectée à des capteurs en direct.

## Pourquoi UrbanFlow Smart ?

### Prévision du trafic
À partir des 12 dernières mesures d'un capteur, les modèles prévoient les 12 suivantes. Le GCN-LSTM utilise aussi les capteurs voisins.

### Alertes de congestion
Une alerte est créée quand la vitesse prévue passe sous 40 mph. Elle est classée modérée, ou forte sous 25 mph.

### Choix de l'heure de départ
Le conducteur choisit un trajet sur la carte et compare 13 départs sur une heure. Le calcul de l'itinéraire se fait dans le navigateur.

### Résistance aux pannes
Les alertes passent par RabbitMQ et une table d'envoi (*outbox*). Si le service d'alertes ou RabbitMQ s'arrête, les prévisions continuent et les événements attendent.

### Résultats vérifiables
Chaque prévision archivée garde la version du modèle et peut être comparée aux vitesses mesurées.

### Mode Marrakech expérimental
Un LSTM entraîné à Los Angeles est appliqué à des vitesses simulées ou importées par CSV. Sa précision à Marrakech n'est pas connue.

## Technologies

![Java](https://img.shields.io/badge/Java_17-ED8B00?style=for-the-badge&logo=openjdk&logoColor=white)
![Spring Boot](https://img.shields.io/badge/Spring_Boot-6DB33F?style=for-the-badge&logo=springboot&logoColor=white)
![Python](https://img.shields.io/badge/Python_3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![RabbitMQ](https://img.shields.io/badge/RabbitMQ_4-FF6600?style=for-the-badge&logo=rabbitmq&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?style=for-the-badge&logo=javascript&logoColor=black)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Maven](https://img.shields.io/badge/Maven-C71A36?style=for-the-badge&logo=apachemaven&logoColor=white)
![OpenStreetMap](https://img.shields.io/badge/OpenStreetMap-7EBC6F?style=for-the-badge&logo=openstreetmap&logoColor=white)

## Architecture logicielle

![Architecture d'UrbanFlow Smart : une passerelle, cinq microservices, PostgreSQL et RabbitMQ](microservices/figures/architecture.png)

| Composant | Rôle |
| --- | --- |
| `api-gateway` | Point d'entrée unique, interface web et routage |
| `road-network-service` | Capteurs et liens du graphe routier |
| `traffic-data-service` | Vitesses mesurées et imports CSV |
| `traffic-forecast-service` | Contrôle, coordination, archivage et évaluation des prévisions |
| `ai-inference` | Exécution des modèles PyTorch |
| `alert-service` | Réception des événements et stockage des alertes |

Le [diagramme de séquence](microservices/figures/sequence.png) détaille une demande de prévision.

## Sommaire

- [Présentation](#présentation)
- [Architecture logicielle](#architecture-logicielle)
- [Documentation de l'API](#documentation-de-lapi)
- [Démarrage](#démarrage)
  - [Prérequis](#prérequis)
  - [Installation](#installation)
- [Utilisation](#utilisation)
- [Étude de deep learning](#étude-de-deep-learning)
- [Documents](#documents)
- [Contribuer](#contribuer)
- [Contact](#contact)
- [Licence](#licence)

---

## Documentation de l'API

Toutes les requêtes passent par la passerelle : `http://127.0.0.1:8080`.

| Méthode et chemin | Résultat |
| --- | --- |
| `POST /api/predictions` | Crée une prévision |
| `GET /api/predictions/{id}` | Lit une prévision archivée |
| `GET /api/predictions/{id}/evaluation` | Compare la prévision aux vitesses mesurées |
| `GET /api/alerts` | Liste les dernières alertes |
| `GET /api/models` | Liste les modèles et leurs versions |
| `GET /api/network/graphs/1` | Renvoie le graphe des capteurs |
| `POST /api/data/import` | Importe des observations CSV |

Exemple :

```bash
curl http://127.0.0.1:8080/api/predictions \
  -H 'Content-Type: application/json' \
  -d '{"graphId":1,"sensorIds":[126],"model":"gcn_lstm","horizonSteps":12,"issuedAt":"2012-06-19T07:30:00"}'
```

La [liste complète des opérations](microservices/README.md#services-et-contrats) se trouve dans le guide de l'application.

### Captures d'écran

#### Carte des trajets à Los Angeles
![Carte des trajets à Los Angeles avec les vitesses prévues](microservices/rapport/figures/screen-la.png)

#### Page d'analyse : prévision et vitesse mesurée
![Page d'analyse comparant la prévision à la vitesse mesurée](microservices/rapport/figures/screen-analysis.png)

#### Historique des prévisions et des alertes
![Historique des prévisions archivées et des alertes reçues](microservices/rapport/figures/screen-alerts.png)

---

## Démarrage

### Prérequis

- **Docker** avec Compose v2, et environ 2,5 Go de mémoire libre
- **Git** pour récupérer le code
- Un navigateur web

Java, Maven et les bibliothèques Python sont installés dans les images Docker. Sous Windows, utilisez un terminal WSL.

### Installation

1. **Cloner le dépôt**
   ```bash
   git clone https://github.com/imranelak1/UrbanFlow-Smart-DeepLearning.git
   cd UrbanFlow-Smart-DeepLearning/microservices
   ```

2. **Construire et lancer l'application**
   ```bash
   sh start.sh
   ```

Le script crée un fichier `.env` avec des mots de passe aléatoires, puis attend que les huit conteneurs soient prêts. Le premier lancement télécharge les images et les dépendances.

## Utilisation

**Accéder à l'application**

- Carte des trajets : `http://127.0.0.1:8080`
- Analyse et historique : `http://127.0.0.1:8080/analyse.html`

Exécutez les commandes suivantes depuis le dossier `microservices`.

1. Voir l'état des conteneurs

```bash
docker compose ps
```

2. Voir les journaux

```bash
docker compose logs -f traffic-forecast-service alert-service
```

3. Vérifier l'application de bout en bout (Python 3)

```bash
python3 tests/verify.py --base-url http://127.0.0.1:8080
```

4. Arrêter l'application en gardant les données

```bash
docker compose down
```

Si le port 8080 est occupé, lancez `PORT=8090 sh start.sh`.

## Étude de deep learning

L'étude compare les modèles LSTM et GCN-LSTM sur un corridor de 26 capteurs. Les erreurs ci-dessous portent sur neuf jours de test et douze horizons.

| Méthode | MAE (mph) | RMSE (mph) | Utilisation |
| --- | ---: | ---: | --- |
| Dernière vitesse connue | 4,032 | 8,059 | Référence simple |
| LSTM partagé | 4,065 | 7,299 | Servi par l'application |
| GCN-LSTM | 4,050 | 7,009 | Servi par l'application |
| GCN-LSTM, moyenne de trois modèles | 3,973 | 6,977 | Étude hors ligne |
| Combinaison finale | 3,085 | 5,622 | Étude hors ligne |

**Dans Google Colab**

1. Téléchargez [UrbanFlow_Smart_Colab.ipynb](UrbanFlow_Smart_Colab.ipynb).
2. Importez-le dans [Google Colab](https://colab.research.google.com/).
3. Choisissez **Exécution → Tout exécuter**. Un environnement CPU suffit.

**En local**, avec Python 3.12 sous macOS ou Linux, depuis la racine du dépôt :

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python fetch_data.py
unzip -q UrbanFlow_Smart_SAI7_G2_Supplement.zip '*/results/*/checkpoints/*.pt' '*/results/statistical-26/model.npz'
cp -R UrbanFlow_Smart_SAI7_G2_Supplement/results/. results/
python verify_replay.py
```

Ces commandes rejouent les prévisions sans réentraînement. Le [guide des expériences](BENCHMARK.md) explique comment entraîner les modèles.

## Documents

| Document | Liens |
| --- | --- |
| Rapport final | [Français](microservices/rapport/UrbanFlow_Smart_Rapport_Final_FR.pdf) · [English](microservices/rapport/UrbanFlow_Smart_Rapport_Final_EN.pdf) · [Sources LaTeX](microservices/rapport/) |
| Article de deep learning | [PDF](UrbanFlow_Smart_SAI7_G2_article_revise.pdf) · [Notebook et article (ZIP)](UrbanFlow_Smart_SAI7_G2_Livrable_DeepLearning.zip) · [Supplément (ZIP)](UrbanFlow_Smart_SAI7_G2_Supplement.zip) |
| Application | [Guide complet](microservices/README.md) · [Travaux pratiques](microservices/COURS-ET-TP.md) · [Mesures](microservices/mesures/) |
| Données | [Provenance et format](data/README.md) |

## Contribuer

1. Créez un fork du dépôt
2. Créez une branche
3. Validez vos modifications
4. Poussez la branche
5. Ouvrez une Pull Request

## Contact

Pour une question ou un problème, ouvrez une [issue](https://github.com/imranelak1/UrbanFlow-Smart-DeepLearning/issues).

**Équipe**

- Imrane Lakniti ([@imranelak1](https://github.com/imranelak1))
- Soufiane Fijaoui
- Aymen El-Byazi ([@aymen-elbyazi](https://github.com/aymen-elbyazi))

**Encadrants :** Pr. M. Lachgar et Pr. Oudghiri

## Licence

Aucune licence n'a encore été choisie pour le code. Les données PeMSD7-M gardent leurs propres conditions. Les données routières proviennent d'OpenStreetMap, © [les contributeurs d'OpenStreetMap](https://www.openstreetmap.org/copyright), sous licence ODbL 1.0.

---

**UrbanFlow Smart** - Prévoir le trafic, anticiper la congestion, choisir la bonne heure de départ
