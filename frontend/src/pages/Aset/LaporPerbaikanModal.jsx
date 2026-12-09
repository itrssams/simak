import React, { useState, useRef } from 'react';
import { createPortal } from 'react-dom';
import { X, Calendar, Save, Camera, Trash2 } from 'lucide-react';
import api from '../../api/axiosConfig';
import { useToast } from '../../context/ToastContext';
import DateField from '../../components/DateField';
import useBodyScrollLock from './useBodyScrollLock';
import { prepareAsetImageFile } from './asetFormat';
import './Aset.css';

export default function LaporPerbaikanModal({ isOpen, onClose, onSuccess, aset }) {
    useBodyScrollLock(isOpen, onClose);

    const toast = useToast();
    const today = new Date().toISOString().split('T')[0];

    const [tanggalLaporan] = useState(today);
    const [tanggalKerusakan, setTanggalKerusakan] = useState(today);
    const [tingkatKerusakan, setTingkatKerusakan] = useState('ringan');
    const [rincianKerusakan, setRincianKerusakan] = useState('');
    const [fotoKerusakan, setFotoKerusakan] = useState(null);
    const [fotoPreview, setFotoPreview] = useState(null);
    const [loading, setLoading] = useState(false);
    const fileInputRef = useRef(null);

    if (!isOpen || !aset) return null;

    const handleFileChange = async (e) => {
        const rawFile = e.target.files?.[0];
        if (!rawFile) return;
        const { file, error } = await prepareAsetImageFile(rawFile);
        if (error || !file) {
            toast.error(error || 'Format foto tidak valid.');
            if (fileInputRef.current) fileInputRef.current.value = '';
            return;
        }
        setFotoKerusakan(file);
        setFotoPreview(prev => {
            if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
            return URL.createObjectURL(file);
        });
    };

    const handleRemoveFoto = (e) => {
        e.stopPropagation();
        setFotoKerusakan(null);
        if (fotoPreview) URL.revokeObjectURL(fotoPreview);
        setFotoPreview(null);
        if (fileInputRef.current) fileInputRef.current.value = '';
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!rincianKerusakan.trim()) {
            toast.error('Mohon isi rincian kerusakan atau gejala yang dialami.');
            return;
        }

        setLoading(true);
        try {
            const formData = new FormData();
            formData.append('aset', aset.id);
            formData.append('tanggal_laporan', tanggalLaporan);
            if (tanggalKerusakan) formData.append('tanggal_kerusakan', tanggalKerusakan);
            formData.append('tingkat_kerusakan', tingkatKerusakan);
            formData.append('rincian_kerusakan', rincianKerusakan);
            if (fotoKerusakan) formData.append('foto_kerusakan', fotoKerusakan);

            const res = await api.post('/aset/perbaikan/', formData, {
                headers: { 'Content-Type': 'multipart/form-data' }
            });

            toast.success(`Tiket perbaikan ${res.data?.nomor_tiket || ''} berhasil dibuat.`);
            if (onSuccess) onSuccess();
            onClose();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal mengirim laporan perbaikan.');
        } finally {
            setLoading(false);
        }
    };

    return createPortal(
        <div className="aset-modal-overlay" onClick={onClose}>
            <div className="aset-modal-content" style={{ maxWidth: '580px' }} onClick={e => e.stopPropagation()}>
                <div className="aset-modal-header">
                    <h3>Lapor Kerusakan / Permintaan Perbaikan</h3>
                    <button className="aset-modal-close" onClick={onClose}><X size={18} /></button>
                </div>

                <form onSubmit={handleSubmit}>
                    <div className="aset-modal-body">
                        {/* Info Aset Singkat */}
                        <div className="aset-detail-section" style={{
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            gap: '12px'
                        }}>
                            <div>
                                <div className="aset-detail-label" style={{ textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                                    Unit Fisik Aset
                                </div>
                                <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--gdg-text)', marginTop: '2px' }}>
                                    {aset.deskripsi} {aset.merk ? `(${aset.merk})` : ''}
                                </div>
                                <div style={{ fontSize: '12px', color: 'var(--gdg-muted)', marginTop: '2px', fontFamily: 'monospace', fontVariantNumeric: 'tabular-nums' }}>
                                    {aset.kode_aset} &bull; {aset.unit_nama || '-'} {aset.lokasi_teks ? `• ${aset.lokasi_teks}` : ''}
                                </div>
                            </div>
                            <span className={`aset-status-text ${aset.status_kelayakan === 'A' ? 'emerald' : aset.status_kelayakan === 'B' ? 'sky' : aset.status_kelayakan === 'C' ? 'amber' : aset.status_kelayakan === 'D' ? 'orange' : 'rose'}`}>
                                <span className="aset-status-dot" />
                                <span>Grade {aset.status_kelayakan || 'A'}</span>
                            </span>
                        </div>

                        {/* Tanggal Pelaporan & Tanggal Kejadian (Side-by-Side dengan DateField) */}
                        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px', marginBottom: '14px' }}>
                            <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                <label className="aset-form-label" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                                    <span>Tanggal Pelaporan</span>
                                    <span style={{ fontSize: '11px', color: 'var(--gdg-muted)', fontWeight: 400 }}>
                                        Terkunci otomatis
                                    </span>
                                </label>
                                <div className="aset-readonly-box" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '0 12px' }}>
                                    <span style={{ fontWeight: 500, fontVariantNumeric: 'tabular-nums' }}>{tanggalLaporan}</span>
                                    <Calendar size={14} color="var(--gdg-muted)" />
                                </div>
                            </div>
                            <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                <label className="aset-form-label">Tanggal Kerusakan Terjadi *</label>
                                <DateField
                                    value={tanggalKerusakan}
                                    onChange={val => setTanggalKerusakan(val)}
                                    placeholder="Pilih tanggal kejadian..."
                                />
                            </div>
                        </div>

                        {/* Tingkat Kerusakan (Pilihan Visual Card) */}
                        <div className="aset-form-group">
                            <label className="aset-form-label">Tingkat Kerusakan *</label>
                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '8px', marginTop: '2px' }}>
                                {[
                                    { id: 'ringan', label: 'Ringan', icon: '🟡', desc: 'Fungsi sebagian' },
                                    { id: 'sedang', label: 'Sedang', icon: '🟠', desc: 'Terganggu / butuh servis' },
                                    { id: 'berat', label: 'Berat', icon: '🔴', desc: 'Mati total / tidak fungsi' },
                                ].map(item => {
                                    const isSelected = tingkatKerusakan === item.id;
                                    return (
                                        <div
                                            key={item.id}
                                            onClick={() => setTingkatKerusakan(item.id)}
                                            className={`aset-choice-card ${isSelected ? `selected active-${item.id}` : ''}`}
                                            role="button"
                                            tabIndex={0}
                                        >
                                            <div style={{ fontSize: '12.5px', fontWeight: isSelected ? 700 : 600 }}>
                                                {item.icon} {item.label}
                                            </div>
                                            <div style={{ fontSize: '10.5px', opacity: isSelected ? 0.95 : 0.75, marginTop: '2px', lineHeight: 1.2 }}>
                                                {item.desc}
                                            </div>
                                        </div>
                                    );
                                })}
                            </div>
                        </div>

                        {/* Rincian Kerusakan */}
                        <div className="aset-form-group">
                            <label className="aset-form-label">Rincian / Gejala Kerusakan *</label>
                            <textarea
                                className="aset-form-textarea"
                                rows="3"
                                placeholder="Jelaskan detail masalah (contoh: AC tidak dingin hanya keluar angin, layar monitor mati saat dinyalakan, kabel power putus, dll)..."
                                value={rincianKerusakan}
                                onChange={e => setRincianKerusakan(e.target.value)}
                                required
                            />
                        </div>

                        {/* Upload Foto Kerusakan dengan Dropzone Modern */}
                        <div className="aset-form-group" style={{ marginBottom: 0 }}>
                            <label className="aset-form-label">Foto Bukti Kerusakan (Opsional)</label>
                            <input
                                type="file"
                                ref={fileInputRef}
                                accept="image/*"
                                onChange={handleFileChange}
                                style={{ display: 'none' }}
                            />
                            <div
                                className="aset-file-dropzone"
                                onClick={() => fileInputRef.current?.click()}
                                style={{ height: 'auto', padding: '10px 14px' }}
                            >
                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
                                    <Camera size={16} color="#818cf8" />
                                    <span style={{ fontSize: '12px', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                        {fotoKerusakan ? fotoKerusakan.name : 'Upload Foto Bukti Kerusakan (Klik di sini)...'}
                                    </span>
                                </div>
                                <span className="aset-file-dropzone-badge">
                                    Pilih Foto
                                </span>
                            </div>

                            {fotoPreview && (
                                <div className="aset-file-preview-card" style={{ padding: '8px 12px' }}>
                                    <img
                                        src={fotoPreview}
                                        alt="Preview Kerusakan"
                                        style={{ width: '48px', height: '48px', objectFit: 'cover', borderRadius: '4px', border: '1px solid #334155' }}
                                    />
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--gdg-text)', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                            {fotoKerusakan?.name || 'Foto Kerusakan'}
                                        </div>
                                        <div style={{ fontSize: '10.5px', color: 'var(--gdg-muted)' }}>
                                            {fotoKerusakan ? `${(fotoKerusakan.size / 1024).toFixed(0)} KB` : ''}
                                        </div>
                                    </div>
                                    <button
                                        type="button"
                                        onClick={handleRemoveFoto}
                                        className="aset-modal-close"
                                        style={{ color: '#ef4444', padding: '4px' }}
                                        title="Hapus Foto"
                                    >
                                        <Trash2 size={16} />
                                    </button>
                                </div>
                            )}
                        </div>
                    </div>

                    <div className="aset-modal-footer">
                        <button type="button" className="btn-aset btn-aset-secondary" onClick={onClose} disabled={loading}>
                            Batal
                        </button>
                        <button
                            type="submit"
                            className="btn-aset btn-aset-primary"
                            disabled={loading}
                        >
                            <Save size={14} /> {loading ? 'Mengirim...' : 'Kirim Laporan Perbaikan'}
                        </button>
                    </div>
                </form>
            </div>
        </div>,
        document.body
    );
}
