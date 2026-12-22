package ma.emsi.gateway;

import java.util.Map;
import org.slf4j.LoggerFactory;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.client.ResourceAccessException;

@SpringBootApplication
@RestController
public class Gateway {
    public static void main(String[] args) {
        SpringApplication.run(Gateway.class, args);
    }

    @GetMapping("/health")
    public Map<String,String> health() { return Map.of("status","ok"); }

    /** One stopped service makes its own routes unavailable. The others keep answering. */
    @RestControllerAdvice
    static class Unreachable {
        @ExceptionHandler(ResourceAccessException.class)
        ResponseEntity<Map<String,Object>> unavailable(ResourceAccessException failure) {
            LoggerFactory.getLogger(Gateway.class).warn("Upstream unreachable: {}", failure.getMessage());
            return ResponseEntity.status(503).body(Map.of("status", 503, "message", "Service temporarily unavailable"));
        }
    }
}
