/**
 * Imported dashboards: time series panels on a 24-column grid, variables, time range and refresh.
 * The dashboard JSON is untrusted: every string from it is written with textContent.
 */
import { queryStep, rankSeries, renderChart, toPoints } from './timeseries.js';
import { formatUnit, knownUnit } from './units.js';

const ALL = '$__all';
const API = '/api/dashboards';

let model = null;
let variables = [];
let selections = {};
let results = {};
let loading = null;      // the request in flight, so a newer one can replace it
let timer = null;
let ready = false;
const collapsed = new Set();
const colours = new Map();  // panel id -> colour slots of the series it drew last

const byId = id => document.getElementById(id);

function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function message(text, isError = false) {
    byId('dash-message').textContent = text;
    byId('dash-message').classList.toggle('dash-error', isError);
}

function remember(key, value) {
    try { localStorage.setItem(`tinyolly-dash-${key}`, JSON.stringify(value)); } catch { /* a convenience only */ }
}

function recall(key, fallback) {
    try { return JSON.parse(localStorage.getItem(`tinyolly-dash-${key}`)) ?? fallback; } catch { return fallback; }
}

async function request(url, options) {
    const response = await fetch(url, options);
    const body = await response.json().catch(() => null);
    if (!response.ok || !body) {
        const error = new Error(body?.error || body?.detail || `HTTP ${response.status}`);
        error.status = response.status;
        throw error;
    }
    return body;
}

/** Set a <select> to a value it may not list (a dashboard's own range or interval). */
function choose(select, value, label) {
    if (![...select.options].some(o => Number(o.value) === value)) select.add(new Option(label, value));
    select.value = String(value);
}

async function showList(selectId) {
    const list = await request(API);
    const select = byId('dash-select');
    select.replaceChildren(...list.map(d => new Option(d.builtin ? `${d.title} (built-in)` : d.title, d.id)));
    const wanted = [selectId, recall('current')].find(id => list.some(d => d.id === id)) || list[0]?.id;
    for (const id of ['dash-export', 'dash-delete', 'dash-select', 'dash-range', 'dash-refresh', 'dash-reload']) {
        byId(id).hidden = !list.length;
    }
    if (!wanted) {
        model = null;
        byId('dash-variables').replaceChildren();
        byId('dash-sections').replaceChildren(element('p', 'dash-reason',
            'No dashboards. Import a Grafana dashboard JSON; it is kept until TinyOlly restarts.'));
        return;
    }
    select.value = wanted;
    await open(wanted);
}

async function open(id) {
    model = await request(`${API}/${id}`);
    remember('current', id);
    selections = recall(`${id}-variables`, {});
    variables = [];
    results = {};
    colours.clear();
    collapsed.clear();
    model.sections.forEach((s, i) => { if (s.collapsed) collapsed.add(i); });
    byId('dash-export').href = `${API}/${id}/export`;
    byId('dash-delete').hidden = model.builtin;
    choose(byId('dash-range'), model.time, `Last ${model.time} s`);
    choose(byId('dash-refresh'), model.refresh, `Every ${model.refresh} s`);
    byId('dash-variables').replaceChildren();
    draw();
    schedule();
    await refresh();
}

function schedule() {
    clearInterval(timer);
    const seconds = Number(byId('dash-refresh').value);
    if (!seconds) return;
    timer = setInterval(() => {
        const visible = !document.hidden && byId('dashboards-content').classList.contains('active');
        if (visible && !loading && !document.querySelector('.dash-variable[open]')) refresh();
    }, Math.max(seconds, 5) * 1000);
}

async function refresh() {
    if (!model) return;
    loading?.abort();
    const controller = loading = new AbortController();
    const range = Number(byId('dash-range').value);
    const step = queryStep(range);
    const end = Math.floor(Date.now() / 1000 / step) * step;
    const start = end - range;
    const panels = model.sections.flatMap((s, i) => collapsed.has(i) ? [] : s.panels)
        .filter(p => !p.unsupported).map(p => p.id);
    message('Loading…');
    try {
        const body = await request(`${API}/${model.id}/data`, {
            method: 'POST', signal: controller.signal, headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ start, end, step, panels, selections }),
        });
        variables = body.data.variables;
        results = Object.fromEntries(Object.entries(body.data.panels)
            .map(([id, data]) => [id, { ...data, start, end, step }]));
        drawVariables();
        draw();
        message('');
    } catch (error) {
        if (error.status === 404) {  // TinyOlly restarted and no longer has it
            await showList();
            message('TinyOlly restarted: import that dashboard again.', true);
        } else if (error.name !== 'AbortError') message(error.message, true);
    } finally {
        if (loading === controller) loading = null;
    }
}

function pick(name, value) {
    selections[name] = value;
    remember(`${model.id}-variables`, selections);
    refresh();
}

function drawVariables() {
    const box = byId('dash-variables');
    const openName = box.querySelector('.dash-variable[open]')?.dataset.name;
    box.replaceChildren(...variables.filter(v => !v.hide).map(v => {
        const details = element('details', 'dash-variable');
        details.dataset.name = v.name;
        details.open = v.name === openName;
        const chosen = v.selected === ALL ? 'All' : v.selected.join(', ') || 'none';
        details.append(element('summary', '', `${v.label}: ${chosen.length > 40 ? `${chosen.slice(0, 40)}…` : chosen}`));
        const options = element('div', 'dash-options');
        const add = (text, checked, onChange) => {
            const label = element('label');
            const input = element('input');
            input.type = v.multi ? 'checkbox' : 'radio';
            input.name = `dash-${v.name}`;
            input.checked = checked;
            input.addEventListener('change', () => onChange(input.checked));
            label.append(input, element('span', '', text));
            options.append(label);
        };
        if (v.includeAll) add('All', v.selected === ALL, () => pick(v.name, ALL));
        for (const option of v.options) {
            add(option, v.selected !== ALL && v.selected.includes(option), checked => {
                const current = v.selected === ALL ? [] : v.selected;
                const next = !v.multi ? [option] : checked ? [...current, option] : current.filter(o => o !== option);
                pick(v.name, next.length || !v.includeAll ? next : ALL);
            });
        }
        if (v.error || !v.options.length) options.append(element('div', 'dash-reason', v.error || 'no values'));
        details.append(options);
        return details;
    }));
}

function draw() {
    const root = byId('dash-sections');
    const nodes = [];
    const charts = [];
    model.sections.forEach((section, index) => {
        if (section.title !== null) {
            const toggle = element('button', 'dash-row', `${collapsed.has(index) ? '▶' : '▼'} ${section.title}`);
            toggle.setAttribute('aria-expanded', String(!collapsed.has(index)));
            toggle.addEventListener('click', () => {
                if (collapsed.has(index)) collapsed.delete(index);
                else collapsed.add(index);
                draw();
                refresh();
            });
            nodes.push(toggle);
        }
        if (collapsed.has(index) || !section.panels.length) return;
        const grid = element('div', 'dash-grid');
        const top = Math.min(...section.panels.map(p => p.grid.y));
        for (const panel of section.panels) {
            const card = element('section', 'dash-panel');
            const { x, y, w, h } = panel.grid;
            card.style.gridColumn = `${x + 1} / span ${w}`;
            card.style.gridRow = `${y - top + 1} / span ${h}`;
            const title = element('h3', '', panel.title);
            title.title = panel.description;
            const body = element('div', 'dash-panel-body');
            card.append(title, body);
            grid.append(card);
            charts.push([panel, body]);
        }
        nodes.push(grid);
    });
    root.replaceChildren(...nodes);
    for (const [panel, body] of charts) fill(panel, body);  // after insertion, so widths are known
}

function fill(panel, body) {
    const data = results[panel.id];
    if (panel.unsupported) {
        body.append(element('div', 'dash-reason', `Not shown: ${panel.unsupported}.`));
        return;
    }
    if (!data) {
        body.append(element('div', 'dash-reason', 'Loading…'));
        return;
    }
    if (data.series.length) {
        const chart = element('div');
        body.append(chart);
        // The highest peaks, not the first names: a failing series must not hide behind the alphabet.
        const { shown, slots } = rankSeries(
            data.series.map(s => ({ name: s.name, points: toPoints(s.values) })), colours.get(panel.id));
        colours.set(panel.id, slots);
        renderChart(chart, {
            series: shown,
            note: data.series.length > shown.length
                ? `Showing the ${shown.length} highest of ${data.series.length} series, by peak.` : '',
            start: data.start, end: data.end, step: data.step,
            format: value => formatUnit(value, panel.unit),
            height: Math.max(body.clientHeight - 64, 110),
        });
    }
    const reasons = [...data.errors, ...data.notes];
    if (!knownUnit(panel.unit)) reasons.push(`unit '${panel.unit}' is shown as a plain number`);
    for (const reason of reasons) body.append(element('div', 'dash-reason', reason));
}

async function importFile(file) {
    if (file.size > 1024 * 1024) throw new Error('The file is larger than 1 MB.');
    const created = await request(API, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: await file.text(),
    });
    await showList(created.id);
}

const report = error => message(error.message, true);

function wire() {
    byId('dash-select').addEventListener('change', event => open(event.target.value).catch(report));
    byId('dash-range').addEventListener('change', refresh);
    byId('dash-reload').addEventListener('click', refresh);
    byId('dash-refresh').addEventListener('change', schedule);
    byId('dash-file').addEventListener('change', event => {
        const [file] = event.target.files;
        event.target.value = '';
        if (file) importFile(file).catch(report);
    });
    // Two clicks instead of a browser dialog.
    const remove = byId('dash-delete');
    let armed = null;
    remove.addEventListener('click', () => {
        if (!armed) {
            remove.textContent = 'Click again to delete';
            armed = setTimeout(() => { armed = null; remove.textContent = 'Delete'; }, 4000);
            return;
        }
        clearTimeout(armed);
        armed = null;
        remove.textContent = 'Delete';
        loading?.abort();
        request(`${API}/${model.id}`, { method: 'DELETE' }).then(() => showList()).catch(report);
    });
    // Close variable menus on an outside click.
    document.addEventListener('click', event => {
        for (const menu of document.querySelectorAll('.dash-variable[open]')) {
            if (!menu.contains(event.target) && event.target.isConnected) menu.open = false;
        }
    });
}

export async function loadDashboards() {
    if (!ready) {
        wire();
        ready = true;
    } else if (model) {
        refresh();
        return;
    }
    await showList().catch(report);
}
