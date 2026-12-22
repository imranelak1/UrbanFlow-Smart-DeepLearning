package ma.emsi.alerts;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.time.Instant;
import java.time.LocalDateTime;
import java.util.List;

import org.springframework.amqp.core.Binding;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.FanoutExchange;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.QueueBuilder;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.amqp.support.converter.Jackson2JavaTypeMapper;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.stereotype.Component;

/** Topology and contract owned by this consumer. The producer only knows the exchange. */
@Configuration
class AlertEvents {
    static final String EXCHANGE = "urbanflow.events";
    static final String QUEUE = "alerts.forecast-created";
    static final String DEAD = "alerts.dead";

    /** Unknown fields are ignored so that the producer can extend the event. */
    @JsonIgnoreProperties(ignoreUnknown = true)
    record ForecastCreated(String eventId, Instant occurredAt, String predictionId, String model,
                           String modelVersion, LocalDateTime issuedAt, List<Crossing> alerts) {}

    @JsonIgnoreProperties(ignoreUnknown = true)
    record Crossing(int sensorId, LocalDateTime expectedAt, double predictedMph) {}

    @Bean
    TopicExchange events() {
        return new TopicExchange(EXCHANGE, true, false);
    }

    @Bean
    FanoutExchange deadLetters() {
        return new FanoutExchange(DEAD, true, false);
    }

    @Bean
    Queue forecastCreated() {
        return QueueBuilder.durable(QUEUE).deadLetterExchange(DEAD).build();
    }

    @Bean
    Queue dead() {
        return QueueBuilder.durable(DEAD).build();
    }

    @Bean
    Binding forecastBinding(Queue forecastCreated, TopicExchange events) {
        return BindingBuilder.bind(forecastCreated).to(events).with("forecast.created");
    }

    @Bean
    Binding deadBinding(Queue dead, FanoutExchange deadLetters) {
        return BindingBuilder.bind(dead).to(deadLetters);
    }

    @Bean
    Jackson2JsonMessageConverter json(ObjectMapper mapper) {
        var converter = new Jackson2JsonMessageConverter(mapper);
        // The listener signature selects the type. Class names sent by a producer are never loaded.
        converter.setTypePrecedence(Jackson2JavaTypeMapper.TypePrecedence.INFERRED);
        return converter;
    }

    @Component
    static class Listener {
        private final AlertStore store;

        Listener(AlertStore store) {
            this.store = store;
        }

        @RabbitListener(queues = QUEUE)
        void on(ForecastCreated event) {
            store.record(event);
        }
    }
}
