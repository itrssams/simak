import React from 'react';
import { FileCheck2, FileText } from 'lucide-react';
import { getAsetFileMeta } from './asetFormat';

/**
 * Menampilkan nama file beserta informasi ukuran awal -> ukuran akhir setelah kompresi client-side.
 * Jika file null dan fallbackTitle diisi, menampilkan placeholder file tersimpan di server.
 */
export default function AsetFileMetaInfo({
    file,
    fallbackTitle = '',
    fallbackSub = '',
    titleColor,
    asCard = false,
}) {
    const meta = getAsetFileMeta(file);

    if (!meta) {
        if (!fallbackTitle) return null;
        return (
            <div style={{ flex: 1, minWidth: 0 }}>
                <div
                    style={{
                        fontSize: '11.5px',
                        fontWeight: 600,
                        color: titleColor,
                        whiteSpace: 'nowrap',
                        textOverflow: 'ellipsis',
                        overflow: 'hidden',
                    }}
                >
                    {fallbackTitle}
                </div>
                {fallbackSub && (
                    <div style={{ fontSize: '10.5px', opacity: 0.75 }}>{fallbackSub}</div>
                )}
            </div>
        );
    }

    const renamed = meta.originalName && meta.originalName !== meta.finalName;
    const titleText = renamed
        ? `${meta.finalName} (dari ${meta.originalName})`
        : meta.finalName;

    const body = (
        <div style={{ flex: 1, minWidth: 0 }}>
            <div
                title={titleText}
                style={{
                    fontSize: '11.5px',
                    fontWeight: 600,
                    color: titleColor,
                    whiteSpace: 'nowrap',
                    textOverflow: 'ellipsis',
                    overflow: 'hidden',
                }}
            >
                {meta.finalName}
                {renamed && (
                    <span style={{ fontWeight: 400, opacity: 0.72, marginLeft: '4px', fontSize: '10.5px' }}>
                        (dari {meta.originalName})
                    </span>
                )}
            </div>
            <div style={{ fontSize: '10.5px', opacity: 0.85, display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '4px', marginTop: '2px' }}>
                {!meta.isImage ? (
                    <span>Ukuran: <strong>{meta.finalSizeText}</strong> (dokumen asli)</span>
                ) : meta.compressed ? (
                    <>
                        <span>Awal: {meta.originalSizeText}</span>
                        <span>&rarr;</span>
                        <span style={{ color: '#10b981', fontWeight: 700 }}>
                            Akhir: {meta.finalSizeText} (-{meta.savedPercent}%)
                        </span>
                    </>
                ) : (
                    <>
                        <span>Awal: {meta.originalSizeText}</span>
                        <span>&rarr;</span>
                        <span>
                            Akhir: <strong>{meta.finalSizeText}</strong> (sudah optimal)
                        </span>
                    </>
                )}
            </div>
        </div>
    );

    if (!asCard) {
        return body;
    }

    const IconComp = meta.isImage ? FileCheck2 : FileText;
    return (
        <div className="aset-file-preview-card" style={{ marginTop: '6px', padding: '7px 10px' }}>
            <IconComp size={16} color={meta.compressed ? '#10b981' : '#818cf8'} style={{ flexShrink: 0 }} />
            {body}
        </div>
    );
}
