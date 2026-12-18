import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
    AlertTriangle,
    ArrowRight,
    Building2,
    Calendar,
    CheckCircle2,
    ClipboardCheck,
    ExternalLink,
    History,
    Lock,
    LogIn,
    MapPin,
    QrCode,
    ShieldCheck,
    Tag,
    Wrench,
} from 'lucide-react';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import LaporPerbaikanModal from './LaporPerbaikanModal';
import UpdateKelayakanModal from './UpdateKelayakanModal';
import { formatRupiahDisplay } from './asetFormat';
import './Aset.css';

const formatMonthYear = (isoDate) => {
    if (!isoDate) return '-';
    const parsed = new Date(`${String(isoDate).slice(0, 10)}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return String(isoDate).slice(0, 7);
    return parsed.toLocaleDateString('id-ID', { month: 'long', year: 'numeric' });
};

const STATUS_ASET_TONE = {
    aktif: 'emerald',
    dipinjamkan: 'sky',
    dalam_perbaikan: 'amber',
    tidak_digunakan: 'slate',
    afkir: 'rose',
    dijual: 'rose',
    hilang: 'rose',
};

const KELAYAKAN_TONE = {
    A: 'emerald',
    B: 'sky',
    C: 'amber',
    D: 'orange',
    E: 'rose',
};

export default function AsetQrLanding() {
    const { token } = useParams();
    const { user, loading: authLoading } = useAuth();

    const [payload, setPayload] = useState(null);
    const [loading, setLoading] = useState(true);
    const [errorMsg, setErrorMsg] = useState('');
    const [activeTab, setActiveTab] = useState('ringkasan');
    const [isLaporOpen, setIsLaporOpen] = useState(false);
    const [isKelayakanOpen, setIsKelayakanOpen] = useState(false);

    useEffect(() => {
        const saved = localStorage.getItem('simak_theme')
            || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        document.documentElement.setAttribute('data-theme', saved);
    }, []);

    const fetchQrInfo = useCallback(async () => {
        if (!token) return;
        setLoading(true);
        setErrorMsg('');
        try {
            const res = await api.get(`/aset/qr/${encodeURIComponent(token)}/`, {
                skipAuthRedirect: true,
            });
            setPayload(res.data);
        } catch (err) {
            setPayload(null);
            setErrorMsg(err.response?.data?.detail || 'QR Code aset tidak ditemukan atau sudah tidak berlaku.');
        } finally {
            setLoading(false);
        }
    }, [token]);

    useEffect(() => {
        if (authLoading) return;
        fetchQrInfo();
    }, [authLoading, user?.id, fetchQrInfo]);

    const loginNextHref = `/login?next=${encodeURIComponent(`/qr/a/${token || ''}`)}`;

    if (authLoading || loading) {
        return (
            <div className="aset-qr-page">
                <div className="aset-qr-shell">
                    <div className="aset-qr-card" style={{ textAlign: 'center', padding: '48px 24px' }}>
                        <QrCode size={32} color="#6366f1" style={{ marginBottom: '12px' }} />
                        <div style={{ fontSize: '15px', fontWeight: 700 }}>Memuat Data Inventaris...</div>
                        <div style={{ fontSize: '12.5px', color: '#94a3b8', marginTop: '6px' }}>
                            Menghubungkan QR permanen ke database RS Siaga Al-Munawwarah
                        </div>
                    </div>
                </div>
            </div>
        );
    }

    if (errorMsg || !payload) {
        return (
            <div className="aset-qr-page">
                <div className="aset-qr-shell">
                    <header className="aset-qr-topbar">
                        <div className="aset-qr-brand">
                            <img src="/logo.png" alt="Logo RS" onError={(e) => { e.currentTarget.style.display = 'none'; }} />
                            <div>
                                <strong>RS Siaga Al-Munawwarah</strong>
                                <span>Verifikasi QR Inventaris SIMAK</span>
                            </div>
                        </div>
                        <Link to={user ? '/' : loginNextHref} className="btn-aset btn-aset-secondary">
                            {user ? 'Beranda SIMAK' : 'Masuk SIMAK'}
                        </Link>
                    </header>

                    <div className="aset-qr-card" style={{ textAlign: 'center', padding: '42px 24px' }}>
                        <AlertTriangle size={36} color="#f59e0b" style={{ marginBottom: '12px' }} />
                        <h2 style={{ margin: '0 0 8px 0', fontSize: '18px' }}>QR Code Tidak Dikenali</h2>
                        <p style={{ margin: '0 0 20px 0', fontSize: '13.5px', color: '#94a3b8' }}>
                            {errorMsg || 'Token QR tidak ditemukan di sistem.'}
                        </p>
                        <Link to={user ? '/aset/daftar' : '/login'} className="btn-aset btn-aset-primary">
                            {user ? 'Buka Daftar Aset' : 'Masuk ke SIMAK'}
                        </Link>
                    </div>
                </div>
            </div>
        );
    }

    const pub = payload.public_info || {};
    const detail = payload.detail;
    const perms = payload.permissions || {};
    const locationLabel = [pub.unit_nama, pub.ruangan_nama || pub.lokasi_teks].filter(Boolean).join(' • ') || '-';
    const assetTone = STATUS_ASET_TONE[pub.status_aset] || 'slate';
    const kelayakanTone = detail ? (KELAYAKAN_TONE[detail.status_kelayakan] || 'slate') : 'slate';
    const primaryPhoto = detail?.foto_terkini || detail?.foto_awal || detail?.foto || '';

    return (
        <div className="aset-qr-page">
            <div className="aset-qr-shell">
                {/* Top Header */}
                <header className="aset-qr-topbar">
                    <div className="aset-qr-brand">
                        <img src="/logo.png" alt="Logo RS" onError={(e) => { e.currentTarget.style.display = 'none'; }} />
                        <div>
                            <strong>{pub.hospital_name || 'RS Siaga Al-Munawwarah'}</strong>
                            <span>Kartu Identitas Digital Inventaris (Dynamic QR)</span>
                        </div>
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
                        {payload.authenticated ? (
                            <Link to="/aset/daftar" className="btn-aset btn-aset-secondary">
                                <ExternalLink size={14} /> Daftar Aset
                            </Link>
                        ) : (
                            <Link to={loginNextHref} className="btn-aset btn-aset-primary">
                                <LogIn size={14} /> Masuk SIMAK
                            </Link>
                        )}
                    </div>
                </header>

                {/* Primary Asset Identity Card (Public + Live Status) */}
                <section className="aset-qr-card">
                    <div className="aset-qr-badges">
                        <span className="aset-code-mono" style={{ fontSize: '13px', padding: '4px 10px' }}>
                            {pub.kode_aset}
                        </span>
                        <span className={`aset-status-pill ${assetTone}`}>
                            {pub.status_aset_label}
                        </span>
                        {pub.status_verifikasi === 'terverifikasi' ? (
                            <span className="aset-status-pill emerald">
                                <ShieldCheck size={12} /> Terdaftar Resmi
                            </span>
                        ) : (
                            <span className="aset-status-pill amber">
                                {pub.status_verifikasi_label}
                            </span>
                        )}
                    </div>

                    <h1 className="aset-qr-title">{pub.deskripsi}</h1>
                    {(pub.merk || pub.spesifikasi) && (
                        <p className="aset-qr-subtitle">
                            {[pub.merk, pub.spesifikasi].filter(Boolean).join(' — ')}
                        </p>
                    )}

                    <div className="aset-qr-meta-grid">
                        <div className="aset-qr-meta-item">
                            <Tag size={15} />
                            <div>
                                <span className="lbl">Kategori &amp; Jenis</span>
                                <strong>{[pub.kategori_nama, pub.jenis_nama].filter(Boolean).join(' • ') || '-'}</strong>
                            </div>
                        </div>
                        <div className="aset-qr-meta-item">
                            <Building2 size={15} />
                            <div>
                                <span className="lbl">Unit Penanggung Jawab</span>
                                <strong>{pub.unit_nama || '-'}</strong>
                            </div>
                        </div>
                        <div className="aset-qr-meta-item">
                            <MapPin size={15} />
                            <div>
                                <span className="lbl">Ruangan / Penempatan Saat Ini</span>
                                <strong>{pub.ruangan_nama || pub.lokasi_teks || locationLabel}</strong>
                            </div>
                        </div>
                    </div>

                    {/* Quick Staff Actions */}
                    {payload.authenticated && detail && (perms.can_report_repair || perms.can_update_kelayakan) && (
                        <div className="aset-qr-actions-bar">
                            {perms.can_report_repair && (
                                <button
                                    type="button"
                                    className="btn-aset btn-aset-warning"
                                    onClick={() => setIsLaporOpen(true)}
                                >
                                    <Wrench size={14} /> Lapor Kerusakan
                                </button>
                            )}
                            {perms.can_update_kelayakan && (
                                <button
                                    type="button"
                                    className="btn-aset btn-aset-primary"
                                    onClick={() => setIsKelayakanOpen(true)}
                                >
                                    <ClipboardCheck size={14} /> Update Kondisi / Kelayakan
                                </button>
                            )}
                        </div>
                    )}
                </section>

                {/* Guest / Unauthenticated Hybrid Gate */}
                {!payload.authenticated && (
                    <section className="aset-qr-card aset-qr-guest-box">
                        <div className="aset-qr-guest-icon">
                            <Lock size={20} />
                        </div>
                        <div style={{ flex: 1 }}>
                            <h3>Mode Informasi Publik</h3>
                            <p>
                                Data sensitif rumah sakit (foto kondisi unit, nomor seri/registrasi, jadwal kalibrasi, riwayat perbaikan,
                                dan nilai aset) dilindungi. Masuk dengan akun SIMAK Anda untuk melihat detail penuh atau membuat laporan kerusakan langsung.
                            </p>
                            <Link to={loginNextHref} className="btn-aset btn-aset-primary" style={{ marginTop: '10px', display: 'inline-flex' }}>
                                Masuk untuk Detail &amp; Aksi Lengkap <ArrowRight size={14} />
                            </Link>
                        </div>
                    </section>
                )}

                {/* Authenticated User Without Unit Access */}
                {payload.authenticated && !perms.can_view_detail && (
                    <section className="aset-qr-card aset-qr-guest-box">
                        <div className="aset-qr-guest-icon">
                            <Lock size={20} />
                        </div>
                        <div style={{ flex: 1 }}>
                            <h3>Akses Terbatas Antar Unit</h3>
                            <p>
                                Anda masuk sebagai <strong>{payload.viewer?.nama || payload.viewer?.username}</strong>
                                {payload.viewer?.unit_nama ? ` (${payload.viewer.unit_nama})` : ''}. Detail teknis dan riwayat aset hanya ditampilkan
                                untuk unit pemilik aset atau tim pengelola/teknisi IPSRS.
                            </p>
                        </div>
                    </section>
                )}

                {/* Authenticated Full Details */}
                {payload.authenticated && perms.can_view_detail && detail && (
                    <section className="aset-qr-card">
                        <div className="aset-qr-tabs">
                            <button
                                type="button"
                                className={`aset-qr-tab ${activeTab === 'ringkasan' ? 'active' : ''}`}
                                onClick={() => setActiveTab('ringkasan')}
                            >
                                Spesifikasi &amp; Kondisi
                            </button>
                            <button
                                type="button"
                                className={`aset-qr-tab ${activeTab === 'perbaikan' ? 'active' : ''}`}
                                onClick={() => setActiveTab('perbaikan')}
                            >
                                Perbaikan ({detail.perbaikan_list?.length || 0})
                            </button>
                            <button
                                type="button"
                                className={`aset-qr-tab ${activeTab === 'pemeliharaan' ? 'active' : ''}`}
                                onClick={() => setActiveTab('pemeliharaan')}
                            >
                                Pemeliharaan ({detail.pemeliharaan_list?.length || 0})
                            </button>
                            <button
                                type="button"
                                className={`aset-qr-tab ${activeTab === 'riwayat' ? 'active' : ''}`}
                                onClick={() => setActiveTab('riwayat')}
                            >
                                Riwayat ({detail.riwayat_list?.length || 0})
                            </button>
                        </div>

                        {activeTab === 'ringkasan' && (
                            <div className="aset-qr-detail-body">
                                <div className="aset-qr-kpis">
                                    <div className="aset-qr-kpi">
                                        <span>Kelayakan Fisik</span>
                                        <strong className={`aset-status-text ${kelayakanTone}`} style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                                            <span className="aset-status-dot" />
                                            {detail.status_kelayakan_label || detail.status_kelayakan}
                                        </strong>
                                    </div>
                                    <div className="aset-qr-kpi">
                                        <span>Kepemilikan</span>
                                        <strong>{detail.status_kepemilikan_label || '-'}</strong>
                                    </div>
                                    <div className="aset-qr-kpi">
                                        <span>No. Seri / Registrasi</span>
                                        <strong>
                                            {[detail.nomor_seri, detail.nomor_registrasi].filter(Boolean).join(' • ') || '-'}
                                        </strong>
                                    </div>
                                    <div className="aset-qr-kpi">
                                        <span>Kalibrasi &amp; Garansi</span>
                                        <strong>
                                            {detail.perlu_kalibrasi ? 'Wajib Kalibrasi' : 'Non-Kalibrasi'}
                                            {detail.garansi_berakhir ? ` • Garansi s.d ${detail.garansi_berakhir}` : ''}
                                        </strong>
                                    </div>
                                    {detail.bulan_perolehan && (
                                        <div className="aset-qr-kpi">
                                            <span>Perolehan</span>
                                            <strong>{formatMonthYear(detail.bulan_perolehan)}</strong>
                                        </div>
                                    )}
                                    {perms.is_financial_viewer && detail.harga_perolehan !== null && (
                                        <div className="aset-qr-kpi">
                                            <span>Harga / Nilai Buku</span>
                                            <strong>
                                                {formatRupiahDisplay(detail.harga_perolehan)}
                                                {detail.penyusutan?.is_calculable
                                                    ? ` (NBV: ${formatRupiahDisplay(detail.penyusutan.nilai_buku)})`
                                                    : ''}
                                            </strong>
                                        </div>
                                    )}
                                </div>

                                {detail.peminjaman_aktif && (
                                    <div className="aset-qr-callout amber">
                                        <Calendar size={16} />
                                        <div>
                                            <strong>Sedang Dipinjam ({detail.peminjaman_aktif.nomor_peminjaman})</strong>
                                            <div>
                                                Peminjam: {detail.peminjaman_aktif.unit_peminjam_nama || detail.peminjaman_aktif.nama_peminjam || '-'}
                                                {' '}• Rencana Kembali: {detail.peminjaman_aktif.tanggal_rencana_kembali}
                                            </div>
                                        </div>
                                    </div>
                                )}

                                {(detail.rekomendasi_tindakan || detail.catatan) && (
                                    <div className="aset-qr-callout indigo">
                                        <CheckCircle2 size={16} />
                                        <div>
                                            {detail.rekomendasi_tindakan && (
                                                <div><strong>Rekomendasi Tindakan:</strong> {detail.rekomendasi_tindakan}</div>
                                            )}
                                            {detail.catatan && (
                                                <div><strong>Catatan:</strong> {detail.catatan}</div>
                                            )}
                                        </div>
                                    </div>
                                )}

                                {primaryPhoto && (
                                    <div className="aset-qr-photos">
                                        {detail.foto_terkini && (
                                            <a href={detail.foto_terkini} target="_blank" rel="noreferrer" className="aset-qr-photo-card">
                                                <img src={detail.foto_terkini} alt="Foto Kondisi Terkini" />
                                                <span>Foto Kondisi Terkini</span>
                                            </a>
                                        )}
                                        {detail.foto_awal && detail.foto_awal !== detail.foto_terkini && (
                                            <a href={detail.foto_awal} target="_blank" rel="noreferrer" className="aset-qr-photo-card">
                                                <img src={detail.foto_awal} alt="Foto Registrasi Awal" />
                                                <span>Foto Saat Registrasi</span>
                                            </a>
                                        )}
                                    </div>
                                )}
                            </div>
                        )}

                        {activeTab === 'perbaikan' && (
                            <div className="aset-qr-list">
                                {!detail.perbaikan_list?.length ? (
                                    <div className="aset-qr-empty">Belum ada riwayat laporan kerusakan/perbaikan.</div>
                                ) : detail.perbaikan_list.map((pb) => (
                                    <div key={pb.id} className="aset-qr-list-row">
                                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                                            <strong>{pb.nomor_tiket} • {pb.status_perbaikan_label}</strong>
                                            <span className="aset-cell-muted">{pb.tanggal_laporan}</span>
                                        </div>
                                        <div style={{ marginTop: '4px', fontSize: '13px' }}>{pb.rincian_kerusakan}</div>
                                        {pb.tindak_lanjut && (
                                            <div className="aset-cell-muted" style={{ marginTop: '3px', fontSize: '12px' }}>
                                                Tindak lanjut: {pb.tindak_lanjut}
                                            </div>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}

                        {activeTab === 'pemeliharaan' && (
                            <div className="aset-qr-list">
                                {!detail.pemeliharaan_list?.length ? (
                                    <div className="aset-qr-empty">Belum ada jadwal/catatan pemeliharaan atau kalibrasi.</div>
                                ) : detail.pemeliharaan_list.map((pm) => (
                                    <div key={pm.id} className="aset-qr-list-row">
                                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                                            <strong>{pm.jenis_kegiatan_label || pm.jenis_kegiatan} • {pm.status_label || pm.status}</strong>
                                            <span className="aset-cell-muted">{pm.tanggal_rencana || pm.tanggal_selesai || '-'}</span>
                                        </div>
                                        {pm.catatan && (
                                            <div style={{ marginTop: '4px', fontSize: '12.5px' }}>{pm.catatan}</div>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}

                        {activeTab === 'riwayat' && (
                            <div className="aset-qr-list">
                                {!detail.riwayat_list?.length ? (
                                    <div className="aset-qr-empty">Belum ada catatan riwayat perubahan aset.</div>
                                ) : detail.riwayat_list.slice(0, 15).map((rw) => (
                                    <div key={rw.id} className="aset-qr-list-row">
                                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                                            <strong style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}>
                                                <History size={13} /> {rw.aksi_label || rw.aksi}
                                            </strong>
                                            <span className="aset-cell-muted">
                                                {rw.dilakukan_oleh_nama || 'Sistem'} • {String(rw.created_at || '').slice(0, 10)}
                                            </span>
                                        </div>
                                        {rw.catatan && (
                                            <div style={{ marginTop: '4px', fontSize: '12.5px' }}>{rw.catatan}</div>
                                        )}
                                    </div>
                                ))}
                            </div>
                        )}
                    </section>
                )}

                <footer className="aset-qr-foot">
                    QR Permanen: <code>{payload.qr_url}</code>
                </footer>
            </div>

            {detail && (
                <>
                    <LaporPerbaikanModal
                        isOpen={isLaporOpen}
                        aset={detail}
                        onClose={() => setIsLaporOpen(false)}
                        onSuccess={() => {
                            setIsLaporOpen(false);
                            fetchQrInfo();
                        }}
                    />
                    <UpdateKelayakanModal
                        isOpen={isKelayakanOpen}
                        aset={detail}
                        onClose={() => setIsKelayakanOpen(false)}
                        onSuccess={() => {
                            setIsKelayakanOpen(false);
                            fetchQrInfo();
                        }}
                    />
                </>
            )}
        </div>
    );
}
