// Each road is ordered in the direction of travel. Use the very same vertex
// objects for both the selected route and the atlas, including at curved exits.
export function network(data) {
  const used = new Set();
  const roads = data.map(road => {
    const {path, stops, sensorIds} = road;
    const sensorGroups = road.sensorGroups || sensorIds.map(id => [id]);
    if (stops.length < 2 || [road.coords, sensorIds, sensorGroups].some(x => x.length !== stops.length))
      throw new Error('Incomplete road');
    let index = -1;
    const coords = road.coords.map(([x,y], i) => {
      do { index++; } while (index < path.length && (path[index][0] !== x || path[index][1] !== y));
      if (!path[index] || !sensorGroups[i].includes(sensorIds[i])) throw new Error('Unknown location');
      for (const id of sensorGroups[i]) {
        if (!Number.isInteger(id) || id < 0 || used.has(id)) throw new Error('Invalid station');
        used.add(id);
      }
      return path[index];
    });
    return {...road, coords, sensorGroups};
  });
  if (!used.size || Math.max(...used) !== used.size - 1) throw new Error('Missing station');
  return roads;
}

function distance([a,b], [x,y]) {
  const rad = Math.PI / 180;
  const h = Math.sin((b-y)*rad/2)**2 + Math.cos(b*rad)*Math.cos(y*rad)*Math.sin((a-x)*rad/2)**2;
  return 12742 * Math.asin(Math.sqrt(h));
}

export function trip(road, first=0, last=road.stops.length-1) {
  if (![first,last].every(Number.isInteger) || first < 0 || first >= last || last >= road.stops.length)
    throw new RangeError('Invalid endpoints');
  const cut = list => list.slice(first,last+1);
  const coords = cut(road.coords);
  const path = road.path.slice(road.path.indexOf(coords[0]),road.path.indexOf(coords.at(-1))+1);
  const km = [];
  let length = 0;
  for (let i=1; i<path.length; i++) {
    length += distance(path[i-1], path[i]);
    if (path[i] === coords[km.length+1]) {
      km.push(length);
      length = 0;
    }
  }
  if (km.length !== coords.length-1 || km.some(v => !(v > 0))) throw new Error('Invalid geometry');
  return {...road, stops:cut(road.stops), from:road.stops[first], to:road.stops[last],
    sensorIds:cut(road.sensorIds), sensorGroups:cut(road.sensorGroups), coords, path, km,
    distanceKm:km.reduce((a,b) => a+b, 0)};
}

export function clock(minutes) {
  const pad = num => String(num).padStart(2,'0');
  return pad(Math.floor(minutes/60)%24) + ':' + pad(minutes%60);
}

export const bands = {la:[25,40], marrakech:[18,28]};
export const colors = ['#e54d48','#f1a21c','#009676'];

export function outlook(roads, data) {
  const {city, sensorIds, speeds, time, day, unit, source} = data;
  const ids = roads.flatMap(r => r.sensorGroups.flat());
  const validDay = /^\d{4}-\d\d-\d\d$/.test(day) && Number.isFinite(Date.parse(day)) &&
    new Date(day).toISOString().slice(0,10) === day;
  if (!(validDay || (city === 'marrakech' && day === 'simulation')) ||
      !/^([01]\d|2[0-2]):[0-5][05]$/.test(time) || time < '00:55' ||
      !bands[city] || unit !== (city === 'la' ? 'mph' : 'km/h') || speeds.length !== 13 ||
      source !== (city === 'la' ? 'pems' : day === 'simulation' ? 'simulation' : 'import') ||
      ids.length !== sensorIds.length || new Set(sensorIds).size !== ids.length ||
      !ids.every(id => sensorIds.includes(id))) throw new Error('Wrong network');
  const [low,free] = bands[city];
  const color = v => colors[v < low ? 0 : v < free ? 1 : 2];
  const pairs = roads.flatMap(r => r.sensorGroups.filter(g => g.length > 1));
  const [hh,mm] = time.split(':').map(Number);
  return speeds.map((row,step) => {
    if (row.length !== sensorIds.length || row.some(v => !Number.isFinite(v) || v < 0 || v > (city === 'la' ? 90 : 150)))
      throw new Error('Invalid reading');
    const allSpeeds = [];
    sensorIds.forEach((id,i) => allSpeeds[id] = row[i]);
    for (const group of pairs) {
      const mean = group.reduce((sum,id) => sum + allSpeeds[id], 0)/group.length;
      for (const id of group) allSpeeds[id] = mean;
    }
    const minutes = hh*60 + mm + step*5;
    return {allSpeeds, allColors:allSpeeds.map(color), step, minutes, time:clock(minutes), unit};
  });
}

// Use the departure snapshot along the whole route. Half a link belongs to
// each end, as on the map. A stationary endpoint cannot give a finite ETA.
export function estimates(route, frames) {
  return frames.map(frame => {
    const speeds = route.sensorIds.map(id => frame.allSpeeds[id]);
    const colors = route.sensorIds.map(id => frame.allColors[id]);
    const factor = frame.unit === 'mph' ? 1.609344 : 1;
    const drive = route.km.reduce((sum,km,i) => sum + 30*km/factor*(1/speeds[i]+1/speeds[i+1]), 0);
    const duration = Number.isFinite(drive) && drive < 1440 ? Math.max(1, Math.round(drive)) : null;
    const arrival = duration ? clock(frame.minutes + duration) + (frame.minutes+duration >= 1440 ? ' +1 j' : '') : '–';
    return {...frame,speeds,colors,duration,arrival};
  });
}

export function recommend(slots, flex, objective='drive') {
  const score = slot => slot.duration + (objective === 'arrival' ? slot.step*5 : 0);
  const valid = slots.filter(s => s.step*5 <= flex && s.duration !== null);
  return valid.sort((a,b) => score(a)-score(b) || a.step-b.step)[0] || null;
}

// Only 12 same-day, local five-minute readings for exactly the selected sites.
// Strict numeric CSV avoids silently treating blanks as stationary vehicles.
export function parseReadings(text, sensorIds) {
  const lines = text.replace(/^\uFEFF/,'').trim().split(/\r?\n/);
  if (lines.length !== 13 || lines.shift() !== ['timestamp',...sensorIds].join(','))
    throw new Error('Utilisez les colonnes du modèle et 12 lignes de mesures.');
  let day, time, previous;
  const window = lines.map(line => {
    const [stamp,...row] = line.split(',');
    if (!/^\d{4}-\d\d-\d\dT([01]\d|2[0-2]):[0-5][05]$/.test(stamp) ||
        !Number.isFinite(Date.parse(stamp+'Z')) || new Date(stamp+'Z').toISOString().slice(0,16) !== stamp ||
        (previous !== undefined && (Date.parse(stamp+'Z')-previous !== 300000 || !stamp.startsWith(day+'T'))))
      throw new Error('Les heures doivent se suivre de 5 en 5 min sur une journée, jusqu’à 22:55.');
    [day,time] = stamp.split('T');
    previous = Date.parse(stamp+'Z');
    if (row.length !== sensorIds.length || row.some(v => !/^\d+(\.\d+)?$/.test(v) || +v > 150))
      throw new Error('Chaque point doit avoir une vitesse entre 0 et 150 km/h.');
    return row.map(Number);
  });
  return {day,time,sensorIds,window};
}

// Covered links use the matching traffic station. Elsewhere keep the same
// road-class baseline for every departure and show it separately on the map.
export function journey(route, frames) {
  if (!route.custom) return estimates(route,frames);
  return frames.map(frame => {
    const factor = frame.unit === 'mph' ? 1.609344 : 1;
    const speeds = route.sensorIds.map(id => frame.allSpeeds[id]);
    if (speeds.some(v => !Number.isFinite(v))) throw new Error('Missing forecast');
    let drive = 0;
    const routeColors = route.links.map(({id,km,speed}) => {
      const kmh = id === null ? speed : frame.allSpeeds[id]*factor;
      drive += 60*km/kmh;
      return id === null ? null : frame.allColors[id];
    });
    const duration = Number.isFinite(drive) && drive<1440 ? Math.max(1,Math.round(drive)) : null;
    const arrival = duration ? clock(frame.minutes+duration)+(frame.minutes+duration>=1440?' +1 j':'') : '–';
    return {...frame,routeColors,speeds,duration,arrival};
  });
}
