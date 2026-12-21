import React, { useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { X, Printer, QrCode, ExternalLink, Layers, CheckCircle2 } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import useBodyScrollLock from './useBodyScrollLock';
import './Aset.css';

const PUBLIC_ORIGIN = 'https://simak.rssiaga.id';

const PRINT_PRESETS = [
    {
        id: 'a4_70x32',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Standar — 70 × 32 mm (4×6 Landscape / 2×8 Portrait)',
        mode: 'a4',
        widthMm: 70,
        heightMm: 32,
        colsLandscape: 4,
        rowsLandscape: 6,
        colsPortrait: 2,
        rowsPortrait: 8,
        qrPx: 66,
        qrMm: 17.5,
        paddingMm: '1.4mm 1.8mm',
        innerGapMm: '2.2mm',
        lineGapMm: '1.0mm',
        gapMm: '1.5mm 1.5mm',
        hospPt: 8.2,
        kodePt: 11.8,
        descPt: 11.2,
    },
    {
        id: 'a4_93x38',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Lega — 93 × 38 mm (3×5 Landscape / 2×7 Portrait)',
        mode: 'a4',
        widthMm: 93,
        heightMm: 38,
        colsLandscape: 3,
        rowsLandscape: 5,
        colsPortrait: 2,
        rowsPortrait: 7,
        qrPx: 79,
        qrMm: 21,
        paddingMm: '1.6mm 2.2mm',
        innerGapMm: '2.6mm',
        lineGapMm: '1.1mm',
        gapMm: '1.5mm 1.5mm',
        hospPt: 10.0,
        kodePt: 14.5,
        descPt: 13.8,
    },
    {
        id: 'a4_93x47',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Besar — 93 × 47 mm (3×4 Landscape / 2×6 Portrait)',
        mode: 'a4',
        widthMm: 93,
        heightMm: 47,
        colsLandscape: 3,
        rowsLandscape: 4,
        colsPortrait: 2,
        rowsPortrait: 6,
        qrPx: 83,
        qrMm: 22,
        paddingMm: '2mm 2.2mm',
        innerGapMm: '2.8mm',
        lineGapMm: '1.3mm',
        gapMm: '1.5mm 1.5mm',
        hospPt: 10.5,
        kodePt: 15.0,
        descPt: 14.6,
    },
    {
        id: 'a4_56x32',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Kecil — 56 × 32 mm (5×6 Landscape / 3×8 Portrait)',
        mode: 'a4',
        widthMm: 56,
        heightMm: 32,
        colsLandscape: 5,
        rowsLandscape: 6,
        colsPortrait: 3,
        rowsPortrait: 8,
        qrPx: 57,
        qrMm: 15,
        paddingMm: '1.2mm 1.5mm',
        innerGapMm: '1.6mm',
        lineGapMm: '0.9mm',
        gapMm: '1.2mm 1.2mm',
        hospPt: 6.4,
        kodePt: 9.2,
        descPt: 9.2,
    },
    {
        id: 'thermal_50x30',
        group: 'Printer Thermal Label',
        label: 'Thermal 50 × 30 mm (Standar Inventaris)',
        mode: 'thermal',
        widthMm: 50,
        heightMm: 30,
        qrPx: 53,
        qrMm: 14,
        paddingMm: '1.2mm 1.4mm',
        innerGapMm: '1.6mm',
        lineGapMm: '0.8mm',
        hospPt: 5.6,
        kodePt: 8.0,
        descPt: 8.2,
        compact: false,
    },
    {
        id: 'thermal_70x40',
        group: 'Printer Thermal Label',
        label: 'Thermal Besar 70 × 40 mm',
        mode: 'thermal',
        widthMm: 70,
        heightMm: 40,
        qrPx: 68,
        qrMm: 18,
        paddingMm: '1.5mm 2mm',
        innerGapMm: '2.4mm',
        lineGapMm: '1.1mm',
        hospPt: 7.8,
        kodePt: 11.4,
        descPt: 11.2,
        compact: false,
    },
    {
        id: 'thermal_33x15',
        group: 'Printer Thermal Label',
        label: 'Thermal Mini 33 × 15 mm (Alat Kecil)',
        mode: 'thermal',
        widthMm: 33,
        heightMm: 15,
        qrPx: 38,
        qrMm: 10,
        paddingMm: '0.8mm 1mm',
        innerGapMm: '1.2mm',
        lineGapMm: '0.6mm',
        hospPt: 4.0,
        kodePt: 5.2,
        descPt: 6.2,
        compact: true,
    },
];

const CUT_STYLE_OPTIONS = [
    {
        id: 'dashed_grid',
        label: 'Garis Putus-putus Penuh (0 mm Tanpa Celah — Pemotong Kertas)',
    },
    {
        id: 'crop_plus',
        label: "Tanda Potong Tepi Penuh + '+' Sudut Tipis (Stiker Polos)",
    },
    {
        id: 'crop_only',
        label: 'Tanda Potong Tepi Penuh Saja (Stiker 100% Polos)',
    },
    {
        id: 'box_gap',
        label: 'Kotak Border Standar (Celah Rapat)',
    },
];

const cleanText = (val) => {
    const s = String(val ?? '').trim();
    return s && s !== '-' ? s : '';
};

const getQrUrlForAsset = (item) => {
    if (item?.qr_url) return item.qr_url;
    if (item?.qr_token) return `${PUBLIC_ORIGIN}/qr/a/${item.qr_token}`;
    return `${PUBLIC_ORIGIN}/aset/daftar?q=${encodeURIComponent(item?.kode_aset || '')}`;
};

const getRelativeQrPath = (item) => {
    if (item?.qr_token) return `/qr/a/${item.qr_token}`;
    return null;
};

function getA4Geometry(preset, paperOrientation) {
    const isLandscape = paperOrientation !== 'portrait';
    const pageW = isLandscape ? 297 : 210;
    const pageH = isLandscape ? 210 : 297;
    const cols = isLandscape ? preset.colsLandscape : preset.colsPortrait;
    const rows = isLandscape ? preset.rowsLandscape : preset.rowsPortrait;
    const gridW = cols * preset.widthMm;
    const gridH = rows * preset.heightMm;
    const padX = Number(((pageW - gridW) / 2).toFixed(2));
    const padY = Number(((pageH - gridH) / 2).toFixed(2));
    return { isLandscape, pageW, pageH, cols, rows, gridW, gridH, padX, padY };
}

function getAdaptiveTypography(preset, kode, desc) {
    const kodeLen = String(kode || '').length;
    const descLen = String(desc || '').length;

    let kodePt = preset.kodePt;
    if (kodeLen > 22) kodePt *= 0.80;
    else if (kodeLen > 17) kodePt *= 0.88;

    let descPt = preset.descPt;
    if (descLen > 85) descPt *= 0.62;
    else if (descLen > 58) descPt *= 0.72;
    else if (descLen > 40) descPt *= 0.82;
    else if (descLen > 26) descPt *= 0.90;

    return {
        hospPt: Number(preset.hospPt.toFixed(1)),
        kodePt: Number(Math.max(4.4, kodePt).toFixed(1)),
        descPt: Number(Math.max(4.2, descPt).toFixed(1)),
    };
}

function buildPrintCss(preset, paperOrientation = 'landscape', cutStyle = 'dashed_grid') {
    const baseTextRules = `
        * { box-sizing: border-box; }
        html, body { margin: 0; padding: 0; background: #ffffff; color: #000000; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        .qr-code-box { flex-shrink: 0; display: flex; align-items: center; justify-content: center; }
        .qr-code-box svg { display: block; width: ${preset.qrMm}mm; height: ${preset.qrMm}mm; }
        .qr-info { flex: 1; min-width: 0; display: flex; flex-direction: column; justify-content: center; gap: ${preset.lineGapMm || '0.9mm'}; text-align: left; }
        .qr-hosp { font-weight: 800; color: #334155; text-transform: uppercase; letter-spacing: 0.02em; line-height: 1.08; white-space: normal; overflow-wrap: break-word; }
        .qr-kode { font-weight: 900; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #000000; line-height: 1.08; white-space: normal; overflow-wrap: anywhere; }
        .qr-desc { font-weight: 700; color: #111827; line-height: 1.15; white-space: normal; overflow-wrap: break-word; }
    `;

    if (preset.mode === 'thermal') {
        return `
            @page { size: ${preset.widthMm}mm ${preset.heightMm}mm; margin: 0; }
            ${baseTextRules}
            .qr-sheet-container { display: block; }
            .qr-label-card {
                width: ${preset.widthMm}mm;
                height: ${preset.heightMm}mm;
                padding: ${preset.paddingMm};
                display: flex;
                align-items: center;
                gap: ${preset.innerGapMm};
                overflow: hidden;
                page-break-after: always;
                break-after: page;
                background: #ffffff;
                border: ${preset.compact ? 'none' : '0.35mm solid #0f172a'};
                border-radius: ${preset.compact ? '0' : '1mm'};
            }
            .qr-label-card:last-child { page-break-after: auto; break-after: auto; }
        `;
    }

    const geom = getA4Geometry(preset, paperOrientation);

    if (cutStyle === 'box_gap') {
        return `
            @page { size: A4 ${geom.isLandscape ? 'landscape' : 'portrait'}; margin: 6mm 4mm; }
            ${baseTextRules}
            .qr-sheet-container {
                display: grid;
                grid-template-columns: repeat(${geom.cols}, ${preset.widthMm}mm);
                gap: ${preset.gapMm};
                justify-content: center;
                align-content: start;
            }
            .qr-label-card {
                width: ${preset.widthMm}mm;
                height: ${preset.heightMm}mm;
                border: 0.35mm solid #0f172a;
                border-radius: 1.2mm;
                padding: ${preset.paddingMm};
                display: flex;
                align-items: center;
                gap: ${preset.innerGapMm};
                background: #ffffff;
                break-inside: avoid;
                page-break-inside: avoid;
                overflow: hidden;
            }
        `;
    }

    return `
        @page { size: A4 ${geom.isLandscape ? 'landscape' : 'portrait'}; margin: 0; }
        ${baseTextRules}
        .qr-a4-page {
            position: relative;
            width: ${geom.pageW}mm;
            height: ${(geom.pageH - 0.6).toFixed(1)}mm;
            overflow: hidden;
            background: #ffffff;
            page-break-after: always;
            break-after: page;
        }
        .qr-a4-page:last-child { page-break-after: auto; break-after: auto; }
        .qr-a4-grid {
            position: absolute;
            left: ${geom.padX}mm;
            top: ${geom.padY}mm;
            width: ${geom.gridW}mm;
            height: ${geom.gridH}mm;
            display: grid;
            grid-template-columns: repeat(${geom.cols}, ${preset.widthMm}mm);
            grid-auto-rows: ${preset.heightMm}mm;
            gap: 0;
        }
        .qr-label-card {
            width: ${preset.widthMm}mm;
            height: ${preset.heightMm}mm;
            border: none;
            border-radius: 0;
            padding: ${preset.paddingMm};
            display: flex;
            align-items: center;
            gap: ${preset.innerGapMm};
            background: transparent;
            overflow: hidden;
        }
        .qr-crop-overlay {
            position: absolute;
            left: 0;
            top: 0;
            width: ${geom.pageW}mm;
            height: ${geom.pageH}mm;
            pointer-events: none;
        }
    `;
}

function CropMarksOverlay({ geom, preset, cutStyle }) {
    const { pageW, pageH, cols, rows, padX, padY } = geom;
    const xCoords = Array.from({ length: cols + 1 }, (_, i) => Number((padX + i * preset.widthMm).toFixed(2)));
    const yCoords = Array.from({ length: rows + 1 }, (_, i) => Number((padY + i * preset.heightMm).toFixed(2)));

    // Keep outer edge marks >= 3.5mm inside sheet edge (safe for Epson L3210 roller margins)
    // and clear of sticker border (>= 1.2mm gap).
    const edgeInset = 3.5;
    const tickClearX = padX >= 10 ? 2.0 : 1.2;
    const tickClearY = padY >= 10 ? 2.0 : 1.2;
    const topTickEnd = Number(Math.max(edgeInset + 1.5, padY - tickClearY).toFixed(2));
    const botTickStart = Number(Math.min(pageH - edgeInset - 1.5, pageH - padY + tickClearY).toFixed(2));
    const leftTickEnd = Number(Math.max(edgeInset + 1.5, padX - tickClearX).toFixed(2));
    const rightTickStart = Number(Math.min(pageW - edgeInset - 1.5, pageW - padX + tickClearX).toFixed(2));

    const crossArm = 1.0;

    return (
        <svg
            className="qr-crop-overlay"
            viewBox={`0 0 ${pageW} ${pageH}`}
            xmlns="http://www.w3.org/2000/svg"
            shapeRendering="crispEdges"
        >
            {xCoords.map((x, idx) => (
                <g key={`v-${idx}`}>
                    <line x1={x} y1={edgeInset} x2={x} y2={topTickEnd} stroke="#475569" strokeWidth="0.3" />
                    <line x1={x} y1={botTickStart} x2={x} y2={pageH - edgeInset} stroke="#475569" strokeWidth="0.3" />
                    {cutStyle === 'dashed_grid' && (
                        <line
                            x1={x}
                            y1={padY}
                            x2={x}
                            y2={pageH - padY}
                            stroke="#94a3b8"
                            strokeWidth="0.22"
                            strokeDasharray="1.8 1.4"
                        />
                    )}
                </g>
            ))}

            {yCoords.map((y, idx) => (
                <g key={`h-${idx}`}>
                    <line x1={edgeInset} y1={y} x2={leftTickEnd} y2={y} stroke="#475569" strokeWidth="0.3" />
                    <line x1={rightTickStart} y1={y} x2={pageW - edgeInset} y2={y} stroke="#475569" strokeWidth="0.3" />
                    {cutStyle === 'dashed_grid' && (
                        <line
                            x1={padX}
                            y1={y}
                            x2={pageW - padX}
                            y2={y}
                            stroke="#94a3b8"
                            strokeWidth="0.22"
                            strokeDasharray="1.8 1.4"
                        />
                    )}
                </g>
            ))}

            {cutStyle === 'crop_plus' &&
                xCoords.map((x, ci) =>
                    yCoords.map((y, ri) => (
                        <g key={`c-${ci}-${ri}`}>
                            <line x1={x - crossArm} y1={y} x2={x + crossArm} y2={y} stroke="#94a3b8" strokeWidth="0.22" />
                            <line x1={x} y1={y - crossArm} x2={x} y2={y + crossArm} stroke="#94a3b8" strokeWidth="0.22" />
                        </g>
                    ))
                )}
        </svg>
    );
}

export default function QrLabelModal({
    aset = null,
    asets = null,
    skippedUnverified = 0,
    isOpen,
    onClose,
}) {
    useBodyScrollLock(isOpen, onClose);

    const printAreaRef = useRef(null);
    const [presetId, setPresetId] = useState('a4_70x32');
    const [paperOrientation, setPaperOrientation] = useState('landscape');
    const [cutStyle, setCutStyle] = useState('dashed_grid');
    const [showHospitalName, setShowHospitalName] = useState(true);

    const items = useMemo(() => {
        if (Array.isArray(asets) && asets.length > 0) return asets;
        if (aset) return [aset];
        return [];
    }, [aset, asets]);

    const isBulk = items.length > 1 || (Array.isArray(asets) && asets.length > 0);
    const activePreset = PRINT_PRESETS.find((p) => p.id === presetId) || PRINT_PRESETS[0];

    const a4Geom = useMemo(
        () => (activePreset.mode === 'a4' ? getA4Geometry(activePreset, paperOrientation) : null),
        [activePreset, paperOrientation]
    );

    const a4Pages = useMemo(() => {
        if (!a4Geom) return [];
        const perPage = a4Geom.cols * a4Geom.rows;
        const pages = [];
        for (let i = 0; i < items.length; i += perPage) {
            pages.push(items.slice(i, i + perPage));
        }
        return pages;
    }, [a4Geom, items]);

    if (!isOpen || items.length === 0) return null;

    const handlePrint = () => {
        const printContent = printAreaRef.current;
        if (!printContent) return;

        const titleText = isBulk
            ? `Cetak QR Massal Aset (${items.length} Label)`
            : `Label Stiker Aset - ${items[0].kode_aset}`;

        const printWindow = window.open('', '', 'width=960,height=720');
        if (!printWindow) return;

        printWindow.document.write(`
            <html>
                <head>
                    <title>${titleText}</title>
                    <style>${buildPrintCss(activePreset, paperOrientation, cutStyle)}</style>
                </head>
                <body>
                    ${printContent.innerHTML}
                    <script>
                        window.onload = function() {
                            setTimeout(function() {
                                window.focus();
                                window.print();
                            }, 120);
                        };
                    </script>
                </body>
            </html>
        `);
        printWindow.document.close();
    };

    const previewItems = items.slice(0, 60);

    const renderLabelCard = (item, idx) => {
        const qrUrl = getQrUrlForAsset(item);
        const deskripsiClean = cleanText(item.deskripsi) || '-';
        const merkClean = cleanText(item.merk);
        const labelDesc = merkClean ? `${deskripsiClean} (${merkClean})` : deskripsiClean;
        const typo = getAdaptiveTypography(activePreset, item.kode_aset, labelDesc);

        return (
            <div key={item.id || item.kode_aset || idx} className="qr-label-card aset-qr-tag-batch">
                <div className="qr-code-box">
                    <QRCodeSVG
                        value={qrUrl}
                        size={activePreset.qrPx}
                        level="M"
                        includeMargin={false}
                    />
                </div>
                <div className="qr-info">
                    {showHospitalName && !activePreset.compact && (
                        <div className="qr-hosp" style={{ fontSize: `${typo.hospPt}pt` }}>
                            RS SIAGA AL MUNAWWARAH
                        </div>
                    )}
                    <div className="qr-kode" style={{ fontSize: `${typo.kodePt}pt` }}>
                        {item.kode_aset}
                    </div>
                    <div className="qr-desc" style={{ fontSize: `${typo.descPt}pt` }}>
                        {labelDesc}
                    </div>
                </div>
            </div>
        );
    };

    const singleItem = items[0];
    const singleUrl = getQrUrlForAsset(singleItem);
    const singleRelPath = getRelativeQrPath(singleItem);
    const useCropSheets = activePreset.mode === 'a4' && cutStyle !== 'box_gap';

    return createPortal(
        <div className="aset-modal-overlay" onClick={onClose}>
            <div
                className="aset-modal-content"
                style={{ maxWidth: isBulk ? '940px' : '560px', width: '94vw' }}
                onClick={(e) => e.stopPropagation()}
            >
                <div className="aset-modal-header">
                    <h3>
                        {isBulk ? <Layers size={18} color="#6366f1" /> : <QrCode size={18} color="#6366f1" />}
                        {isBulk ? `Cetak QR Massal Aset (${items.length} Stiker)` : 'Label Dynamic QR Code Aset'}
                    </h3>
                    <button type="button" className="aset-modal-close" onClick={onClose}><X size={18} /></button>
                </div>

                <div className="aset-modal-body">
                    <p style={{ fontSize: '12px', color: '#94a3b8', margin: '0 0 12px 0', lineHeight: 1.5 }}>
                        QR menggunakan link permanen SIMAK (<code>simak.rssiaga.id</code>).
                        {activePreset.mode === 'a4' && cutStyle !== 'box_gap' && a4Geom && (
                            <> Dicetak rapat dalam <strong>{a4Pages.length} lembar A4 {a4Geom.isLandscape ? 'Landscape' : 'Portrait'}</strong> ({a4Geom.cols}×{a4Geom.rows} = {a4Geom.cols * a4Geom.rows} label/lbr, margin tepi {a4Geom.padX}×{a4Geom.padY} mm).</>
                        )}
                    </p>

                    {skippedUnverified > 0 && (
                        <div className="aset-qr-warn-strip">
                            <CheckCircle2 size={14} />
                            <span>{skippedUnverified} aset berstatus belum terverifikasi otomatis dilewati dari antrean cetak.</span>
                        </div>
                    )}

                    {/* Preset Ukuran Kertas, Orientasi & Gaya Garis Potong */}
                    <div className="aset-qr-controls">
                        <label className="aset-qr-control-field">
                            <span>Ukuran Kertas / Jenis Printer</span>
                            <select
                                className="aset-select"
                                value={presetId}
                                onChange={(e) => setPresetId(e.target.value)}
                            >
                                <optgroup label="Printer Biasa — Kertas Stiker A4">
                                    {PRINT_PRESETS.filter((p) => p.mode === 'a4').map((p) => (
                                        <option key={p.id} value={p.id}>{p.label}</option>
                                    ))}
                                </optgroup>
                                <optgroup label="Printer Thermal Label (TSC / Xprinter / Epson)">
                                    {PRINT_PRESETS.filter((p) => p.mode === 'thermal').map((p) => (
                                        <option key={p.id} value={p.id}>{p.label}</option>
                                    ))}
                                </optgroup>
                            </select>
                        </label>

                        {activePreset.mode === 'a4' && (
                            <>
                                <label className="aset-qr-control-field" style={{ flex: '0 0 190px', minWidth: '170px' }}>
                                    <span>Orientasi Kertas A4</span>
                                    <select
                                        className="aset-select"
                                        value={paperOrientation}
                                        onChange={(e) => setPaperOrientation(e.target.value)}
                                    >
                                        <option value="landscape">Landscape (Mendatar)</option>
                                        <option value="portrait">Portrait (Tegak)</option>
                                    </select>
                                </label>

                                <label className="aset-qr-control-field" style={{ flex: '1 1 260px', minWidth: '240px' }}>
                                    <span>Gaya Garis Potong</span>
                                    <select
                                        className="aset-select"
                                        value={cutStyle}
                                        onChange={(e) => setCutStyle(e.target.value)}
                                    >
                                        {CUT_STYLE_OPTIONS.map((opt) => (
                                            <option key={opt.id} value={opt.id}>{opt.label}</option>
                                        ))}
                                    </select>
                                </label>
                            </>
                        )}

                        {!activePreset.compact && (
                            <label className="aset-qr-toggle">
                                <input
                                    type="checkbox"
                                    checked={showHospitalName}
                                    onChange={(e) => setShowHospitalName(e.target.checked)}
                                />
                                <span>Tampilkan nama RS di stiker</span>
                            </label>
                        )}
                    </div>

                    {/* Visual Preview */}
                    {isBulk ? (
                        <div className="aset-qr-preview-wrap">
                            <div className="aset-qr-preview-grid">
                                {previewItems.map(renderLabelCard)}
                            </div>
                            {items.length > previewItems.length && (
                                <div className="aset-qr-preview-more">
                                    Menampilkan pratinjau {previewItems.length} stiker pertama. Saat klik Cetak, seluruh <strong>{items.length} stiker</strong> akan dicetak lengkap.
                                </div>
                            )}
                        </div>
                    ) : (
                        <div style={{ textAlign: 'center' }}>
                            <div style={{ display: 'inline-block', maxWidth: '100%' }}>
                                {renderLabelCard(singleItem, 0)}
                            </div>
                            <div className="aset-form-section" style={{ marginTop: '14px', padding: '12px 14px', textAlign: 'left' }}>
                                <div style={{ fontSize: '11.5px', color: '#818cf8', fontWeight: 600, marginBottom: '6px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                                        <QrCode size={13} /> Link Permanen Saat Di-Scan:
                                    </span>
                                    {singleRelPath && (
                                        <a
                                            href={singleRelPath}
                                            target="_blank"
                                            rel="noreferrer"
                                            style={{ color: '#818cf8', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '4px', fontSize: '11.5px' }}
                                        >
                                            Tes Buka Halaman QR <ExternalLink size={12} />
                                        </a>
                                    )}
                                </div>
                                <pre className="aset-qr-payload-pre" style={{ margin: 0 }}>{singleUrl}</pre>
                            </div>
                        </div>
                    )}

                    {/* Hidden Full Printable DOM Container */}
                    <div ref={printAreaRef} style={{ display: 'none' }} aria-hidden="true">
                        {useCropSheets && a4Geom ? (
                            a4Pages.map((pageItems, pageIdx) => (
                                <div key={`page-${pageIdx}`} className="qr-a4-page">
                                    <div className="qr-a4-grid">
                                        {pageItems.map(renderLabelCard)}
                                    </div>
                                    <CropMarksOverlay
                                        geom={a4Geom}
                                        preset={activePreset}
                                        cutStyle={cutStyle}
                                    />
                                </div>
                            ))
                        ) : (
                            <div className="qr-sheet-container">
                                {items.map(renderLabelCard)}
                            </div>
                        )}
                    </div>
                </div>

                <div className="aset-modal-footer">
                    <button type="button" className="btn-aset btn-aset-secondary" onClick={onClose}>
                        Tutup
                    </button>
                    <button type="button" className="btn-aset btn-aset-primary" onClick={handlePrint}>
                        <Printer size={14} /> {isBulk ? `Cetak ${items.length} Stiker QR` : 'Cetak Label Stiker'}
                    </button>
                </div>
            </div>
        </div>,
        document.body
    );
}
