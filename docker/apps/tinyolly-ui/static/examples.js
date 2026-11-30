/**
 * Sample queries for the Explore box. Ranges are literal: the box does not expand $__rate_interval.
 */
const requests = 'agentgateway_requests_total';
const calls = 'traces_span_metrics_calls';
const duration = 'traces_span_metrics_duration_bucket';
const errors = `sum by (service_name) (rate(${calls}{status_code="STATUS_CODE_ERROR"}[5m]))`;

export const EXAMPLES = [
    ['Gateway requests/s by status', requests, `sum by (gateway, status) (rate(${requests}[1m]))`],
    ['Gateway requests per route, last 5 min', requests, `sum by (route) (increase(${requests}[5m]))`],
    ['MCP calls/s by method', 'agentgateway_mcp_requests_total', 'sum by (method) (rate(agentgateway_mcp_requests_total[1m]))'],
    ['LLM tokens/s, input and output', 'agentgateway_gen_ai_client_token_usage_sum',
        'sum by (gen_ai_token_type) (rate(agentgateway_gen_ai_client_token_usage_sum[5m]))'],
    ['LLM request time, p95 by route', 'agentgateway_gen_ai_server_request_duration_bucket',
        'histogram_quantile(0.95, sum by (le, route) (rate(agentgateway_gen_ai_server_request_duration_bucket[5m])))'],
    ['Spans/s by service', calls, `sum by (service_name) (rate(${calls}[5m]))`],
    ['Error ratio by service', calls, `${errors} / sum by (service_name) (rate(${calls}[5m]))`],
    ['Span duration p95 by service', duration,
        `histogram_quantile(0.95, sum by (le, service_name) (rate(${duration}[5m])))`],
    ['HTTP server requests/s by job', 'http_server_duration_count', 'sum by (job) (rate(http_server_duration_count[5m]))'],
    ['Ready containers by namespace', 'k8s_container_ready', 'sum by (namespace) (k8s_container_ready)'],
].map(([title, metric, query]) => ({ title, metric, query }));

/** Only the samples whose metric is stored here; all of them while the names are still unknown. */
export function availableExamples(names, examples = EXAMPLES) {
    if (!names.length) return examples;
    const stored = new Set(names);
    return examples.filter(example => stored.has(example.metric));
}
