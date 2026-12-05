/**
 * API Module - Handles all backend API calls
 */
import { renderSpans, renderTraces, renderLogs, renderMetrics, renderServiceMap, renderStats } from './render.js';
import { renderServiceCatalog } from './serviceCatalog.js';
import { renderErrorState, renderLoadingState } from './utils.js';
import { filterTinyOllyData, filterTinyOllyTrace, filterTinyOllyMetric, filterTinyOllyMetricSeries } from './filter.js';
import { loadOpampStatus, initCollector } from './collector.js';
import { postureSummary } from './serviceMapUtils.js';

const requestInFlight = {
    traces: false,
    spans: false,
    logs: false,
};

export async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        const stats = await response.json();
        renderStats(stats);
    } catch (error) {
        console.error('Error loading stats:', error);
    }
}

export async function loadTraces() {
    if (requestInFlight.traces) return;
    requestInFlight.traces = true;
    try {
        const response = await fetch('/api/traces?limit=1000');
        let traces = await response.json();

        // Filter out TinyOlly traces if hide toggle is active
        traces = traces.filter(filterTinyOllyTrace);

        renderTraces(traces);
    } catch (error) {
        console.error('Error loading traces:', error);
        document.getElementById('traces-container').innerHTML = renderErrorState('Error loading traces');
    } finally {
        requestInFlight.traces = false;
    }
}

export async function loadSpans(serviceName = null, options = {}) {
    const container = document.getElementById('spans-container');
    if (!container) {
        console.error('Spans container not found');
        return;
    }

    const background = Boolean(options.background);

    if (requestInFlight.spans) {
        return;
    }
    requestInFlight.spans = true;

    // Only show loading state for foreground loads. Background auto-refresh keeps current rows visible.
    if (!background) {
        container.innerHTML = renderLoadingState('Loading spans...');
    }

    try {
        let url = '/api/spans?limit=1000';
        if (serviceName) {
            url += `&service=${encodeURIComponent(serviceName)}`;
        }
        
        const response = await fetch(url);
        
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        
        let spans = await response.json();

        // Ensure spans is an array
        if (!Array.isArray(spans)) {
            console.error('Invalid spans response:', spans);
            container.innerHTML = renderErrorState('Invalid response format');
            return;
        }

        // Filter out TinyOlly spans if hide toggle is active
        spans = spans.filter(filterTinyOllyData);

        renderSpans(spans);
    } catch (error) {
        console.error('Error loading spans:', error);
        if (container && !background) {
            container.innerHTML = renderErrorState('Error loading spans: ' + error.message);
        }
    } finally {
        requestInFlight.spans = false;
    }
}

export async function loadLogs(filterTraceId = null, options = {}) {
    const background = Boolean(options.background);

    if (requestInFlight.logs) {
        return;
    }
    requestInFlight.logs = true;

    try {
        let url = '/api/logs?limit=1000';
        if (filterTraceId) {
            url += `&trace_id=${encodeURIComponent(filterTraceId)}`;
        } else {
            const input = document.getElementById('trace-id-filter');
            if (input && input.value) {
                url += `&trace_id=${input.value.trim()}`;
            }
        }

        const response = await fetch(url);
        let logs = await response.json();

        // Filter out TinyOlly logs if hide toggle is active
        logs = logs.filter(filterTinyOllyData);

        renderLogs(logs, 'logs-container');
    } catch (error) {
        console.error('Error loading logs:', error);
        if (!background) {
            document.getElementById('logs-container').innerHTML = renderErrorState('Error loading logs');
        }
    } finally {
        requestInFlight.logs = false;
    }
}

export async function loadMetrics() {
    // Only load if metrics tab is active
    const metricsTab = document.getElementById('metrics-content');
    if (!metricsTab || !metricsTab.classList.contains('active')) {
        return;
    }
    
    try {
        const response = await fetch('/api/metrics');
        let metrics = await response.json();

        // Filter out TinyOlly metrics if hide toggle is active
        metrics = metrics.filter(filterTinyOllyMetric);

        renderMetrics(metrics);
    } catch (error) {
        console.error('Error loading metrics:', error);
    }
}

export async function loadServiceMap() {
    try {
        const merge = localStorage.getItem('tinyolly.map.merge') !== '0';
        const response = await fetch(`/api/service-map?limit=500&merge=${merge}`);
        let graph = await response.json();
        loadPosture();

        // Filter out TinyOlly nodes and edges
        if (graph.nodes) {
            graph.nodes = graph.nodes.filter(filterTinyOllyData);
        }
        if (graph.edges) {
            graph.edges = graph.edges.filter(edge => {
                return edge.source !== 'tinyolly-ui' && edge.target !== 'tinyolly-ui';
            });
        }

        renderServiceMap(graph);
    } catch (error) {
        console.error('Error loading service map:', error);
    }
}

async function loadPosture() {
    try {
        const p = await (await fetch('/api/mesh-posture')).json();
        const el = document.getElementById('map-posture');
        if (el) {
            el.textContent = postureSummary(p);
            el.title = (p.plaintext || []).map(e => `plaintext: ${e.source} → ${e.target}`)
                .concat((p.denied || []).map(e => `denied: ${e.source} → ${e.target} (${e.count})`)).join('\n');
        }
    } catch (error) {
        console.error('Error loading mesh posture:', error);
    }
}

export async function refreshServiceMap() {
    const response = await fetch('/api/service-map/refresh', { method: 'POST' });
    if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
    }
    await loadServiceMap();
}

export async function fetchTraceDetail(traceId) {
    const response = await fetch(`/api/traces/${encodeURIComponent(traceId)}`);
    return await response.json();
}

export async function loadServiceCatalog() {
    try {
        const response = await fetch('/api/service-catalog');
        let services = await response.json();

        // Filter out TinyOlly service if hide toggle is active
        services = services.filter(filterTinyOllyData);

        renderServiceCatalog(services);
    } catch (error) {
        console.error('Error loading service catalog:', error);
        document.getElementById('catalog-container').innerHTML = renderErrorState('Error loading service catalog');
    }
}

export async function refreshServiceCatalog() {
    const response = await fetch('/api/service-catalog/refresh', { method: 'POST' });
    if (!response.ok) {
        throw new Error(`HTTP error! status: ${response.status}`);
    }
    await loadServiceCatalog();
}

export async function loadCollector() {
    await loadOpampStatus();
}

export { initCollector };
