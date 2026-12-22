package com.urbanflow.forecast;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import static com.urbanflow.forecast.ForecastGateway.unavailable;
import static com.urbanflow.forecast.ForecastModels.*;

@Service
class ForecastService {
    private static final int STEP_MINUTES = 5;
    private static final int MAX_HORIZON = 12;
    private static final double CONGESTION_MPH = 40.0;

    private final ForecastGateway gateway;
    private final ForecastArchive archive;

    ForecastService(ForecastGateway gateway, ForecastArchive archive) {
        this.gateway = gateway;
        this.archive = archive;
    }

    List<AiModel> models() {
        return gateway.models();
    }

    Prediction predict(PredictionRequest request) {
        validate(request);
        AiModel model = gateway.models().stream()
                .filter(candidate -> candidate.model() != null && candidate.model().equalsIgnoreCase(request.model()))
                .filter(candidate -> request.modelVersion() == null || request.modelVersion().equals(candidate.version()))
                .findFirst().orElseThrow(() -> invalid("Unknown model or model version"));
        if (model.version() == null || model.sensorIds() == null || model.sensorIds().isEmpty()) {
            throw unavailable("Inference model metadata is incomplete");
        }

        int steps = model.historySteps() == null ? MAX_HORIZON : model.historySteps();
        if (steps < 1 || steps > 288) {
            throw unavailable("Inference model history length is invalid");
        }
        Graph graph = gateway.graph(request.graphId());
        if (!model.sensorIds().equals(graph.sensorIds())) {
            throw conflict("Road graph sensor order differs from the selected model");
        }
        if (!graph.sensorIds().containsAll(request.sensorIds())) {
            throw invalid("Requested sensors are outside the selected graph");
        }
        int sensorCount = graph.sensorIds().size();
        if (!matrix(graph.adjacency(), sensorCount, sensorCount, 0, Double.POSITIVE_INFINITY)) {
            throw unavailable("Road graph adjacency is invalid");
        }

        Window history = gateway.history(request.issuedAt(), steps);
        if (!graph.sensorIds().equals(history.sensorIds())) {
            throw conflict("Observation sensor order differs from the selected graph");
        }
        if (!matrix(history.window(), steps, sensorCount, 0, 90)) {
            throw conflict("The requested observation window is incomplete or invalid");
        }

        LocalDateTime issue = request.issuedAt();
        int issueSlot = (issue.getHour() * 60 + issue.getMinute()) / STEP_MINUTES;
        AiPrediction infer = gateway.predict(new AiPredictionRequest(
                model.model(), model.version(), graph.sensorIds(), history.window(), graph.adjacency(),
                issueSlot, issue.getDayOfWeek().getValue() - 1, request.sensorIds(), request.horizonSteps()
        ));
        if (!request.sensorIds().equals(infer.sensorIds()) || !model.version().equals(infer.modelVersion())
                || !matrix(infer.speeds(), request.horizonSteps(), request.sensorIds().size(),
                Double.NEGATIVE_INFINITY, Double.POSITIVE_INFINITY)
                || infer.latencyMs() == null || !Double.isFinite(infer.latencyMs()) || infer.latencyMs() < 0) {
            throw unavailable("Inference returned invalid speeds, latency or model metadata");
        }

        List<Point> points = new ArrayList<>();
        List<Alert> alerts = new ArrayList<>();
        var alerted = new HashSet<Integer>();
        for (int step = 1; step <= request.horizonSteps(); step++) {
            LocalDateTime target = issue.plusMinutes((long) step * STEP_MINUTES);
            for (int column = 0; column < request.sensorIds().size(); column++) {
                int sensor = request.sensorIds().get(column);
                double speed = infer.speeds().get(step - 1).get(column);
                points.add(new Point(sensor, step, target, speed));
                if (speed < CONGESTION_MPH && alerted.add(sensor)) {
                    alerts.add(new Alert(sensor, target, speed));
                }
            }
        }

        Prediction prediction = new Prediction(
                UUID.randomUUID().toString(), model.model(), model.version(), issue,
                infer.latencyMs(), List.copyOf(points), List.copyOf(alerts)
        );
        archive.save(prediction);
        return prediction;
    }

    Prediction find(String id) {
        return archive.find(id);
    }

    List<Prediction> recent() {
        return archive.recent();
    }

    List<Alert> recentAlerts() {
        return archive.recent().stream().flatMap(prediction -> prediction.alerts().stream()).toList();
    }

    Evaluation evaluate(String id) {
        Prediction prediction = archive.find(id);
        LocalDateTime from = prediction.points().get(0).targetTime();
        LocalDateTime to = prediction.points().get(prediction.points().size() - 1).targetTime();
        Map<Integer, Map<LocalDateTime, Double>> observations = new HashMap<>();
        for (int sensor : prediction.points().stream().map(Point::sensorId).distinct().toList()) {
            var observed = new HashMap<LocalDateTime, Double>();
            for (Observation observation : gateway.observations(sensor, from, to)) {
                if (observation.sensorId() == sensor && observation.ts() != null
                        && Double.isFinite(observation.speedMph())) {
                    observed.put(observation.ts(), observation.speedMph());
                }
            }
            observations.put(sensor, observed);
        }

        List<EvaluatedPoint> points = new ArrayList<>();
        int count = 0;
        double absoluteError = 0;
        double squaredError = 0;
        for (Point point : prediction.points()) {
            Double observed = observations.get(point.sensorId()).get(point.targetTime());
            if (observed != null) {
                double error = point.predictedMph() - observed;
                absoluteError += Math.abs(error);
                squaredError += error * error;
                count++;
            }
            points.add(new EvaluatedPoint(point.sensorId(), point.stepAhead(), point.targetTime(), point.predictedMph(), observed));
        }
        if (count == 0) {
            throw conflict("No observed speeds are available for this forecast yet");
        }
        return new Evaluation(absoluteError / count, Math.sqrt(squaredError / count), count, points);
    }

    private static boolean matrix(List<List<Double>> values, int rows, int columns, double min, double max) {
        return values != null && values.size() == rows
                && values.stream().allMatch(row -> row != null && row.size() == columns
                && row.stream().allMatch(value -> value != null && Double.isFinite(value) && value >= min && value <= max));
    }

    private static void validate(PredictionRequest request) {
        if (request.graphId() == null || request.graphId() < 1) {
            throw invalid("graphId must be a positive integer");
        }
        List<Integer> sensors = request.sensorIds();
        if (sensors == null || sensors.isEmpty() || sensors.stream().anyMatch(sensor -> sensor == null || sensor < 0)
                || new HashSet<>(sensors).size() != sensors.size()) {
            throw invalid("sensorIds must contain unique, nonnegative source sensor IDs");
        }
        if (request.horizonSteps() == null || request.horizonSteps() < 1 || request.horizonSteps() > MAX_HORIZON) {
            throw invalid("horizonSteps must be between 1 and 12");
        }
        if (request.model() == null || request.model().isBlank()) {
            throw invalid("model is required");
        }
        LocalDateTime issue = request.issuedAt();
        if (issue == null || issue.getMinute() % STEP_MINUTES != 0 || issue.getSecond() != 0 || issue.getNano() != 0) {
            throw invalid("issuedAt must be a local timestamp aligned to a five-minute slot");
        }
    }

    private static ResponseStatusException invalid(String message) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }

    private static ResponseStatusException conflict(String message) {
        return new ResponseStatusException(HttpStatus.CONFLICT, message);
    }
}
