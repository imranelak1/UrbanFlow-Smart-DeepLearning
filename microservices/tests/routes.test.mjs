import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {segment} from '../gateway/src/main/resources/static/segments.mjs';

const read = file => readFileSync(new URL(file, import.meta.url), 'utf8');
const assets = '../gateway/src/main/resources/static/';
const routes = JSON.parse(read(assets + 'routes.json'));
const sensors = read('../demo/sensors.csv').trim().split(/\r?\n/).slice(1).map(line => {
  const [id, , , freeway, direction, latitude, longitude] = line.split(',');
  return {sensorId: +id, freeway: +freeway, direction, latitude: +latitude, longitude: +longitude};
});
const key = item => item.freeway + item.direction;
const inLA = ([x, y]) => x >= -118.54 && x <= -117.93 && y >= 33.73 && y <= 34.112;

test('each multi-station direction is covered exactly once in PeMS travel order', () => {
  const groups = new Map();
  for (const sensor of sensors) {
    if (!groups.has(key(sensor))) groups.set(key(sensor), []);
    groups.get(key(sensor)).push(sensor);
  }
  const covered = [...groups.keys()].filter(id => groups.get(id).length >= 2);
  assert.equal(covered.length, 6);
  assert.deepEqual(routes.map(key).sort(), covered.sort());
  for (const route of routes) {
    const progress = {E: s => s.longitude, W: s => -s.longitude, S: s => -s.latitude}[route.direction];
    const ordered = groups.get(key(route)).sort((a, b) => progress(a) - progress(b));
    assert.deepEqual(route.sensorIds, ordered.map(s => s.sensorId));
    assert.equal(route.stops.length, ordered.length);
    assert.equal(new Set(route.stops).size, ordered.length);
    assert.ok(route.stops.every(stop => typeof stop === 'string' && stop.trim()));
    assert.equal(route.from, route.stops[0]);
    assert.equal(route.to, route.stops.at(-1));
    assert.ok(route.path.length >= 2 && route.path.every(inLA));
  }
});

test('all 47 forward journeys retain bends, stop labels and traffic markers within 10 m', () => {
  let count = 0;
  for (const route of routes) {
    const full = segment(route, sensors);
    for (let first = 0; first < route.stops.length - 1; first++) {
      for (let last = first + 1; last < route.stops.length; last++) {
        const trip = segment(route, sensors, first, last);
        count++;
        assert.equal(trip.from, route.stops[first]);
        assert.equal(trip.to, route.stops[last]);
        assert.deepEqual(trip.stops, route.stops.slice(first, last + 1));
        assert.deepEqual(trip.sensorIds, route.sensorIds.slice(first, last + 1));
        assert.equal(trip.coords.length, last - first + 1);
        assert.equal(trip.path[0], trip.coords[0]);
        assert.equal(trip.path.at(-1), trip.coords.at(-1));
        const begin = full.path.indexOf(full.coords[first]);
        const end = full.path.indexOf(full.coords[last]);
        assert.deepEqual(trip.path, full.path.slice(begin, end + 1));
        let previous = -1;
        for (const [i, point] of trip.coords.entries()) {
          const position = trip.path.indexOf(point);
          assert.ok(position > previous);
          previous = position;
          const station = sensors.find(s => s.sensorId === trip.sensorIds[i]);
          const [x, y] = point;
          assert.ok(Math.hypot((x - station.longitude) * 92280, (y - station.latitude) * 110925) < 10);
        }
      }
    }
  }
  assert.equal(count, 47);
});

test('two interior stops on one straight edge project between the original vertices', () => {
  const route = {freeway: 10, direction: 'E', path: [[-118.3, 34], [-118.2, 34]],
    sensorIds: [0, 1], stops: ['A', 'B']};
  const markers = [-118.29, -118.25].map((longitude, sensorId) =>
    ({freeway: 10, direction: 'E', sensorId, longitude, latitude: 34.00004}));
  assert.deepEqual(segment(route, markers).path, [[-118.29, 34], [-118.25, 34]]);
});

test('rejects reversed, missing, wrong-direction and off-route stations', () => {
  const route = routes[0];
  for (const pair of [[0, 0], [1, 0], [-1, 1], [0, route.stops.length], [0.2, 2]]) {
    assert.throws(() => segment(route, sensors, ...pair), RangeError);
  }
  const selected = route.sensorIds.map(id => sensors.find(s => s.sensorId === id));
  assert.throws(() => segment(route, selected.slice(1)));
  assert.throws(() => segment(route, [...selected, selected[0]]));
  for (const change of [{direction: 'W'}, {freeway: 5}, {latitude: 34.08}]) {
    assert.throws(() => segment(route, [{...selected[0], ...change}, ...selected.slice(1)]));
  }
  assert.throws(() => segment({...route, path: [...route.path].reverse()}, sensors));
});

test('offline map layers are populated within the LA bounds', () => {
  const map = JSON.parse(read(assets + 'map/la.json'));
  for (const name of ['streets', 'arterials', 'freeways', 'parks', 'water']) {
    assert.ok(map[name].length > 0);
    assert.ok(map[name].every(line => line.length >= 2 && line.every(inLA)), name);
  }
});
