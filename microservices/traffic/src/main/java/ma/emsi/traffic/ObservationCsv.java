package ma.emsi.traffic;

import java.time.LocalDateTime;
import java.time.format.DateTimeParseException;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;

import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;

final class ObservationCsv {
    static final int STEP_MINUTES = 5;
    static final List<Integer> SENSOR_IDS = List.of(
            0, 1, 4, 7, 8, 11, 15, 108, 109, 114, 115, 118, 120,
            123, 124, 126, 127, 129, 130, 132, 133, 136, 139, 144, 147, 216);

    record Sample(LocalDateTime ts, List<Double> speeds) {}

    private ObservationCsv() {}

    static List<Sample> parse(String csv) {
        String content = csv.startsWith("\uFEFF") ? csv.substring(1) : csv;
        List<String> lines = content.lines().toList();
        if (lines.size() < 2) {
            throw invalid("Expected a CSV header and at least one observation row");
        }
        validateHeader(lines.get(0));

        List<Sample> samples = new ArrayList<>();
        var timestamps = new HashSet<LocalDateTime>();
        for (int row = 1; row < lines.size(); row++) {
            String[] cells = lines.get(row).split(",", -1);
            int number = row + 1;
            if (cells.length != SENSOR_IDS.size() + 1) {
                throw invalid("CSV line " + number + " must contain a timestamp and 26 speeds");
            }
            LocalDateTime at = timestamp(cell(cells[0]), "CSV line " + number);
            requireSlot(at, "CSV line " + number);
            if (!timestamps.add(at)) {
                throw new ResponseStatusException(HttpStatus.CONFLICT, "Duplicate CSV timestamp " + at);
            }
            List<Double> speeds = new ArrayList<>(SENSOR_IDS.size());
            for (int column = 1; column < cells.length; column++) {
                speeds.add(speed(cell(cells[column]), number, SENSOR_IDS.get(column - 1)));
            }
            samples.add(new Sample(at, speeds));
        }

        for (int row = 1; row < samples.size(); row++) {
            if (!samples.get(row).ts().equals(samples.get(row - 1).ts().plusMinutes(STEP_MINUTES))) {
                throw invalid("CSV line " + (row + 2) + " must follow the preceding row by five minutes");
            }
        }
        return samples;
    }

    private static void validateHeader(String header) {
        String[] columns = header.split(",", -1);
        if (columns.length != SENSOR_IDS.size() + 1 || !cell(columns[0]).equals("ts")) {
            throw invalid("The CSV header must start with ts followed by the 26 corridor sensor IDs");
        }
        for (int column = 0; column < SENSOR_IDS.size(); column++) {
            if (!cell(columns[column + 1]).equals(SENSOR_IDS.get(column).toString())) {
                throw invalid("CSV sensor columns must match the demo order");
            }
        }
    }

    private static String cell(String value) {
        String stripped = value.strip();
        if (stripped.length() >= 2 && stripped.startsWith("\"") && stripped.endsWith("\"")) {
            return stripped.substring(1, stripped.length() - 1).strip();
        }
        return stripped;
    }

    private static double speed(String value, int line, int sensorId) {
        try {
            double speed = Double.parseDouble(value);
            if (Double.isFinite(speed) && speed >= 0 && speed <= 90) {
                return speed;
            }
        } catch (NumberFormatException ignored) {
            // Report the input location the same way for malformed and out-of-range speeds.
        }
        throw invalid("Speed must be between 0 and 90 mph on CSV line " + line + ", sensor " + sensorId);
    }

    static LocalDateTime timestamp(String text, String field) {
        try {
            return LocalDateTime.parse(text);
        } catch (DateTimeParseException exception) {
            throw invalid(field + " must be an ISO local timestamp without a time zone");
        }
    }

    static void requireSlot(LocalDateTime timestamp, String field) {
        if (timestamp.getMinute() % STEP_MINUTES != 0 || timestamp.getSecond() != 0 || timestamp.getNano() != 0) {
            throw invalid(field + " must be aligned to a five-minute slot");
        }
    }

    static ResponseStatusException invalid(String message) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }
}
