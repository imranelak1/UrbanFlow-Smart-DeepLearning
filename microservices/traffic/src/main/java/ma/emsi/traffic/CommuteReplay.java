package ma.emsi.traffic;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.time.LocalDate;
import java.time.LocalTime;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;
import java.util.stream.IntStream;
import java.util.zip.GZIPInputStream;

import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;

import static ma.emsi.traffic.ObservationCsv.invalid;

/** Read-only replay, independent of the 26-station observation and import database. */
@Component
final class CommuteReplay {
    private static final int SLOTS = 288;
    private static final int HISTORY = 12;
    private static final int HORIZON = 12;

    record Window(int[] sensorIds, double[][] window) {}
    private record City(int[] sensorIds, Map<String, double[][]> days) {}

    private final Map<String, City> cities;

    CommuteReplay() throws IOException {
        cities = Map.of("la", read("la", 9), "marrakech", read("marrakech", 1));
    }

    Window window(String city, String day, String time) {
        City replay = cities.get(city);
        if (replay == null || !replay.days().containsKey(day)) {
            throw invalid("No replay for that city and day");
        }
        if (!time.matches("(?:[01][0-9]|2[0-3]):[0-5][05]")) {
            throw invalid("Expected HH:mm on a five-minute boundary");
        }
        int end = LocalTime.parse(time).toSecondOfDay() / 300 + 1;
        if (end < HISTORY || end > SLOTS - HORIZON) {
            throw invalid("Replay time must be between 00:55 and 22:55");
        }
        // The final row is the selected observation. Future rows never leave this service.
        return new Window(replay.sensorIds(), Arrays.copyOfRange(replay.days().get(day), end - HISTORY, end));
    }

    private static City read(String city, int dayCount) throws IOException {
        var resource = new ClassPathResource("commute/" + city + ".csv.gz");
        try (var input = resource.getInputStream();
             var csv = new BufferedReader(new InputStreamReader(new GZIPInputStream(input), StandardCharsets.UTF_8))) {
            String header = csv.readLine();
            String[] fields = header == null ? new String[0] : header.split(",", -1);
            int width = fields.length - 2;
            if (width < 1 || city.equals("la") && width != 228 ||
                    !fields[0].equals("day") || !fields[1].equals("time")) {
                throw new IOException("Invalid replay header for " + city);
            }
            int[] ids = IntStream.range(0, width).toArray();
            for (int id : ids) {
                if (!fields[id + 2].equals(Integer.toString(id))) {
                    throw new IOException("Unexpected station order for " + city);
                }
            }
            Map<String, double[][]> days = new HashMap<>();
            for (int i = 0; i < dayCount; i++) {
                String day = null;
                double[][] rows = new double[SLOTS][width];
                for (int slot = 0; slot < SLOTS; slot++) {
                    String line = csv.readLine();
                    String[] row = line == null ? new String[0] : line.split(",", -1);
                    if (row.length != fields.length) {
                        throw new IOException("Incomplete replay for " + city);
                    }
                    if (slot == 0) {
                        day = row[0];
                        if (city.equals("la")) LocalDate.parse(day);
                        else if (!day.equals("simulation")) throw new IOException("Invalid simulation day");
                        if (days.put(day, rows) != null) throw new IOException("Duplicate day in replay");
                    }
                    if (!row[0].equals(day) || !row[1].equals(LocalTime.ofSecondOfDay(slot * 300L).toString())) {
                        throw new IOException("Out-of-order replay observation for " + city);
                    }
                    for (int id : ids) {
                        double speed = Double.parseDouble(row[id + 2]);
                        if (!Double.isFinite(speed) || speed < 0 || city.equals("la") && speed > 90) {
                            throw new IOException("Invalid replay speed for " + city);
                        }
                        rows[slot][id] = speed;
                    }
                }
            }
            if (csv.readLine() != null) throw new IOException("Unexpected extra rows for " + city);
            return new City(ids, days);
        }
    }
}
