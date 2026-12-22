package com.urbanflow.forecast;

import com.fasterxml.jackson.databind.JsonNode;

import java.util.List;
import java.util.Map;

import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

import static com.urbanflow.forecast.ForecastGateway.unavailable;
import static com.urbanflow.forecast.ForecastModels.*;

@RestController
class ForecastController {
    private final ForecastService service;
    private final ForecastArchive archive;
    private final CommuteService commutes;

    ForecastController(ForecastService service, ForecastArchive archive, CommuteService commutes) {
        this.service = service;
        this.archive = archive;
        this.commutes = commutes;
    }

    @GetMapping("/health")
    Map<String, String> health() {
        if (!archive.ready()) {
            throw unavailable("Forecast database is not ready");
        }
        return Map.of("status", "ok");
    }

    @GetMapping("/api/models")
    List<AiModel> models() {
        return service.models();
    }

    @GetMapping("/api/commute/{city:la|marrakech}")
    JsonNode commute(@PathVariable String city, @RequestParam String day, @RequestParam String time) {
        return commutes.replay(city, day, time);
    }

    @PostMapping("/api/commute/marrakech")
    JsonNode localCommute(@RequestBody JsonNode input) {
        return commutes.imported(input);
    }

    @PostMapping("/api/predictions")
    @ResponseStatus(HttpStatus.CREATED)
    Prediction predict(@RequestBody PredictionRequest request) {
        return service.predict(request);
    }

    @GetMapping("/api/predictions")
    List<Prediction> recent() {
        return service.recent();
    }

    @GetMapping("/api/predictions/{id}")
    Prediction find(@PathVariable String id) {
        return service.find(id);
    }

    @GetMapping("/api/predictions/{id}/evaluation")
    Evaluation evaluate(@PathVariable String id) {
        return service.evaluate(id);
    }

    @GetMapping("/api/alerts")
    List<Alert> recentAlerts() {
        return service.recentAlerts();
    }

    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<Map<String, Object>> serviceError(ResponseStatusException exception) {
        return ResponseEntity.status(exception.getStatusCode())
                .body(Map.of("status", exception.getStatusCode().value(),
                        "message", exception.getReason() == null ? "Request did not complete" : exception.getReason()));
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<Map<String, Object>> unreadable() {
        return serviceError(new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid prediction request JSON"));
    }

    @ExceptionHandler(DataAccessException.class)
    ResponseEntity<Map<String, Object>> storageError() {
        return serviceError(unavailable("Forecast database is unavailable"));
    }
}
