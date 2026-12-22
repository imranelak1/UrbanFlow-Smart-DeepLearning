package ma.emsi.alerts;

import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.support.converter.Jackson2JsonMessageConverter;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.test.web.servlet.MockMvc;

import java.nio.charset.StandardCharsets;

import static ma.emsi.alerts.AlertEvents.ForecastCreated;
import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest(properties = "spring.rabbitmq.listener.simple.auto-startup=false")
@AutoConfigureMockMvc
class AlertFlowTest {
    private static final String EVENT = """
            {"eventId":"e1","type":"forecast.created","occurredAt":"2026-12-20T14:00:00Z","predictionId":"p1",
             "model":"gcn_lstm","modelVersion":"distance-0","issuedAt":"2012-06-19T07:00:00","addedLater":1,
             "alerts":[{"sensorId":126,"expectedAt":"2012-06-19T07:25:00","predictedMph":24.9},
                       {"sensorId":0,"expectedAt":"2012-06-19T08:00:00","predictedMph":39.5}]}
            """;

    @Autowired MockMvc mvc;
    @Autowired AlertStore store;
    @Autowired AlertEvents.Listener listener;
    @Autowired Jackson2JsonMessageConverter converter;

    @Test
    void storesOneAlertPerSensorAndIgnoresARepeatedDelivery() throws Exception {
        var properties = new MessageProperties();
        properties.setContentType(MessageProperties.CONTENT_TYPE_JSON);
        // A producer cannot choose which class is created.
        properties.setHeader("__TypeId__", "java.lang.ProcessBuilder");
        var message = new org.springframework.amqp.core.Message(EVENT.getBytes(StandardCharsets.UTF_8), properties);
        message.getMessageProperties().setInferredArgumentType(ForecastCreated.class);
        var event = (ForecastCreated) converter.fromMessage(message, ParameterizedTypeReference.forType(ForecastCreated.class));

        listener.on(event);
        listener.on(event);
        assertThat(store.record(event)).isFalse();

        mvc.perform(get("/api/alerts/summary")).andExpect(status().isOk())
                .andExpect(jsonPath("$.events").value(1))
                .andExpect(jsonPath("$.alerts").value(2))
                .andExpect(jsonPath("$.severe").value(1));
        mvc.perform(get("/api/alerts").param("predictionId", "p1")).andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(2))
                .andExpect(jsonPath("$[0].sensorId").value(0))
                .andExpect(jsonPath("$[0].leadMinutes").value(60))
                .andExpect(jsonPath("$[0].severity").value("moderate"))
                .andExpect(jsonPath("$[1].predictedMph").value(24.9))
                .andExpect(jsonPath("$[1].leadMinutes").value(25))
                .andExpect(jsonPath("$[1].severity").value("severe"));
        mvc.perform(get("/api/alerts").param("predictionId", "other")).andExpect(jsonPath("$.length()").value(0));
        mvc.perform(get("/health")).andExpect(status().isOk());
    }
}
