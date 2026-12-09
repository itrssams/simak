import { compressImage, formatFileSize } from '../../utils/imageCompression';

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

const ASET_IMAGE_EXT_RE = /\.(jpe?g|png|webp|jfif|bmp|gif)$/i;
const MAX_PRE_COMPRESS_BYTES = 25 * 1024 * 1024;

export const isAsetImageCandidate = (file) => {
    if (!file) return false;
    if (file.type && file.type.startsWith('image/')) return true;
    return ASET_IMAGE_EXT_RE.test(file.name || '');
};

const attachAsetFileMeta = (outFile, rawFile, compressed) => {
    if (!outFile) return outFile;
    const originalSize = Number(rawFile?.size ?? outFile.size ?? 0);
    const finalSize = Number(outFile.size ?? 0);
    const savedBytes = Math.max(0, originalSize - finalSize);
    const savedPercent = originalSize > 0 ? Math.round((savedBytes / originalSize) * 100) : 0;
    const isImage = isAsetImageCandidate(rawFile || outFile);
    try {
        Object.defineProperty(outFile, '_asetCompressionMeta', {
            value: {
                originalName: rawFile?.name || outFile.name,
                finalName: outFile.name,
                originalSize,
                finalSize,
                originalSizeText: formatFileSize(originalSize),
                finalSizeText: formatFileSize(finalSize),
                savedBytes,
                savedPercent,
                isImage,
                compressed: Boolean(compressed && finalSize < originalSize),
            },
            configurable: true,
        });
    } catch {
        // Fallback aman jika defineProperty dibatasi browser
    }
    return outFile;
};

export const getAsetFileMeta = (file) => {
    if (!file) return null;
    if (file._asetCompressionMeta) return file._asetCompressionMeta;
    const size = Number(file.size ?? 0);
    return {
        originalName: file.name || 'file',
        finalName: file.name || 'file',
        originalSize: size,
        finalSize: size,
        originalSizeText: formatFileSize(size),
        finalSizeText: formatFileSize(size),
        savedBytes: 0,
        savedPercent: 0,
        isImage: isAsetImageCandidate(file),
        compressed: false,
    };
};

/**
 * Kompres file foto upload di sisi klien memakai utilitas global imageCompression.
 * Bila allowDocument=true, file non-gambar (PDF/Word/Excel) dibiarkan apa adanya.
 */
export const prepareAsetImageFile = async (file, options = {}) => {
    if (!file) return { file: null, compressed: false, error: null };
    const {
        allowDocument = false,
        maxSizeMB = 0.5,
        maxWidthOrHeight = 1920,
        quality = 0.78,
    } = options;

    if (!isAsetImageCandidate(file)) {
        if (allowDocument) {
            return { file: attachAsetFileMeta(file, file, false), compressed: false, error: null };
        }
        return { file: null, compressed: false, error: 'File harus berupa foto (JPEG, PNG, atau WebP).' };
    }

    if (file.size > MAX_PRE_COMPRESS_BYTES) {
        return {
            file: null,
            compressed: false,
            error: `Ukuran foto terlalu besar (${formatFileSize(file.size)}, maksimal 25 MB).`,
        };
    }

    try {
        const compressedFile = await compressImage(file, {
            maxSizeMB,
            maxWidthOrHeight,
            quality,
            fileType: 'image/jpeg',
        });
        if (compressedFile && compressedFile.size > 0 && compressedFile.size < file.size) {
            const tagged = attachAsetFileMeta(compressedFile, file, true);
            return { file: tagged, compressed: true, ...tagged._asetCompressionMeta, error: null };
        }
        const tagged = attachAsetFileMeta(file, file, false);
        return { file: tagged, compressed: false, ...tagged._asetCompressionMeta, error: null };
    } catch {
        const tagged = attachAsetFileMeta(file, file, false);
        return { file: tagged, compressed: false, ...tagged._asetCompressionMeta, error: null };
    }
};
