// PeMS timestamps are local wall-clock values. UTC arithmetic keeps the replay
// independent of the browser's time zone.
const STEP_MS = 5 * 60_000;
const HORIZON = 12;

function timestamp(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d(:00)?$/.test(value)) {
    throw new Error('Invalid replay timestamp');
  }
  const minute = value.slice(0, 16);
  const ms = Date.parse(minute + ':00Z');
  if (ms % STEP_MS !== 0 || new Date(ms).toISOString().slice(0, 16) !== minute) {
    throw new Error('Invalid replay time slot');
  }
  return ms;
}

function validIds(ids) {
  return Array.isArray(ids) && ids.length > 0 && new Set(ids).size === ids.length &&
    ids.every(id => Number.isSafeInteger(id) && id >= 0);
}

export function buildOutlook(sensorIds, observation, forecast) {
  const {sensorIds: columns, window} = observation ?? {};
  if (!validIds(sensorIds) || !validIds(columns) ||
      !Array.isArray(window) || window.length !== 1 || !Array.isArray(window[0]) ||
      window[0].length !== columns.length || !sensorIds.every(id => columns.includes(id)) ||
      !window[0].every(v => Number.isFinite(v) && v >= 0 && v <= 90)) {
    throw new Error('Incomplete current traffic readings');
  }
  const {issuedAt, points} = forecast ?? {};
  const start = timestamp(issuedAt);
  if (!Array.isArray(points) || points.length !== sensorIds.length * HORIZON) {
    throw new Error('Incomplete traffic forecast');
  }
  // Every expected (step, sensor) must occur exactly once. Only the first row
  // comes from measurements, even when later readings exist in the archive.
  const rows = Array.from({length: HORIZON + 1}, () => new Map());
  for (const id of sensorIds) rows[0].set(id, window[0][columns.indexOf(id)]);
  for (const {sensorId, stepAhead, targetTime, predictedMph} of points) {
    if (!Number.isInteger(stepAhead) || stepAhead < 1 || stepAhead > HORIZON ||
        !rows[0].has(sensorId) || rows[stepAhead].has(sensorId) ||
        !Number.isFinite(predictedMph) || predictedMph < 0 ||
        timestamp(targetTime) !== start + stepAhead * STEP_MS) {
      throw new Error('Invalid traffic forecast point');
    }
    rows[stepAhead].set(sensorId, predictedMph);
  }
  return rows.map((row, step) => {
    const speeds = sensorIds.map(id => row.get(id));
    const time = new Date(start + step * STEP_MS).toISOString().slice(11, 16);
    const mean = speeds.reduce((total, speed) => total + speed, 0) / speeds.length;
    return {step, time, speeds, mean, slow: speeds.filter(speed => speed < 40).length};
  });
}

// Compare conditions at departure, not travel times. Prefer leaving earlier
// when waiting improves the mean by at most 2 mph with the same slow-site count.
export function recommend(slots, flexMinutes) {
  if (![15, 30, 45, 60].includes(flexMinutes) || slots.length !== HORIZON + 1) {
    throw new Error('Invalid departure window');
  }
  const options = slots.slice(0, 1 + flexMinutes / 5);
  const fewest = Math.min(...options.map(slot => slot.slow));
  const candidates = options.filter(slot => slot.slow === fewest);
  const fastest = Math.max(...candidates.map(slot => slot.mean));
  return candidates.find(slot => slot.mean >= fastest - 2);
}
