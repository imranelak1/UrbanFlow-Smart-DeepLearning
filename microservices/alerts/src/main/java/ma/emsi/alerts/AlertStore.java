package ma.emsi.alerts;

import java.sql.Timestamp;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.support.TransactionTemplate;

import static ma.emsi.alerts.AlertEvents.ForecastCreated;

/** RabbitMQ delivers at least once. The event identifier makes a repeated delivery harmless. */
@Repository
class AlertStore {
    private static final double SEVERE_MPH = 25;

    record Alert(String predictionId, int sensorId, String model, String modelVersion, LocalDateTime issuedAt,
                 LocalDateTime expectedAt, int leadMinutes, double predictedMph, String severity,
                 Instant receivedAt, double deliveryMs) {}

    record Summary(long events, long alerts, long severe) {}

    private final JdbcTemplate jdbc;
    private final TransactionTemplate transaction;

    AlertStore(JdbcTemplate jdbc, TransactionTemplate transaction) {
        this.jdbc = jdbc;
        this.transaction = transaction;
        jdbc.execute("CREATE SCHEMA IF NOT EXISTS alerts");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS alerts.event (
                    event_id VARCHAR(36) PRIMARY KEY,
                    prediction_id VARCHAR(36) NOT NULL,
                    model VARCHAR(64) NOT NULL,
                    model_version VARCHAR(64) NOT NULL,
                    issued_at TIMESTAMP NOT NULL,
                    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
                    received_at TIMESTAMP WITH TIME ZONE NOT NULL
                )
                """);
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS alerts.alert (
                    event_id VARCHAR(36) NOT NULL REFERENCES alerts.event(event_id),
                    sensor_id INTEGER NOT NULL,
                    expected_at TIMESTAMP NOT NULL,
                    predicted_mph DOUBLE PRECISION NOT NULL,
                    severity VARCHAR(8) NOT NULL,
                    PRIMARY KEY (event_id, sensor_id)
                )
                """);
        jdbc.execute("CREATE INDEX IF NOT EXISTS event_received ON alerts.event (received_at)");
    }

    /** Returns false when the event was already recorded. */
    boolean record(ForecastCreated event) {
        return Boolean.TRUE.equals(transaction.execute(status -> {
            int inserted = jdbc.update("""
                    INSERT INTO alerts.event
                    (event_id, prediction_id, model, model_version, issued_at, occurred_at, received_at)
                    VALUES (?,?,?,?,?,?,?) ON CONFLICT DO NOTHING
                    """, event.eventId(), event.predictionId(), event.model(), event.modelVersion(),
                    event.issuedAt(), Timestamp.from(event.occurredAt()), Timestamp.from(Instant.now()));
            if (inserted == 0) return false;
            jdbc.batchUpdate("INSERT INTO alerts.alert VALUES (?,?,?,?,?)", event.alerts(), 100, (row, crossing) -> {
                row.setString(1, event.eventId());
                row.setInt(2, crossing.sensorId());
                row.setObject(3, crossing.expectedAt());
                row.setDouble(4, crossing.predictedMph());
                row.setString(5, crossing.predictedMph() < SEVERE_MPH ? "severe" : "moderate");
            });
            return true;
        }));
    }

    List<Alert> recent(String predictionId, int limit) {
        return jdbc.query("""
                SELECT e.prediction_id, a.sensor_id, e.model, e.model_version, e.issued_at, a.expected_at,
                       a.predicted_mph, a.severity, e.occurred_at, e.received_at
                FROM alerts.alert a JOIN alerts.event e ON e.event_id = a.event_id
                WHERE CAST(? AS VARCHAR) IS NULL OR e.prediction_id = ?
                ORDER BY e.received_at DESC, a.sensor_id LIMIT ?
                """, (row, index) -> {
            var issued = row.getObject("issued_at", LocalDateTime.class);
            var expected = row.getObject("expected_at", LocalDateTime.class);
            Instant received = row.getTimestamp("received_at").toInstant();
            Duration delivery = Duration.between(row.getTimestamp("occurred_at").toInstant(), received);
            return new Alert(row.getString("prediction_id"), row.getInt("sensor_id"), row.getString("model"),
                    row.getString("model_version"), issued, expected,
                    (int) Duration.between(issued, expected).toMinutes(), row.getDouble("predicted_mph"),
                    row.getString("severity"), received, delivery.toNanos() / 1e6);
        }, predictionId, predictionId, limit);
    }

    Summary summary() {
        return jdbc.queryForObject("""
                SELECT (SELECT count(*) FROM alerts.event), (SELECT count(*) FROM alerts.alert),
                       (SELECT count(*) FROM alerts.alert WHERE severity = 'severe')
                """, (row, index) -> new Summary(row.getLong(1), row.getLong(2), row.getLong(3)));
    }
}
