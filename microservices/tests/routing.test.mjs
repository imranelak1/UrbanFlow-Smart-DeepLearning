import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {gunzipSync} from 'node:zlib';
import {Coverage, DriveGraph, normalize} from '../gateway/src/main/resources/static/routing.mjs';
import {journey, network, outlook, recommend} from '../gateway/src/main/resources/static/planner.mjs';

const read = file => readFileSync(new URL('../gateway/src/main/resources/static/map/' + file, import.meta.url));
const near = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-7, actual + ' vs ' + expected);
const pin = (graph, coords) => graph.snap({coords});
const way = (path, speed = 30, directed = 0, name = 1, type = 'residential', ref = '') =>
  [name, speed, directed, path, ref, type];
const fixture = ways => new DriveGraph({
  // A 1 km square near the equator, with an isolated road north of it.
  nodes: [[0,0],[1,0],[1,1],[0,1],[0,2],[1,2]].map(p => p.map(n => n / 111.195)),
  names: ['', 'Boulevard de la Gare','Rue de la Liberté','Back Lane','North Street'],
  places: [['École du Nord',0,0,'École']], ways
});
const point = (x,y = 0) => [x / 111.195, y / 111.195];

test('A* charges partial edges and can travel along a single two-way edge in either direction', () => {
  const graph = fixture([way([0,1]), way([1,2], 14, 0, 2, 'service')]);
  const a = pin(graph, point(.15)), b = pin(graph, point(.75)), c = pin(graph, point(1,.4));
  near(graph.route(a,b).distanceKm, .6);
  near(graph.route(b,a).distanceKm, .6);
  const route = graph.route(b,c);
  near(route.distanceKm, .65);
  assert.deepEqual(route.path, [b.coords, graph.nodes[1], c.coords]);
  assert.deepEqual(route.links.map(l => l.speed), [30,14]);
  assert.throws(() => graph.route(a,pin(graph,point(.155))));
});

test('reverse travel on a one-way edge requires a legal detour, never a direct shortcut', () => {
  const graph = fixture([way([0,1],30,1), way([1,2,3,0],30,1,2)]);
  const a = pin(graph,point(.2)), b = pin(graph,point(.8));
  near(graph.route(a,b).distanceKm,.6);
  const reverse = graph.route(b,a);
  near(reverse.distanceKm,3.4);
  assert.deepEqual(reverse.path.slice(1,-1),[1,2,3,0].map(i => graph.nodes[i]));
  const isolated = fixture([way([0,1],30,1), way([4,5])]);
  assert.throws(() => isolated.route(pin(isolated,point(.8)), pin(isolated,point(.2))));
  assert.throws(() => isolated.route(pin(isolated,point(.2)), pin(isolated,point(.2,2))));
});

test('A* prefers a faster three-edge route over the direct slow road, without snapping pins to ramps', () => {
  const graph = fixture([way([0,1],14,0,1,'service'), way([0,3,2,1],92,1,2,'motorway','I 10'),
    way([4,5],46,1,3,'motorway_link')]);
  const route = graph.route(pin(graph,point(0)),pin(graph,point(1)));
  near(route.distanceKm,3);
  assert.deepEqual(route.links.map(l => l.speed),[92,92,92]);
  assert.throws(() => pin(graph,point(.5,1)));
  assert.throws(() => pin(graph,point(.5,2)));
});

test('search normalizes names, intersections and GPS coordinates and rejects distant pins', () => {
  const graph = fixture([way([0,1]), way([1,2],24,0,2)]);
  assert.equal(normalize('Av. de la LIBERTÉ'),normalize('Avenue de la Liberte'));
  assert.equal(graph.search('ecole du Nord')[0].name,'École du Nord');
  assert.equal(graph.search('bd de la gare')[0].name,'Boulevard de la Gare');
  for (const sep of [' / ',' & ']) {
    const [hit] = graph.search('gare' + sep + 'liberte');
    assert.equal(hit.kind,'Carrefour');
    assert.deepEqual(hit.coords,graph.nodes[1]);
  }
  assert.deepEqual(graph.search(' 34.05, -118.25 ')[0].coords,[-118.25,34.05]);
  for (const query of ['-90.1, 0', '0,181', '95,-225']) assert.deepEqual(graph.search(query),[]);
  assert.deepEqual(graph.search(''),[]);
  assert.throws(() => graph.snap(graph.search('34.05,-118.25')[0]));
  const incoming = fixture([way([0,1],30,1),way([2,1],30,1,2)]);
  assert.deepEqual(incoming.search('gare & liberte')[0].coords,incoming.nodes[1]);
});

test('coverage respects road direction, ref, ramp, proximity, crossing and corridor endpoints', () => {
  const path = [[0,0],[100,0],[200,0]];
  for (const freeway of [10,0]) {
    const coverage = new Coverage([{freeway, path, coords:path, sensorIds:[0,1,2]}], p => p);
    const match = (a,b,type = freeway ? 'motorway' : 'primary',ref = freeway ? 'I 10' : '') =>
      coverage.match(a,b,way([0,1],30,1,1,type,ref));
    assert.equal(match([0,0],[20,0]),0);
    assert.equal(match([70,0],[80,0]),1);
    assert.equal(match([181,0],[199,0]),2);
    assert.equal(match([100,0],[80,0]),null);
    assert.equal(match([100,-20],[100,20]),null);
    assert.equal(match([0,32],[20,32]),null);
    assert.equal(match([80,0],[100,0],'motorway_link'),null);
    assert.equal(match([80,0],[100,0],'service'),null);
    assert.equal(match([-10,0],[0,0]),null);
    assert.equal(match([200,0],[210,0]),null);
    if (freeway) assert.equal(match([0,0],[20,0],'motorway','I 110'),null);
  }
});

test('uncovered links use fixed km/h while PeMS speeds are converted from mph and zero is unavailable', () => {
  const route = {custom:true,sensorIds:[0],links:[
    {id:null,km:4,speed:24}, {id:0,km:16.09344,speed:92}
  ]};
  const frames = [60,30,0].map((v,step) => ({
    unit:'mph', step, minutes: 480 + step * 5, allSpeeds:[v], allColors:['green']
  }));
  const slots = journey(route,frames);
  assert.deepEqual(slots.map(s => s.duration),[20,30,null]);
  assert.deepEqual(slots[0].routeColors,[null,'green']);
  assert.equal(slots[1].arrival,'08:35');
  assert.throws(() => journey(route,[{...frames[0],allSpeeds:[]}]));
});

function checkRoute(graph, points, frames, minKm, maxKm, minCovered) {
  const [a,b] = points.map(p => graph.snap(typeof p === 'string' ? graph.search(p)[0] : {coords:p}));
  const route = graph.route(a,b);
  assert.ok(route.distanceKm > minKm && route.distanceKm < maxKm, String(route.distanceKm));
  assert.equal(route.path.length,route.links.length + 1);
  assert.deepEqual(route.path[0],a.coords);
  assert.deepEqual(route.path.at(-1),b.coords);
  assert.ok(route.links.every(l => l.km > 0 && l.speed > 0));
  near(route.distanceKm, route.links.reduce((sum,l) => sum+l.km,0));
  near(route.coveredKm, route.links.reduce((sum,l) => sum+(l.id===null?0:l.km),0));
  const slots = journey(route,frames);
  assert.deepEqual(route.sensorIds,[...new Set(route.links.map(l => l.id).filter(id => id !== null))]);
  for (const slot of slots) {
    assert.equal(slot.routeColors.length,route.links.length);
    const modelKph = (slot.step ? 50 : 10) * (slot.unit === 'mph' ? 1.609344 : 1);
    const hours = route.links.reduce((sum,l) => sum + l.km/(l.id === null ? l.speed : modelKph),0);
    assert.equal(slot.duration,Math.max(1,Math.round(hours * 60)));
    route.links.forEach((l,i) => assert.equal(slot.routeColors[i] === null, l.id === null));
  }
  if (minCovered) {
    assert.ok(route.coveredKm >= minCovered && route.coveredKm < route.distanceKm);
    assert.ok(slots[0].duration > slots[1].duration);
    assert.equal(recommend(slots,15,'drive'),slots[1]);
  } else {
    assert.equal(route.coveredKm,0);
    assert.deepEqual(route.sensorIds,[]);
    assert.ok(slots[0].routeColors.every(c => c === null));
    assert.ok(slots.every(s => s.duration === slots[0].duration));
    assert.equal(recommend(slots,15),slots[0]);
  }
}

for (const city of ['marrakech','la']) {
  test(city + ' offline graph routes independent pins and landmarks with and without traffic data', () => {
    const roads = network(JSON.parse(read(city + '-roads.json')));
    const graph = new DriveGraph(JSON.parse(gunzipSync(read(city + '-drive.json.gz'))),roads);
    const sensorIds = roads.flatMap(r => r.sensorGroups.flat());
    const la = city === 'la';
    // Controlled speed changes isolate coverage from the variation in the real replay.
    const frames = outlook(roads, {city, sensorIds, time:'07:30', day:la?'2012-06-19':'simulation',
      unit:la?'mph':'km/h', source:la?'pems':'simulation',
      speeds:Array.from({length:13},(_,i)=>sensorIds.map(()=>i?50:10))});
    if (la) {
      assert.ok(graph.search('Sunset Blvd').some(p=>p.name==='Sunset Boulevard'));
      checkRoute(graph,['Santa Monica Pier','Union Station'],frames,22,35,10);
      const crossTown = [[-118.4912,34.0128],[-118.2382,34.058]];
      checkRoute(graph,crossTown,frames,22,35,10);
      checkRoute(graph,[...crossTown].reverse(),frames,22,35,10);
      checkRoute(graph,[[-118.254,34.049],[-118.242,34.056]],frames,1,4,0);
    } else {
      assert.equal(graph.search('Gueliz')[0].name,'Guéliz');
      checkRoute(graph,['Guéliz','Mosquée Koutoubia'],frames,1,5,1);
      checkRoute(graph,['Gare de Marrakech','Place Jemaa el-Fna'],frames,1,5,1);
      checkRoute(graph,['Place Jemaa el-Fna','Palais de la Bahia'],frames,.6,3,0);
    }
  });
}
