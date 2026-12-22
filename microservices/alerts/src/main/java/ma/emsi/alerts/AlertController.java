package ma.emsi.alerts;

import java.util.List;
import java.util.Map;

import org.springframework.dao.DataAccessException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
class AlertController {
    private final AlertStore store;

    AlertController(AlertStore store) {
        this.store = store;
    }

    @GetMapping("/health")
    Map<String, String> health() {
        store.summary();
        return Map.of("status", "ok");
    }

    @GetMapping("/api/alerts")
    List<AlertStore.Alert> alerts(@RequestParam(required = false) String predictionId,
                                  @RequestParam(defaultValue = "50") int limit) {
        return store.recent(predictionId, Math.max(1, Math.min(limit, 1000)));
    }

    @GetMapping("/api/alerts/summary")
    AlertStore.Summary summary() {
        return store.summary();
    }

    @ExceptionHandler(DataAccessException.class)
    ResponseEntity<Map<String, Object>> storageError() {
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .body(Map.of("status", 503, "message", "Alert database is unavailable"));
    }
}
