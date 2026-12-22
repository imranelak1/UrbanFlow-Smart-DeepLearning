// Local metres per degree around Los Angeles, as in tools/ROUTES.md.
const EAST = 92280;
const NORTH = 110925;

// Keep a fractional vertex index so even two stops on the same edge can clip it.
function project({longitude, latitude}, path) {
  let best;
  for (let i = 0; i < path.length - 1; i++) {
    const [x, y] = path[i];
    const [nextX, nextY] = path[i + 1];
    const dx = (nextX - x) * EAST;
    const dy = (nextY - y) * NORTH;
    const px = (longitude - x) * EAST;
    const py = (latitude - y) * NORTH;
    const length2 = dx * dx + dy * dy;
    if (!length2) continue;
    const t = Math.max(0, Math.min(1, (px * dx + py * dy) / length2));
    const distance = Math.hypot(px - t * dx, py - t * dy);
    if (!best || distance < best.distance) {
      best = {distance, index: i + t, point: [x + t * (nextX - x), y + t * (nextY - y)]};
    }
  }
  if (best?.distance <= 10) return best;
  throw new Error('Station outside route');
}

export function segment(route, sensors, first = 0, last = route.sensorIds.length - 1) {
  if (!Number.isInteger(first) || !Number.isInteger(last) || first < 0 || first >= last ||
      last >= route.sensorIds.length || route.stops.length !== route.sensorIds.length) {
    throw new RangeError('Invalid route stops');
  }
  const byId = new Map(sensors.map(sensor => [sensor.sensorId, sensor]));
  if (byId.size !== sensors.length) throw new Error('Duplicate station');
  const stops = route.stops.slice(first, last + 1);
  const sensorIds = route.sensorIds.slice(first, last + 1);
  const projections = sensorIds.map(id => {
    const sensor = byId.get(id);
    if (!sensor || sensor.freeway !== route.freeway || sensor.direction !== route.direction ||
        !Number.isFinite(sensor.longitude) || !Number.isFinite(sensor.latitude)) {
      throw new Error('Station does not match route');
    }
    return project(sensor, route.path);
  });
  // Include projected stops as vertices so traffic colors line up with markers.
  const coords = projections.map(p => p.point);
  const path = [coords[0]];
  for (let i = 1; i < projections.length; i++) {
    const start = projections[i - 1].index;
    const end = projections[i].index;
    if (end <= start) throw new Error('Stations out of travel order');
    path.push(...route.path.slice(Math.floor(start) + 1, Math.ceil(end)), coords[i]);
  }
  return {...route, from: stops[0], to: stops.at(-1), sensorIds, stops, coords, path};
}
