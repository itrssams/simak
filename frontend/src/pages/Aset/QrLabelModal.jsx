import React, { useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { X, Printer, QrCode, ExternalLink, Layers, CheckCircle2 } from 'lucide-react';
import { QRCodeSVG } from 'qrcode.react';
import useBodyScrollLock from './useBodyScrollLock';
import './Aset.css';

const PUBLIC_ORIGIN = 'https://simak.rssiaga.id';

const PRINT_PRESETS = [
    {
        id: 'a4_64x34',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 — 64 × 34 mm (4×5 Landscape / 3×8 Portrait)',
        mode: 'a4',
        widthMm: 64,
        heightMm: 34,
        colsLandscape: 4,
        rowsLandscape: 5,
        colsPortrait: 3,
        rowsPortrait: 8,
        qrPx: 68,
        qrMm: 19,
        paddingMm: '2.5mm 3mm',
        gapMm: '3mm 3mm',
        sizeTier: 'normal',
    },
    {
        id: 'a4_88x36',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Lega — 88 × 36 mm (3×5 Landscape / 2×7 Portrait)',
        mode: 'a4',
        widthMm: 88,
        heightMm: 36,
        colsLandscape: 3,
        rowsLandscape: 5,
        colsPortrait: 2,
        rowsPortrait: 7,
        qrPx: 74,
        qrMm: 22,
        paddingMm: '2.5mm 3.5mm',
        gapMm: '3mm 3.5mm',
        sizeTier: 'normal',
    },
    {
        id: 'a4_90x46',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Besar — 90 × 46 mm (3×4 Landscape / 2×6 Portrait)',
        mode: 'a4',
        widthMm: 90,
        heightMm: 46,
        colsLandscape: 3,
        rowsLandscape: 4,
        colsPortrait: 2,
        rowsPortrait: 6,
        qrPx: 90,
        qrMm: 26,
        paddingMm: '3.5mm 4mm',
        gapMm: '3mm 4mm',
        sizeTier: 'large',
    },
    {
        id: 'a4_45x26',
        group: 'Kertas Stiker A4',
        label: 'Stiker A4 Mini — 45 × 26 mm (6×7 Landscape / 4×10 Portrait)',
        mode: 'a4',
        widthMm: 45,
        heightMm: 26,
        colsLandscape: 6,
        rowsLandscape: 7,
        colsPortrait: 4,
        rowsPortrait: 10,
        qrPx: 50,
        qrMm: 15,
        paddingMm: '1.8mm 2mm',
        gapMm: '2.5mm 3mm',
        sizeTier: 'mini',
    },
    {
        id: 'thermal_50x30',
        group: 'Printer Thermal Label',
        label: 'Thermal 50 × 30 mm (Standar Inventaris)',
        mode: 'thermal',
        widthMm: 50,
        heightMm: 30,
        qrPx: 74,
        compact: false,
    },
    {
        id: 'thermal_70x40',
        group: 'Printer Thermal Label',
        label: 'Thermal Besar 70 × 40 mm',
        mode: 'thermal',
        widthMm: 70,
        heightMm: 40,
        qrPx: 98,
        compact: false,
    },
    {
        id: 'thermal_33x15',
        group: 'Printer Thermal Label',
        label: 'Thermal Mini 33 × 15 mm (Alat Kecil)',
        mode: 'thermal',
        widthMm: 33,
        heightMm: 15,
        qrPx: 42,
        compact: true,
    },
];

const CUT_STYLE_OPTIONS = [
    {
        id: 'crop_plus',
        label: "Tanda Potong Tepi Penuh + '+' Sudut Tipis (Pemotong Kertas)",
    },
    {
        id: 'crop_only',
        label: 'Tanda Potong Tepi Penuh Saja (Stiker 100% Polos)',
    },
    {
        id: 'dashed_grid',
        label: 'Garis Putus-putus Penuh (0 mm Tanpa Celah)',
    },
    {
        id: 'box_gap',
        label: 'Kotak Border Standar (Dengan Celah)',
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

function buildPrintCss(preset, paperOrientation = 'landscape', cutStyle = 'crop_plus') {
    if (preset.mode === 'thermal') {
        const fontScale = preset.compact ? 0.72 : preset.widthMm >= 70 ? 1.08 : 0.92;
        return `
            @page { size: ${preset.widthMm}mm ${preset.heightMm}mm; margin: 0; }
            * { box-sizing: border-box; }
            html, body { margin: 0; padding: 0; background: #ffffff; color: #000000; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
            .qr-sheet-container { display: block; }
            .qr-label-card {
                width: ${preset.widthMm}mm;
                height: ${preset.heightMm}mm;
                padding: ${preset.compact ? '1mm 1.5mm' : '2mm 2.5mm'};
                display: flex;
                align-items: center;
                gap: ${preset.compact ? '1.5mm' : '2.2mm'};
                overflow: hidden;
                page-break-after: always;
                break-after: page;
                background: #ffffff;
                border: ${preset.compact ? 'none' : '0.4mm solid #0f172a'};
                border-radius: ${preset.compact ? '0' : '1.2mm'};
            }
            .qr-label-card:last-child { page-break-after: auto; break-after: auto; }
            .qr-code-box { flex-shrink: 0; display: flex; align-items: center; justify-content: center; }
            .qr-code-box svg { display: block; width: ${preset.compact ? '11.5mm' : preset.widthMm >= 70 ? '26mm' : '19mm'}; height: auto; }
            .qr-info { flex: 1; min-width: 0; text-align: left; }
            .qr-hosp { font-size: ${(6.5 * fontScale).toFixed(1)}pt; font-weight: 800; color: #334155; text-transform: uppercase; letter-spacing: 0.03em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
            .qr-kode { font-size: ${(9.5 * fontScale).toFixed(1)}pt; font-weight: 900; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #000000; margin: 0.3mm 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
            .qr-desc { font-size: ${(7.5 * fontScale).toFixed(1)}pt; font-weight: 700; color: #111827; line-height: 1.15; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
            .qr-loc { font-size: ${(6.5 * fontScale).toFixed(1)}pt; color: #475569; margin-top: 0.4mm; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        `;
    }

    const geom = getA4Geometry(preset, paperOrientation);
    const isMini = preset.sizeTier === 'mini';
    const isLarge = preset.sizeTier === 'large';

    const commonTypography = `
        * { box-sizing: border-box; }
        html, body { margin: 0; padding: 0; background: #ffffff; color: #000000; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
        .qr-code-box { flex-shrink: 0; display: flex; align-items: center; justify-content: center; }
        .qr-code-box svg { display: block; width: ${preset.qrMm}mm; height: auto; }
        .qr-info { flex: 1; min-width: 0; text-align: left; }
        .qr-hosp { font-size: ${isMini ? '5.5pt' : isLarge ? '8pt' : '6.5pt'}; font-weight: 800; color: #475569; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 0.5mm; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .qr-kode { font-size: ${isMini ? '7.8pt' : isLarge ? '12.5pt' : '9.5pt'}; font-weight: 900; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; color: #000000; line-height: 1.15; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
        .qr-desc { font-size: ${isMini ? '6.5pt' : isLarge ? '9.5pt' : '7.5pt'}; font-weight: 700; color: #111827; line-height: 1.2; margin-top: 0.5mm; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
        .qr-loc { font-size: ${isMini ? '5.8pt' : isLarge ? '8.5pt' : '6.5pt'}; color: #475569; margin-top: 0.6mm; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    `;

    if (cutStyle === 'box_gap') {
        return `
            @page { size: A4 ${geom.isLandscape ? 'landscape' : 'portrait'}; margin: 8mm 5mm; }
            ${commonTypography}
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
                border: 0.4mm solid #0f172a;
                border-radius: 1.8mm;
                padding: ${preset.paddingMm};
                display: flex;
                align-items: center;
                gap: ${isMini ? '2mm' : '3mm'};
                background: #ffffff;
                break-inside: avoid;
                page-break-inside: avoid;
                overflow: hidden;
            }
        `;
    }

    // Seamless edge-to-edge 0 mm grid with explicit perimeter crop marks per page
    return `
        @page { size: A4 ${geom.isLandscape ? 'landscape' : 'portrait'}; margin: 0; }
        ${commonTypography}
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
            gap: ${isMini ? '2mm' : '3mm'};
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

    // Keep edge tick marks >= 3.5mm inside physical sheet edge (safe for Epson L3210 roller margins)
    // and leave >= 1.5mm clear breathing room before the sticker edges.
    const edgeInset = 3.5;
    const tickClearX = padX >= 12 ? 2.5 : 1.5;
    const tickClearY = padY >= 12 ? 2.5 : 1.5;
    const topTickEnd = Number(Math.max(edgeInset + 2, padY - tickClearY).toFixed(2));
    const botTickStart = Number(Math.min(pageH - edgeInset - 2, pageH - padY + tickClearY).toFixed(2));
    const leftTickEnd = Number(Math.max(edgeInset + 2, padX - tickClearX).toFixed(2));
    const rightTickStart = Number(Math.min(pageW - edgeInset - 2, pageW - padX + tickClearX).toFixed(2));

    const crossArm = 1.1;

    return (
        <svg
            className="qr-crop-overlay"
            viewBox={`0 0 ${pageW} ${pageH}`}
            xmlns="http://www.w3.org/2000/svg"
            shapeRendering="crispEdges"
        >
            {/* Outer perimeter crop marks on all 4 sheet edges across the full grid */}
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

            {/* Subtle '+' alignment hairlines at label corners so cut strips stay alignable */}
            {cutStyle === 'crop_plus' &&
                xCoords.map((x, ci) =>
                    yCoords.map((y, ri) => (
                        <g key={`c-${ci}-${ri}`}>
                            <line
                                x1={x - crossArm}
                                y1={y}
                                x2={x + crossArm}
                                y2={y}
                                stroke="#94a3b8"
                                strokeWidth="0.22"
                            />
                            <line
                                x1={x}
                                y1={y - crossArm}
                                x2={x}
                                y2={y + crossArm}
                                stroke="#94a3b8"
                                strokeWidth="0.22"
                            />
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
    const [presetId, setPresetId] = useState('a4_64x34');
    const [paperOrientation, setPaperOrientation] = useState('landscape');
    const [cutStyle, setCutStyle] = useState('crop_plus');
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
        const unitText = [cleanText(item.unit_nama), cleanText(item.ruangan_nama) || cleanText(item.lokasi_teks)]
            .filter(Boolean)
            .join(' • ') || '-';
        const labelDesc = merkClean ? `${deskripsiClean} (${merkClean})` : deskripsiClean;

        return (
            <div key={item.id || item.kode_aset || idx} className="qr-label-card aset-qr-tag-batch">
                <div className="qr-code-box">
                    <QRCodeSVG
                        value={qrUrl}
                        size={isBulk ? activePreset.qrPx : 92}
                        level="M"
                        includeMargin={false}
                    />
                </div>
                <div className="qr-info">
                    {showHospitalName && !activePreset.compact && (
                        <div className="qr-hosp">RS SIAGA AL-MUNAWWARAH</div>
                    )}
                    <div className="qr-kode">{item.kode_aset}</div>
                    <div className="qr-desc">{labelDesc}</div>
                    {!activePreset.compact && (
                        <div className="qr-loc">{unitText}</div>
                    )}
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
                            <> Dicetak dalam <strong>{a4Pages.length} lembar A4 {a4Geom.isLandscape ? 'Landscape' : 'Portrait'}</strong> ({a4Geom.cols}×{a4Geom.rows} grid penuh) dengan tanda potong di seluruh 4 ujung kertas.</>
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
