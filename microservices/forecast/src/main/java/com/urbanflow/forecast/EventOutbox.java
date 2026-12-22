package com.urbanflow.forecast;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.core.MessageBuilder;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import static com.urbanflow.forecast.ForecastModels.Alert;
import static com.urbanflow.forecast.ForecastModels.Prediction;

/**
 * Transactional outbox. The event is written in the transaction that archives the forecast, then relayed to
 * RabbitMQ. A broker outage delays events and never blocks a forecast.
 */
@Component
@ConditionalOnProperty("urbanflow.events.enabled")
class EventOutbox {
    static final String EXCHANGE = "urbanflow.events";
    static final String FORECAST_CREATED = "forecast.created";
    private static final Logger LOG = LoggerFactory.getLogger(EventOutbox.class);
    private static final int BATCH = 200;

    record ForecastCreated(String eventId, String type, Instant occurredAt, String predictionId, String model,
                           String modelVersion, LocalDateTime issuedAt, List<Alert> alerts) {}

    private record Row(String id, String payload) {}
    private record Sent(String id, CorrelationData confirmation) {}

    private final JdbcTemplate jdbc;
    private final ObjectMapper json;
    private final RabbitTemplate rabbit;
    private boolean brokerDown;

    EventOutbox(JdbcTemplate jdbc, ObjectMapper json, RabbitTemplate rabbit) {
        this.jdbc = jdbc;
        this.json = json;
        this.rabbit = rabbit;
        jdbc.execute("CREATE SCHEMA IF NOT EXISTS forecast");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS forecast.outbox (
                    position BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    event_id VARCHAR(36) UNIQUE NOT NULL,
                    payload TEXT NOT NULL,
                    published_at TIMESTAMP WITH TIME ZONE
                )
                """);
        jdbc.execute("CREATE INDEX IF NOT EXISTS outbox_pending ON forecast.outbox (published_at, position)");
    }

    /** Call inside the transaction that saves the forecast. */
    void append(Prediction prediction) throws JsonProcessingException {
        var event = new ForecastCreated(UUID.randomUUID().toString(), FORECAST_CREATED, Instant.now(),
                prediction.predictionId(), prediction.model(), prediction.modelVersion(),
                prediction.issuedAt(), prediction.alerts());
        jdbc.update("INSERT INTO forecast.outbox(event_id, payload) VALUES (?,?)",
                event.eventId(), json.writeValueAsString(event));
    }

    @Scheduled(fixedDelayString = "${urbanflow.events.relay-ms:100}")
    void relay() {
        try {
            List<Row> pending;
            do {
                pending = jdbc.query("""
                        SELECT event_id, payload FROM forecast.outbox
                        WHERE published_at IS NULL ORDER BY position LIMIT ?
                        """, (row, index) -> new Row(row.getString(1), row.getString(2)), BATCH);
            } while (!pending.isEmpty() && publish(pending) && pending.size() == BATCH);
            if (brokerDown) LOG.info("Event relay resumed");
            brokerDown = false;
        } catch (Exception failure) {
            if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
            // One line per outage. Rows stay pending and the next run retries them.
            if (!brokerDown) LOG.warn("Event relay paused: {}", failure.toString());
            brokerDown = true;
        }
    }

    /** A row is marked as published only after the broker confirms that a queue accepted it. */
    private boolean publish(List<Row> rows) throws Exception {
        List<Sent> sent = new ArrayList<>();
        for (Row row : rows) {
            var confirmation = new CorrelationData(row.id());
            var message = MessageBuilder.withBody(row.payload().getBytes(StandardCharsets.UTF_8))
                    .setContentType("application/json").setMessageId(row.id())
                    .setDeliveryMode(MessageDeliveryMode.PERSISTENT).build();
            rabbit.send(EXCHANGE, FORECAST_CREATED, message, confirmation);
            sent.add(new Sent(row.id(), confirmation));
        }
        List<Object[]> accepted = new ArrayList<>();
        for (Sent event : sent) {
            boolean confirmed = event.confirmation().getFuture().get(5, TimeUnit.SECONDS).isAck();
            if (confirmed && event.confirmation().getReturned() == null) accepted.add(new Object[]{event.id()});
        }
        jdbc.batchUpdate("UPDATE forecast.outbox SET published_at = CURRENT_TIMESTAMP WHERE event_id = ?", accepted);
        return accepted.size() == rows.size();
    }

    @Configuration
    @EnableScheduling
    @ConditionalOnProperty("urbanflow.events.enabled")
    static class Relay {
        @Bean
        TopicExchange events() {
            return new TopicExchange(EXCHANGE, true, false);
        }
    }
}
