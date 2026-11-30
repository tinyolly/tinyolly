import { test } from 'node:test';
import assert from 'node:assert/strict';
import { matchNames, wordAt } from '../static/autocomplete.js';
import { availableExamples, EXAMPLES } from '../static/examples.js';

const at = text => {
    const cursor = text.indexOf('|');
    return wordAt(text.slice(0, cursor) + text.slice(cursor + 1), cursor)?.word ?? null;
};

test('finds the metric name being typed', () => {
    assert.equal(at('agent|'), 'agent');
    assert.equal(at('sum(rate(http.serv|'), 'http.serv');
    assert.equal(at('a{x="1"} / ag|'), 'ag');
    assert.equal(at('sum by (code) (req|)'), 'req');
    assert.deepEqual(wordAt('rate(abc_total[1m])', 7), { start: 5, end: 14, word: 'ab' });
});

test('offers nothing where a metric name cannot go', () => {
    for (const text of ['|', 'rate(m[5m|', 'm{co|', 'm{code="ag|', 'sum by (co|', 'a * on(po|', 'x group_left(g, na|',
        'rate(m) # note ag|', '1e|', 'm offset 5|', '$__rate|']) {
        assert.equal(at(text), null, text);
    }
});

test('prefix matches come first, then substrings, and an exact name alone is not offered', () => {
    const names = ['agent_up', 'http_agent_total', 'agentgateway_requests_total', 'other'];
    assert.deepEqual(matchNames(names, 'agent'), ['agent_up', 'agentgateway_requests_total', 'http_agent_total']);
    assert.deepEqual(matchNames(names, 'AGENT', 1), ['agent_up']);
    assert.deepEqual(matchNames(names, 'http.agent'), ['http_agent_total']);
    assert.deepEqual(matchNames(names, 'other'), []);
});

test('samples are limited to stored metrics and agree with their own queries', () => {
    assert.equal(availableExamples([]).length, EXAMPLES.length);
    assert.deepEqual(availableExamples(['k8s_container_ready', 'x']).map(e => e.metric), ['k8s_container_ready']);
    for (const example of EXAMPLES) {
        assert.ok(example.query.includes(example.metric), example.title);
        assert.ok(!example.query.includes('$'), example.title);
    }
});
