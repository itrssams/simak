import React, { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { X, CheckCircle, CheckCircle2, Camera, Trash2, AlertTriangle, Save } from 'lucide-react';
import api from '../../api/axiosConfig';
import { useToast } from '../../context/ToastContext';
import useBodyScrollLock from './useBodyScrollLock';
import { prepareAsetImageFile } from './asetFormat';
import './Aset.css';

const KELAYAKAN_OPTIONS = [
    {
        value: 'A',
        shortLabel: 'Sangat Layak',
        pct: '90–100%',
        desc: 'Berfungsi sempurna 100%, bodi & komponen lengkap, aman digunakan.',
        rekomHint: 'Contoh: Lanjutkan pemeliharaan preventif berkala sesuai jadwal',
        color: '#10b981',
    },
    {
        value: 'B',
        shortLabel: 'Layak',
        pct: '70–89%',
        desc: 'Berfungsi normal pemakaian wajar; goresan/keausan kosmetik ringan.',
        rekomHint: 'Contoh: Pemeliharaan rutin berkala sesuai jadwal unit / IPSRS',
        color: '#38bdf8',
    },
    {
        value: 'C',
        shortLabel: 'Cukup Layak',
        pct: '50–69%',
        desc: 'Fungsi mulai menurun / performa tidak optimal, butuh servis ringan.',
        rekomHint: 'Contoh: Ajukan tiket perbaikan untuk pengecekan / penyetelan ringan',
        color: '#eab308',
    },
    {
        value: 'D',
        shortLabel: 'Kurang Layak',
        pct: '30–49%',
        desc: 'Fungsi utama terganggu / sering rusak, butuh perbaikan besar atau kajian ganti.',
        rekomHint: 'Contoh: Batasi penggunaan & lapor tiket perbaikan prioritas ke IPSRS/IT',
        color: '#f97316',
    },
    {
        value: 'E',
        shortLabel: 'Tidak Layak',
        pct: '<30%',
        desc: 'Rusak berat/total atau tidak aman bagi pasien/petugas — hentikan pemakaian & karantina.',
        rekomHint: 'Contoh: Hentikan pemakaian, pindahkan ke karantina & proses usulan afkir',
        color: '#ef4444',
    },
];

export default function UpdateKelayakanModal({ aset, isOpen, onClose, onSuccess }) {
    useBodyScrollLock(isOpen, onClose);

    const toast = useToast();
    const fotoInputRef = useRef(null);
    const [statusKelayakan, setStatusKelayakan] = useState(aset?.status_kelayakan || 'A');
    const [rekomendasi, setRekomendasi] = useState(aset?.rekomendasi_tindakan || '');
    const [catatan, setCatatan] = useState('');
    const [fotoFile, setFotoFile] = useState(null);
    const [fotoPreview, setFotoPreview] = useState(null);
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        if (isOpen && aset) {
            setStatusKelayakan(aset.status_kelayakan || 'A');
            setRekomendasi(aset.rekomendasi_tindakan || '');
            setCatatan('');
            setFotoFile(null);
            setFotoPreview(prev => {
                if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
                return null;
            });
            if (fotoInputRef.current) fotoInputRef.current.value = '';
        }
    }, [isOpen, aset]);

    useEffect(() => {
        return () => {
            if (fotoPreview && fotoPreview.startsWith('blob:')) {
                URL.revokeObjectURL(fotoPreview);
            }
        };
    }, [fotoPreview]);

    if (!isOpen || !aset) return null;

    const handleFileChange = async (e) => {
        const rawFile = e.target.files?.[0];
        if (!rawFile) return;
        const { file, error } = await prepareAsetImageFile(rawFile);
        if (error || !file) {
            toast.error(error || 'Format foto tidak valid.');
            if (fotoInputRef.current) fotoInputRef.current.value = '';
            return;
        }
        setFotoFile(file);
        setFotoPreview(prev => {
            if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
            return URL.createObjectURL(file);
        });
    };

    const handleRemoveFoto = (e) => {
        e.stopPropagation();
        setFotoFile(null);
        setFotoPreview(prev => {
            if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
            return null;
        });
        if (fotoInputRef.current) fotoInputRef.current.value = '';
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setLoading(true);
        try {
            const formData = new FormData();
            formData.append('status_kelayakan', statusKelayakan);
            formData.append('rekomendasi_tindakan', rekomendasi || '');
            if (catatan) formData.append('catatan', catatan);
            if (fotoFile) formData.append('foto', fotoFile);

            const res = await api.post(`/aset/aset/${aset.id}/update_kelayakan/`, formData, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });

            toast.success(res.data.message || 'Status kelayakan berhasil diperbarui.');
            if (onSuccess) onSuccess(res.data.data);
            onClose();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal memperbarui status kelayakan.');
        } finally {
            setLoading(false);
        }
    };

    const specParts = [aset.merk, aset.spesifikasi]
        .map(v => (v || '').trim())
        .filter(v => v && v !== '-');
    const selectedOpt = KELAYAKAN_OPTIONS.find(o => o.value === statusKelayakan) || KELAYAKAN_OPTIONS[0];
    const currentGrade = aset.status_kelayakan || 'A';

    return createPortal(
        <div className="aset-modal-overlay" onClick={() => !loading && onClose()}>
            <div className="aset-modal-content aset-modal-kelayakan" onClick={e => e.stopPropagation()}>
                <div className="aset-modal-header">
                    <h3>
                        <CheckCircle size={18} color="#10b981" />
                        Update Status Kelayakan Fisik
                    </h3>
                    <button
                        type="button"
                        className="aset-modal-close"
                        onClick={onClose}
                        disabled={loading}
                        aria-label="Tutup modal"
                    >
                        <X size={18} />
                    </button>
                </div>

                <form onSubmit={handleSubmit} className="aset-modal-flex-form">
                    <div className="aset-modal-body">
                        {/* Identitas Aset Ringkas */}
                        <div className="aset-kelayakan-asset-bar">
                            <div style={{ minWidth: 0 }}>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                    <span className="aset-code-mono" style={{ fontSize: '12.5px', fontWeight: 700 }}>
                                        {aset.kode_aset}
                                    </span>
                                    {aset.unit_nama && (
                                        <span className="badge-unit">{aset.unit_nama}</span>
                                    )}
                                </div>
                                <div style={{ marginTop: '4px', fontSize: '13.5px', fontWeight: 600, color: 'var(--gdg-text)' }}>
                                    {aset.deskripsi}
                                    {specParts.length > 0 && (
                                        <span style={{ fontWeight: 400, fontSize: '12.5px', color: 'var(--gdg-muted)' }}>
                                            {' '}&bull; {specParts.join(' • ')}
                                        </span>
                                    )}
                                </div>
                                <div style={{ fontSize: '11.5px', marginTop: '2px', color: 'var(--gdg-muted)' }}>
                                    Lokasi: {aset.lokasi_teks || aset.ruangan_nama || '-'}
                                </div>
                            </div>

                            <div className="aset-kelayakan-asset-meta">
                                <span style={{ fontSize: '10.5px', color: 'var(--gdg-muted)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                                    Kondisi Saat Ini
                                </span>
                                <span className={`badge-kelayakan badge-kelayakan-${currentGrade}`}>
                                    Grade {currentGrade}
                                </span>
                            </div>
                        </div>

                        {/* Selector 5 Grade Horizontal */}
                        <div className="aset-form-group" style={{ marginBottom: '14px' }}>
                            <label className="aset-form-label" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                                <span>Pilih Tingkat Kelayakan Terbaru *</span>
                                <span style={{ fontSize: '11px', color: 'var(--gdg-muted)', fontWeight: 400 }}>
                                    Acuan Standar Grade A–E RS
                                </span>
                            </label>

                            <div className="aset-kelayakan-grid" role="radiogroup" aria-label="Tingkat Kelayakan Aset">
                                {KELAYAKAN_OPTIONS.map((opt) => {
                                    const isSelected = statusKelayakan === opt.value;
                                    return (
                                        <div
                                            key={opt.value}
                                            role="radio"
                                            aria-checked={isSelected}
                                            tabIndex={0}
                                            onClick={() => setStatusKelayakan(opt.value)}
                                            onKeyDown={(e) => {
                                                if (e.key === 'Enter' || e.key === ' ') {
                                                    e.preventDefault();
                                                    setStatusKelayakan(opt.value);
                                                }
                                            }}
                                            className={`aset-choice-card aset-kelayakan-tile ${isSelected ? `selected grade-card-${opt.value}` : ''}`}
                                        >
                                            {isSelected && (
                                                <CheckCircle2
                                                    size={13}
                                                    color={opt.color}
                                                    style={{ position: 'absolute', top: '6px', right: '6px' }}
                                                />
                                            )}
                                            <span className={`badge-kelayakan badge-kelayakan-${opt.value}`} style={{ fontSize: '11px' }}>
                                                Grade {opt.value}
                                            </span>
                                            <span className="aset-kelayakan-tile-title">{opt.shortLabel}</span>
                                            <span className="aset-kelayakan-tile-pct">{opt.pct}</span>
                                        </div>
                                    );
                                })}
                            </div>

                            {/* Info Kriteria Grade Terpilih */}
                            <div className={`aset-kelayakan-desc-banner is-tone-${selectedOpt.value}`}>
                                {(selectedOpt.value === 'D' || selectedOpt.value === 'E') ? (
                                    <AlertTriangle size={15} style={{ flexShrink: 0 }} />
                                ) : (
                                    <CheckCircle2 size={15} style={{ flexShrink: 0 }} />
                                )}
                                <span>
                                    <strong>{selectedOpt.shortLabel} ({selectedOpt.pct}):</strong> {selectedOpt.desc}
                                </span>
                            </div>
                        </div>

                        {/* Rekomendasi & Catatan Side-by-Side */}
                        <div className="aset-form-grid-2" style={{ marginBottom: '12px' }}>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Rekomendasi Tindakan (opsional)</label>
                                <textarea
                                    className="aset-form-textarea"
                                    rows={2}
                                    placeholder={selectedOpt.rekomHint}
                                    value={rekomendasi}
                                    onChange={(e) => setRekomendasi(e.target.value)}
                                />
                            </div>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Catatan Kondisi / Kerusakan (opsional)</label>
                                <textarea
                                    className="aset-form-textarea"
                                    rows={2}
                                    placeholder="Jelaskan kondisi fisik, kelengkapan, atau gejala kendala terkini..."
                                    value={catatan}
                                    onChange={(e) => setCatatan(e.target.value)}
                                />
                            </div>
                        </div>

                        {/* Upload Foto Kondisi Dropzone */}
                        <div className="aset-form-group" style={{ marginBottom: 0 }}>
                            <label className="aset-form-label">Foto Kondisi Terkini (opsional)</label>
                            <input
                                ref={fotoInputRef}
                                type="file"
                                accept="image/*"
                                onChange={handleFileChange}
                                style={{ display: 'none' }}
                            />
                            <div
                                className="aset-file-dropzone"
                                onClick={() => fotoInputRef.current?.click()}
                                role="button"
                                tabIndex={0}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                        e.preventDefault();
                                        fotoInputRef.current?.click();
                                    }
                                }}
                            >
                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
                                    <Camera size={15} color="#818cf8" style={{ flexShrink: 0 }} />
                                    <span style={{ fontSize: '12px', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                        {fotoFile ? fotoFile.name : 'Unggah foto kondisi aset terkini (Klik di sini)...'}
                                    </span>
                                </div>
                                <span className="aset-file-dropzone-badge">Pilih Foto</span>
                            </div>

                            {fotoPreview && (
                                <div className="aset-file-preview-card">
                                    <img
                                        src={fotoPreview}
                                        alt="Preview Foto Kondisi"
                                        style={{ width: '48px', height: '48px', objectFit: 'cover', borderRadius: '4px', border: '1px solid #334155', flexShrink: 0 }}
                                    />
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--gdg-text)', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                            {fotoFile?.name || 'Foto Kondisi Terkini'}
                                        </div>
                                        {fotoFile && (
                                            <div style={{ fontSize: '10.5px', color: 'var(--gdg-muted)' }}>
                                                {(fotoFile.size / 1024).toFixed(0)} KB
                                            </div>
                                        )}
                                    </div>
                                    <button
                                        type="button"
                                        onClick={handleRemoveFoto}
                                        className="aset-modal-close"
                                        style={{ color: '#ef4444', padding: '4px' }}
                                        title="Hapus Foto"
                                        aria-label="Hapus foto"
                                    >
                                        <Trash2 size={15} />
                                    </button>
                                </div>
                            )}
                        </div>
                    </div>

                    <div className="aset-modal-footer">
                        <button type="button" className="btn-aset btn-aset-secondary" onClick={onClose} disabled={loading}>
                            Batal
                        </button>
                        <button type="submit" className="btn-aset btn-aset-primary" disabled={loading}>
                            <Save size={14} />
                            {loading ? 'Menyimpan...' : 'Simpan Pembaruan'}
                        </button>
                    </div>
                </form>
            </div>
        </div>,
        document.body
    );
}
