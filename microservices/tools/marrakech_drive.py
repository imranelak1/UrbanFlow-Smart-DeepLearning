# /// script
# requires-python = ">=3.12"
# dependencies = ["ijson==3.6.0", "numpy==2.5.5", "scipy==1.18.1", "networkx==3.7", "requests==2.34.2", "shapely==2.2.0"]
# ///
"""Build the offline car network and place index for Marrakech.

© OpenStreetMap contributors (ODbL 1.0). See DRIVE_GRAPH.md for sources.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unicodedata

import requests
import shapely as geo

import drive_graph
import marrakech_roads as base


# Extra road links, vehicle barriers and searchable landmarks on the same date
# as the basemap. "small" uses centres only. The link geometries come separately.
QUERIES = {
    "small": """[out:json][timeout:60][date:"2026-01-01T00:00:00Z"][bbox:31.54,-8.12,31.72,-7.87];
(
 node[barrier];
 node[motorcar];
 node[motor_vehicle];
 node[vehicle];
 wr[amenity~"^(place_of_worship|hospital|university|college|clinic|marketplace|bus_station|townhall|arts_centre|theatre|cinema)$"][name];
 node[amenity~"^(hospital|university|college|clinic|marketplace|bus_station|townhall|arts_centre|theatre|cinema)$"][name];
 nwr[tourism~"^(zoo|theme_park|gallery|hotel|aquarium)$"][name];
 nwr[shop~"^(mall|supermarket|department_store)$"][name];
 nwr[leisure~"^(sports_centre|stadium|water_park)$"][name];
 nwr[aeroway=terminal];
 nwr[public_transport=station][name];
 relation[historic][name];
 relation[tourism~"^(museum|attraction)$"][name];
 way[highway~"^(motorway|motorway_link|trunk_link)$"];
);
out center;""",
    "links": """[out:json][timeout:60][date:"2026-01-01T00:00:00Z"][bbox:31.54,-8.12,31.72,-7.87];
(
 way[highway~"^(motorway|motorway_link|trunk_link)$"];
);
out geom;""",
}
HASHES = {
    "small": "424c83933671e57d591f0fac07f620ba165dfe811ae2768cdc5b502fb2aac47f",
    "links": "e2e67a28b1077ee72c306537fd1d016b04a77f25a75f97f213711d89b76d4077",
}


def download(cache, endpoint, key):
    path = cache / f"{key}.json"
    if path.exists():
        raw = path.read_bytes()
    else:
        response = requests.post(endpoint, data={"data": QUERIES[key]}, timeout=180,
                                 headers={"User-Agent": "UrbanFlow-Marrakech-Road-Export/1.0"})
        response.raise_for_status()
        raw = response.content
    result = json.loads(raw)
    canonical = json.dumps(result["elements"], sort_keys=True, separators=(",", ":")).encode()
    if "remark" in result or sha256(canonical).hexdigest() != HASHES[key]:
        raise ValueError(f"Incomplete or unexpected {key} extract")
    if not path.exists():
        cache.mkdir(exist_ok=True, parents=True)
        path.write_bytes(raw)
    return result["elements"]


# Chosen approaches from the road geometry. In particular the airport uses
# Dépose Rapide and the square uses Rue El Mouahidine outside pedestrian space.
APPROACHES = [
    ("Place Jemaa el-Fna", -7.991158, 31.624125, "Place"),
    ("Jardin Majorelle", -8.002402, 31.641711, "Jardin"),
    ("Mosquée Koutoubia", -7.993019, 31.624980, "Monument"),
    ("Aéroport Marrakech-Ménara", -8.026966, 31.600835, "Aéroport"),
    ("Gare de Marrakech", -8.016605, 31.630861, "Gare"),
    ("Jardins de la Ménara", -8.017045, 31.614216, "Jardin"),
    ("Jardins de l’Agdal", -7.979965, 31.602289, "Jardin"),
    ("Grand Stade de Marrakech", -7.982801, 31.706972, "Stade"),
    ("Université Cadi Ayyad · Faculté des sciences Semlalia", -8.014800, 31.649963, "Université"),
    ("CHU Mohammed VI", -7.995617, 31.662287, "Hôpital"),
    ("Hôpital Ibn Tofaïl", -8.015825, 31.640624, "Hôpital"),
    ("Faculté de médecine et de pharmacie", -8.012218, 31.642045, "Université"),
    ("Menara Mall", -8.009341, 31.617381, "Centre commercial"),
    ("Carré Eden", -8.011782, 31.634509, "Centre commercial"),
]
LANDMARKS = {
    1103652701: ("Gare routière de Marrakech", "Gare routière"),
    126153259: ("Gare routière Bab Doukkala", "Gare routière"),
    310263692: ("Gare Supratours", "Gare routière"),
    315257806: ("Gare CTM", "Gare routière"),
    1770461: ("Médersa Ben Youssef", "Monument"),
    3241554: ("Palais El Badi", "Monument"),
    4627685: ("Musée de Marrakech", "Musée"),
    15662474: ("Tombeaux Saadiens", "Monument"),
    325334612: ("Théâtre Royal", "Théâtre"),
    4838054203: ("Maison de la Photographie", "Musée"),
    126302986: ("Stade El Harti", "Stade"),
    292695486: ("Oasiria", "Parc aquatique"),
    591104562: ("Eden Aquapark", "Parc aquatique"),
    46791011: ("Hôpital Ibn Zohr", "Hôpital"),
    789241701: ("Hôpital militaire Avicenne", "Hôpital"),
    127127590: ("Faculté des sciences économiques et juridiques", "Université"),
    127127593: ("Faculté des lettres et des sciences humaines", "Université"),
    127127607: ("Cité universitaire Cadi Ayyad", "Université"),
    299506190: ("Faculté des sciences et techniques", "Université"),
    317572788: ("École nationale des sciences appliquées", "Université"),
    369523444: ("Marché central", "Marché"),
    126306410: ("La Mamounia", "Hôtel"),
    1808265195: ("Royal Mansour", "Hôtel"),
    253315643: ("Four Seasons Marrakech", "Hôtel"),
}
CATEGORIES = {
    "mall": "Centre commercial", "supermarket": "Supermarché", "marketplace": "Marché",
    "hospital": "Hôpital", "clinic": "Clinique", "hotel": "Hôtel", "gallery": "Galerie",
    "arts_centre": "Centre culturel", "cinema": "Cinéma", "sports_centre": "Sport",
    "stadium": "Stade", "townhall": "Mairie", "college": "École", "university": "Université",
}
# These OSM features already have dedicated approaches or a preferred label.
COVERED = {387508076, 299506577, 150782355, 589942599, 328555734, 328962592, 3320049181,
           288102794, 7487205, 1833032047, 10178559481, 126306407, 11368330724}
# Keep French spellings consistent with the labels on the traffic layer.
STREET_LABELS = {
    "Boulevard Mohammed Abdelkaraim el Khattabi": "Boulevard Abdelkrim El Khattabi",
    "Avenue Prince Moulay Abdullah": "Avenue Prince Moulay Abdellah",
    "Avenue de la Menara": "Avenue de la Ménara",
    "Route d'Amiziz": "Route d’Amizmiz",
}


def candidates(features):
    yield from APPROACHES
    indexed = {item["id"]: item for item in features}
    for key, (name, kind) in LANDMARKS.items():
        item = indexed[key]
        pt = item.get("center", item)
        yield name, pt["lon"], pt["lat"], kind
    background = json.loads((drive_graph.OUTPUT / "marrakech.json").read_bytes())
    for name, x, y in background["pois"]:
        kind = ("Sport" if name.startswith("Club ") else "Musée" if "Musée" in name
                else "Jardin" if "Jardin" in name or "Parc" in name
                else "Place" if name.startswith("Place ") else "Monument")
        yield name, x, y, kind
    for name, x, y in background["districts"]:
        if name != "Marrakech":
            yield name, x, y, "Quartier"
    for item in features:
        if item["id"] in LANDMARKS or item["id"] in COVERED:
            continue
        tags = item["tags"]
        kind = next((CATEGORIES[tags[k]] for k in ("amenity", "tourism", "shop", "leisure")
                     if tags.get(k) in CATEGORIES), None)
        name = tags.get("name:fr") or tags.get("name:en") or tags.get("name")
        if kind and name and drive_graph.allowed(tags):
            pt = item.get("center", item)
            yield " ".join(name.split()), pt["lon"], pt["lat"], kind


def places(graph, features):
    nodes = [(x * 94880, y * 110880) for x, y in graph["nodes"]]
    roads = [geo.LineString([nodes[i] for i in path]) for _, _, _, path, _, road in graph["ways"]
             if road not in {"motorway", "motorway_link", "trunk", "trunk_link"}]
    tree = geo.STRtree(roads)
    seen = set()
    for name, lon, lat, kind in candidates(features):
        key = "".join(c for c in unicodedata.normalize("NFD", name.lower()) if c.isalnum())
        if key in seen or len(key) < 3 or len(name) > 80:
            continue
        point = geo.Point(lon * 94880, lat * 110880)
        road = roads[tree.nearest(point)]
        # Retain the real location for short approaches. For a large site,
        # return a nearby public street instead of its inaccessible centre.
        distance = point.distance(road)
        if distance > 350:
            continue
        if distance > 100:
            access = road.interpolate(road.project(point))
            lon, lat = access.x / 94880, access.y / 110880
        seen.add(key)
        yield [name, round(lon, 6), round(lat, 6), kind]


def generate(args):
    cache = args.cache
    for key in ("main", "streets"):
        base.read(key, cache, args.endpoint)
    download(cache, args.extra_endpoint, "links")
    extra = download(cache, args.extra_endpoint, "small")
    with tempfile.TemporaryDirectory() as folder:
        gates = Path(folder) / "barriers.json"
        gates.write_text(json.dumps({"elements": [e for e in extra if e["type"] == "node"]}))
        sources = [cache / "main.json", cache / "streets.json", cache / "links.json", gates]
        graph = drive_graph.build("marrakech", sources, [])
    graph["names"] = [STREET_LABELS.get(name, name) for name in graph["names"]]
    graph["places"] = list(places(graph, extra))
    print(f"{len(graph['places'])} searchable places")
    drive_graph.export(graph, args.out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/urbanflow/marrakech-20260101")
    parser.add_argument("--endpoint", default="https://overpass-api.de/api/interpreter")
    parser.add_argument("--extra-endpoint", default="https://maps.vk.com/osm/tools/overpass/api/interpreter")
    parser.add_argument("--out", type=Path, default=drive_graph.OUTPUT / "marrakech-drive.json.gz")
    generate(parser.parse_args())
