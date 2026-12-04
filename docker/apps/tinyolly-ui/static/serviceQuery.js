/**
 * Search box syntax: "service:<name>" matches the service exactly; anything else is a text search.
 */
const PREFIX = 'service:';

export function serviceQuery(name) {
    return PREFIX + name;
}

export function parseServiceQuery(term) {
    return term.startsWith(PREFIX) ? term.slice(PREFIX.length).trim() || null : null;
}

export function matchesSearch(term, rowText, services) {
    const service = parseServiceQuery(term);
    if (service !== null) return services.includes(service);
    return rowText.toLowerCase().includes(term.toLowerCase());
}

/** A trace summary as seen by one service: its entry span's name, route, status and duration */
export function traceForService(trace, service) {
    const entry = service === null ? undefined : trace.service_entries?.[service];
    if (!entry) return trace;
    return {
        ...trace,
        service_name: service,
        duration_ms: entry.duration_ms,
        root_span_name: entry.name,
        root_span_method: entry.method,
        root_span_route: entry.route,
        root_span_url: entry.url,
        root_span_server_name: entry.server_name,
        root_span_host: entry.host,
        root_span_scheme: entry.scheme,
        root_span_target: entry.target,
        root_span_status_code: entry.status_code,
        root_span_status: entry.status,
        has_error: false   // the status shown is this span's own
    };
}
