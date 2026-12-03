// Telemetry strings must never reach the DOM as markup (XSS). Covers the shared helpers every tab uses.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { escapeHtml, formatRoute, renderActionButton } from '../static/utils.js';

const EVIL = `"><img src=x onerror=alert(1)>'`;

test('escapeHtml escapes all five HTML metacharacters and handles non-strings', () => {
    assert.equal(escapeHtml(`<a href="x" title='y'>&</a>`), '&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;&amp;&lt;/a&gt;');
    assert.equal(escapeHtml(0), '0');
    assert.equal(escapeHtml(null), '');
    assert.equal(escapeHtml(undefined), '');
});

test('formatRoute escapes every span-derived piece', () => {
    for (const span of [
        { url: `http://h/${EVIL}` },
        { url: EVIL },                                   // not a URL: falls back to the raw string
        { server_name: EVIL, scheme: 'http', target: EVIL },
        { name: EVIL },
    ]) {
        const html = formatRoute(span);
        assert.ok(!html.includes('<img'), html);
        assert.ok(!html.includes("'"), html);           // raw quote would let a value break out of an attribute
    }
});

test('renderActionButton escapes the id', () => {
    assert.ok(!renderActionButton(EVIL, 'x').includes('<img'));
});
