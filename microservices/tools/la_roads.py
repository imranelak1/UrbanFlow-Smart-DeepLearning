# /// script
# requires-python = ">=3.12"
# dependencies = ["pyshp==3.2.0", "shapely==2.2.0"]
# ///
"""Rebuild the offline PeMSD7-M corridor geometry from TIGER/Line 2025."""

import argparse
import csv
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import shapefile
from shapely import LineString, Point
from shapely.ops import substring


ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / 'gateway/src/main/resources/static/map'
SOURCE = ROOT.parent / 'data/raw/PeMSD7_M_Station_Info_228.csv'
STATIONS_URL = ('https://raw.githubusercontent.com/VeritasYin/STGCN_IJCAI-18/'
                '4ab75ab69af354d6a0ab86aefa082d389b187127/dataset/' + SOURCE.name)
STATIONS_SHA256 = '5a9744215880f2ec1a5b3efdbd6ee662eb1533b9b3d68924d85f5e45c28a02fe'
TIGER_URL = 'https://www2.census.gov/geo/tiger/TIGER2025/ROADS/tl_2025_06037_roads.zip'
TIGER_SHA256 = '242425987631ce0edb0a41d447e73e6dca31432a9168f322fb55c1d00cf34871'
# Signed TIGER LINEARIDs in driving order. Negative means reverse the vertices.
# Names are nearby landmarks, checked against Census geometry below.
CARRIAGEWAYS = {
    '10E': ((-1106087425741,), (
        '20th St', 'Sepulveda Blvd', 'Robertson Blvd', 'National Blvd', 'Ernest Ave',
        'Sycamore Ave', '12th Ave', 'Cimarron St', 'Gramercy Pl', 'Ellendale Pl',
        'Venice Blvd', 'Maple Ave', 'Compton Ave', 'Olympic Blvd')),
    '10W': ((11013782474898,), (
        'Magnolia Ave', 'Budlong Ave', 'Burchard Ave', 'National Blvd', '18th St')),
    '5S': ((-1101576648078, 1104492838426, 1104486441073), (
        'State St', 'Concord St', 'Calzona St', 'Bonnie Beach Pl', 'McBride Ave',
        'Telegraph Rd', 'Carrier Ave', 'Rosemead Blvd', 'Pioneer Blvd',
        'Metro Center Dr', 'Firestone Blvd')),
    '5N': ((-1104486441072,), (
        'Glenworth St', 'Manzanar Ave', 'Bangle Rd', 'Washington Blvd', 'Telegraph Rd')),
    '60E': ((1108296282689,), (
        'Indiana St', 'Mednik Ave', 'Atlantic Blvd', 'Town Center Dr',
        'San Gabriel Blvd', 'Santa Anita Ave', 'Fairview Dr')),
    '60W': ((1108296282733,), (
        'Famosa St', 'Paramount Blvd', 'Neil Armstrong St', 'Atlantic Blvd',
        'Mednik Ave', 'Record Ave', 'Camulos St')),
    '710S': ((1104485567591,), (
        'Ford Blvd', 'Eastern Ave', 'Florence Ave', 'Edgebrook Ave', 'Olanda St')),
    '710N': ((-1104493254561,), ('Rosecrans Ave', 'Imperial Hwy', 'Firestone Blvd')),
    '405S': ((1104481837986,), (
        'Olympic Blvd', 'National Blvd', 'Sawtelle Blvd', 'Palms Blvd', 'Globe Ave',
        'Slauson Ave', 'La Tijera Blvd', 'La Cienega Blvd', 'Florence Ave', '117th St',
        'El Segundo Blvd', 'Rosecrans Ave', 'Inglewood Ave', 'Yukon Ave', 'Crenshaw Blvd',
        'Van Ness Ave', 'Western Ave', 'Normandie Ave', 'Avalon Blvd', '223rd St',
        'McHelen Ave', 'Cedar Ave', 'Long Beach Blvd', 'Atlantic Ave', 'Lakewood Blvd',
        'Vernon St', 'Willow St', 'Bellflower Blvd', 'Woodruff Ave')),
    '405N': ((1104486658392,), (
        'Clark Ave', 'Lakewood Blvd', 'Kilroy Airport Way', 'Spring St', 'Cherry Ave',
        'Orange Ave', 'Wardlow Rd', '223rd St', 'Westward Ave', 'Carson St', '213th St',
        'Avalon Blvd', 'Main St', '190th St', 'Vermont Ave', 'Western Ave', 'Crenshaw Blvd',
        'Prairie Ave', 'Osage Ave', 'Hawthorne Blvd', 'Inglewood Ave', '153rd Pl',
        'La Cienega Blvd', 'Arbor Vitae St', 'Florence Ave', 'La Tijera Blvd',
        'Centinela Ave', 'Globe Ave', 'Tuller Ave', 'Palms Blvd', 'Cotner Ave')),
    '605S': ((-1104493105024,), (
        'Peck Rd', 'Rose Hills Rd', 'Whittier Blvd', 'Danby Ave', 'Rose Hedge Dr',
        'Washington Blvd', 'Placita Pl', 'Telegraph Rd', 'Imperial Hwy', 'Rosecrans Ave',
        'Piuma Ave', 'Fairton St', 'Alondra Blvd', 'Carson St')),
    '605N': ((-1104493126563,), (
        'Del Amo Blvd', 'Rosecrans Ave', 'Behrens Ave', 'Foster Rd', 'Firestone Blvd',
        'Florence Ave', 'Dunning St', 'Flossmoor Rd', 'Placita Pl', 'Slauson Ave',
        'Rose Hedge Dr', 'Pioneer Blvd', 'Rose Hills Rd', 'Peck Rd', 'Pellissier Pl', 'Kaydel Rd')),
    '105E': ((1104493254199,), (
        'Inglewood Ave', 'Firmona Ave', 'Hawthorne Blvd', 'Crenshaw Blvd', '119th St',
        'Berendo Ave', 'Broadway', '117th St', 'Main St', 'Stanford Ave',
        'Long Beach Blvd', 'Orange Ave', 'Somerset Ranch Rd', 'Laurelwood Ln')),
    '105W': ((1101576649383,), (
        'Adoree St', 'Stanbridge Ave', 'Somerset Ranch Rd', 'Long Beach Blvd',
        'Imperial Hwy', 'Hoover St', 'Lemoli Ave')),
    '91E': ((-1108296282438, 11010936339117, 1108296281898), (
        'Hoover St', 'Figueroa St', 'Wall St', 'Keene Ave', 'Stanley St', 'Long Beach Blvd',
        'Coolidge St', 'Coachella Ave', 'Orange Ave', 'Sarnia Ave', 'Downey Ave',
        'Bellflower Blvd', 'Palm St', 'I-605', 'Pioneer Blvd', 'Horst Ave', 'Norwalk Blvd',
        'Artesia Blvd', '183rd St', 'Andy St')),
    '91W': ((-1108296282134,), (
        'Darvalle St', 'Artesia Blvd', 'Maria Ave', 'Sierra Vista Way', '170th St',
        'Pioneer Blvd', 'Bellflower Blvd', 'Lakewood Blvd', 'Indiana Ave', 'Paramount Blvd')),
    '110S': ((1104493001017,), (
        'Exposition Blvd', '66th St', '70th St', '78th St', '120th St', 'Hamilton Ave')),
    '110N': ((-1104747998684,), (
        '235th St', 'Del Amo Blvd', 'Alondra Blvd', '94th St', '87th St', 'Manchester Ave',
        'Slauson Ave')),
}


def project(lon, lat):
    # Preserve the same local scale as the canvas.
    return (float(lon) + 118) * 92280, (float(lat) - 34) * 110925


def geographic(x, y):
    return [round(x / 92280 - 118, 7), round(y / 110925 + 34, 7)]


def read_stations(path):
    # Duplicate coordinates are real PeMS records. Keep all column IDs at each site.
    groups = defaultdict(lambda: defaultdict(list))
    with path.open(encoding='utf-8-sig', newline='') as stream:
        rows = csv.DictReader(stream)
        raw = 'Fwy' in rows.fieldnames
        for row in rows:
            if raw:
                sid, freeway, direction = row[''], row['Fwy'], row['Dir']
                lon, lat = row['Longitude'], row['Latitude']
            else:
                sid, freeway, direction = row['sensorId'], row['freeway'], row['direction']
                lon, lat = row['longitude'], row['latitude']
            groups[freeway + direction][project(lon, lat)].append(int(sid))
    ids = sorted(i for sites in groups.values() for group in sites.values() for i in group)
    if ids != list(range(228)) or set(groups) != set(CARRIAGEWAYS):
        raise ValueError('Expected all 228 unique PeMSD7-M source columns')
    return groups


def read_roads(archive):
    if sha256(archive.read_bytes()).hexdigest() != TIGER_SHA256:
        raise ValueError('The Los Angeles County TIGER/Line 2025 archive has changed')
    highways = {abs(k) for seq, _ in CARRIAGEWAYS.values() for k in seq}
    landmarks = {name for _, names in CARRIAGEWAYS.values() for name in names}
    ways, streets = {}, defaultdict(list)
    with shapefile.Reader(str(archive)) as reader:
        for item in reader.iterShapeRecords(bbox=(-118.49, 33.79, -117.99, 34.05)):
            record = item.record
            key = int(record.LINEARID)
            name = re.sub(r'^[NSWE] ', '', record.FULLNAME).replace('I- ', 'I-')
            if key not in highways and name not in landmarks:
                continue
            if len(item.shape.parts) != 1:
                raise ValueError(f'Disconnected geometry for {key}')
            line = LineString([project(*p) for p in item.shape.points])
            if key in highways:
                if record.MTFCC != 'S1100':
                    raise ValueError(f'Expected a primary road for {key}')
                ways[key] = line
            if name in landmarks:
                streets[name].append(line)
    return ways, streets


def centerline(keys, ways):
    coords = []
    for key in keys:
        part = list(ways[abs(key)].coords)
        if key < 0:
            part.reverse()
        if coords and coords[-1] != part[0]:
            raise ValueError(f'Gap before TIGER/Line segment {key}')
        coords.extend(part[1:] if coords else part)
    return LineString(coords)


def corridor(key, sites, ways, streets):
    keys, names = CARRIAGEWAYS[key]
    line = centerline(keys, ways)
    ordered = sorted((line.project(Point(p)), p, sorted(ids)) for p, ids in sites.items())
    if len(ordered) != len(names) or len(set(names)) != len(names):
        raise ValueError(f'Unexpected stop count or repeated name on {key}')
    coords, path, groups = [], [], []
    previous = None
    for (position, point, ids), name in zip(ordered, names):
        stop = line.interpolate(position)
        if stop.distance(Point(point)) > 20:
            raise ValueError(f'Stations {ids} too far from {key}')
        if min(street.distance(stop) for street in streets[name]) > 250:
            raise ValueError(f'Landmark {name} too far from stations {ids}')
        if previous is not None:
            if position <= previous:
                raise ValueError(f'Coincident projections on {key}')
            # Keep every intermediate vertex. Never draw straight links across bends.
            part = substring(line, previous, position)
            path.extend(geographic(*p) for p in list(part.coords)[1:-1])
        coords.append(geographic(stop.x, stop.y))
        path.append(coords[-1])
        groups.append(ids)
        previous = position
    if not LineString(path).is_simple or len(set(map(tuple, path))) != len(path):
        raise ValueError(f'Unexpected loop on {key}')
    return {
        'freeway': int(key[:-1]), 'direction': key[-1], 'from': names[0], 'to': names[-1],
        'stops': names, 'sensorIds': [group[0] for group in groups], 'sensorGroups': groups,
        'coords': coords, 'path': path,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sensors', type=Path, help='Local PeMSD7-M station metadata (228 rows)')
    parser.add_argument('--roads', type=Path, help='Existing TIGER/Line Los Angeles County 2025 roads ZIP')
    parser.add_argument('--output', type=Path, default=MAP / 'la-roads.json')
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        sensors = args.sensors or SOURCE
        if args.sensors is None and not SOURCE.exists():
            sensors = Path(folder) / SOURCE.name
            with urlopen(STATIONS_URL, timeout=30) as response:
                sensors.write_bytes(response.read())
        if args.sensors is None and sha256(sensors.read_bytes()).hexdigest() != STATIONS_SHA256:
            raise ValueError('The reference station file has changed')
        stations = read_stations(sensors)
        archive = args.roads
        if archive is None:
            archive = Path(folder) / 'roads.zip'
            with urlopen(TIGER_URL, timeout=90) as response:
                archive.write_bytes(response.read())
        ways, streets = read_roads(archive)
    routes = [corridor(key, stations[key], ways, streets) for key in CARRIAGEWAYS]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(routes, separators=(',', ':')) + '\n', encoding='utf-8')
    counts = [len(r['sensorIds']) for r in routes]
    pairs = sum(n * (n - 1) // 2 for n in counts)
    print(f'{len(routes)} directed corridors, {sum(counts)} sites, {pairs} ordered pairs')


if __name__ == '__main__':
    main()
