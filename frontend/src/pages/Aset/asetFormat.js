/** Helper konversi angka ke format Rupiah Indonesia (Rp pemisah ribuan titik dan koma desimal). */
export const formatRupiahDisplay = (val) => {
    if (val === null || val === undefined || val === '') return '';
    const clean = String(val).replace(/Rp\s?/i, '').trim();
    if (!clean) return '';

    let intRaw = '';
    let decDigits = '';
    let hasTrailingComma = false;

    if (clean.includes(',')) {
        const parts = clean.split(',');
        intRaw = parts[0].replace(/\D/g, '');
        decDigits = parts.slice(1).join('').replace(/\D/g, '').slice(0, 2);
        hasTrailingComma = clean.endsWith(',');
    } else if (clean.includes('.') && clean.split('.').length === 2 && clean.split('.')[1].length <= 2) {
        // Format desimal backend, contoh '2500000.00' atau '750000.50'
        const parts = clean.split('.');
        intRaw = parts[0].replace(/\D/g, '');
        decDigits = parts[1].replace(/\D/g, '').slice(0, 2);
    } else {
        intRaw = clean.replace(/\D/g, '');
    }

    if (!intRaw && !decDigits) return '';

    const intFormatted = intRaw ? new Intl.NumberFormat('id-ID').format(Number(intRaw)) : '0';
    let result = `Rp ${intFormatted}`;

    if (hasTrailingComma && !decDigits) {
        result += ',';
    } else if (decDigits && decDigits !== '00') {
        result += `,${decDigits}`;
    }

    return result;
};

/** Helper parsing string Rupiah ke numeric string untuk disimpan ke database (mis. '15000000' atau '15000000.50'). */
export const parseRupiahRaw = (displayStr) => {
    if (!displayStr) return '';
    const clean = String(displayStr).replace(/Rp\s?/i, '').trim();
    if (!clean) return '';

    const parts = clean.split(',');
    const intPart = parts[0].replace(/\D/g, '');
    const decPart = parts.length > 1 ? parts[1].replace(/\D/g, '').slice(0, 2) : '';

    if (!intPart && !decPart) return '';
    if (decPart && decPart !== '00') {
        return `${intPart || '0'}.${decPart}`;
    }
    return intPart;
};

/** Mengubah input Rupiah menjadi pasangan { display, raw } siap-pakai pada state form. */
export const handleRupiahInputChange = (inputVal) => {
    if (!inputVal || inputVal === 'Rp' || inputVal === 'Rp ') {
        return { display: '', raw: '' };
    }
    return {
        display: formatRupiahDisplay(inputVal),
        raw: parseRupiahRaw(inputVal),
    };
};
