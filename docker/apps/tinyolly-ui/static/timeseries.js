/**
 * Time series chart as inline SVG, no chart library. Everything from the data is written with textContent.
 */
export const MAX_DRAWN_SERIES = 8;  // one per palette slot; hues are never cycled

const SVG = 'http://www.w3.org/2000/svg';
const HEIGHT = 260;
const MARGIN = { top: 10, right: 12, bottom: 24, left: 64 };

export function niceTicks(min, max, count = 5) {
    if (min === max) {
        const pad = Math.abs(min) / 2 || 1;
        min -= pad;
        max += pad;
    }
    const raw = (max - min) / count;
    const magnitude = 10 ** Math.floor(Math.log10(raw));
    const step = magnitude * [1, 2, 5, 10].find(m => m * magnitude >= raw);
    const ticks = [];
    for (let i = Math.floor(min / step + 1e-9); i <= Math.ceil(max / step - 1e-9); i++) {
        ticks.push(Number((i * step).toPrecision(12)));
    }
    return ticks;
}

export function formatValue(value) {
    if (Number.isNaN(value)) return 'NaN';
    if (!Number.isFinite(value)) return value > 0 ? '+Inf' : '-Inf';
    const size = Math.abs(value);
    if (size !== 0 && size < 0.001) return value.toExponential(2).replace(/\.?0+e/, 'e');
    for (const [limit, suffix] of [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']]) {
        if (size >= limit) return `${Number((value / limit).toPrecision(3))}${suffix}`;
    }
    return String(Number(value.toPrecision(3)));
}

export function seriesName(metric) {
    const labels = Object.keys(metric).filter(k => k !== '__name__').sort()
        .map(k => `${k}=${JSON.stringify(metric[k])}`).join(', ');
    const name = metric.__name__ || '';
    return labels || !name ? `${name}{${labels}}` : name;
}

export function toPoints(values) {
    const special = { '+Inf': Infinity, '-Inf': -Infinity };
    return values.map(([t, v]) => [t, v in special ? special[v] : Number(v)]);
}

/** Split points into drawable runs: a missing step or a non-finite value breaks the line. */
export function segments(points, step) {
    const runs = [];
    let run = [];
    let previous = null;
    for (const point of points) {
        const gap = previous !== null && point[0] - previous > step * 1.5;
        if ((gap || !Number.isFinite(point[1])) && run.length) {
            runs.push(run);
            run = [];
        }
        if (Number.isFinite(point[1])) run.push(point);
        previous = point[0];
    }
    if (run.length) runs.push(run);
    return runs;
}

export function queryStep(rangeSeconds) {
    return Math.max(Math.ceil(rangeSeconds / 250), 5);
}

const peak = s => s.points.reduce((top, [, v]) => (v > top ? v : top), -Infinity);  // NaN never wins

/**
 * The series with the highest peaks, highest first, each with a colour slot. A series that was drawn last time
 * (`previous`, from the returned `slots`) keeps its colour; newcomers take the free ones.
 */
export function rankSeries(series, previous = new Map(), limit = MAX_DRAWN_SERIES) {
    const seen = new Map();
    const ranked = series.map(s => ({ ...s, score: peak(s) }))
        .sort((a, b) => (a.score === b.score ? 0 : b.score - a.score) || a.name.localeCompare(b.name))
        .slice(0, limit)
        .map(({ score, ...s }) => {
            const copy = (seen.get(s.name) || 0) + 1;
            seen.set(s.name, copy);
            return { ...s, key: JSON.stringify([s.name, copy]) };
        });
    const slots = new Map(ranked.filter(s => previous.has(s.key)).map(s => [s.key, previous.get(s.key)]));
    const used = new Set(slots.values());
    let free = 0;
    for (const s of ranked) {
        if (slots.has(s.key)) continue;
        while (used.has(free)) free++;
        slots.set(s.key, free);
        used.add(free);
    }
    return { shown: ranked.map(({ key, ...s }) => ({ ...s, slot: slots.get(key) })), slots };
}

function svg(tag, attributes = {}, text) {
    const node = document.createElementNS(SVG, tag);
    for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
    if (text !== undefined) node.textContent = text;
    return node;
}

function div(className, text) {
    const node = document.createElement('div');
    node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour12: false });
const color = i => `var(--series-${i + 1})`;

/** series: [{metric or name, points: [[unixSeconds, number]]}] */
export function renderChart(container, { series, start, end, step, format = formatValue, height = HEIGHT, note }) {
    const named = s => s.name ?? seriesName(s.metric);
    const shown = series.slice(0, MAX_DRAWN_SERIES);
    const finite = shown.flatMap(s => s.points.map(p => p[1]).filter(Number.isFinite));
    container.replaceChildren();
    if (!finite.length) {
        container.append(div('ts-note', 'No finite values to draw. Try the table view.'));
        return;
    }
    const width = Math.max(container.clientWidth, 320);
    const low = finite.reduce((a, b) => Math.min(a, b), Infinity);
    const high = finite.reduce((a, b) => Math.max(a, b), -Infinity);
    const ticks = niceTicks(Math.min(low, 0), high);
    const x = t => MARGIN.left + (t - start) / (end - start || 1) * (width - MARGIN.left - MARGIN.right);
    const y = v => height - MARGIN.bottom
        - (v - ticks[0]) / (ticks.at(-1) - ticks[0]) * (height - MARGIN.top - MARGIN.bottom);

    const chart = svg('svg', { class: 'ts-chart', width, height, role: 'img',
        'aria-label': `Time series chart of ${shown.length} series` });
    for (const tick of ticks) {
        chart.append(svg('line', { class: 'ts-grid', x1: MARGIN.left, x2: width - MARGIN.right, y1: y(tick), y2: y(tick) }),
            svg('text', { class: 'ts-axis', x: MARGIN.left - 8, y: y(tick) + 4, 'text-anchor': 'end' }, format(tick)));
    }
    const columns = Math.max(2, Math.floor((width - MARGIN.left) / 130));
    for (let i = 0; i <= columns; i++) {
        const t = start + (end - start) * i / columns;
        const anchor = i === 0 ? 'start' : i === columns ? 'end' : 'middle';
        chart.append(svg('text', { class: 'ts-axis', x: x(t), y: height - 6, 'text-anchor': anchor }, clock(t)));
    }
    const slot = i => shown[i].slot ?? i;
    shown.forEach((s, i) => {
        for (const run of segments(s.points, step)) {
            if (run.length === 1) {  // a lone sample would be an invisible line
                chart.append(svg('circle', { cx: x(run[0][0]), cy: y(run[0][1]), r: 3, style: `fill: ${color(slot(i))}` }));
            } else {
                const path = run.map((p, j) => `${j ? 'L' : 'M'}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join('');
                chart.append(svg('path', { class: 'ts-line', d: path, style: `stroke: ${color(slot(i))}` }));
            }
        }
    });
    const cursor = svg('line', { class: 'ts-cursor', y1: MARGIN.top, y2: height - MARGIN.bottom, visibility: 'hidden' });
    chart.append(cursor);

    const tooltip = div('ts-tooltip');
    tooltip.hidden = true;
    const byTime = shown.map(s => new Map(s.points));
    const times = [...new Set(shown.flatMap(s => s.points.map(p => p[0])))].sort((a, b) => a - b);
    chart.addEventListener('mousemove', event => {
        const at = event.offsetX;
        const t = times.reduce((best, c) => Math.abs(x(c) - at) < Math.abs(x(best) - at) ? c : best, times[0]);
        cursor.setAttribute('x1', x(t));
        cursor.setAttribute('x2', x(t));
        cursor.setAttribute('visibility', 'visible');
        tooltip.replaceChildren(div('ts-tooltip-time', clock(t)));
        shown.forEach((s, i) => {
            if (byTime[i].has(t)) tooltip.append(legendRow(slot(i), `${format(byTime[i].get(t))}  ${named(s)}`));
        });
        tooltip.hidden = false;
        tooltip.style.left = at > width / 2 ? '' : `${at + 12}px`;
        tooltip.style.right = at > width / 2 ? `${width - at + 12}px` : '';
    });
    chart.addEventListener('mouseleave', () => {
        tooltip.hidden = true;
        cursor.setAttribute('visibility', 'hidden');
    });

    const plot = div('ts-plot');
    plot.append(chart, tooltip);
    const legend = div('ts-legend');
    shown.forEach((s, i) => legend.append(legendRow(slot(i), named(s))));
    container.append(plot, legend);
    const caption = note ?? (series.length > shown.length
        ? `Showing the first ${shown.length} of ${series.length} series.` : '');
    if (caption) container.append(div('ts-note', caption));
}

function legendRow(index, text) {
    const row = div('ts-legend-row');
    const key = div('ts-key');
    key.style.background = color(index);
    const label = document.createElement('span');
    label.textContent = text;
    row.append(key, label);
    return row;
}
