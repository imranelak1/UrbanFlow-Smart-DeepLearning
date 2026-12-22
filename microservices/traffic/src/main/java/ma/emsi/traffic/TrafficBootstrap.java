package ma.emsi.traffic;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Component;

@Component
class TrafficBootstrap implements ApplicationRunner {
    private static final Logger LOG = LoggerFactory.getLogger(TrafficBootstrap.class);

    private final TrafficStore store;
    private final Path source;

    TrafficBootstrap(TrafficStore store, @Value("${demo.dir}") String demoDir) {
        this.store = store;
        this.source = Path.of(demoDir, "observations.csv");
    }

    @Override
    public void run(ApplicationArguments args) throws IOException {
        store.initialize();
        if (!Files.isRegularFile(source)) {
            LOG.info("No demo observations file at {}", source.toAbsolutePath());
            return;
        }
        if (!store.hasObservations()) {
            var samples = ObservationCsv.parse(Files.readString(source));
            try {
                TrafficStore.ImportJob seed = store.save(samples);
                LOG.info("Loaded {} demo observation rows", seed.rowsImported());
            } catch (DuplicateKeyException exception) {
                if (!store.hasObservations()) {
                    throw exception;
                }
                LOG.info("Demo observations were already imported by another instance");
            }
        }
    }
}
