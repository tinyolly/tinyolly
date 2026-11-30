/**
 * Value formatting for the dashboard units the renderer knows.
 */
function plain(value) {
    const size = Math.abs(value);
    for (const [limit, suffix] of [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']]) {
        if (size >= limit) return `${Number((value / limit).toPrecision(3))}${suffix}`;
    }
    return String(Number(value.toPrecision(3)));
}

const KNOWN = new Set(['', 'none', 'short', 'reqps', 'bytes', 's', 'ms', 'currencyUSD', 'tps']);

export function knownUnit(unit) {
    return KNOWN.has(unit);
}

export function formatUnit(value, unit) {
    if (Number.isNaN(value)) return 'NaN';
    if (!Number.isFinite(value)) return value > 0 ? '+Inf' : '-Inf';
    switch (unit) {
        case 'reqps':
            return `${plain(value)} req/s`;
        case 'tps':
            return `${plain(value)} tps`;
        case 'bytes': {
            const size = Math.abs(value);
            for (const [limit, suffix] of [[1024 ** 4, 'TiB'], [1024 ** 3, 'GiB'], [1024 ** 2, 'MiB'], [1024, 'KiB']]) {
                if (size >= limit) return `${Number((value / limit).toPrecision(3))} ${suffix}`;
            }
            return `${Number(value.toFixed(size < 10 ? 2 : 0))} B`;  // 1023 stays 1023
        }
        case 'ms':
            return formatUnit(value / 1000, 's');
        case 's': {
            if (value === 0) return '0 s';
            const size = Math.abs(value);
            if (size < 1e-6) return `${Number((value * 1e9).toPrecision(3))} ns`;
            if (size < 1e-3) return `${Number((value * 1e6).toPrecision(3))} µs`;
            if (size < 1) return `${Number((value * 1e3).toPrecision(3))} ms`;
            if (size < 60) return `${Number(value.toPrecision(3))} s`;
            if (size < 3600) return `${Number((value / 60).toPrecision(3))} min`;
            return `${Number((value / 3600).toPrecision(3))} h`;
        }
        case 'currencyUSD': {
            if (value === 0) return '$0';
            const size = Math.abs(value);
            const sign = value < 0 ? '-' : '';
            if (size >= 1000) return `${sign}$${plain(size)}`;
            if (size >= 0.01) return `${sign}$${size.toFixed(2)}`;
            return `${sign}$${Number(size.toPrecision(2))}`;
        }
        default:
            return plain(value);
    }
}
