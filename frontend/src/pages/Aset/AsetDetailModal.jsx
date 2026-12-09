import React, { useState, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import {
    X, Calculator, History, FileText, QrCode, Wrench,
    ChevronDown, ChevronRight, FolderOpen, CalendarClock,
    Upload, Trash2, ExternalLink
} from 'lucide-react';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import DateField from '../../components/DateField';
import useBodyScrollLock from './useBodyScrollLock';
import { isAsetManagerUser, canHandleAsetPerbaikanUser } from './asetPermissions';
import { prepareAsetImageFile } from './asetFormat';
import AsetFileMetaInfo from './AsetFileMetaInfo';
import resolveMediaUrl from '../../utils/resolveMediaUrl';
import './Aset.css';

const DOKUMEN_KATEGORI_OPTIONS = [
    { value: 'faktur', label: 'Faktur / Kwitansi Pembelian', financialOnly: true },
    { value: 'garansi', label: 'Kartu / Sertifikat Garansi' },
    { value: 'kalibrasi', label: 'Sertifikat Kalibrasi' },
    { value: 'manual', label: 'Manual / SOP Penggunaan' },
    { value: 'legalitas', label: 'Dokumen Legalitas / Kepemilikan' },
    { value: 'bast', label: 'Berita Acara Serah Terima' },
    { value: 'lainnya', label: 'Dokumen Lainnya' },
];

export default function AsetDetailModal({ asetId, isOpen, onClose, isFinancialViewer, onOpenQr }) {
    useBodyScrollLock(isOpen, onClose);
    const { user } = useAuth();
    const toast = useToast();
    const navigate = useNavigate();
    const isAsetAdmin = isAsetManagerUser(user);
    const canTechHandle = canHandleAsetPerbaikanUser(user);

    const bodyRef = useRef(null);
    const [tab, setTab] = useState('info');
    const [data, setData] = useState(null);
    const [jadwal, setJadwal] = useState(null);
    const [jadwalView, setJadwalView] = useState('tahunan'); // 'tahunan' | 'bulanan'
    const [loading, setLoading] = useState(false);
    const [loadingJadwal, setLoadingJadwal] = useState(false);
    const [expandedRepairIds, setExpandedRepairIds] = useState({});

    // Form unggah dokumen baru
    const [showUploadDoc, setShowUploadDoc] = useState(false);
    const [uploadingDoc, setUploadingDoc] = useState(false);
    const [docForm, setDocForm] = useState({
        kategori: 'lainnya',
        judul: '',
        nomor_dokumen: '',
        tanggal_dokumen: '',
        tanggal_berlaku_sampai: '',
        catatan: '',
    });
    const [docFile, setDocFile] = useState(null);

    useEffect(() => {
        if (isOpen && asetId) {
            setTab('info');
            setExpandedRepairIds({});
            setShowUploadDoc(false);
            setDocFile(null);
            loadDetail();
            if (isFinancialViewer) {
                loadJadwal();
            }
        }
    }, [isOpen, asetId]);

    const handleUploadDocument = async (e) => {
        e.preventDefault();
        if (!docFile) {
            toast.error('Pilih file dokumen terlebih dahulu.');
            return;
        }
        setUploadingDoc(true);
        try {
            const fd = new FormData();
            fd.append('aset', asetId);
            fd.append('kategori', docForm.kategori);
            fd.append('judul', docForm.judul.trim());
            fd.append('nomor_dokumen', docForm.nomor_dokumen.trim());
            fd.append('tanggal_dokumen', docForm.tanggal_dokumen || '');
            fd.append('tanggal_berlaku_sampai', docForm.tanggal_berlaku_sampai || '');
            fd.append('catatan', docForm.catatan.trim());
            fd.append('file', docFile);
            await api.post('/aset/dokumen/', fd, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            toast.success('Dokumen aset berhasil diunggah.');
            setShowUploadDoc(false);
            setDocForm({
                kategori: 'lainnya',
                judul: '',
                nomor_dokumen: '',
                tanggal_dokumen: '',
                tanggal_berlaku_sampai: '',
                catatan: '',
            });
            setDocFile(null);
            loadDetail();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.file || d?.tanggal_berlaku_sampai || d?.detail || 'Gagal mengunggah dokumen.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setUploadingDoc(false);
        }
    };

    const handleDeleteDocument = async (docId) => {
        if (!window.confirm('Hapus dokumen ini dari arsip aset?')) return;
        try {
            await api.delete(`/aset/dokumen/${docId}/`);
            toast.success('Dokumen berhasil dihapus.');
            loadDetail();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal menghapus dokumen.');
        }
    };

    const toggleRepairExpand = (pbkId) => {
        setExpandedRepairIds(prev => ({ ...prev, [pbkId]: !prev[pbkId] }));
    };

    useEffect(() => {
        if (bodyRef.current) {
            bodyRef.current.scrollTop = 0;
        }
    }, [tab]);

    const loadDetail = async () => {
        setLoading(true);
        try {
            const res = await api.get(`/aset/aset/${asetId}/`);
            setData(res.data);
        } catch (err) {
            console.error('Failed to load asset detail', err);
        } finally {
            setLoading(false);
        }
    };

    const loadJadwal = async () => {
        setLoadingJadwal(true);
        try {
            const res = await api.get(`/aset/aset/${asetId}/jadwal_penyusutan/`);
            setJadwal(res.data);
        } catch (err) {
            console.error('Failed to load depreciation schedule', err);
        } finally {
            setLoadingJadwal(false);
        }
    };

    if (!isOpen) return null;

    const formatRp = (val) => {
        if (val === null || val === undefined) return '-';
        return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(val);
    };

    const getKelayakanTone = (grade) => {
        if (grade === 'A') return 'emerald';
        if (grade === 'B') return 'sky';
        if (grade === 'C') return 'amber';
        if (grade === 'D') return 'orange';
        return 'rose';
    };

    const getPerbaikanTone = (status) => {
        if (status === 'selesai') return 'emerald';
        if (status === 'dalam_proses') return 'amber';
        if (status === 'inspeksi') return 'sky';
        return 'rose';
    };

    return createPortal(
        <div className="aset-modal-overlay" onClick={onClose}>
            <div className="aset-modal-content aset-modal-lg aset-modal-detail" onClick={e => e.stopPropagation()}>
                <div className="aset-modal-header">
                    <h3>Detail Aset: {data?.kode_aset || 'Memuat...'}</h3>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        {data && (
                            <button
                                type="button"
                                className="aset-btn-ghost aset-btn-qr"
                                onClick={() => onOpenQr && onOpenQr(data)}
                            >
                                <QrCode size={14} /> Label QR
                            </button>
                        )}
                        <button className="aset-modal-close" onClick={onClose}><X size={18} /></button>
                    </div>
                </div>

                {/* Tabs */}
                <div className="aset-tabs">
                    <button
                        type="button"
                        className={`aset-tab-btn ${tab === 'info' ? 'active' : ''}`}
                        onClick={() => setTab('info')}
                    >
                        <FileText size={14} /> Informasi Fisik
                    </button>
                    {isFinancialViewer && (
                        <button
                            type="button"
                            className={`aset-tab-btn ${tab === 'jadwal' ? 'active' : ''}`}
                            onClick={() => setTab('jadwal')}
                        >
                            <Calculator size={14} /> Jadwal Penyusutan PMK 72
                        </button>
                    )}
                    <button
                        type="button"
                        className={`aset-tab-btn ${tab === 'riwayat' ? 'active' : ''}`}
                        onClick={() => setTab('riwayat')}
                    >
                        <History size={14} /> Riwayat & Mutasi ({data?.riwayat_list?.length || 0})
                    </button>
                    <button
                        type="button"
                        className={`aset-tab-btn ${tab === 'perbaikan' ? 'active' : ''}`}
                        onClick={() => setTab('perbaikan')}
                    >
                        <Wrench size={14} /> Riwayat Perbaikan ({data?.perbaikan_list?.length || 0})
                    </button>
                    <button
                        type="button"
                        className={`aset-tab-btn ${tab === 'pemeliharaan' ? 'active' : ''}`}
                        onClick={() => setTab('pemeliharaan')}
                    >
                        <CalendarClock size={14} /> Preventif &amp; Kalibrasi ({data?.pemeliharaan_list?.length || 0})
                    </button>
                    <button
                        type="button"
                        className={`aset-tab-btn ${tab === 'dokumen' ? 'active' : ''}`}
                        onClick={() => setTab('dokumen')}
                    >
                        <FolderOpen size={14} /> Dokumen &amp; Arsip ({data?.dokumen_list?.length || 0})
                    </button>
                </div>

                <div className="aset-modal-body" ref={bodyRef}>
                    {loading ? (
                        <div style={{ padding: '30px', textAlign: 'center', color: 'var(--gdg-muted)' }}>Memuat data aset...</div>
                    ) : !data ? (
                        <div style={{ padding: '20px', color: '#ef4444' }}>Aset tidak ditemukan.</div>
                    ) : (
                        <>
                            {/* TAB 1: INFORMASI FISIK */}
                            {tab === 'info' && (
                                <div>
                                    {/* Seksi 1: Identitas & Spesifikasi */}
                                    <div className="aset-detail-section">
                                        <div className="aset-detail-category-header">Identitas &amp; Spesifikasi</div>
                                        <div className="aset-detail-grid-3">
                                            <div>
                                                <div className="aset-detail-label">Kode Aset</div>
                                                <div className="aset-detail-value is-mono is-strong">
                                                    {data.kode_aset}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Deskripsi &amp; Nama Barang</div>
                                                <div className="aset-detail-value is-strong">{data.deskripsi}</div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Merek &amp; Spesifikasi</div>
                                                <div className="aset-detail-value is-muted">
                                                    {data.merk || '-'} {data.spesifikasi ? `(${data.spesifikasi})` : ''}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Nomor Seri (S/N)</div>
                                                <div className="aset-detail-value is-mono">
                                                    {data.nomor_seri || '-'}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Nomor Registrasi</div>
                                                <div className="aset-detail-value">
                                                    {data.nomor_registrasi || '-'}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Kalibrasi Berkala</div>
                                                {data.perlu_kalibrasi ? (
                                                    <span className="aset-status-text emerald">
                                                        <span className="aset-status-dot" />
                                                        <span>Wajib Kalibrasi</span>
                                                    </span>
                                                ) : (
                                                    <div className="aset-detail-value is-muted">
                                                        Tidak Perlu
                                                    </div>
                                                )}
                                            </div>
                                        </div>
                                    </div>

                                    {/* Seksi 2: Lokasi & Kondisi */}
                                    <div className="aset-detail-section">
                                        <div className="aset-detail-category-header">Lokasi &amp; Kondisi</div>
                                        <div className="aset-detail-grid-3">
                                            <div>
                                                <div className="aset-detail-label">Unit Penanggung Jawab</div>
                                                <div className="aset-detail-value is-strong">{data.unit_nama}</div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Ruangan / Lokasi Fisik</div>
                                                <div className="aset-detail-value">
                                                    {data.ruangan_nama ? (
                                                        <>
                                                            {data.ruangan_nama}
                                                            {data.lokasi_teks && data.lokasi_teks !== data.ruangan_nama ? ` — ${data.lokasi_teks}` : ''}
                                                        </>
                                                    ) : (
                                                        <>
                                                            {data.lokasi_teks || '-'}
                                                            <span className="aset-detail-unmapped-hint">
                                                                Belum terpetakan ke Master Ruangan
                                                            </span>
                                                        </>
                                                    )}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Tingkat Kelayakan</div>
                                                <span className={`aset-status-text ${getKelayakanTone(data.status_kelayakan)}`}>
                                                    <span className="aset-status-dot" />
                                                    <span>
                                                        {data.status_kelayakan_label}
                                                        {data.kondisi_pedoman ? ` • ${data.kondisi_pedoman}` : ''}
                                                    </span>
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    {/* Seksi 3: Status & Verifikasi */}
                                    <div className="aset-detail-section">
                                        <div className="aset-detail-category-header">Status &amp; Verifikasi</div>
                                        <div className="aset-detail-grid-3">
                                            <div>
                                                <div className="aset-detail-label">Status Operasional</div>
                                                <div className="aset-detail-value">{data.status_aset_label}</div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Status Kepemilikan</div>
                                                <div className="aset-detail-value">
                                                    {data.status_kepemilikan_label || (
                                                        data.status_kepemilikan === 'milik_rs'
                                                            ? 'Milik RS'
                                                            : data.status_kepemilikan === 'kso'
                                                                ? 'KSO'
                                                                : data.status_kepemilikan?.replace('_', ' ')
                                                    )}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Status Data</div>
                                                <span className={`aset-status-text ${data.status_data === 'lengkap' ? 'emerald' : 'amber'}`}>
                                                    <span className="aset-status-dot" />
                                                    <span>{data.status_data_label}</span>
                                                </span>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Status Verifikasi</div>
                                                <span className={`aset-status-text ${
                                                    data.status_verifikasi === 'terverifikasi'
                                                        ? 'emerald'
                                                        : data.status_verifikasi === 'ditolak'
                                                            ? 'rose'
                                                            : 'amber'
                                                }`}>
                                                    <span className="aset-status-dot" />
                                                    <span>{data.status_verifikasi_label || data.status_verifikasi}</span>
                                                </span>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Diverifikasi Oleh</div>
                                                <div className="aset-detail-value">
                                                    {data.verified_by_nama || (data.status_verifikasi === 'terverifikasi' ? 'Admin Aset' : 'Menunggu Verifikasi')}
                                                </div>
                                            </div>
                                        </div>
                                        {data.catatan_verifikasi && (
                                            <div style={{ marginTop: '14px' }}>
                                                <div className="aset-detail-label">Catatan Verifikasi</div>
                                                <div className="aset-detail-prose">{data.catatan_verifikasi}</div>
                                            </div>
                                        )}
                                        {data.peminjaman_aktif && (
                                            <div style={{ marginTop: '14px', padding: '10px 12px', borderRadius: '6px', border: '1px solid rgba(56, 189, 248, 0.3)', background: 'rgba(56, 189, 248, 0.06)' }}>
                                                <div className="aset-detail-label" style={{ marginBottom: '4px' }}>Status Peminjaman Aktif ({data.peminjaman_aktif.nomor_peminjaman})</div>
                                                <div style={{ fontSize: '12.5px', display: 'flex', gap: '14px', flexWrap: 'wrap' }}>
                                                    <span>Peminjam: <strong>{data.peminjaman_aktif.nama_peminjam}</strong>{data.peminjaman_aktif.unit_peminjam_nama ? ` (${data.peminjaman_aktif.unit_peminjam_nama})` : ''}</span>
                                                    <span>Periode: {data.peminjaman_aktif.tanggal_pinjam} s/d <strong>{data.peminjaman_aktif.tanggal_rencana_kembali}</strong></span>
                                                    {data.peminjaman_aktif.status_tempo === 'terlambat' && (
                                                        <span style={{ color: '#f87171', fontWeight: 600 }}>Terlambat {Math.abs(data.peminjaman_aktif.sisa_hari || 0)} hari</span>
                                                    )}
                                                </div>
                                            </div>
                                        )}
                                    </div>

                                    {/* Seksi 3b: Informasi Garansi */}
                                    <div className="aset-detail-section">
                                        <div className="aset-detail-category-header">Masa Garansi</div>
                                        <div className="aset-detail-grid-3">
                                            <div>
                                                <div className="aset-detail-label">Periode Garansi</div>
                                                <div className="aset-detail-value">
                                                    {(data.garansi_mulai || data.garansi_berakhir)
                                                        ? `${data.garansi_mulai || '?'} s/d ${data.garansi_berakhir || '?'}`
                                                        : 'Belum tercatat'}
                                                </div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Penyedia / Vendor Garansi</div>
                                                <div className="aset-detail-value">{data.garansi_penyedia || '-'}</div>
                                            </div>
                                            <div>
                                                <div className="aset-detail-label">Status Garansi</div>
                                                <span className={`aset-status-text ${
                                                    data.status_garansi === 'aktif'
                                                        ? 'emerald'
                                                        : data.status_garansi === 'segera_habis'
                                                            ? 'amber'
                                                            : data.status_garansi === 'berakhir'
                                                                ? 'rose'
                                                                : 'sky'
                                                }`}>
                                                    <span className="aset-status-dot" />
                                                    <span>
                                                        {data.status_garansi === 'aktif'
                                                            ? 'Garansi Aktif'
                                                            : data.status_garansi === 'segera_habis'
                                                                ? 'Segera Berakhir (≤ 30 Hari)'
                                                                : data.status_garansi === 'berakhir'
                                                                    ? 'Masa Garansi Berakhir'
                                                                    : 'Tidak Ada Data Garansi'}
                                                    </span>
                                                </span>
                                            </div>
                                        </div>
                                    </div>

                                    {/* Bagian Finansial (Hanya untuk Admin / Keuangan) */}
                                    {isFinancialViewer && (
                                        <div className="aset-detail-section">
                                            <div className="aset-detail-category-header">
                                                Data Perolehan &amp; Penyusutan (PMK 72/2023)
                                            </div>
                                            <div className="aset-detail-grid-3">
                                                <div>
                                                    <div className="aset-detail-label">Harga Perolehan</div>
                                                    <div className="aset-detail-value is-strong">{formatRp(data.harga_perolehan)}</div>
                                                </div>
                                                <div>
                                                    <div className="aset-detail-label">Bulan/Tahun Perolehan</div>
                                                    <div className="aset-detail-value">{data.bulan_perolehan || '-'}</div>
                                                </div>
                                                <div>
                                                    <div className="aset-detail-label">Kelompok Fiskal</div>
                                                    <div className="aset-detail-value">
                                                        {data.kelompok_nama || '-'} ({data.kelompok_disusutkan === false ? 'Tidak Disusutkan' : `${data.masa_manfaat_bulan} Bln`})
                                                    </div>
                                                </div>
                                                {data.penyusutan?.is_calculable && (
                                                    <>
                                                        <div>
                                                            <div className="aset-detail-label">Beban per Bulan</div>
                                                            <div className="aset-detail-value">{formatRp(data.penyusutan.beban_bulanan)}</div>
                                                        </div>
                                                        <div>
                                                            <div className="aset-detail-label">Akumulasi Penyusutan</div>
                                                            <div className="aset-detail-value aset-num-cell is-warning">{formatRp(data.penyusutan.akumulasi_penyusutan)}</div>
                                                        </div>
                                                        <div>
                                                            <div className="aset-detail-label">Nilai Buku Bersih (NBV)</div>
                                                            <div className="aset-detail-value aset-num-cell is-success">{formatRp(data.penyusutan.nilai_buku)}</div>
                                                        </div>
                                                    </>
                                                )}
                                            </div>
                                        </div>
                                    )}

                                    {/* Rekomendasi Tindakan */}
                                    {data.rekomendasi_tindakan && (
                                        <div className="aset-detail-section">
                                            <div className="aset-detail-category-header">Rekomendasi Tindakan</div>
                                            <div className="aset-detail-prose">
                                                {data.rekomendasi_tindakan}
                                            </div>
                                        </div>
                                    )}

                                    {/* Komparasi Dua Foto: Saat Registrasi Awal vs Terkini dari Unit */}
                                    {(data.foto_awal || data.foto || data.foto_terkini) && (
                                        <div className="aset-detail-section">
                                            <div className="aset-detail-category-header">
                                                Komparasi Kondisi Fisik (Registrasi Awal vs Terkini Lapangan)
                                            </div>
                                            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: '14px' }}>
                                                <div style={{ textAlign: 'center', padding: '10px', border: '1px solid var(--gdg-border)', borderRadius: '6px' }}>
                                                    <div className="aset-detail-label" style={{ marginBottom: '8px' }}>
                                                        1. Kondisi Saat Registrasi Awal
                                                    </div>
                                                    {(data.foto_awal || data.foto) ? (
                                                        <img
                                                            src={resolveMediaUrl(data.foto_awal || data.foto)}
                                                            alt="Foto Registrasi Awal"
                                                            style={{ maxHeight: '160px', maxWidth: '100%', borderRadius: '4px', objectFit: 'contain', cursor: 'pointer' }}
                                                            onClick={() => window.open(resolveMediaUrl(data.foto_awal || data.foto), '_blank')}
                                                            title="Klik untuk membuka foto ukuran penuh"
                                                        />
                                                    ) : (
                                                        <div style={{ padding: '30px 10px', fontSize: '12px', color: 'var(--gdg-muted)' }}>Belum ada foto registrasi</div>
                                                    )}
                                                </div>

                                                <div style={{ textAlign: 'center', padding: '10px', border: '1px solid var(--gdg-border)', borderRadius: '6px' }}>
                                                    <div className="aset-detail-label" style={{ marginBottom: '8px' }}>
                                                        2. Kondisi Terkini di Lapangan
                                                    </div>
                                                    {data.foto_terkini ? (
                                                        <img
                                                            src={resolveMediaUrl(data.foto_terkini)}
                                                            alt="Foto Terkini Unit"
                                                            style={{ maxHeight: '160px', maxWidth: '100%', borderRadius: '4px', objectFit: 'contain', cursor: 'pointer' }}
                                                            onClick={() => window.open(resolveMediaUrl(data.foto_terkini), '_blank')}
                                                            title="Klik untuk membuka foto ukuran penuh"
                                                        />
                                                    ) : (
                                                        <div style={{ padding: '30px 10px', fontSize: '12px', color: 'var(--gdg-muted)' }}>Belum ada update foto unit</div>
                                                    )}
                                                </div>
                                            </div>
                                        </div>
                                    )}
                                </div>
                            )}

                            {/* TAB 2: JADWAL PENYUSUTAN */}
                            {tab === 'jadwal' && isFinancialViewer && (
                                <div>
                                    {loadingJadwal ? (
                                        <div style={{ textAlign: 'center', padding: '24px', color: 'var(--gdg-muted)' }}>Menghitung jadwal penyusutan...</div>
                                    ) : !jadwal?.is_calculable ? (
                                        <div style={{ padding: '8px 0' }}>
                                            <span className="aset-status-text amber">
                                                <span className="aset-status-dot" />
                                                <span>{jadwal?.alasan || 'Aset ini belum memiliki kelengkapan data harga atau tanggal perolehan.'}</span>
                                            </span>
                                        </div>
                                    ) : (
                                        <div>
                                            {/* Toggle Tahunan / Bulanan */}
                                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', flexWrap: 'wrap', gap: '8px' }}>
                                                <div style={{ fontSize: '12.5px', color: 'var(--gdg-muted)', fontVariantNumeric: 'tabular-nums' }}>
                                                    Metode Garis Lurus (PMK No. 72/2023) &bull; Tarif: <span style={{ color: 'var(--gdg-text)', fontWeight: 600 }}>{jadwal.tarif_persen}% / thn</span>
                                                </div>
                                                <div style={{ display: 'flex', gap: '6px' }}>
                                                    <button
                                                        type="button"
                                                        className={`btn-aset ${jadwalView === 'tahunan' ? 'btn-aset-primary' : 'btn-aset-secondary'}`}
                                                        style={{ height: '30px', minHeight: '30px', padding: '0 10px', fontSize: '12px' }}
                                                        onClick={() => setJadwalView('tahunan')}
                                                    >
                                                        Ringkasan Tahunan
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className={`btn-aset ${jadwalView === 'bulanan' ? 'btn-aset-primary' : 'btn-aset-secondary'}`}
                                                        style={{ height: '30px', minHeight: '30px', padding: '0 10px', fontSize: '12px' }}
                                                        onClick={() => setJadwalView('bulanan')}
                                                    >
                                                        Rincian Bulanan
                                                    </button>
                                                </div>
                                            </div>

                                            {/* Table Schedule */}
                                            <div className="aset-table-borderless" style={{ maxHeight: '360px', overflowY: 'auto' }}>
                                                {jadwalView === 'tahunan' ? (
                                                    <table className="aset-table aset-table-stripe">
                                                        <thead>
                                                            <tr>
                                                                <th>Tahun Pajak</th>
                                                                <th>Porsi Bulan</th>
                                                                <th>Tarif</th>
                                                                <th>Beban Penyusutan</th>
                                                                <th>Akumulasi</th>
                                                                <th style={{ textAlign: 'right' }}>Nilai Sisa Buku</th>
                                                            </tr>
                                                        </thead>
                                                        <tbody>
                                                            {jadwal.jadwal_tahunan.map((row) => (
                                                                <tr key={row.tahun}>
                                                                    <td className="aset-num-cell" style={{ fontWeight: 600, color: 'var(--gdg-text)' }}>{row.tahun}</td>
                                                                    <td className="aset-num-cell">{row.porsi} ({row.bulan_dihitung} bln)</td>
                                                                    <td className="aset-num-cell">{row.tarif_persen}%</td>
                                                                    <td className="aset-num-cell">{formatRp(row.beban_penyusutan)}</td>
                                                                    <td className="aset-num-cell is-warning">{formatRp(row.akumulasi_penyusutan)}</td>
                                                                    <td className="aset-num-cell is-success" style={{ textAlign: 'right' }}>{formatRp(row.nilai_buku_akhir)}</td>
                                                                </tr>
                                                            ))}
                                                        </tbody>
                                                    </table>
                                                ) : (
                                                    <table className="aset-table aset-table-stripe">
                                                        <thead>
                                                            <tr>
                                                                <th>Bulan Ke</th>
                                                                <th>Periode</th>
                                                                <th>Beban Bulan Ini</th>
                                                                <th>Akumulasi</th>
                                                                <th style={{ textAlign: 'right' }}>Nilai Sisa Buku</th>
                                                            </tr>
                                                        </thead>
                                                        <tbody>
                                                            {jadwal.jadwal_bulanan.map((row) => (
                                                                <tr key={row.bulan_ke}>
                                                                    <td className="aset-num-cell">{row.bulan_ke}</td>
                                                                    <td className="aset-num-cell" style={{ fontWeight: 600, color: 'var(--gdg-text)' }}>{row.periode}</td>
                                                                    <td className="aset-num-cell">{formatRp(row.beban_bulan)}</td>
                                                                    <td className="aset-num-cell is-warning">{formatRp(row.akumulasi_penyusutan)}</td>
                                                                    <td className="aset-num-cell is-success" style={{ textAlign: 'right' }}>{formatRp(row.nilai_buku)}</td>
                                                                </tr>
                                                            ))}
                                                        </tbody>
                                                    </table>
                                                )}
                                            </div>
                                        </div>
                                    )}
                                </div>
                            )}

                            {/* TAB 3: RIWAYAT & MUTASI */}
                            {tab === 'riwayat' && (
                                <div>
                                    {(!data.riwayat_list || data.riwayat_list.length === 0) ? (
                                        <div style={{ textAlign: 'center', padding: '56px 20px', color: 'var(--gdg-muted)' }}>
                                            <History size={32} style={{ margin: '0 auto 10px', display: 'block', opacity: 0.45 }} />
                                            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--gdg-text)' }}>Belum Ada Riwayat Perubahan Fisik</div>
                                            <div style={{ fontSize: '12px', marginTop: '4px' }}>
                                                Perubahan status kelayakan fisik atau mutasi ruangan akan tercatat otomatis di sini.
                                            </div>
                                        </div>
                                    ) : (
                                        <div className="aset-timeline aset-timeline-flat">
                                            {data.riwayat_list.map((item) => (
                                                <div className="aset-timeline-item" key={item.id}>
                                                    <div className="aset-timeline-dot" />
                                                    <div className="aset-timeline-header">
                                                        <span style={{ fontWeight: 600, color: 'var(--gdg-text)' }}>{item.aksi_label}</span>
                                                        <span>{new Date(item.created_at).toLocaleString('id-ID')}</span>
                                                    </div>
                                                    <div className="aset-timeline-content">
                                                        <div>{item.catatan}</div>
                                                        <div className="aset-timeline-meta">
                                                            {item.status_kelayakan_baru && (
                                                                <span>
                                                                    Kelayakan:{' '}
                                                                    {item.status_kelayakan_lama && item.status_kelayakan_lama !== item.status_kelayakan_baru
                                                                        ? `${item.status_kelayakan_lama} → ${item.status_kelayakan_baru}`
                                                                        : item.status_kelayakan_baru}
                                                                </span>
                                                            )}
                                                            {item.ruangan_baru && (
                                                                <span>Lokasi: {item.ruangan_baru}</span>
                                                            )}
                                                            <span>Oleh: {item.dilakukan_oleh_nama}</span>
                                                        </div>
                                                        {item.foto && (
                                                            <div style={{ marginTop: '8px' }}>
                                                                <img
                                                                    src={resolveMediaUrl(item.foto)}
                                                                    alt="Foto kondisi"
                                                                    style={{ maxHeight: '76px', borderRadius: '6px', border: '1px solid var(--gdg-border)', cursor: 'pointer' }}
                                                                    onClick={() => window.open(resolveMediaUrl(item.foto), '_blank')}
                                                                    title="Klik untuk membuka foto ukuran penuh"
                                                                />
                                                            </div>
                                                        )}
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            )}

                            {/* TAB 4: RIWAYAT PERBAIKAN & KERUSAKAN */}
                            {tab === 'perbaikan' && (
                                <div>
                                    {(!data.perbaikan_list || data.perbaikan_list.length === 0) ? (
                                        <div style={{ textAlign: 'center', padding: '56px 20px', color: 'var(--gdg-muted)' }}>
                                            <Wrench size={32} style={{ margin: '0 auto 10px', display: 'block', opacity: 0.45 }} />
                                            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--gdg-text)' }}>Kondisi Normal / Belum Ada Tiket Perbaikan</div>
                                            <div style={{ fontSize: '12px', marginTop: '4px' }}>
                                                Laporan kerusakan dan tindak lanjut servis teknisi untuk unit ini akan tercatat di sini.
                                            </div>
                                        </div>
                                    ) : (
                                        <div>
                                            {data.perbaikan_list.map((pbk) => {
                                                const logs = pbk.log_list || [];
                                                const isExpanded = Boolean(expandedRepairIds[pbk.id]);

                                                return (
                                                    <div key={pbk.id} className="aset-detail-section">
                                                        <div
                                                            onClick={() => toggleRepairExpand(pbk.id)}
                                                            role="button"
                                                            tabIndex={0}
                                                            onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggleRepairExpand(pbk.id); } }}
                                                            style={{ cursor: 'pointer', userSelect: 'none' }}
                                                            title={isExpanded ? 'Klik untuk tutup log perbaikan' : 'Klik untuk lihat log perbaikan'}
                                                        >
                                                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px', gap: '8px', flexWrap: 'wrap' }}>
                                                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                                                    <span style={{ display: 'inline-flex', alignItems: 'center', color: 'var(--gdg-muted)' }}>
                                                                        {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                                                                    </span>
                                                                    <span style={{ fontFamily: 'monospace', fontWeight: 600, color: 'var(--gdg-text)', fontSize: '13px', fontVariantNumeric: 'tabular-nums' }}>
                                                                        {pbk.nomor_tiket}
                                                                    </span>
                                                                    <span style={{ fontSize: '12px', color: 'var(--gdg-muted)', fontVariantNumeric: 'tabular-nums' }}>
                                                                        {pbk.tanggal_laporan}
                                                                    </span>
                                                                </div>
                                                                <span className={`aset-status-text ${getPerbaikanTone(pbk.status_perbaikan)}`} style={{ fontVariantNumeric: 'tabular-nums' }}>
                                                                    <span className="aset-status-dot" />
                                                                    <span>{pbk.status_perbaikan_label} &bull; {logs.length} Log</span>
                                                                </span>
                                                            </div>
                                                            <div style={{ fontSize: '13px', color: 'var(--gdg-text)', marginBottom: '4px', paddingLeft: '23px' }}>
                                                                <span style={{ color: 'var(--gdg-muted)' }}>Keluhan: </span>{pbk.rincian_kerusakan}
                                                            </div>
                                                            {pbk.tindak_lanjut && (
                                                                <div style={{ fontSize: '13px', color: 'var(--gdg-text)', marginBottom: '4px', paddingLeft: '23px' }}>
                                                                    <span style={{ color: 'var(--gdg-muted)' }}>Tindak Lanjut: </span>{pbk.tindak_lanjut}
                                                                </div>
                                                            )}
                                                            <div className="aset-timeline-meta" style={{ paddingLeft: '23px', marginTop: '4px' }}>
                                                                {pbk.teknisi && <span>Teknisi: {pbk.teknisi}</span>}
                                                                {isFinancialViewer && Number(pbk.estimasi_biaya) > 0 && (
                                                                    <span>Est: {formatRp(pbk.estimasi_biaya)}</span>
                                                                )}
                                                                {isFinancialViewer && Number(pbk.biaya_perbaikan) > 0 && (
                                                                    <span className="aset-num-cell is-success">Biaya Riil: {formatRp(pbk.biaya_perbaikan)}</span>
                                                                )}
                                                                <span style={{ color: 'var(--gdg-text)', fontWeight: 500 }}>
                                                                    {isExpanded ? 'Sembunyikan log' : 'Lihat log perbaikan'}
                                                                </span>
                                                            </div>
                                                        </div>

                                                        {/* Accordion Expand: Kronologis Log Perbaikan (Timeline Datar) */}
                                                        {isExpanded && (
                                                            <div style={{
                                                                marginTop: '12px',
                                                                paddingTop: '12px',
                                                                paddingLeft: '23px',
                                                                borderTop: '1px solid var(--gdg-border)',
                                                            }}>
                                                                {logs.length === 0 ? (
                                                                    <div style={{ fontSize: '12px', color: 'var(--gdg-muted)' }}>
                                                                        Belum ada catatan log kronologis untuk tiket ini.
                                                                    </div>
                                                                ) : (
                                                                    <div className="aset-timeline aset-timeline-flat">
                                                                        {logs.map((logItem, idx) => (
                                                                            <div key={logItem.id || idx} className="aset-timeline-item">
                                                                                <div className="aset-timeline-dot" style={{
                                                                                    background: logItem.status_sesudah === 'selesai'
                                                                                        ? '#10b981'
                                                                                        : logItem.status_sesudah === 'dalam_proses'
                                                                                            ? '#fbbf24'
                                                                                            : logItem.status_sesudah === 'inspeksi'
                                                                                                ? '#38bdf8'
                                                                                                : '#94a3b8'
                                                                                }} />
                                                                                <div className="aset-timeline-header">
                                                                                    <span style={{ fontWeight: 600, color: 'var(--gdg-text)' }}>
                                                                                        {logItem.status_sesudah_label}
                                                                                    </span>
                                                                                    <span>{new Date(logItem.created_at).toLocaleString('id-ID')}</span>
                                                                                </div>
                                                                                <div className="aset-timeline-content">
                                                                                    <div>{logItem.tindakan}</div>
                                                                                    <div className="aset-timeline-meta">
                                                                                        {logItem.teknisi && <span>Teknisi: {logItem.teknisi}</span>}
                                                                                        {isFinancialViewer && Number(logItem.estimasi_biaya) > 0 && (
                                                                                            <span>Est: {formatRp(logItem.estimasi_biaya)}</span>
                                                                                        )}
                                                                                        {isFinancialViewer && Number(logItem.biaya_riil) > 0 && (
                                                                                            <span className="aset-num-cell is-success">Biaya Riil: {formatRp(logItem.biaya_riil)}</span>
                                                                                        )}
                                                                                        <span>Dicatat oleh: {logItem.dibuat_oleh_nama}</span>
                                                                                    </div>
                                                                                    {logItem.foto && (
                                                                                        <div style={{ marginTop: '8px' }}>
                                                                                            <img
                                                                                                src={resolveMediaUrl(logItem.foto)}
                                                                                                alt="Lampiran Log Perbaikan"
                                                                                                style={{ maxHeight: '72px', borderRadius: '6px', border: '1px solid var(--gdg-border)', cursor: 'pointer' }}
                                                                                                onClick={() => window.open(resolveMediaUrl(logItem.foto), '_blank')}
                                                                                                title="Klik untuk membuka foto ukuran penuh"
                                                                                            />
                                                                                        </div>
                                                                                    )}
                                                                                </div>
                                                                            </div>
                                                                        ))}
                                                                    </div>
                                                                )}
                                                            </div>
                                                        )}
                                                    </div>
                                                );
                                            })}
                                        </div>
                                    )}
                                </div>
                            )}

                            {/* TAB 5: PREVENTIF & KALIBRASI */}
                            {tab === 'pemeliharaan' && (
                                <div>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '8px', flexWrap: 'wrap' }}>
                                        <span style={{ fontSize: '12.5px', color: 'var(--gdg-muted)' }}>
                                            Riwayat &amp; jadwal pemeliharaan preventif dan kalibrasi berkala aset.
                                        </span>
                                        <button
                                            type="button"
                                            className="btn-aset btn-aset-secondary"
                                            style={{ height: '30px', minHeight: '30px', padding: '0 10px', fontSize: '12px' }}
                                            onClick={() => {
                                                onClose();
                                                navigate(`/aset/pemeliharaan?q=${encodeURIComponent(data.kode_aset)}`);
                                            }}
                                        >
                                            <CalendarClock size={13} /> Kelola di Menu Preventif &amp; Kalibrasi
                                        </button>
                                    </div>
                                    {(!data.pemeliharaan_list || data.pemeliharaan_list.length === 0) ? (
                                        <div style={{ textAlign: 'center', padding: '48px 20px', color: 'var(--gdg-muted)' }}>
                                            <CalendarClock size={32} style={{ margin: '0 auto 10px', display: 'block', opacity: 0.45 }} />
                                            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--gdg-text)' }}>Belum Ada Jadwal Preventif / Kalibrasi</div>
                                            <div style={{ fontSize: '12px', marginTop: '4px' }}>
                                                Jadwal pemeliharaan rutin dan kalibrasi alat dapat dibuat melalui menu Preventif &amp; Kalibrasi.
                                            </div>
                                        </div>
                                    ) : (
                                        <div style={{ display: 'grid', gap: '10px' }}>
                                            {data.pemeliharaan_list.map(pm => (
                                                <div key={pm.id} className="aset-detail-section" style={{ marginBottom: 0 }}>
                                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '6px' }}>
                                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                                            <span style={{ fontFamily: 'monospace', fontWeight: 600, fontSize: '12.5px' }}>{pm.nomor_jadwal}</span>
                                                            <span style={{ fontSize: '11.5px', color: '#818cf8', fontWeight: 600 }}>{pm.jenis_kegiatan_label}</span>
                                                            <span style={{ fontWeight: 600, fontSize: '13px' }}>{pm.judul}</span>
                                                        </div>
                                                        <span className={`aset-status-text ${
                                                            pm.status === 'selesai'
                                                                ? 'emerald'
                                                                : pm.status_jatuh_tempo === 'terlambat'
                                                                    ? 'rose'
                                                                    : pm.status_jatuh_tempo === 'segera'
                                                                        ? 'amber'
                                                                        : 'sky'
                                                        }`}>
                                                            <span className="aset-status-dot" />
                                                            <span>{pm.status_label}</span>
                                                        </span>
                                                    </div>
                                                    <div style={{ display: 'flex', gap: '14px', flexWrap: 'wrap', fontSize: '12px', color: 'var(--gdg-muted)' }}>
                                                        <span>Jadwal: <strong style={{ color: 'var(--gdg-text)' }}>{pm.tanggal_jadwal}</strong></span>
                                                        {pm.tanggal_pelaksanaan && <span>Dilaksanakan: {pm.tanggal_pelaksanaan}</span>}
                                                        {pm.hasil_label && <span>Hasil: <strong style={{ color: 'var(--gdg-text)' }}>{pm.hasil_label}</strong></span>}
                                                        {pm.nomor_sertifikat && <span>No. Sertifikat: <span style={{ fontFamily: 'monospace' }}>{pm.nomor_sertifikat}</span></span>}
                                                        {pm.pelaksana && <span>Pelaksana: {pm.pelaksana}</span>}
                                                        {pm.lampiran && (
                                                            <a href={resolveMediaUrl(pm.lampiran)} target="_blank" rel="noreferrer" style={{ color: '#38bdf8', display: 'inline-flex', alignItems: 'center', gap: '3px' }}>
                                                                Lampiran <ExternalLink size={11} />
                                                            </a>
                                                        )}
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            )}

                            {/* TAB 6: DOKUMEN & ARSIP */}
                            {tab === 'dokumen' && (
                                <div>
                                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px', gap: '8px', flexWrap: 'wrap' }}>
                                        <span style={{ fontSize: '12.5px', color: 'var(--gdg-muted)' }}>
                                            Arsip faktur, garansi, sertifikat kalibrasi, manual alat, legalitas, dan BAST.
                                        </span>
                                        {(isAsetAdmin || canTechHandle || ['menunggu_verifikasi', 'ditolak'].includes(data.status_verifikasi)) && (
                                            <button
                                                type="button"
                                                className="btn-aset btn-aset-primary"
                                                style={{ height: '30px', minHeight: '30px', padding: '0 10px', fontSize: '12px' }}
                                                onClick={() => setShowUploadDoc(prev => !prev)}
                                            >
                                                <Upload size={13} /> {showUploadDoc ? 'Tutup Form Unggah' : 'Unggah Dokumen'}
                                            </button>
                                        )}
                                    </div>

                                    {showUploadDoc && (
                                        <form onSubmit={handleUploadDocument} className="aset-detail-section" style={{ marginBottom: '16px' }}>
                                            <div className="aset-form-grid-2">
                                                <div className="aset-form-group">
                                                    <label className="aset-form-label">Kategori Dokumen *</label>
                                                    <select
                                                        className="aset-form-select"
                                                        value={docForm.kategori}
                                                        onChange={e => setDocForm({ ...docForm, kategori: e.target.value })}
                                                        required
                                                    >
                                                        {DOKUMEN_KATEGORI_OPTIONS.filter(opt => {
                                                            if (!isAsetAdmin && canTechHandle) {
                                                                return ['kalibrasi', 'manual', 'lainnya'].includes(opt.value);
                                                            }
                                                            if (opt.financialOnly && !isFinancialViewer) return false;
                                                            return true;
                                                        }).map(opt => (
                                                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                                                        ))}
                                                    </select>
                                                </div>
                                                <div className="aset-form-group">
                                                    <label className="aset-form-label">Judul Dokumen *</label>
                                                    <input
                                                        type="text"
                                                        className="aset-form-input"
                                                        placeholder="Misal: Sertifikat Kalibrasi BPFK 2026"
                                                        value={docForm.judul}
                                                        onChange={e => setDocForm({ ...docForm, judul: e.target.value })}
                                                        required
                                                    />
                                                </div>
                                            </div>
                                            <div className="aset-form-grid-3">
                                                <div className="aset-form-group">
                                                    <label className="aset-form-label">Nomor Dokumen (Opsional)</label>
                                                    <input
                                                        type="text"
                                                        className="aset-form-input"
                                                        placeholder="No. Sertifikat / Faktur / BAST"
                                                        value={docForm.nomor_dokumen}
                                                        onChange={e => setDocForm({ ...docForm, nomor_dokumen: e.target.value })}
                                                    />
                                                </div>
                                                <div className="aset-form-group">
                                                    <label className="aset-form-label">Tanggal Dokumen</label>
                                                    <DateField
                                                        value={docForm.tanggal_dokumen}
                                                        onChange={val => setDocForm({ ...docForm, tanggal_dokumen: val })}
                                                        placeholder="Pilih tanggal..."
                                                    />
                                                </div>
                                                <div className="aset-form-group">
                                                    <label className="aset-form-label">Berlaku Sampai</label>
                                                    <DateField
                                                        value={docForm.tanggal_berlaku_sampai}
                                                        onChange={val => setDocForm({ ...docForm, tanggal_berlaku_sampai: val })}
                                                        placeholder="Opsional..."
                                                    />
                                                </div>
                                            </div>
                                            <div className="aset-form-grid-2">
                                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                                    <label className="aset-form-label">File (PDF / Gambar / Word / Excel, maks 10 MB) *</label>
                                                    <input
                                                        type="file"
                                                        className="aset-form-input"
                                                        accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.xls,.xlsx"
                                                        onChange={async e => {
                                                            const inputEl = e.target;
                                                            const rawFile = inputEl.files?.[0];
                                                            if (!rawFile) { setDocFile(null); return; }
                                                            const { file, error } = await prepareAsetImageFile(rawFile, { allowDocument: true });
                                                            if (error || !file) { toast.error(error || 'File tidak valid.'); inputEl.value = ''; return; }
                                                            setDocFile(file);
                                                        }}
                                                        required
                                                    />
                                                    <AsetFileMetaInfo file={docFile} asCard />
                                                </div>
                                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                                    <label className="aset-form-label">Catatan (Opsional)</label>
                                                    <input
                                                        type="text"
                                                        className="aset-form-input"
                                                        placeholder="Keterangan singkat..."
                                                        value={docForm.catatan}
                                                        onChange={e => setDocForm({ ...docForm, catatan: e.target.value })}
                                                    />
                                                </div>
                                            </div>
                                            <div style={{ marginTop: '12px', display: 'flex', justifyContent: 'flex-end', gap: '8px' }}>
                                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setShowUploadDoc(false)}>Batal</button>
                                                <button type="submit" className="btn-aset btn-aset-primary" disabled={uploadingDoc}>
                                                    {uploadingDoc ? 'Mengunggah...' : 'Simpan Dokumen'}
                                                </button>
                                            </div>
                                        </form>
                                    )}

                                    {(!data.dokumen_list || data.dokumen_list.length === 0) ? (
                                        <div style={{ textAlign: 'center', padding: '48px 20px', color: 'var(--gdg-muted)' }}>
                                            <FolderOpen size={32} style={{ margin: '0 auto 10px', display: 'block', opacity: 0.45 }} />
                                            <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--gdg-text)' }}>Belum Ada Dokumen Diarsipkan</div>
                                            <div style={{ fontSize: '12px', marginTop: '4px' }}>
                                                Unggah faktur pembelian, garansi, sertifikat kalibrasi, atau dokumen legalitas aset di sini.
                                            </div>
                                        </div>
                                    ) : (
                                        <div style={{ display: 'grid', gap: '10px' }}>
                                            {data.dokumen_list.map(doc => (
                                                <div key={doc.id} className="aset-detail-section" style={{ marginBottom: 0, display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '12px', flexWrap: 'wrap' }}>
                                                    <div>
                                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                                                            <span style={{ fontSize: '11px', fontWeight: 600, color: '#818cf8' }}>{doc.kategori_label}</span>
                                                            <span style={{ fontWeight: 600, fontSize: '13px' }}>{doc.judul}</span>
                                                            {doc.nomor_dokumen && (
                                                                <span style={{ fontSize: '11.5px', fontFamily: 'monospace', color: 'var(--gdg-muted)' }}>No: {doc.nomor_dokumen}</span>
                                                            )}
                                                        </div>
                                                        <div style={{ fontSize: '11.5px', color: 'var(--gdg-muted)', marginTop: '4px', display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
                                                            {doc.tanggal_dokumen && <span>Tgl: {doc.tanggal_dokumen}</span>}
                                                            {doc.tanggal_berlaku_sampai && <span>Berlaku s/d: {doc.tanggal_berlaku_sampai}</span>}
                                                            <span>Diunggah oleh: {doc.diunggah_oleh_nama || '-'}</span>
                                                        </div>
                                                    </div>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                                                        {doc.file && (
                                                            <a
                                                                href={resolveMediaUrl(doc.file)}
                                                                target="_blank"
                                                                rel="noreferrer"
                                                                className="btn-aset btn-aset-secondary"
                                                                style={{ height: '30px', minHeight: '30px', padding: '0 10px', fontSize: '12px', textDecoration: 'none' }}
                                                            >
                                                                <ExternalLink size={13} /> Buka File
                                                            </a>
                                                        )}
                                                        {(isAsetAdmin || doc.diunggah_oleh === user?.id) && (
                                                            <button
                                                                type="button"
                                                                className="aset-icon-action is-danger"
                                                                onClick={() => handleDeleteDocument(doc.id)}
                                                                title="Hapus Dokumen"
                                                            >
                                                                <Trash2 size={14} />
                                                            </button>
                                                        )}
                                                    </div>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            )}
                        </>
                    )}
                </div>

                <div className="aset-modal-footer">
                    <button type="button" className="btn-aset btn-aset-secondary" onClick={onClose}>
                        Tutup
                    </button>
                </div>
            </div>
        </div>,
        document.body
    );
}

