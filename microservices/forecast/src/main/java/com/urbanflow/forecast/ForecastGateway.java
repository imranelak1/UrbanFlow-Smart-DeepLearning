package com.urbanflow.forecast;

import com.fasterxml.jackson.databind.JsonNode;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.List;
import java.util.function.Supplier;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;
import org.springframework.web.server.ResponseStatusException;

import static com.urbanflow.forecast.ForecastModels.*;

@Component
class ForecastGateway {
    private static final ParameterizedTypeReference<List<AiModel>> MODELS = new ParameterizedTypeReference<>() {};
    private static final ParameterizedTypeReference<List<Observation>> OBSERVATIONS = new ParameterizedTypeReference<>() {};

    private final RestClient network;
    private final RestClient data;
    private final RestClient ai;

    ForecastGateway(
            RestClient.Builder builder,
            @Value("${urbanflow.network-url}") String networkUrl,
            @Value("${urbanflow.data-url}") String dataUrl,
            @Value("${urbanflow.ai-url}") String aiUrl
    ) {
        network = client(builder, networkUrl, Duration.ofSeconds(3));
        data = client(builder, dataUrl, Duration.ofSeconds(3));
        ai = client(builder, aiUrl, Duration.ofSeconds(15));
    }

    private static RestClient client(RestClient.Builder builder, String url, Duration timeout) {
        var factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(Duration.ofSeconds(2));
        factory.setReadTimeout(timeout);
        return builder.clone().baseUrl(url).requestFactory(factory).build();
    }

    List<AiModel> models() {
        return call("Inference model catalog", false, () -> ai.get().uri("/models").retrieve().body(MODELS));
    }

    Graph graph(int id) {
        return call("Road graph", true, () -> network.get()
                .uri("/api/network/graphs/{id}/adjacency", id).retrieve().body(Graph.class));
    }

    Window history(LocalDateTime issuedAt, int steps) {
        return call("Observation window", true, () -> data.get()
                .uri(builder -> builder.path("/api/observations/window")
                        .queryParam("at", issuedAt).queryParam("steps", steps).build())
                .retrieve().body(Window.class));
    }

    JsonNode commuteWindow(String city, String day, String time) {
        return call("Commute observations", false, () -> data.get()
                .uri("/internal/commute/{city}?day={day}&time={time}", city, day, time)
                .retrieve()
                .onStatus(status -> status.value() == 400, (request, response) -> {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid replay day or time");
                })
                .body(JsonNode.class));
    }

    JsonNode commute(CommuteRequest input) {
        return call("Commute inference", false, () -> ai.post().uri("/commute").body(input)
                .retrieve()
                .onStatus(status -> status.value() == 400 || status.value() == 422, (request, response) -> {
                    throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid commute observations");
                })
                .body(JsonNode.class));
    }

    AiPrediction predict(AiPredictionRequest request) {
        return call("Inference", false, () -> ai.post().uri("/predict").body(request)
                .retrieve().body(AiPrediction.class));
    }

    List<Observation> observations(int sensorId, LocalDateTime from, LocalDateTime to) {
        return call("Observed speeds", true, () -> data.get()
                .uri(builder -> builder.path("/api/observations/{id}")
                        .queryParam("from", from).queryParam("to", to).build(sensorId))
                .retrieve().body(OBSERVATIONS));
    }

    private static <T> T call(String source, boolean missingIsConflict, Supplier<T> operation) {
        try {
            T body = operation.get();
            if (body == null) {
                throw unavailable(source + " returned an empty response");
            }
            return body;
        } catch (RestClientResponseException failure) {
            int status = failure.getStatusCode().value();
            if (missingIsConflict && (status == 400 || status == 404 || status == 409 || status == 422)) {
                throw new ResponseStatusException(HttpStatus.CONFLICT, source + " is unavailable for the requested input");
            }
            throw unavailable(source + " returned HTTP " + status);
        } catch (RestClientException failure) {
            throw unavailable(source + " could not be reached or returned an invalid response");
        }
    }

    static ResponseStatusException unavailable(String message) {
        return new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, message);
    }
}
