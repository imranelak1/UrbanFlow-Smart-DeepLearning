package com.urbanflow.forecast;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.AmqpConnectException;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.ReturnedMessage;
import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;

import java.net.ConnectException;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

import static com.urbanflow.forecast.ForecastModels.*;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

@SpringBootTest(properties = {"urbanflow.events.enabled=true", "urbanflow.events.relay-ms=3600000",
        "spring.datasource.url=jdbc:h2:mem:outbox;MODE=PostgreSQL;DB_CLOSE_DELAY=-1"})
class EventOutboxTest {
    @Autowired ForecastArchive archive;
    @Autowired EventOutbox outbox;
    @Autowired JdbcTemplate jdbc;
    @Autowired ObjectMapper json;
    @Autowired Broker rabbit;

    @TestConfiguration
    static class Config {
        @Bean
        Broker rabbitTemplate() {
            return new Broker();
        }
    }

    /** Stands in for RabbitMQ: down, refusing, without a bound queue, or accepting. */
    static class Broker extends RabbitTemplate {
        enum State { DOWN, REFUSING, UNROUTABLE, ACCEPTING }
        private record Delivery(String exchange, String key, Message message) {}
        private final List<Delivery> accepted = new ArrayList<>();
        private State state = State.DOWN;

        @Override
        public void afterPropertiesSet() {}

        @Override
        public void send(String exchange, String key, Message message, CorrelationData confirmation) {
            if (state == State.DOWN) throw new AmqpConnectException(new ConnectException("down"));
            if (state == State.UNROUTABLE) {
                confirmation.setReturned(new ReturnedMessage(message, 312, "NO_ROUTE", exchange, key));
            }
            if (state == State.ACCEPTING) accepted.add(new Delivery(exchange, key, message));
            confirmation.getFuture().complete(new CorrelationData.Confirm(state != State.REFUSING, null));
        }
    }

    @Test
    void keepsTheEventUntilABrokerQueueAcceptsItAndRollsBackWithTheForecast() throws Exception {
        var at = LocalDateTime.parse("2012-06-19T07:30");
        var forecast = new Prediction("p1", "gcn_lstm", "distance-0", at, 1.5,
                List.of(new Point(126, 1, at.plusMinutes(5), 22)), List.of(new Alert(126, at.plusMinutes(5), 22)));

        archive.save(forecast);
        outbox.relay();
        assertThat(archive.find("p1")).isEqualTo(forecast);
        assertThat(pending()).isEqualTo(1);

        rabbit.state = Broker.State.UNROUTABLE;
        outbox.relay();
        assertThat(pending()).as("no queue was bound").isEqualTo(1);
        rabbit.state = Broker.State.REFUSING;
        outbox.relay();
        assertThat(pending()).as("refused by the broker").isEqualTo(1);

        rabbit.state = Broker.State.ACCEPTING;
        outbox.relay();
        assertThat(pending()).isZero();
        outbox.relay();
        assertThat(rabbit.accepted).hasSize(1);
        var delivery = rabbit.accepted.get(0);
        assertThat(delivery.exchange()).isEqualTo("urbanflow.events");
        assertThat(delivery.key()).isEqualTo("forecast.created");
        JsonNode event = json.readTree(delivery.message().getBody());
        assertThat(event.get("predictionId").asText()).isEqualTo("p1");
        assertThat(event.get("alerts").get(0).get("sensorId").asInt()).isEqualTo(126);
        assertThat(event.get("eventId").asText()).isEqualTo(delivery.message().getMessageProperties().getMessageId());

        assertThatThrownBy(() -> archive.save(forecast)).isInstanceOf(org.springframework.dao.DuplicateKeyException.class);
        assertThat(jdbc.queryForObject("SELECT count(*) FROM forecast.outbox", Integer.class)).isEqualTo(1);
    }

    private int pending() {
        return jdbc.queryForObject("SELECT count(*) FROM forecast.outbox WHERE published_at IS NULL", Integer.class);
    }
}
