import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatValue, niceTicks, queryStep, rankSeries, segments, seriesName, toPoints } from '../static/timeseries.js';

test('ticks are round numbers that cover the data', () => {
    assert.deepEqual(niceTicks(0, 97), [0, 20, 40, 60, 80, 100]);
    assert.deepEqual(niceTicks(0.1, 0.34), [0.1, 0.15, 0.2, 0.25, 0.3, 0.35]);
    const flat = niceTicks(5, 5);
    assert.ok(flat[0] < 5 && flat.at(-1) > 5);
    assert.deepEqual(niceTicks(0, 0), [-1, -0.5, 0, 0.5, 1]);
});

test('values are compact and non-finite ones keep their names', () => {
    assert.equal(formatValue(0), '0');
    assert.equal(formatValue(1234567), '1.23M');
    assert.equal(formatValue(0.000012345), '1.23e-5');
    assert.equal(formatValue(-2.5), '-2.5');
    assert.equal(formatValue(NaN), 'NaN');
    assert.equal(formatValue(-Infinity), '-Inf');
});

test('series names read like PromQL', () => {
    assert.equal(seriesName({ __name__: 'up', b: '2', a: 'x"y' }), 'up{a="x\\"y", b="2"}');
    assert.equal(seriesName({ a: '1' }), '{a="1"}');
    assert.equal(seriesName({}), '{}');
});

test('api samples become numbers, including Inf and NaN', () => {
    assert.deepEqual(toPoints([[1, '2'], [2, '+Inf'], [3, '-Inf'], [4, 'NaN']]),
        [[1, 2], [2, Infinity], [3, -Infinity], [4, NaN]]);
});

test('lines break at gaps and non-finite values', () => {
    const points = [[0, 1], [10, 2], [40, 3], [50, NaN], [60, 4], [70, 5]];
    assert.deepEqual(segments(points, 10), [[[0, 1], [10, 2]], [[40, 3]], [[60, 4], [70, 5]]]);
});

test('step keeps a few hundred points', () => {
    assert.equal(queryStep(300), 5);
    assert.equal(queryStep(1800), 8);
    assert.equal(queryStep(86400), 346);
});

const series = (name, ...values) => ({ name, points: values.map((v, i) => [i, v]) });
const names = result => result.shown.map(s => s.name);

test('the highest peaks are drawn, so a failing series is not lost behind the alphabet', () => {
    const all = [...'abcdefghij'].map(n => series(n, 0, 0));
    all.push(series('zzz-failing', 0, 0.4, 0), series('nan', NaN), series('inf', Infinity));
    const result = rankSeries(all);
    assert.equal(result.shown.length, 8);
    assert.deepEqual(names(result).slice(0, 3), ['inf', 'zzz-failing', 'a']);  // ties go by name
    assert.ok(!names(result).includes('nan'));
});

test('colours follow the series across refreshes, not its rank', () => {
    const first = rankSeries([series('a', 5), series('b', 3), series('c', 1)], undefined, 2);
    assert.deepEqual(first.shown.map(s => [s.name, s.slot]), [['a', 0], ['b', 1]]);
    const next = rankSeries([series('a', 1), series('b', 3), series('c', 9)], first.slots, 2);
    assert.deepEqual(next.shown.map(s => [s.name, s.slot]), [['c', 0], ['b', 1]]);  // b keeps its colour, c takes a's
});

test('series that share a name each get their own colour', () => {
    const result = rankSeries([series('x', 2), series('x', 1)]);
    assert.deepEqual(result.shown.map(s => s.slot), [0, 1]);
});
