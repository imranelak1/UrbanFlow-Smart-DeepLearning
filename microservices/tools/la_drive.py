# /// script
# requires-python = ">=3.12"
# dependencies = ["osmium==4.4.0", "ijson==3.6.0", "numpy==2.5.5", "scipy==1.18.1"]
# ///
"""Build the LA car graph from a local OSM extract and matching margins.

© OpenStreetMap contributors, ODbL 1.0. See LA_DRIVE.md for sources and usage.
"""

import argparse
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import drive_graph
import numpy as np
import osmium
from scipy.spatial import cKDTree

BOUNDS = drive_graph.BOUNDS["la"]
OVERPASS = "https://maps.vk.com/osm/tools/overpass/api/interpreter"
# Overlap the BBBike extraction boundary slightly. Prefer full Overpass
# geometries when the PBF contains only some nodes of a way.
FRINGES = {
    "west": "33.73,-118.54,34.112,-118.499",
    "east-s": "33.73,-118.001,33.915,-117.93",
    "east-n": "33.915,-118.001,34.112,-117.93",
}

# The closest road to a stadium or hilltop museum's centre can be on the
# wrong side of a fence or ravine. Use the mapped visitor approach instead.
APPROACHES = {
    "w1353249584": "n1686576885",  # Dodger Stadium, Sunset Gate
    "n4745189816": "w481521009",  # Getty Center, tram arrival area
}


def supplements(path, cache, endpoint):
    header = osmium.FileProcessor(path).header
    box = header.box()
    west, south, east, north = BOUNDS
    if box.bottom_left.lat > south or box.top_right.lat < north:
        raise ValueError("Extract does not span the required latitudes")
    low, high = box.bottom_left.lon, box.top_right.lon
    if low <= west and high >= east:
        return
    if low > -118.499 or high < -118.001:
        raise ValueError("Use the BBBike LosAngeles extract or a larger regional PBF")
    stamp = header.get("osmosis_replication_timestamp")
    folder = cache / datetime.fromisoformat(stamp).strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True, exist_ok=True)
    for side, bbox in FRINGES.items():
        file = folder / f"fringe-{side}.json"
        if not file.exists():
            query = (
                f'[out:json][timeout:100][date:"{stamp}"][bbox:{bbox}];'
                '(way[highway~"^(motorway|trunk|primary|secondary|tertiary)(_link)?$|'
                '^(residential|living_street|unclassified|road|service)$"];'
                "node[barrier];node[place][name];node[motor_vehicle];node[motorcar];);"
                "out body geom qt;"
            )
            request = Request(
                endpoint,
                urlencode({"data": query}).encode(),
                headers={"User-Agent": "UrbanFlow-LA-Routing-Export/1.0"},
            )
            with urlopen(request, timeout=240) as response:
                raw = response.read()
            data = json.loads(raw)
            if data.get("remark") or not data.get("elements"):
                raise ValueError(f"Incomplete Overpass result for {side} ({stamp})")
            file.write_bytes(raw)
        yield file


def inside(lon, lat):
    west, south, east, north = BOUNDS
    return west <= lon <= east and south <= lat <= north


def classify(tags):
    if tags.get("place") in ("city", "town", "village"):
        return "Ville"
    if tags.get("place") in ("neighbourhood", "suburb", "quarter", "borough"):
        return "Quartier"
    if tags.get("railway") == "station" or tags.get("building") == "train_station":
        return "Gare"
    if tags.get("aeroway") in ("aerodrome", "terminal"):
        return "Aéroport"
    if tags.get("amenity") == "university":
        return "Université"
    if tags.get("amenity") == "hospital":
        return "Hôpital"
    if tags.get("tourism") == "museum":
        return "Musée"
    if tags.get("leisure") == "stadium":
        return "Stade"
    if tags.get("leisure") in ("park", "theme_park") and tags.get("wikidata"):
        return "Parc"
    if tags.get("man_made") == "pier" or tags.get("tourism") in ("zoo", "theme_park", "aquarium"):
        return "Lieu"
    if tags.get("wikidata") and (
        tags.get("tourism")
        or tags.get("amenity")
        or tags.get("office")
        or tags.get("building")
        or tags.get("leisure")
    ):
        return "Lieu"


def read_pbf(path, write, places):
    # Keep landmark relations when their outer boundary is spread over multiple ways.
    members = defaultdict(list)
    relations = {}
    for obj in osmium.FileProcessor(path, osmium.osm.RELATION).with_filter(
        osmium.filter.KeyFilter("name")
    ):
        category = classify(obj.tags)
        if category and obj.tags.get("type") in ("boundary", "multipolygon", "site"):
            relations[obj.id] = [obj.tags["name"], category, []]
            for m in obj.members:
                if m.type == "w" and m.role in ("", "outer", "perimeter"):
                    members[m.ref].append(obj.id)

    def add(kind, key, name, category, coords):
        if not coords:
            return
        xs, ys = zip(*coords)
        lon, lat = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        if inside(lon, lat):
            places[kind + str(key)] = [name, round(lon, 6), round(lat, 6), category]

    proc = osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY).with_locations()
    restrictions = ("barrier", "motor_vehicle", "vehicle", "motorcar", "access")
    # Untagged relation member ways must be seen, but untagged nodes need no callbacks.
    node_filter = osmium.filter.KeyFilter("name", *restrictions).enable_for(osmium.osm.NODE)
    for obj in proc.with_filter(node_filter):
        tags = obj.tags
        name = tags.get("name:en") or tags.get("name")
        category = classify(tags) if name else None
        if name and obj.type_str() + str(obj.id) in APPROACHES.values():
            category = "Approach"
        if obj.is_node():
            if inside(obj.location.lon, obj.location.lat):
                if category:
                    add("n", obj.id, name, category, [(obj.location.lon, obj.location.lat)])
                if any(k in tags for k in restrictions):
                    write({"type": "node", "id": obj.id, "tags": dict(tags)})
            continue
        road = tags.get("highway") in drive_graph.SPEEDS
        if not (road or category or obj.id in members):
            continue
        coords = [(p.lon, p.lat) if p.location.valid() else None for p in obj.nodes]
        valid = [p for p in coords if p]
        for rid in members.get(obj.id, ()):
            relations[rid][2].extend(valid)
        if category:
            add("w", obj.id, name, category, valid)
        if not road or not any(inside(*p) for p in valid):
            continue
        write(
            {
                "type": "way",
                "id": obj.id,
                "tags": dict(tags),
                "nodes": [p.ref for p in obj.nodes],
                "geometry": [{"lon": p[0], "lat": p[1]} if p else None for p in coords],
            }
        )
    for rid, (name, category, coords) in relations.items():
        add("r", rid, name, category, coords)


def process(pbf, extras, path):
    points = {}
    margins = {}
    for src in extras:
        data = json.loads(src.read_bytes())
        if data.get("remark") or not data["elements"]:
            raise ValueError(f"Incomplete data from {src}")
        for item in data["elements"]:
            margins[(item["type"], item["id"])] = item
            if (
                item["type"] == "node"
                and item.get("tags", {}).get("name")
                and (category := classify(item.get("tags", {})))
            ):
                points["n" + str(item["id"])] = [
                    item["tags"]["name"],
                    item["lon"],
                    item["lat"],
                    category,
                ]
    with path.open("w", encoding="utf-8") as out:
        out.write('{"elements":[\n')
        first = True

        def write(row):
            nonlocal first
            if not first:
                out.write(",\n")
            out.write(json.dumps(row, separators=(",", ":")))
            first = False

        def write_core(row):
            if (row["type"], row["id"]) not in margins:
                write(row)

        read_pbf(pbf, write_core, points)
        for row in margins.values():
            write(row)
        out.write("]}\n")
    return points


# Promote recognizable landmarks identified by OSM element ID. An empty
# override retains the OSM label. Use a terminal instead of the runway
# centroid for the short airport searches.
FEATURED = {
    "w413226032": "LAX",
    "w22728853": "",
    "r7493269": "UCLA",
    "n7310117254": "Downtown LA",
    "r1483140": "",
    "w385648322": "Hollywood Walk of Fame",
    "w860635712": "",
    "w1353249584": "",
    "r18383936": "USC",
    "n1306888471": "Long Beach Airport",
    "w428021739": "",
    "n4745189816": "Getty Center · J. Paul Getty Museum",
    "w200068201": "",
    "w1576510693": "Venice Beach · Muscle Beach",
    "w358731585": "LACMA · Los Angeles County Museum of Art",
    "r6333150": "",
    "r6333145": "",
    "w407373715": "",
    "w438331516": "",
    "w428021731": "",
    "w904226187": "",
    "w427532197": "",
    "w443675312": "",
    "w26320999": "",
    "w1209626565": "",
    "w913343446": "",
    "n150968103": "",
    "n7310117324": "",
    "n1792515162": "",
    "n1830231415": "",
    "n150946021": "",
    "n6474240715": "",
    "n150974026": "",
}


def select_places(points, graph):
    # Mirror the router's stopping rule. Proximity to a vertex is a conservative
    # upper bound for the distance to the closest point along the same road.
    stops = {
        i
        for _, _, _, line, _, road in graph["ways"]
        if road != "motorway" and not road.endswith("_link")
        for i in line
    }
    scale = np.array([92_300, 111_200])
    tree = cKDTree(np.array(graph["nodes"])[list(stops)] * scale)
    chosen = []
    seen = defaultdict(list)
    for key in dict.fromkeys([*FEATURED, *points]):
        if key not in points:
            continue
        name, lon, lat, category = points[key]
        if category == "Approach":
            continue
        if (approach := APPROACHES.get(key)) in points:
            _, lon, lat, _ = points[approach]
        if name == "Walk of Fame" and key not in FEATURED:
            continue
        name = FEATURED.get(key) or name
        pos = np.array([lon, lat]) * scale
        nearby = seen[name.casefold()]
        if any(np.linalg.norm(x - pos) < 1200 for x in nearby):
            continue
        gap, _ = tree.query(pos)
        if gap > 600:
            continue
        chosen.append([name, lon, lat, category])
        nearby.append(pos)
    return chosen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf", type=Path, required=True)
    parser.add_argument("--cache", type=Path, help="Overpass cache (default: PBF directory)")
    parser.add_argument("--endpoint", default=OVERPASS)
    parser.add_argument("--out", type=Path, default=drive_graph.OUTPUT / "la-drive.json.gz")
    args = parser.parse_args()
    extras = supplements(args.pbf, args.cache or args.pbf.parent, args.endpoint)
    with TemporaryDirectory() as temp:
        roads = Path(temp) / "ways.json"
        points = process(args.pbf, extras, roads)
        graph = drive_graph.build("la", [roads], [])
    graph["places"] = select_places(points, graph)
    print(f"{len(graph['places']):,} searchable places")
    drive_graph.export(graph, args.out)


if __name__ == "__main__":
    main()
