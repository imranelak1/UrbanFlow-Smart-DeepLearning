package com.urbanflow.forecast;

import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.web.server.ResponseStatusException;

import java.time.LocalDate;
import java.time.format.DateTimeParseException;

import static com.urbanflow.forecast.ForecastGateway.unavailable;
import static com.urbanflow.forecast.ForecastModels.CommuteRequest;

/** The city selects the inference contract. Imported speeds are used for one request only. */
@Service
final class CommuteService {
    private final ForecastGateway gateway;

    CommuteService(ForecastGateway gateway) {
        this.gateway = gateway;
    }

    JsonNode replay(String city, String day, String time) {
        JsonNode history = gateway.commuteWindow(city, day, time);
        return forecast(new CommuteRequest(city, day, time, history.path("sensorIds"), history.path("window")));
    }

    JsonNode imported(JsonNode input) {
        String day = input.path("day").asText();
        String time = input.path("time").asText();
        try {
            LocalDate.parse(day);
        } catch (DateTimeParseException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Imports require a YYYY-MM-DD date");
        }
        JsonNode ids = input.path("sensorIds");
        JsonNode rows = input.path("window");
        if (!time.matches("(?:[01][0-9]|2[0-2]):[0-5][05]") || time.compareTo("00:55") < 0
                || !ids.isArray() || ids.isEmpty() || ids.size() > 228 || !matrix(rows, 12, ids.size())) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid local observation window or time");
        }
        // The inference service validates the IDs against its local site inventory and the km/h limits.
        return forecast(new CommuteRequest("marrakech", day, time, ids, rows));
    }

    private JsonNode forecast(CommuteRequest request) {
        JsonNode result = gateway.commute(request);
        boolean la = request.city().equals("la");
        String source = la ? "pems" : request.day().equals("simulation") ? "simulation" : "import";
        if (!request.city().equals(result.path("city").asText())
                || !request.day().equals(result.path("day").asText())
                || !request.time().equals(result.path("time").asText())
                || !request.sensorIds().equals(result.path("sensorIds"))
                || !source.equals(result.path("source").asText())
                || !(la ? "mph" : "km/h").equals(result.path("unit").asText())
                || result.path("model").asText("").isBlank()
                || !matrix(result.path("speeds"), 13, request.sensorIds().size())) {
            throw unavailable("Inconsistent commute forecast");
        }
        return result;
    }

    private static boolean matrix(JsonNode rows, int height, int width) {
        if (!rows.isArray() || rows.size() != height) return false;
        for (JsonNode row : rows) {
            if (!row.isArray() || row.size() != width) return false;
            for (JsonNode value : row) {
                if (!value.isNumber() || !Double.isFinite(value.doubleValue())) return false;
            }
        }
        return true;
    }
}
