# /// script
# requires-python = ">=3.12"
# dependencies = ["networkx==3.7", "requests==2.34.2", "shapely==2.2.0"]
# ///
"""Rebuild Marrakech display data from dated OpenStreetMap geometry.

Map data © OpenStreetMap contributors, ODbL 1.0. See MARRAKECH_ROADS.md.
The sampling positions are virtual. This script produces geometry only.
"""

import argparse
from collections import defaultdict
from hashlib import sha256
from itertools import pairwise
import json
from math import hypot
from pathlib import Path
import unicodedata

import networkx as nx
import requests
import shapely as geo


BOUNDS = (-8.12, 31.54, -7.87, 31.72)
VIEW = geo.box(*BOUNDS)
OUTPUT = Path(__file__).resolve().parents[1] / "gateway/src/main/resources/static/map"

DATE = "2026-01-01T00:00:00Z"
QUERIES = {
    "main": 'way[highway~"^(trunk|primary|secondary|tertiary|primary_link|secondary_link|tertiary_link)$"];',
    "streets": 'way[highway~"^(residential|living_street|unclassified|pedestrian|service)$"];',
    "areas": (
        'wr[leisure~"^(park|garden|golf_course|nature_reserve)$"];'
        'wr[landuse~"^(grass|forest|orchard|recreation_ground|village_green|reservoir|basin)$"];'
        'wr[natural~"^(wood|water)$"];wr[waterway=riverbank];'
    ),
    "labels": (
        'node[place];nw[name][tourism~"^(attraction|museum)$"];nw[name][historic];'
        'nw[name][railway=station];nw[name][aeroway=aerodrome];'
        'nw[name][amenity=place_of_worship];nw[name][place=square];'
    ),
}
# Canonical element hashes exclude the server's changing replication timestamp.
HASHES = {
    "main": "9fb80180f250377082018b8db15e481f4ade5b338500a7cf645afc50f26ff50b",
    "streets": "91dcb78aeee25ca7e156ceddf3d10d5797fbc67f02ac24619f4e66216312bbe8",
    "areas": "5e1ce61960ddfc3973cdc8e25376c925e38ca88ce54c4b06817626e9fc3e3f9a",
    "labels": "11d08e26c9fd058fda171b32a93b106e34a08d8208396ba7b57ada003c40b296",
}


def read(key, cache, endpoint):
    source = cache / f"{key}.json"
    if source.exists():
        raw = source.read_bytes()
    else:
        w, s, e, n = BOUNDS
        query = f'[out:json][timeout:70][date:"{DATE}"][bbox:{s},{w},{n},{e}];({QUERIES[key]});out geom;'
        response = requests.post(endpoint, data={"data": query}, timeout=180,
                                 headers={"User-Agent": "UrbanFlow-Marrakech-Road-Export/1.0"})
        response.raise_for_status()
        raw = response.content
    result = json.loads(raw)
    elements = result["elements"]
    canonical = json.dumps(elements, sort_keys=True, separators=(",", ":")).encode()
    if result.get("remark") or sha256(canonical).hexdigest() != HASHES[key]:
        raise ValueError(f"Incomplete or unexpected Overpass response for {key} on {DATE}")
    if not source.exists():
        cache.mkdir(parents=True, exist_ok=True)
        source.write_bytes(raw)
    return elements


# OSM intersection nodes, in travel order. Roundabouts use the relevant exit
# or entry node. Display spellings shorten the OSM names for the map.
CORRIDORS = [
    ("Bd Mohammed VI", "N", [
        (3356206418, "Route d’Amizmiz"),
        (28300293, "Av. Guemassa"),
        (28300181, "Av. Prince Moulay Rachid"),
        (282444413, "Rue Moulay El Hassan"),
        (5638364435, "Av. Hassan II"),
        (1399025305, "Bd Moulay Rachid"),
        (28307256, "Bd Mohammed Zerktouni"),
        (1399027913, "Route de Targa"),
    ]),
    ("Bd Mohammed V", "E", [
        (5638362713, "Route de Targa"),
        (10763209824, "Bd Mohammed Zerktouni"),
        (2187553661, "Rue El Imam Malik"),
        (28108578, "Av. Hassan II"),
        (3461350764, "Bd El Yarmouk"),
        (1399372374, "Av. de Ouaqalla"),
        (3215346838, "Rue Jebel Lakhdar"),
        (2759776313, "Rue Ibn Khaldoun"),
    ]),
    ("Av. Guemassa", "E", [
        (1216230569, "Av. Omar Khayyam"),
        (1401742851, "Giratoire de l’aéroport"),
        (28300284, "Av. de la Ménara"),
        (28300295, "Bd Mohammed VI"),
        (5642256026, "Bd El Yarmouk"),
    ]),
    ("Bd Allal El Fassi", "S", [
        (12251692814, "Bd Abdelkrim El Khattabi"),
        (6916596565, "Av. Daoudiate"),
        (283353111, "Av. Palestine"),
        (426968024, "Bd Abou Oubeida Al Jarah"),
        (27783273, "Av. Yacoub El Mansour"),
    ]),
    ("Av. Hassan II", "W", [
        (3542199557, "Bd Mohammed V"),
        (3358339020, "Rue El Imam Malik"),
        (1400457765, "Bd Mohammed VI"),
        (4247528406, "Rue El Ordone"),
        (4246920347, "Av. Essaouira"),
    ]),
    ("Bd El Yarmouk", "S", [
        (1296011606, "Bd Mohammed V"),
        (2692801462, "Av. Prince Moulay Rachid"),
        (5642256031, "Av. Guemassa"),
        (12231409393, "Rue Oqba Ben Nafaa"),
    ]),
    ("Route des Remparts", "S", [
        (6683980907, "Bd Oued Issil"),
        (2157981733, "Route Bab Kechich"),
        (149992751, "Triq Bab Aylan"),
        (12791172797, "Route Darih"),
    ]),
    ("Route de Targa", "W", [
        (5638362712, "Bd Mohammed V"),
        (3207182920, "Rue Jbel Guéliz"),
        (2247262889, "Av. Agdal"),
        (930864785, "Route de la Ferraille"),
    ]),
    ("Bd Abdelkrim El Khattabi", "N", [
        (2709889277, "Bd Mohammed VI"),
        (2636412453, "Bd Mohammed Zerktouni"),
        (5638362718, "Bd Mohammed V"),
        (5638364500, "Rue Jbel Guéliz"),
        (28257701, "Av. Prince Moulay Abdellah"),
        (6929582903, "Av. 18 Novembre"),
        (12251692812, "Bd Allal El Fassi"),
        (1407910925, "Av. Abdelkrim Al Khatib"),
    ]),
]

# Label priority, keyed by OSM ID. The selected way and node IDs are disjoint.
DISTRICTS = {
    508040941: "Marrakech", 595960397: "Guéliz", 660578140: "Médina",
    7264948882: "Hivernage", 1406562721: "Agdal", 2164767802: "Ménara",
    2164767800: "Sidi Youssef Ben Ali", 2164767801: "Annakhil",
    5457736066: "Palmeraie", 2206191207: "M’Hamid", 4147079714: "Sidi Abbad",
    7264948884: "Assif", 1407863212: "Amerchich", 595960402: "Bab Doukkala",
    6475678437: "El Hara", 7264948881: "Hay Zitoun", 7264896100: "Taqaddoum",
    7264896101: "Belbekkar", 7264896103: "Bouaâkkaz", 7264948883: "Issil",
    7264948880: "Bin Laqchali", 2255736185: "Hay Hassani", 7264875244: "Inara",
    4258612948: "Masmoudi", 7264875245: "Lalla Hiya", 2255736116: "Massira 2",
    3942697014: "Massira 3", 7264896098: "Azli", 4251945873: "Socoma",
    4262364214: "Sanaoubar", 1407863230: "Hay Andalaous", 1407863236: "Ibn Tofail",
    3431275493: "Sidi Youb", 660578135: "Mouassine", 660578123: "Douar Graoua",
    2284525756: "Quartier des Tanneurs", 4246740641: "Douar Chouhada",
    2206167717: "Saâda", 119865925: "Bab Atlas", 2187794146: "Ouahat Sidi Brahim",
}
POIS = {
    1245964366: "Gare de Marrakech", 41922120: "Jardin Majorelle",
    126453866: "Aéroport Marrakech-Ménara", 1205420793: "Place Jemaa el-Fna",
    6017370262: "Palais de la Bahia", 374299688: "Bab Agnaou",
    25487476: "Jardins de l’Agdal", 672043449: "Musée Yves Saint Laurent",
    126153254: "Bab Nkob", 448190360: "Le Jardin Secret", 102739972: "Dar El Bacha",
    28250828: "Place des Ferblantiers", 385205622: "Bab Ghemat",
    1447124273: "Bab Hmar", 42839736: "Musée Dar Si Saïd", 15164098: "Place des Épices",
    5334105221: "Club Fondation Mohammed VI", 402341740: "Musée de la Palmeraie",
    682308918: "Musée de l’Eau", 26724062: "Jardins de la Ménara",
    126302813: "Cyber Parc", 364290838: "Parc Lalla Hasna", 58120142: "Jardin El Harti",
    126306407: "Jardins de La Mamounia", 329017305: "Place Semlalia", 312736015: "Parc Issil",
}


def street_name(name):
    # Match compact French labels to the spellings in the dated OSM extract.
    names = {
        "Bd Abdelkrim El Khattabi": "Boulevard Mohammed Abdelkaraim el Khattabi",
        "Av. Prince Moulay Abdellah": "Avenue Prince Moulay Abdullah",
        "Route d’Amizmiz": "Route d'Amiziz",
        "Giratoire de l’aéroport": "Entrée Aéroport",
    }
    full = names.get(name, name).replace("Bd ", "Boulevard ").replace("Av. ", "Avenue ")
    return "".join(c for c in unicodedata.normalize("NFD", full.lower()) if c.isalnum())


def check_intersections(ways):
    names = defaultdict(set)
    circles = nx.Graph()
    for way in ways:
        tags = way["tags"]
        if tags.get("junction") == "roundabout":
            circles.add_edges_from(pairwise(way["nodes"]))
        name = tags.get("name:fr") or tags.get("name")
        if name:
            label = street_name(name)
            for node in way["nodes"]:
                names[node].add(label)
    for road, _, sites in CORRIDORS:
        for node, cross in sites:
            junction = nx.node_connected_component(circles, node) if node in circles else {node}
            streets = set().union(*(names[n] for n in junction))
            if not {street_name(road), street_name(cross)} <= streets:
                raise ValueError(f"Unverified intersection {road} / {cross} at OSM node {node}")


def points(feature):
    return [(pt["lon"], pt["lat"]) for pt in feature["geometry"]]


def rounded(coords, digits=5):
    return [[round(x, digits), round(y, digits)] for x, y in coords]


def roads(features):
    """Use OSM topology and the tagged travel direction, including roundabouts."""
    graph = nx.DiGraph()
    positions = {}
    for way in features:
        tags = way["tags"]
        ids = way["nodes"]
        positions.update(zip(ids, points(way), strict=True))
        default = "yes" if tags.get("junction") == "roundabout" else "no"
        oneway = tags.get("oneway", default)
        if oneway == "-1":
            ids = ids[::-1]
        for a, b in pairwise(ids):
            x, y = positions[a]
            u, v = positions[b]
            distance = hypot((u - x) * 94880, (v - y) * 110880)
            graph.add_edge(a, b, weight=distance)
            if oneway not in {"yes", "1", "true", "-1"}:
                graph.add_edge(b, a, weight=distance)

    next_id = 0
    for name, direction, sites in CORRIDORS:
        nodes, labels = zip(*sites)
        path = nx.dijkstra_path(graph, nodes[0], nodes[-1])
        if [n for n in path if n in nodes] != list(nodes) or len(labels) != len(set(labels)):
            raise ValueError(f"Invalid junction sequence for {name}")
        line = rounded((positions[n] for n in path), 6)
        if len(set(map(tuple, line))) != len(line):
            raise ValueError(f"Repeated vertex on {name}")
        yield {
            "name": name, "freeway": 0, "direction": direction,
            "from": labels[0], "to": labels[-1], "stops": labels,
            "sensorIds": list(range(next_id, next_id + len(sites))),
            "coords": [line[path.index(n)] for n in nodes],
            "path": line,
        }
        next_id += len(sites)


def streets(features):
    layers = {"streets": [], "arterials": [], "freeways": []}
    for feature in features:
        tags = feature["tags"]
        if tags.get("area") == "yes":
            continue
        road = tags["highway"].removesuffix("_link")
        if road in {"motorway", "trunk", "primary"}:
            layer = "freeways"
        elif road in {"secondary", "tertiary"}:
            layer = "arterials"
        else:
            if tags.get("service") in {"parking_aisle", "driveway"}:
                continue
            layer = "streets"
        line = geo.LineString(points(feature)).intersection(VIEW)
        layers[layer].extend(p for p in geo.get_parts(line) if p.geom_type == "LineString")
    for layer, lines in layers.items():
        tolerance = 0.00003 if layer == "streets" else 0.00001
        merged = geo.line_merge(geo.MultiLineString(lines)).simplify(tolerance, preserve_topology=False)
        yield layer, [rounded(part.coords) for part in geo.get_parts(merged) if part.length > 0.00004]


def polygon(feature):
    if feature["type"] == "way":
        return geo.make_valid(geo.Polygon(points(feature)))
    # Build multipolygons from all outer/inner member ways, including
    # split outer rings such as Place du 16 Novembre.
    edges = [geo.LineString(points(m)) for m in feature["members"] if m["type"] == "way"]
    return geo.build_area(geo.MultiLineString(edges))


def areas(features):
    layers = {"parks": [], "water": []}
    for feature in features:
        tags = feature["tags"]
        water = (tags.get("natural") == "water" or tags.get("waterway") == "riverbank"
                 or tags.get("landuse") in {"reservoir", "basin"})
        layers["water" if water else "parks"].append(polygon(feature))
    for layer, polygons in layers.items():
        merged = geo.union_all(polygons).intersection(VIEW).simplify(0.00003)
        merged = geo.set_precision(merged, 0.00001)
        rings = []
        for part in geo.get_parts(merged):
            if part.geom_type == "Polygon" and part.area > 0.000000035:
                # Opposite ring winding preserves holes in a canvas nonzero fill.
                for ring in [part.exterior, *part.interiors]:
                    if geo.Polygon(ring).area > 0.000000035:
                        rings.append(rounded(ring.coords))
        yield layer, rings


def markers(features, names):
    for key, name in names.items():
        feature = features[key]
        if feature["type"] == "node":
            point = geo.Point(feature["lon"], feature["lat"])
        else:
            point = polygon(feature).representative_point()
        yield [name, round(point.x, 5), round(point.y, 5)]


def build(data):
    landmarks = {e["id"]: e for e in data["labels"] + data["areas"]}
    all_ways = data["main"] + data["streets"]
    check_intersections(all_ways)
    background = dict(streets(all_ways))
    background.update(areas(data["areas"]))
    background.update(bounds=BOUNDS,
                      districts=list(markers(landmarks, DISTRICTS)),
                      pois=list(markers(landmarks, POIS)))
    return {"marrakech.json": background, "marrakech-roads.json": list(roads(data["main"]))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/urbanflow/marrakech-20260101")
    parser.add_argument("--endpoint", default="https://overpass-api.de/api/interpreter")
    parser.add_argument("--check", action="store_true", help="compare both outputs without rewriting")
    args = parser.parse_args()
    features = {key: read(key, args.cache, args.endpoint) for key in QUERIES}
    for filename, data in build(features).items():
        output = OUTPUT / filename
        encoded = (json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
        if args.check:
            if output.read_bytes() != encoded:
                raise SystemExit(f"Outdated map file: {output}")
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(encoded)
        print(sha256(encoded).hexdigest(), filename)
