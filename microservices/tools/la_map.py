# /// script
# requires-python = ">=3.12"
# dependencies = ["pyshp==3.2.0", "shapely==2.2.0"]
# ///
"""Rebuild the offline Los Angeles background with `uv run tools/la_map.py`.

Source: U.S. Census Bureau, 2025 TIGER/Line® Shapefiles, Los Angeles and Orange County
roads and area water, California area landmarks. TIGER/Line® is a registered
trademark of the U.S. Census Bureau.
https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.2025.html

The simplified geometry is for display only. It supplies no traffic estimates.
"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import shapefile
import shapely as geo


BOUNDS = (-118.54, 33.73, -117.93, 34.112)
VIEW = geo.box(*BOUNDS)
OUTPUT = Path(__file__).resolve().parents[1] / "gateway/src/main/resources/static/map/la.json"
SOURCES = {
    "roads": ("06037", "242425987631ce0edb0a41d447e73e6dca31432a9168f322fb55c1d00cf34871"),
    "areawater": ("06037", "ea70fb50245e2bf2bb876695abae10a9e17b3a8c62b5579f9f1d59293cc8378c"),
    "orange_roads": ("06059", "a72c5c40271959e9e09e45b3937ad69d74e0b0561e6b0999b3e6a38d9420362f"),
    "orange_areawater": ("06059", "c86d838fbb44de2bc38158e8d371d1076d1e21be6c17f1adc9d4059347c3a0a9"),
    "arealm": ("06", "57bacfb6540a779d6814cbc2299c84a815ea863162f309b5d857b8a2229c9172"),
}


def read_archive(key, cache):
    area, checksum = SOURCES[key]
    layer = key.removeprefix("orange_")
    base = "https://www2.census.gov/geo/tiger/TIGER2025"
    archive = cache / f"{key}.zip"
    if not archive.exists():
        with urlopen(f"{base}/{layer.upper()}/tl_2025_{area}_{layer}.zip", timeout=90) as response:
            archive.write_bytes(response.read())
    if sha256(archive.read_bytes()).hexdigest() != checksum:
        raise ValueError(f"Unexpected Census Bureau archive for {layer}")
    with shapefile.Reader(str(archive)) as reader:
        for feature in reader.iterShapeRecords(bbox=BOUNDS):
            geometry = geo.geometry.shape(feature.shape.__geo_interface__)
            if geometry.intersects(VIEW):
                yield feature.record.FULLNAME, feature.record.MTFCC, geometry


def read(layer, cache):
    yield from read_archive(layer, cache)
    if layer != "arealm":
        yield from read_archive("orange_" + layer, cache)


def coordinates(line, digits=5):
    return [[round(x, digits), round(y, digits)] for x, y in line.coords]


def roads(cache):
    layers = {"streets": [], "arterials": [], "freeways": []}
    for name, code, feature in read("roads", cache):
        if code == "S1100":
            layer = "freeways"
        elif code in {"S1200", "S1630"} or (code == "S1400" and name.endswith(" Blvd")):
            layer = "arterials"
        elif code == "S1400":
            layer = "streets"
        else:
            continue
        layers[layer].extend(p for p in geo.get_parts(feature.intersection(VIEW))
                             if p.geom_type == "LineString")
    for layer, lines in layers.items():
        # TIGER lists some freeways multiple times under different route names.
        paths = geo.MultiLineString(lines) if layer == "streets" else geo.union_all(lines)
        # Compact the local street layer more than the main road network.
        tolerance, digits = (0.00008, 4) if layer == "streets" else (0.00003, 5)
        simplified = geo.line_merge(paths).simplify(tolerance, preserve_topology=False)
        yield layer, [coordinates(line, digits) for line in geo.get_parts(simplified)
                      if line.length > tolerance * 2]


def polygons(cache, layer):
    regions = []
    for _, code, feature in read(layer, cache):
        if layer == "arealm" and not (code.startswith("K218") or code in {"K2190", "K2561"}):
            continue
        region = geo.make_valid(feature).intersection(VIEW)
        if code == "H2053":
            # The county's maritime boundary ends offshore. Continue the
            # Pacific to the southwestern corner of this fixed map extent.
            corner = geo.Point(BOUNDS[:2])
            regions.extend(part for part in geo.get_parts(VIEW.difference(region))
                           if part.covers(corner))
        regions.append(region)
    shapes = geo.union_all(regions).simplify(0.00004)
    # Preserve holes, notably the city blocks enclosed by converging rivers.
    return [coordinates(ring) for p in geo.get_parts(shapes)
            if p.geom_type == "Polygon" and p.area > 0.0000001
            for ring in (p.exterior, *p.interiors)]


def build(cache):
    layers = dict(roads(cache))
    layers["parks"] = polygons(cache, "arealm")
    layers["water"] = polygons(cache, "areawater")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(layers, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        build(Path(folder))
