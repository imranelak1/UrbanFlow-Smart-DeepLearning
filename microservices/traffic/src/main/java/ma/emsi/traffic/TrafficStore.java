package ma.emsi.traffic;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import static ma.emsi.traffic.ObservationCsv.SENSOR_IDS;
import static ma.emsi.traffic.ObservationCsv.STEP_MINUTES;

@Repository
class TrafficStore {
    record Observation(int sensorId, LocalDateTime ts, double speedMph) {}
    record Window(List<Integer> sensorIds, List<List<Double>> window) {}
    record ImportJob(String jobId, String status, int rowsImported, int observationsImported) {}

    private static final RowMapper<Observation> OBSERVATION = (result, row) -> new Observation(
            result.getInt("sensor_id"), result.getObject("ts", LocalDateTime.class), result.getDouble("speed_mph")
    );

    private final JdbcTemplate jdbc;

    TrafficStore(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    void initialize() {
        jdbc.execute("CREATE SCHEMA IF NOT EXISTS traffic");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS traffic.observation (
                    ts TIMESTAMP NOT NULL,
                    sensor_id INTEGER NOT NULL,
                    speed_mph DOUBLE PRECISION NOT NULL CHECK (speed_mph >= 0 AND speed_mph <= 90),
                    PRIMARY KEY (ts, sensor_id)
                )
                """);
        jdbc.execute("CREATE INDEX IF NOT EXISTS observation_sensor_ts ON traffic.observation (sensor_id, ts)");
        jdbc.execute("""
                CREATE TABLE IF NOT EXISTS traffic.import_job (
                    job_id VARCHAR(36) PRIMARY KEY,
                    rows_imported INTEGER NOT NULL,
                    observations_imported INTEGER NOT NULL
                )
                """);
    }

    void checkHealth() {
        jdbc.queryForObject("SELECT 1", Integer.class);
    }

    boolean hasObservations() {
        return Boolean.TRUE.equals(jdbc.queryForObject(
                "SELECT EXISTS (SELECT 1 FROM traffic.observation)", Boolean.class));
    }

    Window window(LocalDateTime at, int steps) {
        if (steps < 1) {
            throw ObservationCsv.invalid("steps must be a positive integer");
        }
        ObservationCsv.requireSlot(at, "at");
        LocalDateTime first = at.minusMinutes((long) (steps - 1) * STEP_MINUTES);
        List<Observation> matches = jdbc.query("""
                SELECT sensor_id, ts, speed_mph
                FROM traffic.observation
                WHERE ts BETWEEN ? AND ?
                """, OBSERVATION, first, at);

        Map<LocalDateTime, Map<Integer, Double>> byTime = new HashMap<>();
        for (Observation observation : matches) {
            byTime.computeIfAbsent(observation.ts(), timestamp -> new HashMap<>())
                    .put(observation.sensorId(), observation.speedMph());
        }
        if (byTime.size() != steps) {
            throw incompleteWindow();
        }
        List<List<Double>> readings = new ArrayList<>(steps);
        for (int offset = 0; offset < steps; offset++) {
            Map<Integer, Double> speeds = byTime.get(first.plusMinutes((long) offset * STEP_MINUTES));
            if (speeds == null || !speeds.keySet().containsAll(SENSOR_IDS)) {
                throw incompleteWindow();
            }
            readings.add(SENSOR_IDS.stream().map(speeds::get).toList());
        }
        return new Window(SENSOR_IDS, readings);
    }

    private static ResponseStatusException incompleteWindow() {
        return new ResponseStatusException(HttpStatus.CONFLICT,
                "The requested window has missing five-minute sensor readings");
    }

    List<Observation> observations(int sensorId, LocalDateTime from, LocalDateTime to) {
        if (!SENSOR_IDS.contains(sensorId)) {
            throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown corridor sensor " + sensorId);
        }
        if (from.isAfter(to)) {
            throw ObservationCsv.invalid("from must be earlier than or equal to to");
        }
        return jdbc.query("""
                SELECT sensor_id, ts, speed_mph
                FROM traffic.observation
                WHERE sensor_id = ? AND ts BETWEEN ? AND ?
                ORDER BY ts
                """, OBSERVATION, sensorId, from, to);
    }

    @Transactional
    public ImportJob save(List<ObservationCsv.Sample> samples) {
        List<Observation> records = new ArrayList<>(samples.size() * SENSOR_IDS.size());
        for (ObservationCsv.Sample sample : samples) {
            for (int column = 0; column < SENSOR_IDS.size(); column++) {
                records.add(new Observation(SENSOR_IDS.get(column), sample.ts(), sample.speeds().get(column)));
            }
        }
        jdbc.batchUpdate("""
                INSERT INTO traffic.observation (sensor_id, ts, speed_mph) VALUES (?, ?, ?)
                """, records, 256, (statement, observation) -> {
            statement.setInt(1, observation.sensorId());
            statement.setObject(2, observation.ts());
            statement.setDouble(3, observation.speedMph());
        });
        String id = UUID.randomUUID().toString();
        jdbc.update("""
                INSERT INTO traffic.import_job (job_id, rows_imported, observations_imported) VALUES (?, ?, ?)
                """, id, samples.size(), records.size());
        return new ImportJob(id, "COMPLETED", samples.size(), records.size());
    }

    ImportJob findJob(String jobId) {
        return jdbc.query("""
                SELECT job_id, rows_imported, observations_imported
                FROM traffic.import_job WHERE job_id = ?
                """, (result, row) -> new ImportJob(result.getString("job_id"), "COMPLETED",
                        result.getInt("rows_imported"), result.getInt("observations_imported")), jobId)
                .stream().findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Unknown import job"));
    }
}
