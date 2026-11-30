#!/usr/bin/env node
// Screenshot the Metrics tab's PromQL box, or the Dashboards tab showing the built-in
// TinyOlly RED dashboard ("collector": the built-in OTel Collector one, over the last 5 minutes). Needs Node 22+ (built-in WebSocket) and Chrome (or CHROME=...).
//   scripts/shoot-promql.mjs <graph|table|samples|dashboard|collector> <out.png> [http://localhost:5005]
// Called by scripts/make-doc-images.py. The graph and table need the agentgateway or OpenTelemetry demo's metrics.
import { spawn } from 'node:child_process';
import { mkdtempSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [mode, out, ui = 'http://localhost:5005'] = process.argv.slice(2);
const QUERIES = {
    graph: 'sum by (gen_ai_token_type) (rate(agentgateway_gen_ai_client_token_usage_sum[5m]))',
    table: 'histogram_quantile(0.95, sum by (le, service_name) (rate(traces_span_metrics_duration_bucket[5m])))',
};
if (!out || !(['samples', 'dashboard', 'collector'].includes(mode) || mode in QUERIES)) {
    console.error('usage: shoot-promql.mjs <graph|table|samples|dashboard|collector> <out.png> [ui url]');
    process.exit(2);
}

const dashboard = { dashboard: 'builtin-tinyolly-red', collector: 'builtin-otel-collector' }[mode] ?? null;

const profile = mkdtempSync(join(tmpdir(), 'promql-shot-'));
const chrome = spawn(process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ['--headless=new', '--remote-debugging-port=9334', `--user-data-dir=${profile}`, '--hide-scrollbars', 'about:blank'],
    { stdio: 'ignore' });
const sleep = ms => new Promise(r => setTimeout(r, ms));
try {
    let page;
    for (let i = 0; i < 50 && !page; i++) {
        await sleep(200);
        try { page = (await (await fetch('http://127.0.0.1:9334/json')).json()).find(t => t.type === 'page'); } catch { /* starting */ }
    }
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((ok, bad) => { ws.onopen = ok; ws.onerror = bad; });
    let id = 0;
    const waiting = new Map();
    ws.onmessage = m => { const d = JSON.parse(m.data); waiting.get(d.id)?.(d); };
    const send = (method, params = {}) => new Promise(ok => { waiting.set(++id, ok); ws.send(JSON.stringify({ id, method, params })); });
    const value = async expression => (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true })).result.result.value;

    await send('Emulation.setDeviceMetricsOverride', { width: 1200, height: 900, deviceScaleFactor: 2, mobile: false });
    await send('Emulation.setFocusEmulationEnabled', { enabled: true });
    await send('Page.enable');
    await send('Page.addScriptToEvaluateOnNewDocument', { source: "localStorage.setItem('tinyolly-theme','light')" });
    await send('Page.navigate', { url: `${ui}/?tab=${dashboard ? 'dashboards' : 'metrics'}` });
    await sleep(4000);
    if (!dashboard) await value(`document.querySelector('.explore').open = true`);
    if (dashboard) {
        await value(`(() => { const s = document.getElementById('dash-select'); s.value = '${dashboard}'; s.dispatchEvent(new Event('change')); })()`);
        await sleep(3000);
        if (await value(`document.getElementById('dash-select').value`) !== dashboard) throw new Error(`${dashboard} is not listed`);
        if (mode === 'collector') {
            await value(`(() => { const r = document.getElementById('dash-range'); r.value = '300'; r.dispatchEvent(new Event('change')); })()`);
        }
        await sleep(4000);
    } else if (mode === 'samples') {
        await value(`window.showExploreExamples()`);
        await sleep(1500);
        await value(`document.getElementById('explore-query').dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowDown', bubbles: true}))`);
    } else {
        await value(`document.getElementById('explore-query').value = ${JSON.stringify(QUERIES[mode])}; window.setExploreView('${mode}')`);
    }
    await sleep(3000);
    if (mode in QUERIES && !await value(`!!document.querySelector('.ts-chart, .explore-table td')`)) {
        throw new Error(`no result: ${await value(`document.getElementById('explore-message').textContent`)}`);
    }
    if (dashboard && !await value(`!!document.querySelector('.dash-panel .ts-chart')`)) {
        throw new Error(`no chart drawn: ${await value(`document.getElementById('dashboards-content').innerText.slice(0, 300)`)}`);
    }
    const clip = await value(dashboard ? `(() => {
        const box = document.getElementById('dashboards-content').getBoundingClientRect();
        return { x: box.x - 8, y: box.y + scrollY - 8, width: box.width + 16, height: box.height + 16 };
    })()` : `(() => {
        const box = document.querySelector('.explore').getBoundingClientRect();
        const list = document.getElementById('explore-suggest');
        const bottom = list.hidden ? box.bottom : Math.max(box.bottom, list.getBoundingClientRect().bottom);
        return { x: box.x - 8, y: box.y + scrollY - 8, width: box.width + 16, height: bottom - box.y + 16 };
    })()`);
    const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...clip, scale: 1 } });
    writeFileSync(out, Buffer.from(shot.result.data, 'base64'));
    ws.close();
} finally {
    chrome.kill();
    await sleep(500);
    rmSync(profile, { recursive: true, force: true });
}
