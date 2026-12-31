# UrbanFlow Smart

*Forecast traffic, anticipate congestion, choose the right departure time*

**EMSI Marrakech · SAI-7 · Group 2 · Subject 2.8**

## Overview

UrbanFlow Smart forecasts traffic speed in five-minute steps over one hour and flags forecast speeds below 40 mph (64 km/h). LSTM and GCN-LSTM models are served by a microservice architecture, with a map to compare departure times.

The application replays historical measurements from Los Angeles (PeMSD7-M, 2012). It is not connected to live sensors.

## Video

A 95-second presentation of the project, with subtitles. It plays here a little faster and without sound. [Watch it with sound](docs/video/UrbanFlow_Smart_Video.mp4).

[![Watch the UrbanFlow Smart video](docs/video/UrbanFlow_Smart_Video.gif)](docs/video/UrbanFlow_Smart_Video.mp4)

## Why UrbanFlow Smart?

### Traffic forecasting
From the last 12 measurements of a sensor, the models forecast the next 12. The GCN-LSTM also uses the neighbouring sensors.

### Congestion alerts
An alert is created when the forecast speed drops below 40 mph. It is rated moderate, or severe below 25 mph.

### Choice of departure time
The driver picks a route on the map and compares 13 departures over one hour. The route is computed in the browser.

### Fault tolerance
Alerts go through RabbitMQ and an *outbox* table. If the alert service or RabbitMQ stops, forecasts continue and the events wait.

### Verifiable results
Each archived forecast keeps the model version and can be compared with the measured speeds.

### Experimental Marrakech mode
An LSTM trained on Los Angeles is applied to speeds that are simulated or imported from CSV. Its accuracy in Marrakech is not known.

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

## Software architecture

![UrbanFlow Smart architecture: one gateway, five microservices, PostgreSQL and RabbitMQ](microservices/figures/architecture-en.png)

| Component | Role |
| --- | --- |
| `api-gateway` | Single entry point, web interface and routing |
| `road-network-service` | Sensors and links of the road graph |
| `traffic-data-service` | Measured speeds and CSV imports |
| `traffic-forecast-service` | Validation, coordination, archiving and evaluation of forecasts |
| `ai-inference` | Runs the PyTorch models |
| `alert-service` | Receives events and stores alerts |

The [sequence diagram](microservices/figures/sequence-en.png) details one forecast request.

## Table of contents

- [Overview](#overview)
- [Software architecture](#software-architecture)
- [API documentation](#api-documentation)
- [Getting started](#getting-started)
  - [Prerequisites](#prerequisites)
  - [Installation](#installation)
- [Usage](#usage)
- [Deep learning study](#deep-learning-study)
- [Documents](#documents)
- [Contributing](#contributing)
- [Contact](#contact)
- [License](#license)

---

## API documentation

All requests go through the gateway: `http://127.0.0.1:8080`.

| Method and path | Result |
| --- | --- |
| `POST /api/predictions` | Creates a forecast |
| `GET /api/predictions/{id}` | Reads an archived forecast |
| `GET /api/predictions/{id}/evaluation` | Compares the forecast with the measured speeds |
| `GET /api/alerts` | Lists the latest alerts |
| `GET /api/models` | Lists the models and their versions |
| `GET /api/network/graphs/1` | Returns the sensor graph |
| `POST /api/data/import` | Imports CSV observations |

Example:

```bash
curl http://127.0.0.1:8080/api/predictions \
  -H 'Content-Type: application/json' \
  -d '{"graphId":1,"sensorIds":[126],"model":"gcn_lstm","horizonSteps":12,"issuedAt":"2012-06-19T07:30:00"}'
```

The [full list of operations](microservices/README.md#services-et-contrats) is in the application guide (in French).

### Screenshots

The application interface is in French.

#### Route map in Los Angeles
![Route map in Los Angeles with the forecast speeds](microservices/rapport/figures/screen-la.png)

#### Analysis page: forecast and measured speed
![Analysis page comparing the forecast with the measured speed](microservices/rapport/figures/screen-analysis.png)

#### Forecast and alert history
![History of archived forecasts and received alerts](microservices/rapport/figures/screen-alerts.png)

---

## Getting started

### Prerequisites

- **Docker** with Compose v2, and about 2.5 GB of free memory
- **Git** to get the code
- A web browser

Java, Maven and the Python libraries are installed inside the Docker images. On Windows, use a WSL terminal.

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/imranelak1/UrbanFlow-Smart-DeepLearning.git
   cd UrbanFlow-Smart-DeepLearning/microservices
   ```

2. **Build and start the application**
   ```bash
   sh start.sh
   ```

The script creates a `.env` file with random passwords, then waits until the eight containers are ready. The first run downloads the images and dependencies.

## Usage

**Open the application**

- Route map: `http://127.0.0.1:8080`
- Analysis and history: `http://127.0.0.1:8080/analyse.html`

Run the following commands from the `microservices` folder.

1. Show the state of the containers

```bash
docker compose ps
```

2. Show the logs

```bash
docker compose logs -f traffic-forecast-service alert-service
```

3. Check the application end to end (Python 3)

```bash
python3 tests/verify.py --base-url http://127.0.0.1:8080
```

4. Stop the application and keep the data

```bash
docker compose down
```

If port 8080 is in use, run `PORT=8090 sh start.sh`.

## Deep learning study

The study compares LSTM and GCN-LSTM models on a corridor of 26 sensors. The errors below cover nine test days and twelve horizons.

| Method | MAE (mph) | RMSE (mph) | Use |
| --- | ---: | ---: | --- |
| Last known speed | 4.032 | 8.059 | Simple baseline |
| Shared LSTM | 4.065 | 7.299 | Served by the application |
| GCN-LSTM | 4.050 | 7.009 | Served by the application |
| GCN-LSTM, average of three models | 3.973 | 6.977 | Offline study |
| Final combination | 3.085 | 5.622 | Offline study |

**In Google Colab**

1. Download [UrbanFlow_Smart_Colab.ipynb](UrbanFlow_Smart_Colab.ipynb).
2. Import it into [Google Colab](https://colab.research.google.com/).
3. Choose **Runtime → Run all**. A CPU runtime is enough.

**Locally**, with Python 3.12 on macOS or Linux, from the root of the repository:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python fetch_data.py
unzip -q UrbanFlow_Smart_SAI7_G2_Supplement.zip '*/results/*/checkpoints/*.pt' '*/results/statistical-26/model.npz'
cp -R UrbanFlow_Smart_SAI7_G2_Supplement/results/. results/
python verify_replay.py
```

These commands replay the forecasts without retraining. The [experiment guide](BENCHMARK.md) (in French) explains how to train the models.

## Documents

| Document | Links |
| --- | --- |
| Final report | [English](microservices/rapport/UrbanFlow_Smart_Rapport_Final_EN.pdf) · [French](microservices/rapport/UrbanFlow_Smart_Rapport_Final_FR.pdf) · [LaTeX sources](microservices/rapport/) |
| Deep learning article | [PDF](UrbanFlow_Smart_SAI7_G2_article_revise.pdf) · [Notebook and article (ZIP)](UrbanFlow_Smart_SAI7_G2_Livrable_DeepLearning.zip) · [Supplement (ZIP)](UrbanFlow_Smart_SAI7_G2_Supplement.zip) |
| Application (in French) | [Full guide](microservices/README.md) · [Practical work](microservices/COURS-ET-TP.md) · [Measurements](microservices/mesures/) |
| Data (in French) | [Source and format](data/README.md) |

## Contributing

1. Fork the repository
2. Create a branch
3. Commit your changes
4. Push the branch
5. Open a Pull Request

## Contact

For a question or a problem, open an [issue](https://github.com/imranelak1/UrbanFlow-Smart-DeepLearning/issues).

**Team**

- Imrane Lakniti ([@imranelak1](https://github.com/imranelak1))
- Soufiane Fijaoui
- Aymen El-Byazi ([@aymen-elbyazi](https://github.com/aymen-elbyazi))

**Supervisors:** Pr. M. Lachgar and Pr. Oudghiri

## License

No license has been chosen for the code yet. The PeMSD7-M data keep their own terms. The road data come from OpenStreetMap, © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the ODbL 1.0 license.

---

**UrbanFlow Smart** - Forecast traffic, anticipate congestion, choose the right departure time
