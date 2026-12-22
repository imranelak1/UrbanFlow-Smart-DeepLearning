# /// script
# requires-python = ">=3.12"
# dependencies = ["ijson==3.6.0", "numpy==2.5.5", "scipy==1.18.1"]
# ///
"""Build an offline directed car graph from Overpass-style JSON.

OSM geometry © OpenStreetMap contributors (ODbL 1.0).
Input ways carry node IDs and geometry; restricted nodes are optional.
Places arrive as {"places": [[name, lon, lat, type], ...]}.
"""
import argparse
from array import array
from collections import Counter
import gzip
from itertools import pairwise
import json
from pathlib import Path

import ijson
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components


OUTPUT = Path(__file__).resolve().parents[1] / "gateway/src/main/resources/static/map"
BOUNDS = {
    "marrakech": (-8.12, 31.54, -7.87, 31.72),
    "la": (-118.54, 33.73, -117.93, 34.112),
}
# Baseline routing costs in km/h, never observations or posted speed limits.
SPEEDS = {
    "motorway": 92, "motorway_link": 46,
    "trunk": 68, "trunk_link": 39,
    "primary": 44, "primary_link": 32,
    "secondary": 37, "secondary_link": 28,
    "tertiary": 32, "tertiary_link": 24,
    "unclassified": 27, "residential": 24, "living_street": 12, "service": 14,
}
ACCESS = {"yes", "permissive", "designated", "public", "official"}
BLOCKING = {"block", "bollard", "bus_trap", "cycle_barrier", "chain", "gate",
            "lift_gate", "swing_gate", "jersey_barrier", "wall", "fence", "stile",
            "planter", "sump_buster", "debris", "rope", "log", "guard_rail"}


def allowed(tags):
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if key in tags:
            return tags[key] in ACCESS
    return tags.get("barrier") not in BLOCKING


def direction(tags):
    for key in ("oneway:motorcar", "oneway:motor_vehicle", "oneway:vehicle", "oneway"):
        if key in tags:
            value = tags[key].lower()
            if value in ("1", "yes", "true"):
                return 1
            if value in ("0", "no", "false"):
                return 0
            if value in ("-1", "reverse"):
                return -1
            return None  # alternating / reversible
    return int(tags.get("junction") == "roundabout" or tags["highway"] == "motorway")


def lax_terminal(tags, geometry):
    # Destination traffic uses the LAX terminal loop. Do not extend this
    # exception to private airport roads, loading areas or surrounding streets.
    if tags.get("access") != "destination" or any(k in tags for k in ("vehicle", "motor_vehicle", "motorcar")):
        return False
    road = tags["highway"]
    named = tags.get("name") in {"World Way", "West Century Boulevard", "East Way", "West Way", "Center Way"}
    connector = road == "primary_link" and not tags.get("name")
    return (road in {"primary", "primary_link", "tertiary"} and (named or connector)
            and direction(tags) == 1
            and all(p and -118.411 <= p["lon"] <= -118.391 and 33.940 <= p["lat"] <= 33.947
                    for p in geometry))


def narrow_lane(city, tags):
    # In the medina some passages are tagged service/alley, even where the
    # surface is pedestrian paving. Avoid shortcuts unless cars are explicit.
    if city != "marrakech" or tags.get("motor_vehicle") in ACCESS or tags.get("motorcar") in ACCESS:
        return False
    return (tags.get("service") == "alley"
            or (tags["highway"] == "service" and tags.get("surface") in {"paving_stones", "sett"}))


def chunks(indices, keep):
    """Split at filtered nodes. Do not bridge gaps in a way."""
    group = []
    for index in indices:
        if keep(index):
            if not group or group[-1] != index:
                group.append(index)
        else:
            if len(group) > 1:
                yield group
            group = []
    if len(group) > 1:
        yield group


def read_ways(city, sources):
    west, south, east, north = BOUNDS[city]
    ids, coords, blocked, ways = {}, [], set(), []
    for source in sources:
        with (gzip.open if source.suffix == ".gz" else open)(source, "rb") as stream:
            for element in ijson.items(stream, "elements.item", use_float=True):
                tags = element.get("tags", {})
                if element["type"] == "node":
                    if not allowed(tags):
                        blocked.add(element["id"])
                    continue
                road = tags.get("highway")
                if (element["type"] != "way" or road not in SPEEDS
                        or tags.get("area") == "yes" or tags.get("impassable") == "yes"
                        or narrow_lane(city, tags)
                        or tags.get("service") in {"driveway", "parking_aisle", "drive-through",
                                                   "emergency_access", "bus", "parking"}):
                    continue
                terminal = city == "la" and lax_terminal(tags, element["geometry"])
                if not terminal and not allowed(tags):
                    continue
                sense = direction(tags)
                if sense is None:
                    continue
                speed = min(20, SPEEDS[road]) if tags.get("junction") == "roundabout" else SPEEDS[road]
                if terminal:
                    speed = 14
                name = tags.get("name:fr" if city == "marrakech" else "name:en") or tags.get("name", "")
                ref = tags.get("ref", "")
                nodes = []
                for osm_id, point in zip(element["nodes"], element["geometry"], strict=True):
                    if not point or not (west <= point["lon"] <= east and south <= point["lat"] <= north):
                        nodes.append(None)
                        continue
                    if osm_id not in ids:
                        ids[osm_id] = len(coords)
                        coords.append((round(point["lon"], 7), round(point["lat"], 7)))
                    nodes.append(ids[osm_id])
                if sense == -1:
                    nodes.reverse()
                for section in chunks(nodes, lambda n: n is not None):
                    ways.append((name, speed, abs(sense), section, ref, road))
    excluded = {ids[node] for node in blocked if node in ids}
    if excluded:
        ways = [(name, speed, one, part, ref, road)
                for name, speed, one, nodes, ref, road in ways
                for part in chunks(nodes, lambda n: n not in excluded)]
    return coords, ways


def reachable(coords, ways):
    """Keep the largest mutually reachable driving network."""
    source, target = array("i"), array("i")
    for _, _, one, nodes, _, _ in ways:
        for a, b in pairwise(nodes):
            source.append(a)
            target.append(b)
            if not one:
                source.append(b)
                target.append(a)
    graph = csr_matrix((np.ones(len(source), dtype=bool), (source, target)),
                       shape=(len(coords), len(coords)))
    _, labels = connected_components(graph, directed=True, connection="strong")
    largest = np.bincount(labels).argmax()
    return np.flatnonzero(labels == largest).tolist()


def build(city, sources, places):
    coords, ways = read_ways(city, sources)
    if not ways:
        raise ValueError("No drivable ways in bounds")
    selected = reachable(coords, ways)
    print(f"{city}: preserving {len(selected):,} of {len(coords):,} nodes")
    index = {old: new for new, old in enumerate(selected)}
    nodes = [coords[k] for k in selected]
    names = {"": 0}
    lines = []
    for name, speed, one, group, ref, road in ways:
        for part in chunks(group, index.__contains__):
            line = [index[n] for n in part]
            lines.append([names.setdefault(name, len(names)), speed, one, line, ref, road])
    if not lines:
        raise ValueError("Empty routing network after connectivity check")
    print(f"{len(lines):,} ways, {len(names)-1:,} distinct road names")
    if places:
        print(f"{len(places):,} searchable places")
    print(Counter(line[-1] for line in lines))
    return {"nodes": nodes, "names": list(names), "ways": lines, "places": places}


def export(data, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=7) as stream:
            stream.write(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
    print(f"{output}: {output.stat().st_size:,} bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--city", choices=BOUNDS, required=True)
    parser.add_argument("--ways", type=Path, nargs="+", required=True)
    parser.add_argument("--places", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    places = json.loads(args.places.read_text(encoding="utf-8"))["places"]
    data = build(args.city, args.ways, places)
    export(data, args.out or OUTPUT / f"{args.city}-drive.json.gz")
