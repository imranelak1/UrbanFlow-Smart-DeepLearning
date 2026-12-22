package ma.emsi.network;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.server.ResponseStatusException;

/** Fixed PeMS graph. Source columns, Caltrans IDs and local indices are distinct. */
@RestController
@SpringBootApplication
public class RoadNetwork {
    public static void main(String[] args) { SpringApplication.run(RoadNetwork.class, args); }
    record Sensor(int sensorId, int ordinal, int stationId, int freeway, String direction,
                  double latitude, double longitude) {}
    record Edge(int source, int target, double weight) {}
    record Graph(int graphId, List<Sensor> sensors, List<Edge> edges) {}
    record Matrix(List<Integer> sensorIds, double[][] adjacency) {}
    private final Graph graph;
    private final Matrix matrix;
    private final JdbcTemplate db;

    public RoadNetwork(JdbcTemplate jdbc, TransactionTemplate tx, @Value("${demo.dir}") String directory) throws IOException {
        db = jdbc;
        var nodes = Files.readAllLines(Path.of(directory, "sensors.csv"));
        var links = Files.readAllLines(Path.of(directory, "edges.csv"));
        db.execute("CREATE SCHEMA IF NOT EXISTS network");
        db.execute("""
            CREATE TABLE IF NOT EXISTS network.sensor (
              sensor_id INT PRIMARY KEY, sensor_position INT UNIQUE NOT NULL, station_id INT UNIQUE NOT NULL,
              freeway INT NOT NULL, direction VARCHAR(4) NOT NULL, latitude DOUBLE PRECISION, longitude DOUBLE PRECISION)
            """);
        db.execute("""
            CREATE TABLE IF NOT EXISTS network.edge (
              src INT REFERENCES network.sensor(sensor_id), dst INT REFERENCES network.sensor(sensor_id),
              weight DOUBLE PRECISION NOT NULL CHECK(weight>=0.5 AND weight<=1),
              PRIMARY KEY(src,dst), CHECK(src<dst))
            """);
        tx.executeWithoutResult(status -> {
            if (db.queryForObject("SELECT count(*) FROM network.sensor", Integer.class) > 0) return;
            for (String line : nodes.subList(1,nodes.size())) {
                String[] f = line.split(",");
                db.update("INSERT INTO network.sensor VALUES (?,?,?,?,?,?,?)",
                    Integer.parseInt(f[0]), Integer.parseInt(f[1]), Integer.parseInt(f[2]), Integer.parseInt(f[3]),
                    f[4], Double.parseDouble(f[5]), Double.parseDouble(f[6]));
            }
            for (String line : links.subList(1,links.size())) {
                String[] f = line.split(",");
                db.update("INSERT INTO network.edge VALUES (?,?,?)", Integer.parseInt(f[0]),
                    Integer.parseInt(f[1]), Double.parseDouble(f[2]));
            }
        });
        var sensors = db.query("SELECT * FROM network.sensor ORDER BY sensor_position",
            (r,i) -> new Sensor(r.getInt(1),r.getInt(2),r.getInt(3),r.getInt(4),r.getString(5),r.getDouble(6),r.getDouble(7)));
        var edges = db.query("SELECT * FROM network.edge ORDER BY src,dst",
            (r,i) -> new Edge(r.getInt(1),r.getInt(2),r.getDouble(3)));
        if (sensors.size()!=26 || edges.size()!=75) throw new IllegalStateException("Graphe PeMS incomplet");
        graph = new Graph(1,sensors,edges);
        var ids = sensors.stream().map(Sensor::sensorId).toList();
        double[][] weights = new double[ids.size()][ids.size()];
        for (var e : edges) {
            int i=ids.indexOf(e.source()), j=ids.indexOf(e.target());
            weights[i][j]=weights[j][i]=e.weight();
        }
        matrix = new Matrix(ids,weights);
    }
    @GetMapping("/health")
    public Map<String,String> health() {
        db.queryForObject("SELECT 1", Integer.class);
        return Map.of("status","ok");
    }
    @GetMapping("/api/network/graphs/1")
    public Graph graph() { return graph; }
    @GetMapping("/api/network/graphs/1/adjacency")
    public Matrix adjacency() { return matrix; }
    @GetMapping("/api/network/sensors")
    public List<Sensor> sensors() { return graph.sensors(); }
    @GetMapping("/api/network/sensors/{id}/neighbours")
    public List<Sensor> neighbours(@PathVariable int id) {
        int i = matrix.sensorIds().indexOf(id);
        if (i<0) throw new ResponseStatusException(HttpStatus.NOT_FOUND,"Capteur inconnu");
        return sensors().stream().filter(s -> matrix.adjacency()[i][s.ordinal()]>0).toList();
    }
}
