# Traffic forecast service

This Spring Boot 3 service sends ordered graph and historical observations to the inference service, archives the resulting forecasts, and compares them to later observations on demand.

Build and test using Java 17.

```sh
mvn package
java -jar target/app.jar
```

The service listens on port 8083. Configure the upstreams with `NETWORK_URL`, `DATA_URL` and `AI_URL`. Their local defaults are ports 8081, 8082 and 8000 respectively. The development database defaults to in-memory H2. Set `SPRING_DATASOURCE_URL`, `SPRING_DATASOURCE_USERNAME` and `SPRING_DATASOURCE_PASSWORD` for persistent PostgreSQL storage. The login should be able to create the `forecast` schema and its table on startup.

| Route | Description |
| --- | --- |
| `GET /health` | Forecast database readiness |
| `GET /api/models` | Inference model catalog |
| `POST /api/predictions` | Create and archive a versioned prediction |
| `GET /api/predictions` | Up to 50 most recently archived predictions |
| `GET /api/predictions/{id}` | Read an archived prediction |
| `GET /api/predictions/{id}/evaluation` | Compare archived points with observations at their target times |
| `GET /api/alerts` | Alerts from the recent archive. The gateway uses it only in the variant without RabbitMQ |

With `EVENTS_ENABLED=true`, each archived prediction also writes a `forecast.created` event to `forecast.outbox` in the same transaction. A relay publishes it to the `urbanflow.events` exchange (`RABBITMQ_HOST`, `RABBITMQ_USERNAME`, `RABBITMQ_PASSWORD`) and marks it as sent after the broker confirms it.

Example forecast request body.

```json
{"graphId":1,"sensorIds":[126],"horizonSteps":12,"model":"gcn_lstm","issuedAt":"2012-06-19T07:30"}
```

The forecast origin is a local Los Angeles timestamp aligned to a five-minute slot. Each requested sensor can generate one alert at the first forecast strictly below 40 mph. Evaluation reports MAE and RMSE over the available observations. Missing observations are shown with a null `observedMph`. When none are available, evaluation returns HTTP 409.
