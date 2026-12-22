import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {gunzipSync} from 'node:zlib';
import {network, trip, outlook, estimates, recommend, parseReadings, colors}
  from '../gateway/src/main/resources/static/planner.mjs';

const read = path => readFileSync(new URL(path, import.meta.url));
const map = name => JSON.parse(read('../gateway/src/main/resources/static/map/' + name + '.json'));
const la = network(map('la-roads'));
const marrakech = network(map('marrakech-roads'));

function response(city, roads, value = 30) {
  // Deliberately mix up columns. Speed lookups must use station IDs.
  const sensorIds = roads.flatMap(road => road.sensorGroups.flat()).reverse();
  return {city, sensorIds, time: '22:55', day: city === 'la' ? '2012-06-19' : 'simulation',
    unit: city === 'la' ? 'mph' : 'km/h', source: city === 'la' ? 'pems' : 'simulation',
    speeds: Array.from({length: 13}, () => sensorIds.map(() => value))};
}

// Independent local-plane distance accumulated along the road, including bends.
function cumulative(path) {
  const rad = Math.PI / 180;
  const result = [0];
  for (let i = 1; i < path.length; i++) {
    const [x, y] = path[i - 1], [u, v] = path[i];
    const east = (u - x) * Math.cos((y + v) * rad / 2);
    result.push(result[i - 1] + 6371 * rad * Math.hypot(east, v - y));
  }
  return result;
}

for (const [city, roads, count, stations, pairs] of [
  ['la', la, 18, 228, 1686], ['marrakech', marrakech, 9, 51, 132]
]) {
  test(city + ' replay dates, five-minute intervals and station columns match the map', () => {
    const days = city === 'la' ? map('la-days') : ['simulation'];
    if (city === 'la') assert.deepEqual(days, [19,20,21,22,25,26,27,28,29].map(d => '2012-06-' + d));
    const csv = gunzipSync(read('../traffic/src/main/resources/commute/' + city + '.csv.gz'));
    const [header, ...lines] = csv.toString().trim().split(/\r?\n/);
    const ids = roads.flatMap(road => road.sensorGroups.flat()).sort((a,b) => a - b);
    assert.equal(ids.length, stations);
    assert.equal(header, ['day','time',...ids].join(','));
    assert.equal(lines.length, days.length * 288);
    lines.forEach((line, i) => {
      const time = new Date(i * 300000).toISOString().slice(11,16);
      assert.ok(line.startsWith(days[Math.floor(i / 288)] + ',' + time + ','));
      assert.equal(line.split(',').length, stations + 2);
    });
  });

  test(city + ' validates geometry and constant-speed ETAs for all ' + pairs + ' forward trips', () => {
    assert.equal(roads.length, count);
    const frames = outlook(roads, response(city, roads));
    assert.deepEqual(frames.map(f => f.time),
      Array.from({length: 13}, (_, i) => new Date(Date.UTC(2000, 0, 1, 22, 55 + i * 5)).toISOString().slice(11,16)));
    const seen = new Set();
    for (const road of roads) {
      const lengths = cumulative(road.path);
      const positions = road.coords.map(p => road.path.indexOf(p));
      assert.equal(road.from, road.stops[0]);
      assert.equal(road.to, road.stops.at(-1));
      for (let start = 0; start < road.stops.length; start++) {
        for (let end = start + 1; end < road.stops.length; end++) {
          const route = trip(road, start, end);
          seen.add(route.sensorIds[0] + '-' + route.sensorIds.at(-1));
          assert.equal(route.from, road.stops[start]);
          assert.equal(route.to, road.stops[end]);
          assert.deepEqual(route.sensorIds, road.sensorIds.slice(start, end + 1));
          assert.deepEqual(route.sensorGroups, road.sensorGroups.slice(start, end + 1));
          assert.equal(route.path[0], road.coords[start]);
          assert.equal(route.path.at(-1), road.coords[end]);
          assert.equal(route.path.length, positions[end] - positions[start] + 1);
          const km = lengths[positions[end]] - lengths[positions[start]];
          assert.ok(km > 0 && Math.abs(route.distanceKm - km) < 0.001);
          assert.equal(route.km.length, end - start);
          const kph = city === 'la' ? 48.28032 : 30;
          const [slot] = estimates(route, [frames[0]]);
          assert.equal(slot.duration, Math.max(1, Math.round(60 * km / kph)));
        }
      }
    }
    assert.equal(seen.size, pairs);
  });
}

test('LA merges all 17 co-located pairs by ID before coloring and estimating', () => {
  const pairs = la.flatMap(road => road.sensorGroups.filter(group => group.length > 1));
  assert.equal(pairs.length, 17);
  const data = response('la', la, 25);
  for (const [a,b] of pairs) {
    data.speeds[0][data.sensorIds.indexOf(a)] = 10;
    data.speeds[0][data.sensorIds.indexOf(b)] = 70;
  }
  const [now, later] = outlook(la, data);
  for (const id of pairs.flat()) {
    assert.equal(now.allSpeeds[id], 40);
    assert.equal(now.allColors[id], colors[2]);
    assert.equal(later.allColors[id], colors[1]);
  }
  const road = la.find(r => r.sensorGroups.some(g => g.length > 1));
  const [slot] = estimates(trip(road), [now]);
  assert.deepEqual(slot.speeds, road.sensorGroups.map(g => g.length === 2 ? 40 : 25));
});

test('departure snapshots weight each half-link by its endpoint speed and roll arrival over midnight', () => {
  const route = {km: [6, 12], sensorIds: [2, 0, 1]};
  const frame = {minutes: 1435, unit: 'km/h', allSpeeds: [30, 60, 15], allColors: []};
  const [slot] = estimates(route, [frame]);
  // First link takes 12 + 6 min, second 12 + 6 min.
  assert.equal(slot.duration, 36);
  assert.equal(slot.arrival, '00:31 +1 j');
});

test('minimizing drive time and earliest arrival honor waiting limits and prefer earlier ties', () => {
  const options = [20, 15, 11, 11, 2].map((duration,step) => ({duration,step}));
  assert.equal(recommend(options, 15, 'drive'), options[2]);
  assert.equal(recommend(options, 15, 'arrival'), options[0]);
  assert.equal(recommend(options, 30), options[4]);
  assert.equal(recommend([{step: 0, duration: 26}, ...options.slice(1)], 15, 'arrival'), options[1]);
});

test('zero speeds make the ETA unavailable without disabling later departures', () => {
  const route = trip(marrakech[0], 1, 3);
  const data = response('marrakech', [route], 0);
  data.speeds[4] = [18, 28, 17];
  const slots = estimates(route, outlook([route], {...data, source: 'import', day: '2024-02-29'}));
  assert.equal(slots[0].duration, null);
  assert.equal(slots[0].arrival, '–');
  assert.equal(recommend(slots, 15), null);
  assert.equal(recommend(slots, 30, 'arrival'), slots[4]);
  assert.deepEqual(slots[4].colors, [colors[0], colors[2], colors[1]]);
});

test('malformed networks, reversed endpoints and partial or invalid readings fail closed', () => {
  assert.throws(() => network(map('la-roads').slice(1)));
  assert.throws(() => network([...la, la[0]]));
  for (const args of [[3, 1], [0,0], [-1,1], [1,100], [0,1.5]]) {
    assert.throws(() => trip(la[0], ...args), RangeError);
  }
  const data = response('la', la);
  for (const change of [{unit:'km/h'}, {source:'simulation'}, {speeds:data.speeds.slice(1)},
    {day:'2012-06-31'}, {day:'simulation'}, {time:'00:50'}, {time:'22:54'}, {time:'23:00'},
    {sensorIds:data.sensorIds.slice(1)}, {sensorIds:data.sensorIds.map(() => 0)}]) {
    assert.throws(() => outlook(la, {...data, ...change}));
  }
  for (const v of [null, NaN, Infinity, -1, 91, '30']) {
    data.speeds[12][1] = v;
    assert.throws(() => outlook(la, data));
  }
  data.speeds[12].splice(1,1);
  assert.throws(() => outlook(la, data));
});

const ids = marrakech[0].sensorIds.slice(2, 4);
function csv(hour = '00') {
  const rows = Array.from({length:12}, (_, i) =>
    '2024-02-29T' + hour + ':' + String(i * 5).padStart(2, '0') + ',0,150.0');
  return ['timestamp,' + ids.join(','), ...rows].join('\n');
}

test('CSV accepts local leap day, both time boundaries, zero, decimals, BOM and CRLF', () => {
  for (const hour of ['00','22']) {
    const parsed = parseReadings('\uFEFF' + csv(hour).replaceAll('\n','\r\n') + '\r\n', ids);
    assert.deepEqual(parsed, {day:'2024-02-29', time:hour + ':55', sensorIds:ids,
      window:Array.from({length:12}, () => [0,150])});
  }
});

test('CSV rejects rollover dates, timezone suffixes, irregular slots and incomplete fields', () => {
  const valid = csv();
  // Epoch zero is a valid timestamp. Duplicating it must still trip the spacing check.
  const epoch = valid.replaceAll('2024-02-29','1970-01-01').split('\n');
  epoch.splice(1, 0, epoch[1]);
  epoch.pop();
  for (const invalid of [
    csv('23'), valid.replaceAll('2024-', '2023-'), valid.replaceAll('02-29', '04-31'),
    valid.replace('00:05','00:05:00'), valid.replace('00:05','00:05Z'),
    valid.replace('00:05','00:04'), valid.replace('00:05','00:00'), valid.replace('00:55','01:00'),
    epoch.join('\n'),
    valid.replace('02-29T00:05','03-01T00:05'), valid.replace(ids.join(','), [...ids].reverse().join(',')),
    valid.slice(0, valid.lastIndexOf('\n')), valid + '\n' + valid.split('\n').at(-1),
    ...['', ' ', 'NaN', '1e2', '-1', '150.1', '3,4'].map(value => valid.replace('150.0',value))
  ]) assert.throws(() => parseReadings(invalid, ids));
});
