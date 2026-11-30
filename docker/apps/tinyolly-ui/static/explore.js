/**
 * Explore box: run one PromQL query and show it as a graph or a table.
 */
import { attachAutocomplete } from './autocomplete.js';
import { queryStep, renderChart, seriesName, toPoints } from './timeseries.js';

const MAX_TABLE_ROWS = 500;
let view = 'graph';
let latestRun = 0;
let openExamples = () => {};

const byId = id => document.getElementById(id);

function message(text, isError = false) {
    const node = byId('explore-message');
    node.textContent = text;
    node.classList.toggle('explore-error', isError);
}

async function api(path, params) {
    const response = await fetch(`/api/v1/${path}`, { method: 'POST', body: new URLSearchParams(params) });
    const body = await response.json().catch(() => null);
    if (!body || body.status !== 'success') {
        throw new Error(body?.error || body?.detail || `HTTP ${response.status}`);
    }
    return body.data;
}

function renderTable(container, data) {
    const rows = data.resultType === 'scalar'
        ? [{ metric: {}, value: data.result }]
        : data.result;
    const table = document.createElement('table');
    table.className = 'explore-table';
    const add = (tag, cells) => {
        const row = table.insertRow();
        for (const text of cells) {
            const cell = document.createElement(tag);
            cell.textContent = text;
            row.append(cell);
        }
    };
    add('th', ['Series', 'Value']);
    for (const row of rows.slice(0, MAX_TABLE_ROWS)) add('td', [seriesName(row.metric), row.value[1]]);
    container.replaceChildren(table);
    return rows.length;
}

export async function runExploreQuery() {
    const query = byId('explore-query').value.trim();
    const container = byId('explore-result');
    if (!query) return;
    const run = ++latestRun;
    message('Running…');
    const end = Date.now() / 1000;
    const range = Number(byId('explore-range').value);
    const step = queryStep(range);
    try {
        const data = view === 'graph'
            ? await api('query_range', { query, start: end - range, end, step })
            : await api('query', { query, time: end });
        if (run !== latestRun) return;  // a newer query is already on its way
        let count;
        if (view === 'graph') {
            count = data.result.length;
            const series = data.result.map(s => ({ metric: s.metric, points: toPoints(s.values) }));
            if (count) renderChart(container, { series, start: end - range, end, step });
            else container.replaceChildren();
        } else {
            count = renderTable(container, data);
        }
        if (!count) message('No data for this query and time range.');
        else message(view === 'table' && count > MAX_TABLE_ROWS
            ? `${count} series, showing the first ${MAX_TABLE_ROWS}` : `${count} series`);
    } catch (error) {
        if (run !== latestRun) return;
        container.replaceChildren();
        message(error.message, true);
    }
}

export function setExploreView(next) {
    view = next;
    for (const name of ['graph', 'table']) {
        byId(`explore-view-${name}`).setAttribute('aria-pressed', String(name === view));
    }
    runExploreQuery();
}

export function showExploreExamples() {
    openExamples();
}

export function initExplore() {
    const input = byId('explore-query');
    if (input) openExamples = attachAutocomplete(input, byId('explore-suggest'), runExploreQuery);  // first: an open list takes Enter
    byId('explore-query')?.addEventListener('keydown', event => {
        if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault();
            runExploreQuery();
        }
    });
}
