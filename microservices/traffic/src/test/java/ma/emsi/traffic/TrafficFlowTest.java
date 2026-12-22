package ma.emsi.traffic;

import java.time.LocalDateTime;
import java.util.Collections;
import java.util.stream.Collectors;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.web.servlet.MockMvc;

import static org.hamcrest.Matchers.contains;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

@AutoConfigureMockMvc
@SpringBootTest(properties = "demo.dir=src/test/resources/demo")
class TrafficFlowTest {
    private static final String CSV = "text/csv;charset=UTF-8";
    private static final String HEADER = ObservationCsv.SENSOR_IDS.stream()
            .map(Object::toString).collect(Collectors.joining(",", "ts,", "\n"));

    @Autowired MockMvc mvc;
    @Autowired ObjectMapper json;
    @Autowired TrafficStore store;
    @Autowired TrafficBootstrap bootstrap;

    @Test
    void commuteWindowIncludesOnlyTwelveObservationsFromTheRequestedReplayDay() throws Exception {
        String la = "/internal/commute/la";
        mvc.perform(get(la).param("day", "2012-06-19").param("time", "00:55"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sensorIds.length()").value(228))
                .andExpect(jsonPath("$.sensorIds[0]").value(0))
                .andExpect(jsonPath("$.sensorIds[227]").value(227))
                .andExpect(jsonPath("$.window.length()").value(12))
                .andExpect(jsonPath("$.window[0].length()").value(228))
                .andExpect(jsonPath("$.window[0][0]").value(71.6))
                .andExpect(jsonPath("$.window[11][0]").value(70.6));
        mvc.perform(get(la).param("day", "2012-06-19").param("time", "07:30"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.window[11][126]").value(25.6));
        mvc.perform(get(la).param("day", "2012-06-29").param("time", "22:55"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.window[11][227]").value(21.3));
        String body = mvc.perform(get("/internal/commute/marrakech")
                        .param("day", "simulation").param("time", "19:00"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.window.length()").value(12))
                .andExpect(jsonPath("$.sensorIds[0]").value(0))
                .andReturn().getResponse().getContentAsString();
        var result = json.readTree(body);
        assertEquals(result.get("sensorIds").size(), result.get("window").get(11).size());
    }

    @Test
    void commuteReplayRejectsInvalidSlotsDaysAndCrossCityRequests() throws Exception {
        for (String time : new String[]{"00:50", "23:00", "07:34", "7:00", "01:05:00"}) {
            mvc.perform(get("/internal/commute/la").param("day", "2012-06-19").param("time", time))
                    .andExpect(status().isBadRequest());
        }
        for (String day : new String[]{"simulation", "2012-06-23", "2012-06-30"}) {
            mvc.perform(get("/internal/commute/la").param("day", day).param("time", "07:30"))
                    .andExpect(status().isBadRequest());
        }
        mvc.perform(get("/internal/commute/marrakech").param("day", "2012-06-19").param("time", "07:30"))
                .andExpect(status().isBadRequest());
        mvc.perform(get("/internal/commute/unknown").param("day", "simulation").param("time", "07:30"))
                .andExpect(status().isNotFound());
    }

    @Test
    void seedProvidesInclusiveWindowInModelOrder() throws Exception {
        mvc.perform(get("/health"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.status").value("ok"));
        mvc.perform(get("/api/observations/window")
                        .param("at", "2012-06-19T07:30:00").param("steps", "12"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.sensorIds").value(contains(ObservationCsv.SENSOR_IDS.toArray())))
                .andExpect(jsonPath("$.window.length()").value(12))
                .andExpect(jsonPath("$.window[0].length()").value(26))
                .andExpect(jsonPath("$.window[0][15]").value(69.0))
                .andExpect(jsonPath("$.window[11][15]").value(25.6));
    }

    @Test
    void observationRangeIsInclusiveAndChronological() throws Exception {
        mvc.perform(get("/api/observations/126")
                        .param("from", "2012-06-19T07:35").param("to", "2012-06-19T08:30:00"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(12))
                .andExpect(jsonPath("$[0].sensorId").value(126))
                .andExpect(jsonPath("$[0].ts").value("2012-06-19T07:35:00"))
                .andExpect(jsonPath("$[0].speedMph").value(24.3))
                .andExpect(jsonPath("$[11].ts").value("2012-06-19T08:30:00"))
                .andExpect(jsonPath("$[11].speedMph").value(18.5));

        LocalDateTime from = LocalDateTime.parse("2012-06-19T06:35");
        LocalDateTime to = LocalDateTime.parse("2012-06-19T08:30");
        bootstrap.run(new DefaultApplicationArguments());
        assertEquals(24, store.observations(126, from, to).size());
    }

    @Test
    void incompleteWindowsAndUnknownSensorsReturnJsonErrors() throws Exception {
        mvc.perform(get("/api/observations/window")
                        .param("at", "2012-06-19T07:25").param("steps", "12"))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.status").value(409));
        mvc.perform(get("/api/observations/window")
                        .param("at", "2012-06-19T07:31").param("steps", "12"))
                .andExpect(status().isBadRequest())
                .andExpect(jsonPath("$.status").value(400));
        mvc.perform(get("/api/observations/999")
                        .param("from", "2012-06-19T07:35").param("to", "2012-06-19T08:30"))
                .andExpect(status().isNotFound())
                .andExpect(jsonPath("$.status").value(404));
    }

    @Test
    void importPersistsSamplesAndExposesCompletedJob() throws Exception {
        String content = HEADER + row("2012-06-20T07:30", "20.5") + row("2012-06-20T07:35:00", "30.0");
        String response = mvc.perform(post("/api/data/import").contentType(CSV).content(content))
                .andExpect(status().isCreated())
                .andExpect(jsonPath("$.status").value("COMPLETED"))
                .andExpect(jsonPath("$.rowsImported").value(2))
                .andExpect(jsonPath("$.observationsImported").value(52))
                .andReturn().getResponse().getContentAsString();
        String jobId = json.readTree(response).get("jobId").textValue();
        mvc.perform(get("/api/data/import/{jobId}", jobId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.jobId").value(jobId))
                .andExpect(jsonPath("$.status").value("COMPLETED"));
        mvc.perform(get("/api/observations/window")
                        .param("at", "2012-06-20T07:35").param("steps", "2"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.window[0][23]").value(20.5))
                .andExpect(jsonPath("$.window[1][23]").value(30.0));
        mvc.perform(get("/api/data/import/missing")).andExpect(status().isNotFound());
    }

    @Test
    void rejectsWrongOrderOutOfRangeValuesSpacingAndDuplicateInput() throws Exception {
        String badHeader = HEADER.replace("ts,0,1,", "ts,1,0,");
        mvc.perform(post("/api/data/import").contentType(CSV)
                        .content(badHeader + row("2012-06-21T07:30", "20")))
                .andExpect(status().isBadRequest());
        for (String value : new String[]{"91.0", "NaN", "-1.0", "Infinity"}) {
            mvc.perform(post("/api/data/import").contentType(CSV)
                            .content(HEADER + row("2012-06-21T07:30", value)))
                    .andExpect(status().isBadRequest());
        }
        mvc.perform(post("/api/data/import").contentType(CSV)
                        .content(HEADER + row("2012-06-21T07:30", "20") + row("2012-06-21T07:40", "21")))
                .andExpect(status().isBadRequest());
        mvc.perform(post("/api/data/import").contentType(CSV)
                        .content(HEADER + row("2012-06-21T07:30", "20") + row("2012-06-21T07:30:00", "21")))
                .andExpect(status().isConflict());
    }

    @Test
    void storageConflictRollsBackRowsBeforeAnExistingTimestamp() throws Exception {
        String content = HEADER + row("2012-06-19T06:30", "19.0") + row("2012-06-19T06:35", "20.0");
        mvc.perform(post("/api/data/import").contentType(CSV).content(content))
                .andExpect(status().isConflict())
                .andExpect(jsonPath("$.status").value(409));

        mvc.perform(get("/api/observations/126")
                        .param("from", "2012-06-19T06:30").param("to", "2012-06-19T06:35"))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.length()").value(1))
                .andExpect(jsonPath("$[0].speedMph").value(69.0));
    }

    private static String row(String at, String speed) {
        return at + "," + String.join(",", Collections.nCopies(ObservationCsv.SENSOR_IDS.size(), speed)) + "\n";
    }
}
