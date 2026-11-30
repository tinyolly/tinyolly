import { test } from 'node:test';
import assert from 'node:assert/strict';
import { formatUnit, knownUnit } from '../static/units.js';

const cases = {
    none: [[0, '0'], [1.5, '1.5'], [1234, '1.23k'], [-2500000, '-2.5M'], [3e9, '3G'], [4e12, '4T'], [0.12345, '0.123']],
    reqps: [[0, '0 req/s'], [12.345, '12.3 req/s'], [1500, '1.5k req/s']],
    tps: [[27.04, '27 tps']],
    bytes: [[0, '0 B'], [512, '512 B'], [1536, '1.5 KiB'], [2 * 1024 ** 2, '2 MiB'], [3.25 * 1024 ** 3, '3.25 GiB'],
        [1024 ** 4, '1 TiB'], [-2048, '-2 KiB'], [1000, '1000 B']],
    s: [[0, '0 s'], [2e-9, '2 ns'], [3.5e-6, '3.5 µs'], [0.25, '250 ms'], [1.5, '1.5 s'], [90, '1.5 min'], [5400, '1.5 h'],
        [-0.002, '-2 ms']],
    ms: [[0, '0 s'], [0.002, '2 µs'], [250, '250 ms'], [1500, '1.5 s'], [90000, '1.5 min']],
    currencyUSD: [[0, '$0'], [12.5, '$12.50'], [0.01, '$0.01'], [0.000123, '$0.00012'], [-1.5, '-$1.50'], [1234567, '$1.23M'], [2500, '$2.5k']],
};

for (const [unit, values] of Object.entries(cases)) {
    test(unit, () => {
        for (const [value, text] of values) assert.equal(formatUnit(value, unit), text, `${value} ${unit}`);
    });
}

test('non-finite values keep their names in any unit', () => {
    for (const unit of ['', 'bytes', 's', 'currencyUSD']) {
        assert.equal(formatUnit(NaN, unit), 'NaN');
        assert.equal(formatUnit(Infinity, unit), '+Inf');
        assert.equal(formatUnit(-Infinity, unit), '-Inf');
    }
});

test('empty, short and unknown units are plain numbers', () => {
    for (const unit of ['', undefined, 'short', 'furlongs']) assert.equal(formatUnit(1500, unit), '1.5k');
    for (const unit of ['', 'none', 'short', 'reqps', 'bytes', 's', 'ms', 'currencyUSD', 'tps']) assert.ok(knownUnit(unit), unit);
    assert.ok(!knownUnit('furlongs') && !knownUnit('toString'));
});
