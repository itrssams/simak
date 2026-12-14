/**
 * Format a numeric value into Indonesian Rupiah display string.
 * Integer values omit trailing ",00"; fractional values display comma decimals.
 */
export function formatRupiahDisplay(val, { prefix = 'Rp ', maxDecimals = 2 } = {}) {
    const num = Number(val || 0);
    if (!Number.isFinite(num)) return `${prefix}0`;
    const factor = Math.pow(10, maxDecimals);
    const rounded = Math.round(num * factor) / factor;
    const hasDecimal = !Number.isInteger(rounded);
    const formatted = rounded.toLocaleString('id-ID', {
        minimumFractionDigits: hasDecimal ? maxDecimals : 0,
        maximumFractionDigits: maxDecimals,
    });
    return `${prefix}${formatted}`;
}

/**
 * Parse raw user input or canonical dot-decimal numbers into numeric value and
 * formatted "Rp 1.234,56" draft text while preserving active trailing commas.
 */
export function parseRupiahInput(rawInput, { maxDecimals = 2 } = {}) {
    if (rawInput === '' || rawInput === null || rawInput === undefined) {
        return { numeric: 0, display: '', hasInput: false };
    }

    if (typeof rawInput === 'number') {
        if (!Number.isFinite(rawInput) || rawInput <= 0) {
            return { numeric: 0, display: '', hasInput: false };
        }
        const factor = Math.pow(10, maxDecimals);
        const rounded = Math.round(rawInput * factor) / factor;
        const [intStr, decStr] = String(rounded).split('.');
        const formattedInt = Number(intStr || 0).toLocaleString('id-ID');
        return {
            numeric: rounded,
            display: decStr ? `Rp ${formattedInt},${decStr}` : `Rp ${formattedInt}`,
            hasInput: true,
        };
    }

    const str = String(rawInput).trim();
    if (!str || /^rp\.?$/i.test(str)) {
        return { numeric: 0, display: '', hasInput: false };
    }

    // Raw dot-decimal paste or canonical state (no "Rp" prefix and no comma)
    if (!/rp/i.test(str) && !str.includes(',')) {
        const dotMatches = str.match(/\./g) || [];
        if (dotMatches.length === 1) {
            const dotIdx = str.indexOf('.');
            const intCandidate = str.slice(0, dotIdx).replace(/\D/g, '');
            const decCandidate = str.slice(dotIdx + 1).replace(/\D/g, '');
            if (decCandidate.length <= maxDecimals) {
                const intNum = Number(intCandidate || 0);
                const formattedInt = intNum.toLocaleString('id-ID');
                if (dotIdx === str.length - 1) {
                    return { numeric: intNum, display: `Rp ${formattedInt},`, hasInput: true };
                }
                const trimmedDec = decCandidate.slice(0, maxDecimals);
                const numeric = Number(`${intNum}.${trimmedDec}`);
                return {
                    numeric: Number.isFinite(numeric) ? numeric : 0,
                    display: trimmedDec ? `Rp ${formattedInt},${trimmedDec}` : `Rp ${formattedInt}`,
                    hasInput: true,
                };
            }
        }
    }

    // Remove currency prefix and treat dots as thousand separators; comma is decimal
    const stripped = str.replace(/rp\s*/gi, '').replace(/[^\d,]/g, '');
    if (!stripped) {
        return { numeric: 0, display: '', hasInput: false };
    }

    const commaIdx = stripped.indexOf(',');
    if (commaIdx !== -1) {
        const intPartRaw = stripped.slice(0, commaIdx).replace(/[^\d]/g, '');
        const decPartRaw = stripped.slice(commaIdx + 1).replace(/[^\d]/g, '').slice(0, maxDecimals);
        const intNum = Number(intPartRaw || 0);
        const formattedInt = intNum.toLocaleString('id-ID');
        if (commaIdx === stripped.length - 1 || decPartRaw === '') {
            return {
                numeric: intNum,
                display: `Rp ${formattedInt},`,
                hasInput: true,
            };
        }
        const numeric = Number(`${intNum}.${decPartRaw}`);
        return {
            numeric: Number.isFinite(numeric) ? numeric : 0,
            display: `Rp ${formattedInt},${decPartRaw}`,
            hasInput: true,
        };
    }

    const digitsOnly = stripped.replace(/[^\d]/g, '');
    if (!digitsOnly) {
        return { numeric: 0, display: '', hasInput: false };
    }
    const intNum = Number(digitsOnly);
    return {
        numeric: intNum,
        display: `Rp ${intNum.toLocaleString('id-ID')}`,
        hasInput: true,
    };
}
