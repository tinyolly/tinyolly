import { test } from 'node:test';
import assert from 'node:assert/strict';
import { serviceQuery, parseServiceQuery, matchesSearch, traceForService } from '../static/serviceQuery.js';

test('service query matches the exact service, not a substring of the row', () => {
    const q = serviceQuery('ad');
    assert.ok(matchesSearch(q, 'frontend-web bbe0', ['frontend-web', 'ad']));
    assert.ok(!matchesSearch(q, 'frontend-web ad72ad50 load', ['frontend-web', 'loadgen']));
});

test('plain text still searches the row, ignoring case', () => {
    assert.ok(matchesSearch('CHEVRON', '/icons/Chevron.svg', []));
    assert.equal(parseServiceQuery('ad'), null);
    assert.equal(parseServiceQuery('service:'), null);
});

test('a service view shows that service, not the root', () => {
    const trace = { service_name: 'frontend', root_span_name: 'GET /', service_entries: { ad: { name: 'GetAds' } } };
    const view = traceForService(trace, 'ad');
    assert.equal(view.service_name, 'ad');
    assert.equal(view.root_span_name, 'GetAds');
    assert.equal(traceForService(trace, null), trace);
});
