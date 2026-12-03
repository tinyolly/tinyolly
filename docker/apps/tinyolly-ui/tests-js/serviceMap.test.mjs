// Run: node --test docker/apps/tinyolly-ui/tests-js/
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { formatMs, fmtNum, filterSelfServices, buildElements, graphSignature } from '../static/serviceMapUtils.js';

const node = (id, extra = {}) => ({ id, label: id, ...extra });
const nodesOf = els => Object.fromEntries(els.filter(e => e.group === 'nodes').map(e => [e.data.id, e.data]));

test('formatMs picks a readable unit', () => {
    assert.equal(formatMs(0.123), '0.12ms');
    assert.equal(formatMs(12.34), '12.3ms');
    assert.equal(formatMs(1500), '1.5s');
    assert.equal(formatMs(600002.69), '10m');
    assert.equal(formatMs(7200000), '2h');
    assert.equal(formatMs('x'), '');
    assert.equal(fmtNum(1.23456), 1.23);
});

test('shape = type, fill = type, ring = health', () => {
    const graph = {
        nodes: [node('client'), node('server', { metrics: { error_rate: 2 } }), node('leaf', { metrics: { error_rate: 9 } }),
                node('db', { type: 'database' }), node('mq', { type: 'messaging' }), node('lonely')],
        edges: [{ source: 'client', target: 'server' }, { source: 'server', target: 'leaf' }, { source: 'server', target: 'db' },
                { source: 'server', target: 'mq' }],
    };
    const n = nodesOf(buildElements(graph));
    assert.deepEqual([n.client.shape, n.client.type], ['diamond', 'Client']);
    assert.deepEqual([n.server.shape, n.server.type], ['round-rectangle', 'Server']);
    assert.deepEqual([n.leaf.shape, n.leaf.type], ['hexagon', 'External']);
    assert.equal(n.db.shape, 'barrel');
    assert.equal(n.mq.shape, 'rhomboid');
    assert.deepEqual([n.lonely.shape, n.lonely.type], ['ellipse', 'Isolated']);
    assert.equal(new Set(Object.values(n).map(d => d.color)).size, 6);   // six types here, six colours
    const two = nodesOf(buildElements({ nodes: [node('a', { type: 'database' }), node('b', { type: 'database' })], edges: [] }));
    assert.equal(two.a.color, two.b.color);                              // same type, same colour
    const cls = Object.fromEntries(buildElements(graph).filter(e => e.group === 'nodes').map(e => [e.data.id, e.classes]));
    assert.deepEqual([cls.client, cls.server, cls.leaf], ['', 'degraded', 'failing']);
    assert.equal(nodesOf(buildElements(graph)).server.color, n.server.color);   // errors do not change the fill
});

test('hexagons are drawn wider than tall (regular hexagon), other shapes square', () => {
    const n = nodesOf(buildElements({ nodes: [node('a'), node('b')], edges: [{ source: 'a', target: 'b' }] }));
    assert.equal(n.b.shape, 'hexagon');
    assert.ok(Math.abs(n.b.w / n.b.h - 2 / Math.sqrt(3)) < 0.001);
    assert.deepEqual([n.a.w, n.a.h], [40, 40]);
});

test('edges carry formatted p95 labels', () => {
    const els = buildElements({ nodes: [node('a'), node('b')], edges: [{ source: 'a', target: 'b', p95: 1500, value: 3 }] });
    const e = els.find(x => x.group === 'edges');
    assert.deepEqual([e.data.id, e.data.label, e.data.weight], ['a-b', '1.5s', 3]);
});

test('filterSelfServices removes tinyolly-* nodes and their edges', () => {
    const g = filterSelfServices({
        nodes: [node('cart'), node('tinyolly-ui'), node('tinyolly-opamp-server')],
        edges: [{ source: 'cart', target: 'tinyolly-ui' }, { source: 'tinyolly-ui', target: 'cart' }],
    });
    assert.deepEqual(g.nodes.map(n => n.id), ['cart']);
    assert.equal(g.edges.length, 0);
});

test('graphSignature is stable for metric changes and changes with topology', () => {
    const a = buildElements({ nodes: [node('a'), node('b')], edges: [{ source: 'a', target: 'b' }] });
    const aMetrics = buildElements({ nodes: [node('b', { metrics: { error_rate: 50 } }), node('a')], edges: [{ source: 'a', target: 'b' }] });
    const c = buildElements({ nodes: [node('a'), node('b'), node('c')], edges: [{ source: 'a', target: 'b' }] });
    assert.equal(graphSignature(a), graphSignature(aMetrics));
    assert.notEqual(graphSignature(a), graphSignature(c));
});

test('every static JS file parses as an ES module', () => {
    const dir = fileURLToPath(new URL('../static/', import.meta.url));
    for (const f of readdirSync(dir).filter(f => f.endsWith('.js'))) {
        execFileSync(process.execPath, ['--input-type=module', '--check'], { input: readFileSync(dir + f) });
    }
});

test('mesh roles override shape; edges get security classes', async () => {
    const { edgeClass, postureSummary } = await import('../static/serviceMapUtils.js');
    const graph = {
        nodes: [node('c'), node('wp', { role: 'waypoint' }), node('gw', { role: 'gateway' }), node('s')],
        edges: [{ source: 'c', target: 'wp' }, { source: 'gw', target: 'c' }, { source: 'wp', target: 's' }],
    };
    const n = nodesOf(buildElements(graph));
    assert.deepEqual([n.wp.shape, n.wp.type], ['cut-rectangle', 'Waypoint']);
    assert.deepEqual([n.gw.shape, n.gw.type], ['pentagon', 'Gateway']);
    assert.equal(edgeClass({ mtls: true }), 'mtls');
    assert.equal(edgeClass({ mtls: false }), 'plaintext');
    assert.equal(edgeClass({ mtls: true, denied_count: 2 }), 'denied');
    assert.equal(edgeClass({}), '');
    assert.equal(postureSummary({ total_edges: 4, mtls_pct: 75, plaintext_edges: 1, denied: [{}] }), 'mTLS 75% · 1 plaintext · 1 denied');
    assert.equal(postureSummary({ total_edges: 0 }), '');
});

test('agent, LLM and MCP nodes get their own shapes; AI edges carry tokens or tools', () => {
    const graph = {
        nodes: [node('bot', { type: 'agent' }), node('agentgateway-proxy'), node('ollama', { type: 'llm' }), node('mcp-target', { type: 'mcp' })],
        edges: [{ source: 'bot', target: 'agentgateway-proxy', p95: 700 },
                { source: 'agentgateway-proxy', target: 'ollama', p95: 780, value: 23, req_rate: 0.05, tokens_in: 4690, tokens_out: 755 },
                { source: 'agentgateway-proxy', target: 'mcp-target', p95: 38, value: 69, tools: { fetch: 23 } }],
    };
    const els = buildElements(graph);
    const n = nodesOf(els);
    assert.deepEqual([n.bot.shape, n.bot.type], ['round-triangle', 'Agent']);
    assert.deepEqual([n.ollama.shape, n.ollama.type], ['star', 'LLM']);
    assert.deepEqual([n['mcp-target'].shape, n['mcp-target'].type], ['vee', 'MCP']);
    const label = id => els.find(e => e.group === 'edges' && e.data.id === id).data.label;
    assert.equal(label('agentgateway-proxy-ollama'), '780ms · 710 tok/min');
    assert.equal(label('agentgateway-proxy-mcp-target'), '38ms · fetch');
    assert.equal(label('bot-agentgateway-proxy'), '700ms');
});

test('inferred nodes get health from incoming edges, blocked calls count as errors', () => {
    const graph = {
        nodes: [node('gw'), node('ollama', { type: 'llm', metrics: {} })],
        edges: [{ source: 'gw', target: 'ollama', value: 9, p95: 780, error_count: 0, denied_count: 1, blocked: { Guardrail: 1 } }],
    };
    const els = buildElements(graph);
    const n = nodesOf(els);
    assert.deepEqual(n.ollama.metrics, { duration_p95: 780, error_rate: 10 });
    assert.equal(els.find(x => x.data.id === 'ollama').classes, 'inferred failing');
    const e = els.find(x => x.group === 'edges');
    assert.equal(e.classes, 'denied');
    assert.equal(e.data.label, '780ms · 1 blocked');
});

test('inferred nodes (no spans of their own) get the dashed "inferred" class', () => {
    const els = buildElements({ nodes: [node('gw'), node('ollama', { type: 'llm' }), node('db', { type: 'database' })],
                                edges: [{ source: 'gw', target: 'ollama' }, { source: 'gw', target: 'db' }] });
    const cls = Object.fromEntries(els.filter(e => e.group === 'nodes').map(e => [e.data.id, e.classes]));
    assert.deepEqual(cls, { gw: '', ollama: 'inferred', db: '' });
});
