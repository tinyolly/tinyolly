/** Utils Module - Shared formatting and data manipulation functions across all UI modules */

/** Converts nanosecond timestamp to HH:mm:ss.SSS format */
export function formatTime(ns) {
    const d = new Date(ns / 1000000);
    return d.toLocaleTimeString([], { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3 });
}

/** Strips leading zeros from trace/span IDs for cleaner display */
export function formatTraceId(id) {
    return id.replace(/^0+(?=.)/, '');
}

/** Sets up click-to-copy handlers on all .copyable-id elements within a container */
export function setupCopyableIds(container) {
    container.querySelectorAll('.copyable-id').forEach(el => {
        el.style.cursor = 'pointer';
        el.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const text = el.dataset.copy || el.textContent.trim();
            const orig = el.textContent;
            // Try clipboard API first, fall back to execCommand
            const copyFallback = () => {
                const ta = document.createElement('textarea');
                ta.value = text;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                document.execCommand('copy');
                document.body.removeChild(ta);
            };
            const showFeedback = () => {
                el.classList.add('copied');
                el.textContent = 'Copied!';
                setTimeout(() => {
                    el.textContent = orig;
                    el.classList.remove('copied');
                }, 1000);
            };
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text).then(showFeedback).catch(() => {
                    copyFallback();
                    showFeedback();
                });
            } else {
                copyFallback();
                showFeedback();
            }
        });
    });
}

/** Formats duration in ms to appropriate unit (µs/ms/s) */
export function formatDuration(ms) {
    if (ms < 1) return `${(ms * 1000).toFixed(0)}µs`;
    if (ms < 1000) return `${ms.toFixed(0)}ms`;
    return `${(ms / 1000).toFixed(2)}s`;
}

/** Generates stable ID for log entries combining timestamp and message prefix */
export function getLogStableId(log) {
    return `${log.timestamp}-${log.message}`.substring(0, 50);
}

/** Copies text to clipboard and displays temporary feedback message */
export function copyToClipboard(text, feedbackElement) {
    navigator.clipboard.writeText(text).then(() => {
        feedbackElement.style.display = 'inline';
        setTimeout(() => {
            feedbackElement.style.display = 'none';
        }, 2000);
    }).catch(err => {
        console.error('Failed to copy:', err);
        feedbackElement.textContent = 'Copy failed';
        feedbackElement.style.color = 'var(--error)';
        feedbackElement.style.display = 'inline';
    });
}

/** Downloads JSON data as a file with specified filename */
export function downloadJson(data, filename) {
    const jsonContent = JSON.stringify(data, null, 2);
    const blob = new Blob([jsonContent], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

/** Debounces function execution to prevent rapid consecutive calls */
export function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

let chartJsPromise = null;

/** Lazy loads Chart.js and date-fns adapter libraries, returns cached promise if already loading */
export function loadChartJs() {
    if (window.Chart && window.Chart._adapters) {
        return Promise.resolve(window.Chart);
    }

    if (chartJsPromise) {
        return chartJsPromise;
    }

    chartJsPromise = new Promise((resolve, reject) => {
        // Load Chart.js first
        const chartScript = document.createElement('script');
        chartScript.src = 'https://cdn.jsdelivr.net/npm/chart.js@4.6.1/dist/chart.umd.min.js';

        chartScript.onload = () => {
            // Then load the date adapter for time scales
            const adapterScript = document.createElement('script');
            adapterScript.src = 'https://cdn.jsdelivr.net/npm/chartjs-adapter-date-fns@3.0.0/dist/chartjs-adapter-date-fns.bundle.min.js';
            adapterScript.onload = () => resolve(window.Chart);
            adapterScript.onerror = () => reject(new Error('Failed to load Chart.js date adapter'));
            document.head.appendChild(adapterScript);
        };

        chartScript.onerror = () => reject(new Error('Failed to load Chart.js'));
        document.head.appendChild(chartScript);
    });

    return chartJsPromise;
}

/** Converts Unix seconds timestamp to HH:mm:ss.SSS format */
export function formatTimestamp(seconds) {
    return new Date(seconds * 1000).toLocaleTimeString([], {
        hour12: false,
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        fractionalSecondDigits: 3
    });
}

/**
 * Status label for a span/trace: 'OK', 'ERR' or ''. OTLP status code may be a number (1/2) or an enum name
 * (STATUS_CODE_OK / STATUS_CODE_ERROR) depending on the ingest path; hasError marks a trace with any failed span.
 */
export function spanStatusLabel(status, hasError) {
    const code = status && status.code;
    if (hasError || code === 2 || code === '2' || code === 'STATUS_CODE_ERROR' || code === 'ERROR') return 'ERR';
    if (code === 1 || code === '1' || code === 'STATUS_CODE_OK' || code === 'OK') return 'OK';
    return '';
}

/** Returns color for HTTP status code (green=2xx/3xx, orange=4xx, red=5xx) */
export function getStatusCodeColor(status) {
    if (!status) return 'var(--text-muted)';
    const s = String(status);
    if (s.startsWith('2') || s.startsWith('3') || s === 'OK') return 'var(--success-text)';
    if (s.startsWith('4')) return '#f59e0b';
    if (s.startsWith('5') || s === 'ERR') return 'var(--error-text)';
    return 'var(--text-muted)';
}

/** Formats span route/URL with styled protocol/host prefix and pathname */
/** Returns the span's route as HTML (already escaped). */
export function formatRoute(span) {
    // Handle trace root span object structure which might have different keys
    const urlStr = span.url || span.root_span_url;
    const serverName = span.server_name || span.host || span.root_span_server_name || span.root_span_host;
    const scheme = span.scheme || span.root_span_scheme;
    const target = span.target || span.route || span.root_span_target || span.root_span_route;

    if (urlStr) {
        try {
            const url = new URL(urlStr);
            return `<span style="color: var(--text-muted); font-weight: normal;">${escapeHtml(url.protocol)}//${escapeHtml(url.host)}</span>${escapeHtml(url.pathname)}${escapeHtml(url.search)}`;
        } catch (e) {
            return escapeHtml(urlStr);
        }
    } else if (serverName) {
        const schemeStr = scheme ? scheme + '://' : '';
        return `<span style="color: var(--text-muted); font-weight: normal;">${escapeHtml(schemeStr)}${escapeHtml(serverName)}</span>${escapeHtml(target || '')}`;
    }
    return escapeHtml(span.route || span.name || span.root_span_route || span.root_span_name || '');
}

let jsonViewSeq = 0;

/** Renders JSON data in a styled detail view. `title` and `buttonsHtml` are trusted HTML; the data is escaped. */
export function renderJsonDetailView(data, title, buttonsHtml) {
    // For large objects, use lazy rendering to avoid UI freeze
    const dataSize = JSON.stringify(data).length;
    const isLarge = dataSize > 50000; // 50KB threshold

    const jsonContent = isLarge
        ? '<div style="text-align: center; padding: 20px; color: var(--text-muted);">Rendering large JSON...</div>'
        : `<pre style="font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--text-main); margin: 0; white-space: pre-wrap; word-wrap: break-word; line-height: 1.5;">${escapeHtml(JSON.stringify(data, null, 2))}</pre>`;
    const containerId = `json-content-${++jsonViewSeq}`;

    const html = `
        <div class="json-detail-view" style="background: var(--bg-card); border: 1px solid var(--border-color); border-radius: 8px; padding: 16px; margin: 12px 0;">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; padding-bottom: 12px; border-bottom: 1px solid var(--border-color);">
                <div style="font-size: 14px; font-weight: 600; color: var(--text-main);">
                    ${title}
                </div>
                <div style="display: flex; gap: 8px;">
                    ${buttonsHtml}
                </div>
            </div>
            <div class="json-content-container" id="${containerId}" style="background: var(--bg-hover); border: 1px solid var(--border-color); border-radius: 6px; padding: 12px; overflow: auto; max-height: 500px;">
                ${jsonContent}
            </div>
        </div>
    `;

    // If large, render async after DOM update
    if (isLarge) {
        setTimeout(() => {
            const container = document.getElementById(containerId);
            if (container) {
                const pre = document.createElement('pre');
                pre.style.cssText = "font-family: 'JetBrains Mono', monospace; font-size: 11px; color: var(--text-main); margin: 0; white-space: pre-wrap; word-wrap: break-word; line-height: 1.5;";
                pre.textContent = JSON.stringify(data, null, 2);
                container.replaceChildren(pre);
            }
        }, 10);
    }

    return html;
}


/** Returns color for log severity level (red=ERROR, orange=WARN, blue=INFO, purple=DEBUG) */
export function getSeverityColor(severity) {
    if (!severity) return 'var(--text-muted)';
    const s = String(severity).toUpperCase();
    if (s === 'ERROR' || s === 'CRITICAL' || s === 'FATAL') return 'var(--error-text)';
    if (s === 'WARN' || s === 'WARNING') return '#f59e0b'; // Orange
    if (s === 'INFO') return 'var(--success-text)';
    if (s === 'DEBUG' || s === 'TRACE') return '#8b5cf6'; // Purple
    return 'var(--text-muted)';
}

/** Renders styled button with primary (blue) or secondary (gray) theme */
export function renderActionButton(id, label, style = 'secondary', size = 'default') {
    const isPrimary = style === 'primary';
    const baseClass = 'action-btn';
    const themeClass = isPrimary ? 'action-btn-primary' : 'action-btn-secondary';
    const sizeClass = size === 'dense' ? 'action-btn-dense' : '';

    return `<button id="${escapeHtml(id)}" class="${baseClass} ${themeClass} ${sizeClass}">${label}</button>`;
}

/** Renders empty state with TinyOlly logo and message */
export function renderEmptyState(message) {
    // Use dimmed TinyOlly logo for empty states for consistency
    return `
        <div class="empty">
            <div class="empty-icon">
                <img src="/static/logo.svg" alt="" style="height: 48px; width: 48px; opacity: 0.3;">
            </div>
            <div>${message}</div>
        </div>
    `;
}

/** Renders error state with warning icon and message */
export function renderErrorState(message) {
    return `<div class="empty"><div class="empty-icon">⚠️</div><div>${escapeHtml(message)}</div></div>`;
}

/** Renders loading spinner with TinyOlly logo and optional message */
export function renderLoadingState(message = 'Loading...') {
    return `
        <div class="loading">
            <img src="/static/logo.svg" alt="Loading..." style="height: 48px; width: 48px; animation: spin 1.5s linear infinite;">
            <div style="margin-top: 12px;">${message}</div>
        </div>
    `;
}

/** Renders table header row with column definitions for consistent styling */
export function renderTableHeader(columns) {
    const columnsHtml = columns.map(col => {
        const align = col.align ? `text-align: ${col.align};` : '';
        // Extract flex value - handle both "flex: 0 0 100px" format and just the value
        let flexValue = col.flex;
        if (flexValue.includes('flex:')) {
            flexValue = flexValue.replace('flex:', '').trim();
        }
        // Handle min-width if present (e.g., "1; min-width: 200px")
        const minWidthMatch = flexValue.match(/min-width:\s*(\d+px)/);
        const minWidth = minWidthMatch ? `min-width: ${minWidthMatch[1]};` : '';
        // Remove min-width from flex value if present
        flexValue = flexValue.replace(/;\s*min-width:\s*\d+px/, '').trim();
        return `<div style="flex: ${flexValue}; ${minWidth}${align}">${col.label}</div>`;
    }).join('');

    return `
        <div class="data-table-header">
            ${columnsHtml}
        </div>
    `;
}

/** The value of a CSS variable, for canvas drawing (fillStyle ignores 'var(--x)'). */
export function themeColor(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || '#888888';
}

const HTML_ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };

/**
 * Escapes text for HTML: safe in element content and in quoted attribute values.
 * Use for every telemetry-derived string put into innerHTML. Not for inline JS (onclick="...").
 */
export function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    return String(text).replace(/[&<>"']/g, c => HTML_ESCAPES[c]);
}


/** Attaches hover background color effects to DOM elements */
export function attachHoverEffects(elements, hoverColor = 'var(--bg-hover)') {
    elements.forEach(el => {
        el.addEventListener('mouseenter', () => {
            el.style.background = hoverColor;
        });
        el.addEventListener('mouseleave', () => {
            el.style.background = 'transparent';
        });
    });
}


/** Filters table rows by search term across specified CSS selectors or entire row content */
export function filterTableRows(rows, searchTerm, selectors, displayStyle = 'flex') {
    const term = searchTerm.toLowerCase().trim();

    rows.forEach(row => {
        if (!term) {
            row.style.display = displayStyle;
            row.classList.remove('hidden');
            return;
        }

        let matches = false;

        // If selector is '*', search entire row text content
        if (selectors.length === 1 && selectors[0] === '*') {
            matches = row.textContent.toLowerCase().includes(term);
        } else {
            // Otherwise, search specific selectors
            matches = selectors.some(selector => {
                const element = row.querySelector(selector);
                return element && element.textContent.toLowerCase().includes(term);
            });
        }

        if (matches) {
            row.style.display = displayStyle;
            row.classList.remove('hidden');
        } else {
            row.style.display = 'none';
            row.classList.add('hidden');
        }
    });
}

/** Returns color from predefined palette by index (cycles through 10 colors) */
export function getColorForIndex(idx) {
    const colors = [
        '#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6',
        '#ec4899', '#06b6d4', '#84cc16', '#f97316', '#6366f1'
    ];
    return colors[idx % colors.length];
}

/** Sorts array of objects by column in ascending or descending order (modifies in place) */
export function sortItems(items, column, direction = 'asc') {
    items.sort((a, b) => {
        let aVal = a[column];
        let bVal = b[column];

        // Handle null/undefined - put at end
        if (aVal === null || aVal === undefined) return 1;
        if (bVal === null || bVal === undefined) return -1;

        // Compare based on type
        let comparison = 0;
        if (typeof aVal === 'string') {
            comparison = aVal.localeCompare(bVal);
        } else {
            comparison = aVal - bVal;
        }

        return direction === 'asc' ? comparison : -comparison;
    });
    return items;
}

/** Extracts OTEL attribute value from span/log, checking multiple key formats */
export function getAttributeValue(item, keys) {
    const attributes = item.attributes || [];

    // Handle array format (OTEL)
    if (Array.isArray(attributes)) {
        for (const key of keys) {
            const attr = attributes.find(a => a.key === key);
            if (attr && attr.value) {
                return attr.value.stringValue || attr.value.intValue || attr.value;
            }
        }
    }
    // Handle object format
    else if (typeof attributes === 'object') {
        for (const key of keys) {
            if (attributes[key] !== undefined) {
                return attributes[key];
            }
        }
    }

    return null;
}

/** Creates modal dialog overlay with title, content, and buttons with handlers */
/** Opens a modal. `title` is plain text (escaped); `contentHtml` is trusted HTML. */
export function createModal(title, contentHtml, buttons = []) {
    const modal = document.createElement('div');
    modal.style.cssText = 'position: fixed; top: 0; left: 0; right: 0; bottom: 0; background: rgba(0,0,0,0.5); display: flex; align-items: center; justify-content: center; z-index: 10000;';

    const buttonsHtml = buttons.map(btn =>
        renderActionButton(btn.id, btn.label, btn.style || 'secondary')
    ).join('');

    modal.innerHTML = `
        <div style="background: var(--bg-card); border-radius: 8px; padding: 24px; max-width: 600px; max-height: 80vh; overflow: auto; box-shadow: var(--shadow);">
            <h3 style="margin: 0 0 16px 0; font-size: 16px;">${escapeHtml(title)}</h3>
            <div style="margin-bottom: 20px;">
                ${contentHtml}
            </div>
            <div style="display: flex; gap: 10px; justify-content: flex-end;">
                ${buttonsHtml}
            </div>
        </div>
    `;

    // Attach button handlers
    buttons.forEach(btn => {
        const buttonEl = modal.querySelector(`#${btn.id}`);
        if (buttonEl && btn.handler) {
            buttonEl.onclick = () => btn.handler(modal);
        }
    });

    // Close on background click
    modal.onclick = (e) => {
        if (e.target === modal) {
            document.body.removeChild(modal);
        }
    };

    document.body.appendChild(modal);
    return modal;
}

/** Closes and removes modal from DOM */
export function closeModal(modal) {
    if (modal && modal.parentNode) {
        document.body.removeChild(modal);
    }
}

/** Extracts service.name from OTEL entity (span/trace/log) resource or attributes */
export function extractServiceName(entity) {
    if (!entity) return null;

    // Direct properties
    if (entity.service_name) return entity.service_name;
    if (entity.serviceName) return entity.serviceName;

    // Check resource attributes (OTEL format)
    if (entity.resource && entity.resource['service.name']) {
        return entity.resource['service.name'];
    }

    // Check attributes
    return getAttributeValue(entity, ['service.name']);
}

/** Switches to tab, sets filter input value, and triggers filter function after delay */
export function navigateToTabWithFilter(tabName, inputId, filterValue, filterFnName, delay = 300) {
    if (window.switchTab) {
        window.switchTab(tabName);
    }

    setTimeout(() => {
        const input = document.getElementById(inputId);
        if (input) {
            input.value = filterValue;
            // Trigger the filter function
            if (window[filterFnName]) {
                window[filterFnName]();
            }
        }
    }, delay);
}

/** Copies JSON data to clipboard and shows temporary feedback message */
export function copyJsonWithFeedback(data, feedbackElementId) {
    const feedback = document.getElementById(feedbackElementId);
    copyToClipboard(JSON.stringify(data, null, 2), feedback);
}

/** Downloads telemetry JSON with consistent filename format (type-id.json) */
export function downloadTelemetryJson(data, type, id) {
    const filename = `${type}-${id}.json`;
    downloadJson(data, filename);
}

/** Smoothly scrolls element into view with configurable alignment */
export function smoothScrollTo(element, block = 'nearest') {
    if (element) {
        element.scrollIntoView({ behavior: 'smooth', block });
    }
}

/** Returns sort indicator arrow (↑/↓) for table headers based on current sort state */
export function getSortIndicator(column, currentSort) {
    if (!currentSort || currentSort.column !== column) return '⇅';
    return currentSort.direction === 'asc' ? '↑' : '↓';
}

/** Destroys Chart.js instance and removes from tracking map */
export function destroyChart(chartId, chartInstancesMap) {
    if (chartInstancesMap && chartInstancesMap[chartId]) {
        chartInstancesMap[chartId].destroy();
        delete chartInstancesMap[chartId];
    }
}


/** Closes all expanded UI items (views/modals/details) based on config selectors and callbacks */
export function closeAllExpandedItems(config) {

    if (config.containers) {
        config.containers.forEach(selector => {
            const elements = document.querySelectorAll(selector);
            elements.forEach(el => {
                if (el.remove) el.remove();
                else {
                    el.style.display = 'none';
                    el.innerHTML = '';
                }
            });
        });
    }

    if (config.classes) {
        config.classes.forEach(item => {
            document.querySelectorAll(item.selector).forEach(el => {
                if (item.class) {
                    el.classList.remove(item.class);
                }
                if (item.style) {
                    for (const [prop, value] of Object.entries(item.style)) {
                        el.style[prop] = value;
                    }
                }
            });
        });
    }

    if (config.callbacks) {
        config.callbacks.forEach(fn => {
            if (typeof fn === 'function') fn();
        });
    }
}

/** Formats a number with commas for readability */
export function formatCount(count) {
    if (count === null || count === undefined) return '-';
    return count.toLocaleString();
}

/** Renders limit/pagination note */
export function renderLimitNote(current, total, customMessage) {
    if (customMessage) {
        return `<div style="padding: 10px; text-align: center; color: var(--text-muted); font-size: 12px;">${customMessage}</div>`;
    }
    if (current === total) {
        return '';
    }
    return `<div style="padding: 10px; text-align: center; color: var(--text-muted); font-size: 12px;">Showing ${current} of ${total} items</div>`;
}

/** Preserves and restores search filter value during re-renders */
export function preserveSearchFilter(inputId, filterFn) {
    const searchInput = document.getElementById(inputId);
    const savedValue = searchInput ? searchInput.value : '';

    return {
        savedValue,
        restore() {
            if (savedValue && searchInput) {
                searchInput.value = savedValue;
                if (filterFn) {
                    setTimeout(() => filterFn(), 10);
                }
            }
        }
    };
}
