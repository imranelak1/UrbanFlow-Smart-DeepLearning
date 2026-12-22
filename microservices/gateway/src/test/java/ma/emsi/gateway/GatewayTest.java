package ma.emsi.gateway;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.client.TestRestTemplate;

import static org.assertj.core.api.Assertions.assertThat;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"ALERTS_URL=http://127.0.0.1:1", "FORECAST_URL=http://127.0.0.1:1"})
class GatewayTest {
    @Autowired TestRestTemplate http;

    @Test
    void reportsAStoppedServiceAsUnavailableAndKeepsServingTheInterface() {
        for (String path : new String[]{"/api/alerts", "/api/alerts/summary", "/api/predictions"}) {
            var answer = http.getForEntity(path, String.class);
            assertThat(answer.getStatusCode().value()).as(path).isEqualTo(503);
            assertThat(answer.getBody()).contains("unavailable");
        }
        assertThat(http.getForEntity("/health", String.class).getStatusCode().value()).isEqualTo(200);
        assertThat(http.getForEntity("/analyse.html", String.class).getBody()).contains("id=\"alerts\"");
    }
}
