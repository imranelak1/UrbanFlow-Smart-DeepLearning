package ma.emsi.traffic;

import java.util.List;
import java.util.Map;

import org.springframework.dao.DataAccessException;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
class TrafficController {
    private final TrafficStore store;
    private final CommuteReplay replay;

    TrafficController(TrafficStore store, CommuteReplay replay) {
        this.store = store;
        this.replay = replay;
    }

    @GetMapping("/health")
    Map<String, String> health() {
        try {
            store.checkHealth();
            return Map.of("status", "ok");
        } catch (DataAccessException exception) {
            throw new ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Traffic database unavailable");
        }
    }

    @GetMapping("/api/observations/window")
    TrafficStore.Window window(@RequestParam String at, @RequestParam(defaultValue = "12") int steps) {
        return store.window(ObservationCsv.timestamp(at, "at"), steps);
    }

    @GetMapping("/internal/commute/{city:la|marrakech}")
    CommuteReplay.Window commute(@PathVariable String city, @RequestParam String day, @RequestParam String time) {
        return replay.window(city, day, time);
    }

    @GetMapping("/api/observations/{sensorId}")
    List<TrafficStore.Observation> observations(
            @PathVariable int sensorId, @RequestParam String from, @RequestParam String to
    ) {
        return store.observations(sensorId, ObservationCsv.timestamp(from, "from"),
                ObservationCsv.timestamp(to, "to"));
    }

    @PostMapping(path = "/api/data/import", consumes = "text/csv")
    @ResponseStatus(HttpStatus.CREATED)
    TrafficStore.ImportJob importCsv(@RequestBody String content) {
        return store.save(ObservationCsv.parse(content));
    }

    @GetMapping("/api/data/import/{jobId}")
    TrafficStore.ImportJob importStatus(@PathVariable String jobId) {
        return store.findJob(jobId);
    }

    @ExceptionHandler(DuplicateKeyException.class)
    ResponseEntity<Map<String, Object>> duplicateObservation(DuplicateKeyException exception) {
        return error(new ResponseStatusException(HttpStatus.CONFLICT, "An observation timestamp is already stored"));
    }

    @ExceptionHandler(ResponseStatusException.class)
    ResponseEntity<Map<String, Object>> error(ResponseStatusException exception) {
        return ResponseEntity.status(exception.getStatusCode())
                .body(Map.of("status", exception.getStatusCode().value(), "message", exception.getReason()));
    }
}
