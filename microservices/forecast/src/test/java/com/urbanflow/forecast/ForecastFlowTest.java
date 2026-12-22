package com.urbanflow.forecast;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.MediaType;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.web.servlet.MockMvc;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

@SpringBootTest
@AutoConfigureMockMvc
class ForecastFlowTest {
    private static final String REQUEST = """
            {"graphId":1,"sensorIds":[126],"horizonSteps":4,"model":"gcn_lstm","issuedAt":"2012-06-19T07:30"}
            """;
    private static final String WINDOW = "[" + "[62,55],".repeat(11) + "[62,55]]";
    private static final AtomicReference<String> aiRequest = new AtomicReference<>();
    private static final AtomicInteger observedRequests = new AtomicInteger();
    private static final AtomicReference<JsonNode> commuteRequest = new AtomicReference<>();
    private static final AtomicInteger replayRequests = new AtomicInteger();
    private static HttpServer upstream;

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;

    @DynamicPropertySource
    static void startUpstream(DynamicPropertyRegistry properties) throws IOException {
        upstream = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        upstream.createContext("/models", exchange -> reply(exchange, 200, """
                [{"model":"gcn_lstm","version":"distance-0","sensor_ids":[0,126],
                  "history_steps":12,"threshold":42.0}]
                """));
        upstream.createContext("/api/network/graphs/1/adjacency",
                exchange -> reply(exchange, 200, "{\"sensorIds\":[0,126],\"adjacency\":[[0,0.7],[0.7,0]]}"));
        upstream.createContext("/api/observations/window", exchange -> {
            if (exchange.getRequestURI().getQuery().contains("07:00")) {
                reply(exchange, 409, "{\"message\":\"Missing history\"}");
                return;
            }
            reply(exchange, 200, "{\"sensorIds\":[0,126],\"window\":" + WINDOW + "}");
        });
        upstream.createContext("/predict", exchange -> {
            aiRequest.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            reply(exchange, 200, """
                    {"speeds":[[50],[40],[39],[38]],"sensor_ids":[126],"latency_ms":1.5,
                     "model_version":"distance-0","gate_mean":null,"alert_threshold_mph":42.0}
                    """);
        });
        upstream.createContext("/internal/commute/", exchange -> {
            replayRequests.incrementAndGet();
            if (exchange.getRequestURI().getQuery().contains("2012-06-23")) {
                reply(exchange, 400, "{}");
                return;
            }
            reply(exchange, 200, "{\"sensorIds\":[0,1],\"window\":" + WINDOW + "}");
        });
        upstream.createContext("/commute", exchange -> {
            var json = new ObjectMapper();
            var request = (com.fasterxml.jackson.databind.node.ObjectNode) json.readTree(exchange.getRequestBody());
            commuteRequest.set(request.deepCopy());
            if (request.path("sensorIds").path(0).asInt() == 999) {
                reply(exchange, 422, "{\"detail\":\"Unknown sensor\"}");
                return;
            }
            boolean la = request.get("city").asText().equals("la");
            boolean simulated = request.get("day").asText().equals("simulation");
            request.put("source", la ? "pems" : simulated ? "simulation" : "import");
            request.put("unit", la ? "mph" : "km/h");
            request.put("model", "test");
            request.put("experimental", !la);
            var speeds = request.putArray("speeds");
            JsonNode last = request.remove("window").get(11);
            for (int i = 0; i < 13; i++) speeds.add(last);
            if (request.get("time").asText().equals("10:05")) speeds.remove(12);
            reply(exchange, 200, request.toString());
        });
        upstream.createContext("/api/observations/126", exchange -> {
            observedRequests.incrementAndGet();
            reply(exchange, 200, """
                    [{"sensorId":126,"ts":"2012-06-19T07:35","speedMph":45},
                     {"sensorId":126,"ts":"2012-06-19T07:40","speedMph":38},
                     {"sensorId":126,"ts":"2012-06-19T07:45","speedMph":40},
                     {"sensorId":126,"ts":"2012-06-19T07:50","speedMph":40}]
                    """);
        });
        upstream.start();
        String url = "http://127.0.0.1:" + upstream.getAddress().getPort();
        properties.add("urbanflow.network-url", () -> url);
        properties.add("urbanflow.data-url", () -> url);
        properties.add("urbanflow.ai-url", () -> url);
    }

    @AfterAll
    static void stopUpstream() {
        if (upstream != null) {
            upstream.stop(0);
        }
    }

    @Test
    void forwardsReplayHistoryAndReturnsAllThirteenRowsWithTheSourceAndUnits() throws Exception {
        mvc.perform(get("/api/commute/la").param("day", "2012-06-19").param("time", "19:00"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.source").value("pems"))
                .andExpect(jsonPath("$.unit").value("mph"))
                .andExpect(jsonPath("$.speeds.length()").value(13))
                .andExpect(jsonPath("$.speeds[0][1]").value(55))
                .andExpect(jsonPath("$.window").doesNotExist());
        JsonNode input = commuteRequest.get();
        assertThat(input.path("city").asText()).isEqualTo("la");
        assertThat(input.path("day").asText()).isEqualTo("2012-06-19");
        assertThat(input.path("time").asText()).isEqualTo("19:00");
        assertThat(input.path("window").size()).isEqualTo(12);
        mvc.perform(get("/api/commute/marrakech").param("day", "simulation").param("time", "08:00"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.source").value("simulation"))
                .andExpect(jsonPath("$.experimental").value(true))
                .andExpect(jsonPath("$.unit").value("km/h"));
        mvc.perform(get("/api/commute/la").param("day", "2012-06-23").param("time", "07:30"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/api/commute/la").param("day", "2012-06-19").param("time", "10:05"))
                .andExpect(status().isServiceUnavailable());
        mvc.perform(get("/api/commute/unknown").param("day", "simulation").param("time", "08:00"))
                .andExpect(status().isNotFound());
    }

    @Test
    void importedWindowsKeepStationOrderAndCannotSwitchCityOrMasqueradeAsAReplay() throws Exception {
        String path = "/api/commute/marrakech";
        String body = """
                {"city":"la","day":"2026-12-20","time":"08:00","sensorIds":[5,4],"window":%s}
                """.formatted(WINDOW);
        int calls = replayRequests.get();
        mvc.perform(post(path).contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.city").value("marrakech"))
                .andExpect(jsonPath("$.source").value("import"))
                .andExpect(jsonPath("$.sensorIds[0]").value(5))
                .andExpect(jsonPath("$.sensorIds[1]").value(4));
        assertThat(commuteRequest.get().get("city").asText()).isEqualTo("marrakech");
        assertThat(replayRequests.get()).isEqualTo(calls);
        for (String invalid : new String[]{body.replace("2026-12-20", "simulation"),
                body.replace("08:00", "23:00"), body.replace("[5,4]", "[5]"),
                body.replace(WINDOW, "[]"), body.replace("[5,4]", "[999,4]")}) {
            mvc.perform(post(path).contentType(MediaType.APPLICATION_JSON).content(invalid))
                    .andExpect(status().isBadRequest());
        }
        mvc.perform(post("/api/commute/la").contentType(MediaType.APPLICATION_JSON).content(body))
                .andExpect(status().isMethodNotAllowed());
    }

    @Test
    void forecastsArchivesListsAndEvaluatesUsingAlignedObservedSpeeds() throws Exception {
        mvc.perform(get("/health")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("ok"));
        mvc.perform(get("/api/models")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].history_steps").value(12));
        int callsBefore = observedRequests.get();
        String body = mvc.perform(post("/api/predictions").contentType(MediaType.APPLICATION_JSON).content(REQUEST))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.modelVersion").value("distance-0"))
                .andExpect(jsonPath("$.points.length()").value(4))
                .andExpect(jsonPath("$.points[0].sensorId").value(126))
                .andExpect(jsonPath("$.alerts.length()").value(1))
                .andExpect(jsonPath("$.alerts[0].predictedMph").value(39.0))
                .andReturn().getResponse().getContentAsString();
        assertThat(observedRequests.get()).isEqualTo(callsBefore);
        JsonNode sent = json.readTree(aiRequest.get());
        assertThat(sent.get("sensor_ids").size()).isEqualTo(2);
        assertThat(sent.get("adjacency").get(0).get(1).asDouble()).isEqualTo(0.7);
        assertThat(sent.get("window").size()).isEqualTo(12);
        assertThat(sent.get("weekday").asInt()).isEqualTo(1);
        assertThat(sent.get("issue_slot").asInt()).isEqualTo(90);
        assertThat(sent.get("requested_sensor_ids").get(0).asInt()).isEqualTo(126);

        String predictionId = json.readTree(body).get("predictionId").asText();
        mvc.perform(get("/api/predictions/" + predictionId)).andExpect(status().isOk()).andExpect(content().json(body));
        mvc.perform(get("/api/predictions")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].predictionId").value(predictionId));
        mvc.perform(get("/api/alerts")).andExpect(status().isOk())
                .andExpect(jsonPath("$[0].predictedMph").value(39.0));
        mvc.perform(get("/api/predictions/" + predictionId + "/evaluation"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.mae").value(2.5))
                .andExpect(jsonPath("$.rmse").value(Math.sqrt(8.5)))
                .andExpect(jsonPath("$.observedCount").value(4))
                .andExpect(jsonPath("$.points[3].observedMph").value(40.0));
        assertThat(observedRequests.get()).isEqualTo(callsBefore + 1);
    }

    @Test
    void rejectsAnInvalidRequestAndDoesNotForecastWithoutHistory() throws Exception {
        mvc.perform(post("/api/predictions").contentType(MediaType.APPLICATION_JSON)
                .content(REQUEST.replace("\"horizonSteps\":4", "\"horizonSteps\":13")))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.message").value("horizonSteps must be between 1 and 12"));
        mvc.perform(post("/api/predictions").contentType(MediaType.APPLICATION_JSON)
                .content(REQUEST.replace("07:30", "07:00")))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.message").value("Observation window is unavailable for the requested input"));
        mvc.perform(get("/api/predictions/unknown")).andExpect(status().isNotFound());
    }

    private static void reply(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        try (var output = exchange.getResponseBody()) {
            output.write(bytes);
        }
    }
}
