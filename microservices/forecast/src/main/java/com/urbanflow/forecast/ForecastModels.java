package com.urbanflow.forecast;

import com.fasterxml.jackson.annotation.JsonProperty;
import com.fasterxml.jackson.databind.JsonNode;

import java.time.LocalDateTime;
import java.util.List;

final class ForecastModels {
    private ForecastModels() {}

    record PredictionRequest(
            Integer graphId, List<Integer> sensorIds, Integer horizonSteps, String model,
            String modelVersion, LocalDateTime issuedAt
    ) {}

    record AiModel(
            String model, String version,
            @JsonProperty("sensor_ids") List<Integer> sensorIds,
            @JsonProperty("history_steps") Integer historySteps,
            Double threshold
    ) {}

    record Graph(List<Integer> sensorIds, List<List<Double>> adjacency) {}

    record Window(List<Integer> sensorIds, List<List<Double>> window) {}

    // Keep JSON numbers intact so that the inference API can reject fractional station IDs.
    record CommuteRequest(String city, String day, String time, JsonNode sensorIds, JsonNode window) {}

    record AiPredictionRequest(
            String model, String version,
            @JsonProperty("sensor_ids") List<Integer> sensorIds,
            List<List<Double>> window, List<List<Double>> adjacency,
            @JsonProperty("issue_slot") int issueSlot, int weekday,
            @JsonProperty("requested_sensor_ids") List<Integer> requestedSensorIds,
            @JsonProperty("horizon_steps") int horizonSteps
    ) {}

    record AiPrediction(
            List<List<Double>> speeds,
            @JsonProperty("sensor_ids") List<Integer> sensorIds,
            @JsonProperty("latency_ms") Double latencyMs,
            @JsonProperty("model_version") String modelVersion
    ) {}

    record Prediction(
            String predictionId, String model, String modelVersion, LocalDateTime issuedAt,
            double latencyMs, List<Point> points, List<Alert> alerts
    ) {}

    record Point(int sensorId, int stepAhead, LocalDateTime targetTime, double predictedMph) {}

    record Alert(int sensorId, LocalDateTime expectedAt, double predictedMph) {}

    record Observation(int sensorId, LocalDateTime ts, double speedMph) {}

    record Evaluation(double mae, double rmse, int observedCount, List<EvaluatedPoint> points) {}

    record EvaluatedPoint(
            int sensorId, int stepAhead, LocalDateTime targetTime, double predictedMph, Double observedMph
    ) {}
}
