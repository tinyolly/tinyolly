/**
 * Traces Module - Handles trace list and waterfall visualization
 */
import { formatTime, formatTraceId, formatDuration, copyToClipboard, downloadJson, getStatusCodeColor, formatRoute, renderJsonDetailView, renderActionButton, renderEmptyState, filterTableRows, getAttributeValue, navigateToTabWithFilter, copyJsonWithFeedback, downloadTelemetryJson, smoothScrollTo, extractServiceName, closeAllExpandedItems, renderTableHeader, renderLimitNote, preserveSearchFilter, setupCopyableIds, spanStatusLabel , escapeHtml } from './utils.js';
import { fetchTraceDetail, loadTraces } from './api.js';
import { matchesSearch, parseServiceQuery, traceForService } from './serviceQuery.js';
import { renderTraceMap, destroyTraceMap } from './traceMap.js';

let currentTraceId = null;
let currentTraceData = null;
let selectedSpanIndex = null;
let currentStatusFilter = 'all';
let lastTraces = [];
let renderedService = null;   // service whose view of each trace is on screen
export function renderTraces(traces) {
    const container = document.getElementById('traces-container');
    lastTraces = traces;
    renderedService = parseServiceQuery(document.getElementById('trace-search')?.value || '');

    if (traces.length === 0) {
        container.innerHTML = renderEmptyState('No traces yet. Send some data to get started!');
        return;
    }

    const headerRow = renderTableHeader([
        { label: 'Time', flex: '0 0 100px' },
        { label: 'ServiceName', flex: '0 0 120px' },
        { label: 'traceId', flex: '0 0 260px' },
        { label: 'Spans', flex: '0 0 60px', align: 'right' },
        { label: 'Duration', flex: '0 0 80px', align: 'right' },
        { label: 'Method', flex: '0 0 70px' },
        { label: 'Route / URL', flex: '1' },
        { label: 'Status', flex: '0 0 60px', align: 'right' }
    ]);

    const tracesHtml = traces.map(summary => {
        const trace = traceForService(summary, renderedService);
        const displayTraceId = formatTraceId(trace.trace_id);
        const startTime = formatTime(trace.start_time);

        // Determine method, route, and status
        const method = trace.root_span_method || '';
        const route = formatRoute({
            url: trace.root_span_url,
            server_name: trace.root_span_server_name,
            host: trace.root_span_host,
            scheme: trace.root_span_scheme,
            target: trace.root_span_target,
            route: trace.root_span_route,
            name: trace.root_span_name
        });

        const status = trace.root_span_status_code || spanStatusLabel(trace.root_span_status, trace.has_error);
        const statusColor = getStatusCodeColor(status);

        // Extract service name
        const serviceName = trace.service_name || trace.root_span_service_name || '-';

        return `
            <div class="trace-item data-table-row" data-trace-id="${escapeHtml(trace.trace_id)}" data-services="${escapeHtml(JSON.stringify(trace.services || [serviceName]))}">
                <div class="trace-time text-mono text-muted" style="flex: 0 0 100px;">${startTime}</div>
                <div class="trace-service text-truncate" style="flex: 0 0 120px;" title="${escapeHtml(serviceName)}">${escapeHtml(serviceName)}</div>
                <div class="trace-id text-mono text-muted" style="flex: 0 0 260px; font-size: 0.9em;"><span class="copyable-id" data-copy="${escapeHtml(trace.trace_id)}" title="Click to copy">${escapeHtml(displayTraceId)}</span></div>
                <div class="trace-spans text-muted" style="flex: 0 0 60px; text-align: right;">${trace.span_count}</div>
                <div class="trace-duration text-muted" style="flex: 0 0 80px; text-align: right;">${formatDuration(trace.duration_ms)}</div>
                <div class="trace-method text-primary font-bold text-truncate" style="flex: 0 0 70px;">${escapeHtml(method)}</div>
                <div class="trace-name font-medium text-truncate" style="flex: 1;">${route}</div>
                <div class="trace-status font-medium" style="flex: 0 0 60px; text-align: right; color: ${statusColor};">${escapeHtml(status || '-')}</div>
            </div>
        `;
    }).join('');

    // Preserve current search filter
    const searchFilter = preserveSearchFilter('trace-search', filterTraces);

    container.innerHTML = headerRow + tracesHtml;

    // Restore search filter
    searchFilter.restore();

    // Reapply filters (including status) after rendering
    filterTraces();

    // Add click handlers
    container.querySelectorAll('.trace-item').forEach(item => {
        item.addEventListener('click', () => showTraceDetail(item.dataset.traceId));
    });

    // Add copy-on-click for IDs
    setupCopyableIds(container);

    // Add search functionality
    const searchInput = document.getElementById('trace-search');
    if (searchInput) {
        searchInput.addEventListener('input', filterTraces);
    }
}

export function filterTraces() {
    const searchInput = document.getElementById('trace-search');
    if (!searchInput) return;

    const searchTerm = searchInput.value;
    // Rows differ between a service view and the whole-trace view
    if (lastTraces.length && parseServiceQuery(searchTerm) !== renderedService) {
        renderTraces(lastTraces);   // calls filterTraces again
        return;
    }
    const traceItems = document.querySelectorAll('#traces-container .trace-item');

    traceItems.forEach(row => {
        // Check status filter first
        let showByStatus = true;
        if (currentStatusFilter !== 'all') {
            const statusDiv = row.querySelector('.trace-status');
            if (statusDiv) {
                const statusText = statusDiv.textContent.trim();
                const statusCode = parseInt(statusText);
                if (!isNaN(statusCode)) {
                    if (currentStatusFilter === '2xx') {
                        showByStatus = statusCode >= 200 && statusCode < 300;
                    } else if (currentStatusFilter === '4xx') {
                        showByStatus = statusCode >= 400 && statusCode < 500;
                    } else if (currentStatusFilter === '5xx') {
                        showByStatus = statusCode >= 500 && statusCode < 600;
                    }
                } else {
                    // Non-numeric status (OK, ERR, etc.) - show based on context
                    showByStatus = currentStatusFilter === 'all';
                }
            }
        }

        // Check search filter
        let showBySearch = true;
        if (searchTerm) {
            showBySearch = matchesSearch(searchTerm, row.textContent, JSON.parse(row.dataset.services));
        }

        // Show row only if both filters pass
        row.style.display = (showByStatus && showBySearch) ? 'flex' : 'none';
    });
}

// Filter traces by status code range
export function filterTracesByStatus(status) {
    currentStatusFilter = status;

    // Update button states
    document.querySelectorAll('#traces-content .status-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.status === status);
    });

    // Apply combined filters
    filterTraces();
}

// Expose to window for onclick handlers
window.filterTracesByStatus = filterTracesByStatus;

export function clearTraceFilter() {
    const searchInput = document.getElementById('trace-search');
    if (searchInput) {
        searchInput.value = '';
    }
    // Reset status filter to 'all'
    currentStatusFilter = 'all';
    document.querySelectorAll('#traces-content .status-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.status === 'all');
    });
    filterTraces();
}

export async function showTraceDetail(traceId) {
    currentTraceId = traceId;

    // Update URL with traceId for deep linking
    const url = new URL(window.location);
    url.searchParams.set('tab', 'traces');
    url.searchParams.set('traceId', traceId);
    window.history.replaceState({ tab: 'traces', traceId }, '', url);

    // Show detail view, hide list
    document.getElementById('traces-list-view').style.display = 'none';
    document.getElementById('trace-detail-view').style.display = 'block';

    // Load trace details
    const trace = await fetchTraceDetail(traceId);
    if (trace) {
        await renderWaterfall(trace);
    }
}

export function showTracesList() {
    document.getElementById('traces-list-view').style.display = 'block';
    document.getElementById('trace-detail-view').style.display = 'none';
    currentTraceId = null;
    currentTraceData = null;
    destroyTraceMap();

    // Remove traceId from URL
    const url = new URL(window.location);
    url.searchParams.delete('traceId');
    window.history.replaceState({ tab: 'traces' }, '', url);

    loadTraces(); // Refresh list
}

export function toggleTraceJSON() {
    const jsonView = document.getElementById('trace-json-view');

    if (jsonView.style.display === 'none') {
        // Build buttons HTML
        const buttonsHtml = `
            ${renderActionButton('copy-trace-json-btn', 'Copy JSON', 'secondary')}
            ${renderActionButton('download-trace-json-btn', 'Download JSON', 'secondary')}
            ${renderActionButton('close-trace-json-btn', 'Close', 'secondary')}
            <span id="copy-trace-feedback"
                style="color: var(--success); font-size: 12px; display: none; margin-left: 8px;">Copied!</span>
        `;

        const title = `Trace JSON <span style="font-weight: normal; color: var(--text-muted); font-size: 0.9em; margin-left: 8px; font-family: 'JetBrains Mono', monospace;">(traceId: ${escapeHtml(formatTraceId(currentTraceId))})</span>`;

        jsonView.innerHTML = renderJsonDetailView(currentTraceData, title, buttonsHtml);
        jsonView.style.display = 'block';

        // Attach event handlers for the buttons
        document.getElementById('copy-trace-json-btn').onclick = (e) => {
            e.stopPropagation();
            copyTraceJSON();
        };

        document.getElementById('download-trace-json-btn').onclick = (e) => {
            e.stopPropagation();
            downloadTraceJSON();
        };

        document.getElementById('close-trace-json-btn').onclick = (e) => {
            e.stopPropagation();
            toggleTraceJSON();
        };

        // Scroll to JSON view
        smoothScrollTo(jsonView);
    } else {
        jsonView.style.display = 'none';
        jsonView.innerHTML = '';
    }
}

export function copyTraceJSON() {
    copyJsonWithFeedback(currentTraceData, 'copy-trace-feedback');
}

export function downloadTraceJSON() {
    downloadTelemetryJson(currentTraceData, 'trace', currentTraceId);
}

export function showLogsForTrace() {
    if (!currentTraceId) return;
    navigateToTabWithFilter('logs', 'log-search', currentTraceId, 'filterLogs');
}

async function renderWaterfall(trace) {
    const allSpans = trace.spans;
    currentTraceData = trace;
    selectedSpanIndex = null;

    // Filter out noisy ASGI internal sub-spans (http send, http receive)
    // These are low-level HTTP chunk spans that clutter the waterfall
    const filteredSpans = allSpans.filter(s => {
        const name = s.name || '';
        return !name.endsWith(' http send') && !name.endsWith(' http receive');
    });

    // For large traces, initially show only first 100 spans to avoid UI freeze
    const MAX_INITIAL_SPANS = 100;
    const isLargeTrace = filteredSpans.length > MAX_INITIAL_SPANS;
    const spans = isLargeTrace ? filteredSpans.slice(0, MAX_INITIAL_SPANS) : filteredSpans;

    // Find trace bounds (use all spans for accurate timeline)
    const startTimes = spans.map(s => s.startTimeUnixNano || s.start_time || 0);
    const endTimes = spans.map(s => s.endTimeUnixNano || s.end_time || 0);
    const traceStart = Math.min(...startTimes);
    const traceEnd = Math.max(...endTimes);
    const traceDuration = traceEnd - traceStart;
    const traceDurationMs = traceDuration / 1_000_000;

    const container = document.getElementById('trace-detail-container');
    const displayTraceId = formatTraceId(trace.trace_id);

    // Fetch logs for this trace
    let traceLogs = [];
    try {
        const response = await fetch(`/api/logs?trace_id=${trace.trace_id}`);
        if (response.ok) {
            traceLogs = await response.json();
        }
    } catch (e) {
        console.error('Error fetching trace logs:', e);
    }

    // Create time markers
    const timeMarkers = [0, 0.25, 0.5, 0.75, 1.0].map(fraction => {
        const timeMs = traceDurationMs * fraction;
        let className = 'time-marker';
        let positionStyle = `left: ${fraction * 100}%;`;

        if (fraction === 0) className += ' first';
        else if (fraction === 1.0) {
            className += ' last';
            positionStyle = '';
        }

        return `<div class="${className}" style="${positionStyle}">${timeMs.toFixed(2)}ms</div>`;
    }).join('');

    // Info about filtered spans
    const hiddenCount = allSpans.length - filteredSpans.length;
    const filteredNote = hiddenCount > 0 ? `
        <div style="font-size: 11px; color: var(--text-muted); margin-top: 4px;">
            ${hiddenCount} internal HTTP spans hidden. View "Trace JSON" for complete data.
        </div>
    ` : '';

    // Warning for large traces
    const largeTraceWarning = isLargeTrace ? `
        <div style="background: #fef3c7; border: 1px solid #f59e0b; border-radius: 6px; padding: 12px; margin: 12px 0; color: #92400e;">
            ⚠️ Large trace detected (${filteredSpans.length} spans). Showing first ${MAX_INITIAL_SPANS} spans for performance. Use "Trace JSON" to view complete data.
        </div>
    ` : '';

    // Render action buttons in a white box at the top
    const actionButtonsHtml = `
        <div class="json-detail-view" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 8px; padding: 16px; margin: 12px 0;">
            <div style="display: flex; justify-content: space-between; align-items: center;">
                <div style="font-size: 14px; font-weight: 600; color: var(--text-main);">
                    Trace: <span class="copyable-id" data-copy="${escapeHtml(trace.trace_id)}" title="Click to copy">${escapeHtml(displayTraceId)}</span>
                    <span style="font-weight: normal; color: var(--text-muted); font-size: 0.9em; margin-left: 8px;">
                        ${spans.length} spans - ${traceDurationMs.toFixed(2)}ms total
                    </span>
                    ${filteredNote}
                </div>
                <div style="display: flex; gap: 8px;">
                    ${renderActionButton('back-to-traces-btn', 'Back to Traces', 'primary')}
                    ${renderActionButton('copy-trace-link-btn', 'Copy Link', 'primary')}
                    ${renderActionButton('view-trace-json-btn', 'Trace JSON', 'primary')}
                    ${renderActionButton('view-trace-logs-btn', 'Logs', 'primary')}
                    ${renderActionButton('view-related-metrics-btn', 'Metrics', 'primary')}
                </div>
            </div>
        </div>
        ${largeTraceWarning}
    `;

    // Build logs section
    const logsHtml = traceLogs.length > 0 ? `
        <div style="margin: 16px 0; padding: 12px; background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 8px;">
            <div style="font-weight: 600; color: var(--text-main); margin-bottom: 8px; font-size: 13px;">
                Correlated Logs (${traceLogs.length})
            </div>
            <div style="max-height: 200px; overflow-y: auto;">
                ${traceLogs.map(log => {
        const timestamp = new Date(log.timestamp * 1000).toLocaleTimeString();
        const severity = log.severity || 'INFO';
        const severityColors = {
            'ERROR': '#ef4444',
            'WARN': '#f59e0b',
            'INFO': '#3b82f6',
            'DEBUG': '#6b7280'
        };
        const color = severityColors[severity] || '#6b7280';
        return `
                        <div class="correlated-log-row" style="padding: 6px; border-bottom: 1px solid var(--border-color); font-size: 11px; display: flex; gap: 12px; align-items: start; cursor: pointer;" title="Click to view in Logs tab">
                            <span style="font-family: monospace; color: var(--text-muted); white-space: nowrap;">${timestamp}</span>
                            <span style="font-weight: 600; color: ${color}; min-width: 50px;">${escapeHtml(severity)}</span>
                            <span style="flex: 1; color: var(--text-main);">${escapeHtml(log.message || '')}</span>
                        </div>
                    `;
    }).join('')}
            </div>
        </div>
    ` : `
        <div style="margin: 16px 0; padding: 10px 12px; background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 8px; font-size: 12px; color: var(--text-muted);">
            <span style="font-weight: 600; color: var(--text-main);">Correlated Logs (0)</span>
            &nbsp;No logs carry this trace ID. Logs only correlate when the application exports them with trace context (trace_id and span_id).
        </div>
    `;

    // Build a mapping from filtered index to original allSpans index
    const filteredToOriginal = spans.map(span => allSpans.indexOf(span));

    container.innerHTML = `
        ${actionButtonsHtml}
        <div id="trace-map-container"></div>
        ${logsHtml}
        <div class="waterfall">
            ${spans.map((span, idx) => {
        const startTime = span.startTimeUnixNano || span.start_time || 0;
        const endTime = span.endTimeUnixNano || span.end_time || 0;
        const duration = endTime - startTime;
        const offset = startTime - traceStart;

        const leftPercent = (offset / traceDuration) * 100;
        const widthPercent = (duration / traceDuration) * 100;
        const originalIdx = filteredToOriginal[idx];

        return `
                    <div class="span-row">
                        <div class="span-info">
                            <div class="span-name" title="${escapeHtml(span.name)}">${escapeHtml(span.name)}</div>
                            <div class="span-timeline">
                                <div class="span-bar" data-span-index="${originalIdx}" style="left: ${leftPercent}%; width: ${widthPercent}%;">
                                    ${duration > traceDuration * 0.1 ? (duration / 1_000_000).toFixed(2) + 'ms' : ''}
                                </div>
                            </div>
                            <div class="span-duration">${(duration / 1_000_000).toFixed(2)}ms</div>
                        </div>
                    </div>
                `;
    }).join('')}
        </div>
        <div class="time-axis">
            <div class="time-markers">
                ${timeMarkers}
            </div>
        </div>
        <div id="span-json-container"></div>
    `;

    // Add click handlers for span bars
    container.querySelectorAll('.span-bar').forEach(bar => {
        bar.addEventListener('click', (e) => {
            const spanIndex = parseInt(e.currentTarget.getAttribute('data-span-index'));
            showSpanJson(spanIndex);
        });
    });

    // Add copy-on-click for trace ID in header
    setupCopyableIds(container);

    // Add click handlers for correlated log rows
    container.querySelectorAll('.correlated-log-row').forEach(row => {
        row.addEventListener('click', () => showLogsForTrace());
    });

    // Render trace map automatically
    const mapContainer = document.getElementById('trace-map-container');
    if (mapContainer) {
        renderTraceMap(trace, mapContainer);
    }

    // Add click handlers for action buttons
    document.getElementById('back-to-traces-btn').addEventListener('click', showTracesList);
    document.getElementById('copy-trace-link-btn').addEventListener('click', () => {
        const linkUrl = new URL(window.location.origin + window.location.pathname);
        linkUrl.searchParams.set('tab', 'traces');
        linkUrl.searchParams.set('traceId', trace.trace_id);
        copyToClipboard(linkUrl.toString());
    });
    document.getElementById('view-trace-json-btn').addEventListener('click', toggleTraceJSON);
    document.getElementById('view-trace-logs-btn').addEventListener('click', showLogsForTrace);
    document.getElementById('view-related-metrics-btn').addEventListener('click', () => viewMetricsForTrace(trace));
}

function showSpanJson(spanIndex) {
    if (!currentTraceData || !currentTraceData.spans[spanIndex]) return;

    const span = currentTraceData.spans[spanIndex];
    const container = document.getElementById('span-json-container');

    document.querySelectorAll('.span-bar').forEach((bar, idx) => {
        bar.classList.toggle('selected', idx === spanIndex);
    });

    selectedSpanIndex = spanIndex;

    const buttonsHtml = `
        ${renderActionButton('copy-span-json-btn', 'Copy JSON', 'secondary')}
        ${renderActionButton('download-span-json-btn', 'Download JSON', 'secondary')}
        ${renderActionButton('close-span-json-btn', 'Close', 'secondary')}
        <span id="copy-span-json-feedback" style="color: var(--success); font-size: 12px; display: none; margin-left: 8px;">Copied!</span>
    `;

    const title = `
        Span: ${escapeHtml(span.name)}
        <span style="font-weight: normal; color: var(--text-muted); font-size: 0.9em; margin-left: 8px; font-family: 'JetBrains Mono', monospace;">
            (spanId: ${escapeHtml(span.spanId || span.span_id)})
        </span>
    `;

    container.innerHTML = renderJsonDetailView(span, title, buttonsHtml);

    // Attach handlers for the buttons
    document.getElementById('copy-span-json-btn').onclick = () => {
        copyJsonWithFeedback(span, 'copy-span-json-feedback');
    };

    document.getElementById('download-span-json-btn').onclick = () => {
        const spanId = span.spanId || span.span_id;
        downloadTelemetryJson(span, 'span', spanId);
    };

    document.getElementById('close-span-json-btn').onclick = () => {
        container.innerHTML = '';
        document.querySelectorAll('.span-bar').forEach(bar => bar.classList.remove('selected'));
        selectedSpanIndex = null;
    };
}

function viewMetricsForTrace(trace) {
    // Extract service name from root span
    if (!trace || !trace.spans || trace.spans.length === 0) return;

    // Find root span (no parent)
    const rootSpan = trace.spans.find(s => !s.parentSpanId && !s.parent_span_id) || trace.spans[0];

    // Extract service.name from span
    let serviceName = extractServiceName(rootSpan);

    // Calculate time range (±5 minutes around trace)
    const traceStartNano = rootSpan.startTimeUnixNano || rootSpan.start_time || 0;
    const traceStartSec = traceStartNano / 1_000_000_000;
    const fiveMinutes = 5 * 60;

    // Call global function to view metrics with filters
    if (window.viewMetricsForService) {
        window.viewMetricsForService(serviceName, traceStartSec - fiveMinutes, traceStartSec + fiveMinutes);
    }
}

// Close all expanded trace span details (in waterfall view)
window.closeAllTraceDetails = () => {
    closeAllExpandedItems({
        containers: ['#span-json-container', '#trace-json-view'],
        classes: [{ selector: '.span-bar', class: 'selected' }],
        callbacks: [() => { selectedSpanIndex = null; }]
    });
};

