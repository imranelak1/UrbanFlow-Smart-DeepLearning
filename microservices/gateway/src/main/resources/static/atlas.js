// Both offline maps and their route paths use [longitude, latitude].
const LA_BOUNDS = [-118.54, 33.73, -117.93, 34.112];
const clamp = (n, min, max) => Math.max(min, Math.min(max, n));
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const traffic = speed => speed < 25 ? '#e54d48' : speed < 40 ? '#f1a21c' : '#009676';
const unmeasured = '#2273C5';
const face = '"DM Sans", system-ui, sans-serif';

// Local label anchors, including representative places in the 2025 Gazetteer.
const laDistricts = [
  ['Los Angeles', -118.248, 34.050], ['Long Beach', -118.168, 33.781],
  ['Santa Monica', -118.487, 34.019], ['Torrance', -118.357, 33.83],
  ['Whittier', -118.02, 33.967], ['El Monte', -118.029, 34.075],
  ['Downey', -118.133, 33.946], ['Compton', -118.227, 33.894],
  ['Redondo Beach', -118.401, 33.85], ['Carson', -118.25, 33.84],
  ['Norwalk', -118.083, 33.908], ['Lakewood', -118.122, 33.847],
  ['Inglewood', -118.344, 33.956], ['East Los Angeles', -118.161, 34.027],
  ['Marina del Rey', -118.451, 33.976], ['Gardena', -118.308, 33.894],
  ['South Gate', -118.193, 33.944], ['Buena Park', -118.007, 33.857],
  ['Koreatown', -118.301, 34.059], ['Boyle Heights', -118.201, 34.042],
  ['Monterey Park', -118.124, 34.06], ['Vernon', -118.213, 34.004],
  ['Montebello', -118.111, 34.015], ['Commerce', -118.16, 34.002],
  ['South Park', -118.268, 34.009], ['West Adams', -118.347, 34.03],
  ['Pico-Union', -118.284, 34.045], ['Jefferson Park', -118.316, 34.025],
  ['University Park', -118.282, 34.025], ['Westlake', -118.272, 34.059],
  ['Arts District', -118.232, 34.04], ['Lincoln Heights', -118.209, 34.072],
  ['Echo Park', -118.257, 34.079], ['Silver Lake', -118.271, 34.095],
  ['Hollywood', -118.329, 34.1], ['Mid-City', -118.351, 34.048],
  ['Huntington Park', -118.225, 33.98], ['Bell', -118.188, 33.978],
  ['Maywood', -118.186, 33.986], ['Alhambra', -118.126, 34.091],
  ['Florence', -118.245, 33.974], ['Manhattan Beach', -118.416, 33.887],
  ['Lynwood', -118.202, 33.924], ['La Mirada', -118.009, 33.902],
  ['West Carson', -118.294, 33.823], ['El Segundo', -118.425, 33.91],
  ['Hawthorne', -118.348, 33.915], ['Bellflower', -118.127, 33.888],
  ['Cerritos', -118.069, 33.868], ['Signal Hill', -118.17, 33.803],
  ['Paramount', -118.167, 33.899], ['Cypress', -118.038, 33.818],
  ['Rosemead', -118.083, 34.069], ['Pico Rivera', -118.089, 33.99],
  ['Hacienda Heights', -117.973, 33.996], ['Santa Fe Springs', -118.063, 33.934],
  ['South El Monte', -118.048, 34.05], ['Bell Gardens', -118.154, 33.964],
  ['Westminster', -117.994, 33.752], ['West Hollywood', -118.372, 34.088],
  ['Leimert Park', -118.33, 34.01], ['Historic South Central', -118.261, 34.021],
  ['Adams-Normandie', -118.3, 34.031], ['Harvard Heights', -118.305, 34.044],
  ['Exposition Park', -118.292, 34.015], ['Chinatown', -118.239, 34.062],
  ['City Terrace', -118.182, 34.051], ['Belvedere', -118.183, 34.041],
  ['Beverly Hills', -118.4, 34.073], ['Culver City', -118.395, 34.023],
  ['Westwood', -118.444, 34.063], ['Mar Vista', -118.432, 34.004]
];

// Label anchors on the 2025 Census road centerlines.
const laShields = [
  [110, -118.2809, 34.0157], [10, -118.3355, 34.0351], [5, -118.2171, 34.0429],
  [710, -118.1646, 34.0521], [10, -118.1905, 34.0552], [5, -118.1855, 34.0203],
  [10, -118.259, 34.0305], [710, -118.1726, 34.0067], [10, -118.1222, 34.0715],
  [5, -118.1457, 33.9962], [110, -118.2809, 33.9678], [405, -118.3819, 33.9739],
  [10, -118.2996, 34.0372], [5, -118.2311, 34.085], [10, -118.3829, 34.0357],
  [405, -118.429, 34.0253], [10, -118.4677, 34.0248], [110, -118.2867, 33.9016],
  [105, -118.3367, 33.9253], [105, -118.2323, 33.9279], [710, -118.1923, 33.8797],
  [91, -118.1167, 33.8762], [91, -118.2556, 33.8736], [60, -118.1243, 34.0331],
  [605, -118.0599, 34.0074], [605, -118.1046, 33.9149], [605, -118.0927, 33.8467],
  [405, -118.3262, 33.8644], [405, -118.2341, 33.8257], [405, -118.1344, 33.8028],
  [60, -118.0217, 34.0313], [5, -118.0531, 33.8973], [5, -118.1005, 33.9472],
  [110, -118.287, 33.7978], [405, -118.3685, 33.9459], [710, -118.2076, 33.7788]
];

function trace(path, points) {
  path.moveTo(...points[0]);
  for (let i = 1; i < points.length; i++) path.lineTo(...points[i]);
}

// Split the displayed line midway between successive stations along the road.
// This interpolation affects only the drawing, never the prediction or advice.
function segmentRoute(route, project) {
  const line = route.path.map(project);
  // Both route files include a vertex for every stop. JSON reloads can
  // lose reference equality, so match coordinate values in driving order.
  const lengths = [0];
  for (let i = 1; i < line.length; i++) {
    lengths.push(lengths[i - 1] + distance(line[i - 1], line[i]));
  }
  let k = -1;
  const indices = route.coords.map(([x, y]) => {
    do { k++; } while (k < line.length && (route.path[k][0] !== x || route.path[k][1] !== y));
    if (k >= line.length) throw new Error('Missing road vertex');
    return k;
  });
  const stops = indices.map(i => line[i]);
  const positions = indices.map(i => lengths[i]);
  let j = 1, section = [line[0]];
  const sections = [];
  for (let i = 1; i < positions.length; i++) {
    const mid = (positions[i - 1] + positions[i]) / 2;
    while (lengths[j] < mid) section.push(line[j++]);
    const t = (mid - lengths[j - 1]) / (lengths[j] - lengths[j - 1]);
    const cut = line[j - 1].map((v, axis) => v + t * (line[j][axis] - v));
    sections.push([...section, cut]);
    section = [cut];
  }
  sections.push([...section, ...line.slice(j)]);
  return {source: route, line, stops, indices, sections, from: route.from, to: route.to};
}

export function createAtlas(geometry, options = {}) {
  const [w, s, e, n] = options.bounds ?? geometry.bounds ?? LA_BOUNDS;
  const la = w < -100;
  const [lon0, lat0, dx, dy] = la ? [-118.25, 34.025, 92280, 110925] : [-8, 31.63, 94880, 110880];
  const project = ([lon, lat]) => [(lon - lon0) * dx, (lat0 - lat) * dy];
  const [west, north] = project([w, n]);
  const [east, south] = project([e, s]);
  // Include the city around the instrumented roads (coast, airport and
  // neighbourhoods) without fitting the mostly empty outer map margins.
  const cityExtent = (la ? [[-118.505, 34.085], [-117.991, 33.77]] :
                          [[-8.067, 31.68], [-7.946, 31.58]]).map(project);
  const unit = options.unit ?? (la ? 'mph' : 'km/h');
  const districts = options.districts ?? geometry.districts ?? (la ? laDistricts : []);
  let landmarks = geometry.pois ?? [];
  const shields = la ? laShields : [];
  const cleanup = new AbortController();
  const {signal} = cleanup;
  const area = document.getElementById('map-area');
  const base = document.getElementById('base-layer').getContext('2d');
  const ctx = document.getElementById('route-layer').getContext('2d');
  const planner = document.getElementById('planner');
  const overlays = ['.controls', '.replay', '#timeline', '#network-key', '#pin-hint']
    .map(selector => document.querySelector(selector)).filter(Boolean);
  const layers = {};
  for (const name of ['parks', 'water', 'arterials', 'freeways']) {
    const layer = new Path2D();
    for (const path of geometry[name] ?? []) trace(layer, path.map(project));
    layers[name] = layer;
  }
  // A street belongs to the tile containing its first vertex. Retain each
  // tile's actual extent for culling without clipping long streets at seams.
  const tiles = new Map();
  for (const path of geometry.streets) {
    const points = path.map(project);
    const key = Math.floor(points[0][0] / 2400) + ',' + Math.floor(points[0][1] / 2400);
    let tile = tiles.get(key);
    if (!tile) {
      tile = {path: new Path2D(), l: Infinity, t: Infinity, r: -Infinity, b: -Infinity};
      tiles.set(key, tile);
    }
    for (const [x, y] of points) {
      tile.l = Math.min(tile.l, x); tile.r = Math.max(tile.r, x);
      tile.t = Math.min(tile.t, y); tile.b = Math.max(tile.b, y);
    }
    trace(tile.path, points);
  }

  let width, height, left, mobile, bottom, ratio, minimum;
  let scale, offsetX, offsetY, route, slot, frame;
  let network = [], onPick, whole = true, hitLines = [];
  let picker, pins = [];
  const screen = ([x, y]) => [x * scale + offsetX, y * scale + offsetY];
  const coordinates = ([x, y]) => [lon0 + (x - offsetX) / (scale * dx), lat0 - (y - offsetY) / (scale * dy)];
  const background = '#e6eae5';

  // Blend the edges of the finite offline dataset into the background.
  // The traffic overlay is separate so even outlying lanes stay legible.
  function fadeEdges() {
    const [l, t] = screen([west, north]), [r, b] = screen([east, south]);
    const fade = Math.min(80, (r - l) * .1, (b - t) * .1);
    base.setTransform(ratio, 0, 0, ratio, 0, 0);
    function blend(x, y, dx, dy) {
      const gradient = base.createLinearGradient(x, y, x + dx, y + dy);
      gradient.addColorStop(0, background);
      gradient.addColorStop(1, background + '00');
      base.fillStyle = gradient;
      const padX = Math.sign(dx) * 10, padY = Math.sign(dy) * 10;
      base.fillRect(x - padX, y - padY, dx ? dx + padX : width, dy ? dy + padY : height);
    }
    if (l > -fade) blend(l, 0, fade, 0);
    if (r < width + fade) blend(r, 0, -fade, 0);
    if (t > -fade) blend(0, t, 0, fade);
    if (b < height + fade) blend(0, b, 0, -fade);
  }

  function drawMap() {
    frame = null;
    base.setTransform(ratio, 0, 0, ratio, 0, 0);
    base.fillStyle = background;
    base.fillRect(0, 0, width, height);
    base.translate(offsetX, offsetY);
    base.scale(scale, scale);
    base.lineCap = base.lineJoin = 'round';
    const stroke = (layer, color, size) => {
      base.lineWidth = size / scale;
      base.strokeStyle = color;
      base.stroke(layer);
    };
    const weight = clamp(Math.sqrt(scale / 0.09), 0.38, 2.35);
    base.fillStyle = '#c1dfbb';
    base.fill(layers.parks, 'evenodd');
    base.fillStyle = '#acd9eb';
    base.fill(layers.water, 'evenodd');
    stroke(layers.water, '#acd9eb', 1.6);
    if (scale > .011) {
      for (const tile of tiles.values()) {
        if (tile.l * scale + offsetX > width || tile.r * scale + offsetX < 0 ||
            tile.t * scale + offsetY > height || tile.b * scale + offsetY < 0) continue;
        stroke(tile.path, '#ffffff', 1.65 * weight);
      }
    }
    stroke(layers.arterials, '#fff', 3.8 * weight);
    stroke(layers.freeways, '#c4c9c3', 6.8 * weight);
    stroke(layers.freeways, '#fffdf4', 5.1 * weight);
    fadeEdges();
    drawRoute();
  }

  function drawNetwork() {
    // At city scale opposing lanes project onto much the same pixels.
    // Nudge each rightward in the direction of travel, for both drawing and picking.
    const stroke = whole ? (mobile ? 2.4 : 3.6) : clamp(3 + 12 * scale, 3, 5);
    const shift = Math.max(0, (stroke + 1 - (la ? 20 : 4) * scale) / 2);
    const rightLane = (p, i, line) => {
      const [x, y] = screen(p);
      if (!shift) return [x, y];
      const before = line[Math.max(i - 1, 0)], after = line[Math.min(i + 1, line.length - 1)];
      const f = shift / (distance(before, after) || 1);
      return [x - f * (after[1] - before[1]), y + f * (after[0] - before[0])];
    };
    hitLines = network.map(road => ({road, line: road.line.map(rightLane)}));
    ctx.save();
    ctx.beginPath();
    for (const {line} of hitLines) trace(ctx, line);
    ctx.lineWidth = stroke + 2.6;
    ctx.strokeStyle = '#fffe';
    ctx.stroke();
    ctx.lineWidth = stroke;
    ctx.globalAlpha = whole ? 1 : .77;
    for (const road of network) {
      road.sections.forEach((section, i) => {
        ctx.beginPath();
        trace(ctx, section.map(rightLane));
        const id = road.source.sensorIds[i];
        const speed = slot?.allSpeeds?.[id];
        ctx.strokeStyle = slot?.allColors?.[id] ?? (la && Number.isFinite(speed) ? traffic(speed) : '#94a6a3');
        ctx.stroke();
      });
    }
    ctx.restore();
  }

  function drawRoute() {
    if (!width || frame || signal.aborted) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    ctx.lineCap = ctx.lineJoin = 'round';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    drawNetwork();

    // Reserve control space, labels, and samples along the chosen road.
    const a = area.getBoundingClientRect();
    const occupied = overlays.map(element => {
      const r = element.getBoundingClientRect();
      return [r.left - a.left, r.top - a.top, r.right - a.left, r.bottom - a.top];
    });
    function place(x, y, w, h, gap = 5) {
      const l = x - w / 2, r = x + w / 2, t = y - h / 2, b = y + h / 2;
      if (l < left || r > width - 4 || t < 5 || b > bottom ||
          occupied.some(box => box[0] < r + gap && box[2] > l - gap &&
                               box[1] < b + gap && box[3] > t - gap)) return false;
      occupied.push([l, t, r, b]);
      return true;
    }
    function shadow() {
      ctx.shadowColor = '#12372d48';
      ctx.shadowBlur = ratio * 7;
      ctx.shadowOffsetY = ratio * 2;
    }
    function disk(x, y, radius, color) {
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, 2 * Math.PI);
      ctx.fillStyle = color;
      ctx.fill();
    }
    function tag(point, text, kind) {
      const [x, y] = point;
      const speed = kind === 'speed';
      if (x < left || x > width || y < 0 || y > bottom) return;
      const compact = width - left < 530;
      ctx.font = '700 ' + (speed || compact ? 12 : mobile ? 13 : 14) + 'px ' + face;
      const rows = [text];
      if (!speed && compact && ctx.measureText(text).width > 115) {
        const split = text.lastIndexOf(' ', Math.ceil(text.length / 2) + 3);
        if (split > 0) rows.splice(0, 1, text.slice(0, split), text.slice(split + 1));
      }
      const h = speed ? 25 : (compact ? 28 : mobile ? 30 : 34) + 13 * (rows.length - 1);
      const w = Math.ceil(Math.max(...rows.map(row => ctx.measureText(row).width))) +
                (speed || compact ? 16 : 24);
      const cx = clamp(x, left + w / 2 + 6, width - w / 2 - 8);
      const offsets = kind === 'end' ? [39, -68, 58, -88, 78, -105, 98, -125] :
        speed ? [33, -33] : [-39, 39, -56, 56, -75, 75, -95, 95];
      const candidates = offsets.map(d => [cx, y + d]);
      if (!speed) {
        // Stagger tags at the right edge to clear the zoom controls.
        const inset = Math.min(cx, occupied[0][0] - w / 2 - 10);
        candidates.push([x + w / 2 + 27, y], [x - w / 2 - 27, y],
                        ...offsets.map(d => [inset, y + d]));
        for (const d of [44, -44, 72, -72]) {
          const shifted = clamp(cx + d, left + w / 2 + 6, width - w / 2 - 8);
          candidates.push(...offsets.map(dy => [shifted, y + dy]));
        }
        if (compact) {
          if (kind === 'end') {
            // Allow a label beside the head of the pin on narrow screens.
            candidates.push([x + w / 2 + 25, y - 24], [x - w / 2 - 25, y - 24]);
          }
          // On short mobile viewports the replay and controls can leave only a
          // narrow gap beside the marker. Try positions flush with those edges.
          const aboveTimeline = Math.min(bottom, occupied[2][1] || bottom) - h / 2 - 7;
          for (const tx of [cx, left + w / 2 + 6, occupied[0][0] - w / 2 - 7]) {
            for (const ty of [y, y + 33, y - 33, occupied[1][3] + h / 2 + 7, aboveTimeline]) {
              if (distance(point, [tx, ty]) < 140) candidates.push([tx, ty]);
            }
          }
          candidates.sort((a, b) => distance(point, a) - distance(point, b));
        }
      }
      for (const [tx, ty] of candidates) {
        if (ty + h / 2 > bottom || !place(tx, ty, w, h)) continue;
        ctx.save();
        ctx.beginPath();
        ctx.roundRect(tx - w / 2, ty - h / 2, w, h, speed ? 13 : 9);
        ctx.fillStyle = 'white';
        shadow();
        ctx.fill();
        ctx.restore();
        ctx.fillStyle = speed ? '#425858' : '#142f35';
        rows.forEach((row, i) => ctx.fillText(row, tx, ty + 1 + (i - (rows.length - 1)/2) * 13));
        return;
      }
    }

    function drawPins(markers) {
      for (const {point: [x, y], kind, color} of markers) {
        ctx.save();
        shadow();
        if (kind === 'start') {
          occupied.push([x - 14, y - 14, x + 14, y + 14]);
          disk(x, y, 14, '#fff');
          ctx.shadowColor = 'transparent';
          disk(x, y, 12, '#007967');
          disk(x, y, 9, '#fff');
          if (color) disk(x, y, 6, color);
        } else {
          occupied.push([x - 17, y - 41, x + 17, y + 5]);
          ctx.translate(x, y);
          ctx.beginPath();
          ctx.moveTo(0, 2);
          ctx.bezierCurveTo(-5, -4, -16, -14, -16, -24);
          ctx.arc(0, -24, 16, Math.PI, 2 * Math.PI);
          ctx.bezierCurveTo(16, -14, 5, -4, 0, 2);
          ctx.lineWidth = 3;
          ctx.strokeStyle = '#fff';
          ctx.stroke();
          ctx.shadowColor = 'transparent';
          ctx.fillStyle = '#113d39';
          ctx.fill();
          disk(0, -24, 8, '#fff');
          if (color) disk(0, -24, 5.4, color);
        }
        ctx.restore();
      }
      for (const {point, name, kind} of markers) tag(point, name, kind);
    }

    if (route && !whole) {
      const line = route.line.map(screen);
      const first = line[0], last = line.at(-1);
      // Sample long straight edges too so labels cannot hide a crossing.
      for (let i = 1; i < line.length; i++) {
        const [x, y] = line[i - 1], [u, v] = line[i];
        if (Math.max(x, u) < left || Math.min(x, u) > width ||
            Math.max(y, v) < 0 || Math.min(y, v) > bottom) continue;
        const count = Math.ceil(distance(line[i - 1], line[i]) / 16);
        for (let j = 0; j < count; j++) {
          const px = x + (u - x) * j / count, py = y + (v - y) * j / count;
          if (px >= left && px <= width && py >= 0 && py <= bottom)
            occupied.push([px - 8, py - 8, px + 8, py + 8]);
        }
      }

      ctx.save();
      ctx.beginPath();
      trace(ctx, line);
      ctx.lineWidth = 15;
      ctx.strokeStyle = '#fff';
      shadow();
      ctx.stroke();
      ctx.restore();
      ctx.lineWidth = 9;
      const color = route.custom
        ? i => slot?.routeColors?.[i] ?? unmeasured
        : i => slot?.colors?.[i] ?? (la && Number.isFinite(slot?.speeds?.[i]) ? traffic(slot.speeds[i]) : '#658381');
      if (route.custom) {
        // A computed route may have hundreds of edges with no traffic data.
        // Stroke runs together, preserving the exact boundary of each change.
        for (let start = 0; start < line.length - 1;) {
          let end = start + 1;
          const paint = color(start);
          while (end < line.length - 1 && color(end) === paint) end++;
          ctx.beginPath();
          trace(ctx, line.slice(start, end + 1));
          ctx.strokeStyle = paint;
          ctx.stroke();
          start = end;
        }
      } else {
        route.sections.forEach((section, i) => {
          ctx.beginPath();
          trace(ctx, section.map(screen));
          ctx.strokeStyle = color(i);
          ctx.stroke();
        });
      }
      drawPins([
        {point: first, kind: 'start', name: route.from, color: color(0)},
        {point: last, kind: 'end', name: route.to, color: color(route.custom ? line.length - 2 : route.stops.length - 1)}
      ]);
      if (!route.custom && slot?.speeds) {
        const shown = [first, last];
        route.stops.slice(1, -1).forEach((stop, i) => {
          const p = screen(stop);
          if (p[0] < left || p[0] > width || p[1] < 0 || p[1] > bottom ||
              shown.some(q => distance(p, q) < (mobile ? 85 : 155))) return;
          shown.push(p);
          disk(...p, 2.6, '#fff');
          tag(p, Math.round(slot.speeds[i + 1]) + ' ' + unit, 'speed');
        });
      }
    } else if (pins.length) {
      drawPins(pins.map(pin => ({...pin, point: screen(pin.point)})));
    }
    // Keep background text off traffic and away from the action controls.
    for (const {line} of hitLines) {
      let last;
      for (const point of line) {
        const [x, y] = point;
        if (x < left || x > width || y < 0 || y > bottom || (last && distance(last, point) < 12)) continue;
        occupied.push([x - 3, y - 3, x + 3, y + 3]);
        last = point;
      }
    }
    for (const [name, lon, lat] of districts) {
      const [originX, y] = screen(project([lon, lat]));
      const primary = name === 'Los Angeles' || name === 'Marrakech';
      const size = primary ? mobile || whole ? 17 : 24 : mobile || whole ? 11 : 13;
      ctx.font = (primary ? 700 : 650) + ' ' + size + 'px ' + face;
      const text = primary ? name : name.toUpperCase();
      const w = ctx.measureText(text).width + 8;
      const x = primary ? clamp(originX, left + w / 2 + 5, width - w / 2 - 5) : originX;
      if (Math.abs(x - originX) > 28) continue;
      const offsets = primary ? [[0,0], [0,-20], [0,20], [0,-40], [0,40],
        [32,-28], [-32,-28], [32,28], [-32,28], [0,-60], [0,60],
        [65,-50], [65,50], [-65,-50], [-65,50]] : [[0,0], [0,-14], [0,14]];
      const offset = offsets.find(([dx, dy]) => place(x + dx, y + dy, w, size + 6, whole ? 6 : 9));
      if (!offset) continue;
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#ffffffe6';
      ctx.strokeText(text, x + offset[0], y + offset[1]);
      ctx.fillStyle = primary ? '#586762' : '#788681';
      ctx.fillText(text, x + offset[0], y + offset[1]);
    }
    const placed = new Map();
    for (const [number, lon, lat] of shields) {
      const [x, y] = screen(project([lon, lat]));
      if (placed.has(number) && distance([x, y], placed.get(number)) < 260) continue;
      const offset = [[0,0], [0,-26], [0,26], [-26,0], [26,0]]
        .find(([dx, dy]) => place(x + dx, y + dy, 28, 23, 7));
      if (!offset) continue;
      placed.set(number, [x, y]);
      ctx.save();
      ctx.translate(x + offset[0], y + offset[1]);
      ctx.scale(mobile ? .86 : 1, mobile ? .86 : 1);
      const state = number === 60 || number === 91;
      ctx.beginPath();
      ctx.moveTo(-11, -11);
      ctx.quadraticCurveTo(0, -8, 11, -11);
      ctx.quadraticCurveTo(17, 5, 0, 12);
      ctx.quadraticCurveTo(-17, 5, -11, -11);
      ctx.lineWidth = 3;
      ctx.strokeStyle = 'white';
      ctx.stroke();
      ctx.fillStyle = state ? '#508078' : '#5279a4';
      ctx.fill();
      ctx.clip();
      if (!state) {
        ctx.fillStyle = '#c66c69';
        ctx.fillRect(-13, -12, 26, 6);
      }
      ctx.fillStyle = 'white';
      ctx.font = '750 10px ' + face;
      ctx.fillText(number, 0, 1.5);
      ctx.restore();
    }
    if (landmarks.length) {
      // The directory is ordered by prominence. At city scale show just a
      // few anchors, then allow more neighbourhood detail as the view narrows.
      const limit = scale < (la ? .03 : .065) ? (mobile ? 4 : 10) : scale < .11 ? 48 : landmarks.length;
      const maxLabels = Math.ceil((width - left) * bottom / 24000);
      let shown = 0;
      ctx.font = '600 12px ' + face;
      for (let i = 0; i < Math.min(limit, landmarks.length) && shown < maxLabels; i++) {
        const [name, lon, lat, type] = landmarks[i];
        const [x, y] = screen(project([lon, lat]));
        if (x < left || x > width || y < 0 || y > bottom) continue;
        const text = name.includes('LAX') ? 'LAX' :
          !la && type === 'Aéroport' && scale < .065 ? 'Aéroport' : name;
        const w = ctx.measureText(text).width + 12;
        const offset = [[0,-10], [0,10], [-w/2,0], [w/2,0], [-w*.42,-10], [w*.42,-10]].find(([dx, dy]) =>
          place(x + dx, y + dy, w + (dy ? 0 : 12), dy ? 31 : 21, mobile ? 5 : 9));
        if (!offset) continue;
        shown++;
        const tx = x + offset[0] + (offset[1] ? 0 : Math.sign(offset[0]) * 7);
        const ty = y + offset[1] * 1.4;
        disk(x, y, 4.2, '#fff');
        disk(x, y, 2.7, '#906f4b');
        ctx.lineWidth = 3;
        ctx.strokeStyle = '#fffffff0';
        ctx.strokeText(text, tx, ty);
        ctx.fillStyle = '#866742';
        ctx.fillText(text, tx, ty);
      }
    }
  }

  function center() {
    return [(left + width - (mobile ? 40 : 28)) / 2, (bottom + (mobile ? 48 : 36)) / 2];
  }
  function layout() {
    // Keep the available map tall when the planner is still awaiting a trip.
    const timeline = route && route.coveredKm !== 0;
    bottom = height - (timeline ? mobile ? 120 : 162 : 74);
  }
  function move(x, y, zoom = scale) {
    if (signal.aborted) return;
    scale = clamp(zoom, minimum, 9);
    // Constrain the centre, rather than the canvas edges. This allows even
    // edge-of-map roads to stay entirely within the unobstructed view.
    const [cx, cy] = center();
    offsetX = clamp(x, cx - east * scale, cx - west * scale);
    offsetY = clamp(y, cy - south * scale, cy - north * scale);
    frame ??= requestAnimationFrame(drawMap);
  }
  function fit() {
    layout();
    const [cx, cy] = center();
    let points = route?.line ?? pins.map(pin => pin.point);
    if (whole || !points.length) {
      points = [...cityExtent, ...network.flatMap(road => road.line), ...points];
    }
    if (points.length === 1) {
      const [x, y] = points[0];
      const zoom = Math.max(scale, mobile ? .045 : .085);
      move(cx - x * zoom, cy - y * zoom, zoom);
      return;
    }
    let x1 = Infinity, x2 = -Infinity, y1 = Infinity, y2 = -Infinity;
    for (const [x, y] of points) {
      x1 = Math.min(x1, x); x2 = Math.max(x2, x);
      y1 = Math.min(y1, y); y2 = Math.max(y2, y);
    }
    const available = width - left;
    const padX = whole ? mobile ? 85 : 95 : mobile ? 120 : Math.max(180, available * .2);
    const padY = whole ? 100 : mobile ? 188 : 180;
    const zoom = Math.min((available - padX) / (x2 - x1), (bottom - padY) / (y2 - y1), 5);
    move(cx - (x1 + x2) / 2 * zoom, cy - (y1 + y2) / 2 * zoom, zoom);
  }
  function recenter() { whole = !route && !pins.length; fit(); }
  function overview() { whole = true; fit(); }

  function resize() {
    if (signal.aborted) return;
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    if (width === area.clientWidth && height === area.clientHeight && ratio === dpr) return;
    width = area.clientWidth;
    height = area.clientHeight;
    if (!width || !height) return;
    mobile = innerWidth <= 860;
    left = mobile ? 0 : planner.getBoundingClientRect().right + 25;
    minimum = Math.min((width - left - (mobile ? 120 : 180)) / (east - west),
                       (height - (mobile ? 308 : 342)) / (south - north));
    ratio = dpr;
    for (const {canvas} of [base, ctx]) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    fit();
  }

  // Hit test on the actual drawn lanes. A selected subroute never changes the
  // leg numbering of its full directed road.
  function findRoad([x, y], tolerance) {
    let best, nearest = tolerance ** 2;
    for (const {road, line} of hitLines) {
      let leg = 0;
      for (let i = 1; i < line.length; i++) {
        if (i > road.indices[leg + 1]) leg++;
        const [a, b] = line[i - 1], dx = line[i][0] - a, dy = line[i][1] - b;
        const t = clamp(((x - a) * dx + (y - b) * dy) / (dx * dx + dy * dy || 1), 0, 1);
        const gap = (x - a - t * dx) ** 2 + (y - b - t * dy) ** 2;
        if (gap < nearest) {
          best = {road: road.source, leg};
          nearest = gap;
        }
      }
    }
    return best;
  }
  function zoom(factor, [x, y] = center(), [nx, ny] = [x, y]) {
    const target = clamp(factor * scale, minimum, 9);
    move(nx - (x - offsetX) * target / scale, ny - (y - offsetY) * target / scale, target);
  }
  function anchor(e) {
    const r = area.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }
  function listen(element, event, fn, extra = {}) {
    element.addEventListener(event, fn, {signal, ...extra});
  }
  listen(document.getElementById('zoom-in'), 'click', () => zoom(1.4));
  listen(document.getElementById('zoom-out'), 'click', () => zoom(1 / 1.4));
  listen(document.getElementById('recenter'), 'click', recenter);
  listen(area, 'dblclick', e => zoom(1.6, anchor(e)));
  listen(area, 'wheel', e => {
    e.preventDefault();
    const delta = e.deltaY * (e.deltaMode ? 20 : 1);
    zoom(Math.exp(-clamp(delta, -100, 100) * (e.ctrlKey ? .01 : .003)), anchor(e));
  }, {passive: false});

  const pointers = new Map();
  let tap;
  function gesture() {
    const [a, b] = pointers.values();
    if (!b) return {center: a, size: 1};
    return {center: [(a[0]+b[0])/2, (a[1]+b[1])/2], size: Math.max(1, distance(a, b))};
  }
  listen(area, 'pointerdown', e => {
    if (e.button !== 0) return;
    area.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, anchor(e));
    tap = pointers.size === 1 ? pointers.get(e.pointerId) : null;
    area.style.cursor = 'grabbing';
  });
  listen(area, 'pointermove', e => {
    const p = anchor(e);
    if (!pointers.has(e.pointerId)) {
      if (e.pointerType === 'mouse' && !pointers.size) {
        area.style.cursor = picker ? 'crosshair' : onPick && findRoad(p, 10) ? 'pointer' : '';
      }
      return;
    }
    if (tap && distance(tap, p) < 5) return;
    tap = null;
    const before = gesture();
    pointers.set(e.pointerId, p);
    const after = gesture();
    zoom(after.size / before.size, before.center, after.center);
  });
  function release(e) {
    if (!pointers.delete(e.pointerId)) return;
    const pick = tap && e.type === 'pointerup' && distance(tap, anchor(e)) < 5;
    tap = null;
    if (!pointers.size) area.style.cursor = picker ? 'crosshair' : '';
    if (!pick) return;
    if (picker) {
      picker(coordinates(anchor(e)));
    } else if (onPick) {
      const hit = findRoad(anchor(e), e.pointerType === 'mouse' ? 10 : 17);
      if (hit) onPick(hit.road, hit.leg);
    }
  }
  for (const event of ['pointerup', 'pointercancel', 'lostpointercapture']) listen(area, event, release);
  const observer = new ResizeObserver(entries => {
    if (entries.some(entry => entry.target === area)) resize();
    else drawRoute();
  });
  observer.observe(area);
  for (const element of overlays) observer.observe(element);
  resize();
  document.fonts.ready.then(drawRoute);

  return {
    setNetwork(roads, pick) {
      network = roads.map(road => segmentRoute(road, project));
      onPick = pick;
      if (whole && !pins.length) overview();
      else drawRoute();
    },
    setPicker(callback) {
      picker = callback;
      if (!pointers.size) area.style.cursor = picker ? 'crosshair' : '';
    },
    setPlaces(places) {
      const names = new Set(districts.map(([name]) => name.toLowerCase()));
      landmarks = [...places, ...(geometry.pois ?? [])].filter(([name, , , type]) => {
        if (type === 'Quartier' || type === 'Ville' || name.length > 45 || names.has(name.toLowerCase())) return false;
        names.add(name.toLowerCase());
        return true;
      });
      drawRoute();
    },
    setPins(values, shouldFit = false) {
      pins = values.map(({coords, name, kind}) => ({point: project(coords), name, kind}));
      route = null;
      if (shouldFit) recenter();
      else { layout(); drawRoute(); }
    },
    setRoute(value) {
      pins = [];
      if (value?.custom) {
        route = {custom: true, line: value.path.map(project), from: value.from, to: value.to,
                 coveredKm: value.coveredKm};
      } else {
        route = value && segmentRoute(value, project);
      }
      if (route) slot = null;
      recenter();
    },
    setSlot(value) { slot = value; drawRoute(); },
    overview,
    recenter,
    destroy() {
      cleanup.abort();
      observer.disconnect();
      if (frame != null) cancelAnimationFrame(frame);
      for (const id of pointers.keys()) {
        if (area.hasPointerCapture(id)) area.releasePointerCapture(id);
      }
      pointers.clear();
      area.style.cursor = '';
      for (const layer of [base, ctx]) {
        layer.resetTransform();
        layer.clearRect(0, 0, layer.canvas.width, layer.canvas.height);
      }
    }
  };
}
