import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {buildOutlook, recommend} from '../gateway/src/main/resources/static/outlook.mjs';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
const {forecastRuns} = JSON.parse(read('../mesures/verification.json'));
const {forecast} = forecastRuns[0];
const [header, ...records] = read('../demo/observations.csv').split(/\r?\n/);
const current = records.find(line => line.startsWith(forecast.issuedAt.slice(0, 16)));
const observation = {
  sensorIds: header.split(',').slice(1).map(Number),
  window: [current.split(',').slice(1).map(Number)]
};

test('replays the recorded GCN-LSTM response without future observations', () => {
  const slots = buildOutlook([126], observation, forecast);
  assert.equal(slots.length, 13);
  assert.deepEqual(slots[0], {step: 0, time: '07:30', speeds: [25.6], mean: 25.6, slow: 1});
  assert.equal(slots[1].mean.toFixed(2), '22.18');
  assert.equal(slots[12].time, '08:30');
  assert.equal(slots[12].mean.toFixed(2), '24.03');
  assert.equal(recommend(slots, 60), slots[0]);
});

test('aligns unordered readings and predictions, preserving raw speeds and the strict 40 mph threshold', () => {
  const points = forecast.points.flatMap(point => [
    {...point, predictedMph: 40, observedMph: 1},
    {...point, sensorId: 0, predictedMph: 39.99, observedMph: 80}
  ]).reverse();
  const slots = buildOutlook([126, 0], observation, {...forecast, points});
  assert.deepEqual(slots[0].speeds, [25.6, 39.1]);
  assert.deepEqual(slots[6].speeds, [40, 39.99]);
  assert.equal(slots[6].time, '08:00');
  assert.equal(slots[6].slow, 1);
  assert.ok(Math.abs(slots[6].mean - 39.995) < 1e-12);
});

test('rejects missing, duplicated and invalid observed data', () => {
  const one = {sensorIds: [126], window: [[25.6]]};
  for (const ids of [[], [126, 126], [127]]) {
    assert.throws(() => buildOutlook(ids, one, forecast));
  }
  for (const window of [[], [[null]], [[NaN]], [[91]], [[25.6], [24.3]], [[25.6, 24.3]]]) {
    assert.throws(() => buildOutlook([126], {...one, window}, forecast));
  }
  assert.throws(() => buildOutlook([126], {sensorIds: [126, 126], window: [[10, 10]]}, forecast));
});

test('rejects partial, duplicate, malformed and misaligned forecasts', () => {
  const check = changes => buildOutlook([126], observation, {...forecast, ...changes});
  assert.throws(() => check({points: forecast.points.slice(1)}));
  assert.throws(() => check({issuedAt: '2012-06-19T07:31:00'}));
  for (const change of [
    forecast.points[1], {sensorId: 0}, {stepAhead: 0}, {stepAhead: 1.5},
    {predictedMph: Infinity}, {predictedMph: null}, {predictedMph: '25'},
    {targetTime: '2012-06-19T07:35:01'}, {targetTime: '2012-06-20T07:35:00'}
  ]) {
    const [first, ...rest] = forecast.points;
    assert.throws(() => check({points: [{...first, ...change}, ...rest]}));
  }
});

test('chooses fewest slow locations first, then earliest within 2 mph of the best mean', () => {
  const slots = Array.from({length: 13}, (_, step) => ({step, mean: 54, slow: 2}));
  slots[3] = {step: 3, mean: 43, slow: 1};
  slots[4] = {step: 4, mean: 45, slow: 1};
  slots[6] = {step: 6, mean: 47, slow: 1};
  slots[9] = {step: 9, mean: 40, slow: 0};
  slots[12] = {step: 12, mean: 48, slow: 0};
  for (const [minutes, expected] of [[15, 3], [30, 4], [45, 9], [60, 12]]) {
    assert.equal(recommend(slots, minutes), slots[expected]);
  }
  assert.throws(() => recommend(slots, 90));
});
