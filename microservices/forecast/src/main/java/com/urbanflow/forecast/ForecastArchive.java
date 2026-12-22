package com.urbanflow.forecast;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

import org.springframework.beans.factory.ObjectProvider;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;

import static com.urbanflow.forecast.ForecastModels.Prediction;

@Repository
class ForecastArchive {
    private final JdbcTemplate jdbc;
    private final ObjectMapper json;
    private final TransactionTemplate transaction;
    private final EventOutbox outbox;

    ForecastArchive(JdbcTemplate jdbc, ObjectMapper json, TransactionTemplate transaction,
                    ObjectProvider<EventOutbox> outbox) {
        this.jdbc = jdbc;
        this.json = json;
        this.transaction = transaction;
        this.outbox = outbox.getIfAvailable();
        jdbc.execute("CREATE SCHEMA IF NOT EXISTS forecast");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS forecast.prediction (
                    id VARCHAR(36) PRIMARY KEY,
                    issued_at TIMESTAMP NOT NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    response_json TEXT NOT NULL
                )
                """);
    }

    /** The forecast and its event are stored together or not at all. */
    void save(Prediction prediction) {
        transaction.executeWithoutResult(status -> {
            try {
                jdbc.update(
                        "INSERT INTO forecast.prediction(id, issued_at, response_json) VALUES (?,?,?)",
                        prediction.predictionId(), prediction.issuedAt(), json.writeValueAsString(prediction)
                );
                if (outbox != null) outbox.append(prediction);
            } catch (JsonProcessingException exception) {
                throw new IllegalStateException("Forecast could not be serialized", exception);
            }
        });
    }

    Prediction find(String id) {
        var matches = jdbc.query(
                "SELECT response_json FROM forecast.prediction WHERE id = ?",
                (row, index) -> read(row.getString(1)), id
        );
        if (matches.isEmpty()) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Forecast not found");
        }
        return matches.get(0);
    }

    List<Prediction> recent() {
        return jdbc.query(
                "SELECT response_json FROM forecast.prediction ORDER BY created_at DESC, id DESC LIMIT 50",
                (row, index) -> read(row.getString(1))
        );
    }

    boolean ready() {
        return Integer.valueOf(1).equals(jdbc.queryForObject("SELECT 1", Integer.class));
    }

    private Prediction read(String value) {
        try {
            return json.readValue(value, Prediction.class);
        } catch (JsonProcessingException exception) {
            throw new IllegalStateException("Archived forecast could not be read", exception);
        }
    }
}
