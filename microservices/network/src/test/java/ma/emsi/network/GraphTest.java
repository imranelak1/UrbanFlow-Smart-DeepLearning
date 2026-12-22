package ma.emsi.network;
import static org.junit.jupiter.api.Assertions.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
@SpringBootTest(properties="demo.dir=../demo")
class GraphTest {
    @Autowired RoadNetwork network;
    @Test void orderedAndUndirected() {
        var g=network.adjacency();
        assertEquals(126,g.sensorIds().get(15));
        assertEquals(718335,network.sensors().get(15).stationId());
        int links=0;
        for(int i=0;i<26;i++) {
            assertEquals(0.0,g.adjacency()[i][i]);
            for(int j=0;j<26;j++){
                assertEquals(g.adjacency()[i][j],g.adjacency()[j][i]);
                if(g.adjacency()[i][j]>0)links++;
            }
        }
        assertEquals(150,links);
    }
}
