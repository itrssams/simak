import React, { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useLocation } from 'react-router-dom';
import {
    Plus,
    Search,
    CheckCircle2,
    Edit3,
    Trash2,
    X,
    ExternalLink,
    AlertTriangle,
} from 'lucide-react';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { SimplePagination } from '../../utils/pagination';
import SearchableSelect from '../../components/SearchableSelect';
import DateField from '../../components/DateField';
import AsetMultiSelect from './AsetMultiSelect';
import useBodyScrollLock from './useBodyScrollLock';
import {
    isAsetManagerUser,
    isFinancialViewerUser,
    canHandleAsetPerbaikanUser,
    getAccessibleUnitIds,
} from './asetPermissions';
import { handleRupiahInputChange, prepareAsetImageFile } from './asetFormat';
import AsetFileMetaInfo from './AsetFileMetaInfo';
import resolveMediaUrl from '../../utils/resolveMediaUrl';
import './Aset.css';

const JENIS_KEGIATAN_OPTIONS = [
    { value: 'preventif', label: 'Pemeliharaan Preventif' },
    { value: 'kalibrasi', label: 'Kalibrasi Berkala' },
];

const STATUS_OPTIONS = [
    { value: 'terjadwal', label: 'Terjadwal' },
    { value: 'dalam_proses', label: 'Dalam Proses' },
    { value: 'selesai', label: 'Selesai' },
    { value: 'dibatalkan', label: 'Dibatalkan' },
];

const HASIL_OPTIONS = [
    { value: 'laik', label: 'Laik Pakai / Lulus Uji' },
    { value: 'perlu_tindak_lanjut', label: 'Perlu Tindak Lanjut / Perbaikan' },
    { value: 'tidak_laik', label: 'Tidak Laik Pakai (Hentikan Penggunaan)' },
];

export default function AsetPemeliharaan() {
    const { user } = useAuth();
    const toast = useToast();
    const location = useLocation();
    const queryParams = new URLSearchParams(location.search);

    const isAsetAdmin = isAsetManagerUser(user);
    const isFinancialViewer = isFinancialViewerUser(user);
    const canManageSchedule = canHandleAsetPerbaikanUser(user);
    const accessibleUnitIds = getAccessibleUnitIds(user);
    const canFilterUnits = Boolean(
        isAsetAdmin || isFinancialViewer || canManageSchedule || (Array.isArray(accessibleUnitIds) && accessibleUnitIds.length > 1)
    );

    const [items, setItems] = useState([]);
    const [summary, setSummary] = useState(null);
    const [units, setUnits] = useState([]);
    const [asetList, setAsetList] = useState([]);
    const [teknisiOptions, setTeknisiOptions] = useState([]);
    const [teknisiModeForm, setTeknisiModeForm] = useState('select');
    const [teknisiModeFinish, setTeknisiModeFinish] = useState('select');
    const [loading, setLoading] = useState(true);

    // Filter & Pagination
    const [search, setSearch] = useState(queryParams.get('q') || '');
    const [filterJenis, setFilterJenis] = useState('');
    const [filterStatus, setFilterStatus] = useState([]);
    const [filterJatuhTempo, setFilterJatuhTempo] = useState(queryParams.get('jatuh_tempo') || '');
    const [filterUnit, setFilterUnit] = useState('');
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(15);
    const [totalCount, setTotalCount] = useState(0);

    // Modal Create / Edit Jadwal
    const [isFormOpen, setIsFormOpen] = useState(false);
    const [editItem, setEditItem] = useState(null);
    const [savingForm, setSavingForm] = useState(false);
    const [formData, setFormData] = useState({
        aset: '',
        jenis_kegiatan: 'preventif',
        judul: '',
        interval_bulan: '6',
        tanggal_jadwal: '',
        status: 'terjadwal',
        pelaksana: '',
        catatan: '',
    });

    // Modal Selesaikan Jadwal
    const [finishTarget, setFinishTarget] = useState(null);
    const [savingFinish, setSavingFinish] = useState(false);
    const [finishForm, setFinishForm] = useState({
        tanggal_pelaksanaan: new Date().toISOString().slice(0, 10),
        hasil: 'laik',
        pelaksana: '',
        nomor_sertifikat: '',
        catatan: '',
        buat_jadwal_berikutnya: true,
        simpan_ke_dokumen: true,
    });
    const [finishBiayaRaw, setFinishBiayaRaw] = useState('');
    const [finishBiayaDisplay, setFinishBiayaDisplay] = useState('');
    const [finishFile, setFinishFile] = useState(null);

    useBodyScrollLock(isFormOpen || Boolean(finishTarget), () => {
        if (!savingForm && !savingFinish) {
            setIsFormOpen(false);
            setFinishTarget(null);
        }
    });

    useEffect(() => {
        loadMasterOptions();
    }, []);

    useEffect(() => {
        loadSchedules();
    }, [page, pageSize, search, filterJenis, filterStatus, filterJatuhTempo, filterUnit]);

    const loadMasterOptions = async () => {
        try {
            const [uRes, aRes, sumRes, tekRes] = await Promise.all([
                api.get('/users/units/'),
                api.get('/aset/aset/', { params: { status_verifikasi: 'terverifikasi' } }),
                api.get('/aset/pemeliharaan/ringkasan/'),
                api.get('/aset/perbaikan/teknisi_options/'),
            ]);
            setUnits(uRes.data.results || uRes.data || []);
            setAsetList(aRes.data.results || aRes.data || []);
            setSummary(sumRes.data);
            setTeknisiOptions(Array.isArray(tekRes.data) ? tekRes.data : (tekRes.data?.results || []));
        } catch (err) {
            console.error('Failed to load master options for pemeliharaan', err);
        }
    };

    const loadRingkasan = async () => {
        try {
            const sumRes = await api.get('/aset/pemeliharaan/ringkasan/');
            setSummary(sumRes.data);
        } catch (err) {
            console.error('Failed to refresh pemeliharaan ringkasan', err);
        }
    };

    const loadSchedules = async () => {
        setLoading(true);
        try {
            const params = { page, page_size: pageSize };
            if (search.trim()) params.q = search.trim();
            if (filterJenis) params.jenis_kegiatan = filterJenis;
            if (filterStatus.length > 0) params.status = filterStatus.join(',');
            if (filterJatuhTempo) params.jatuh_tempo = filterJatuhTempo;
            if (filterUnit) params.unit_id = filterUnit;

            const res = await api.get('/aset/pemeliharaan/', { params });
            if (res.data && res.data.results) {
                setItems(res.data.results);
                setTotalCount(res.data.count || 0);
            } else {
                const list = Array.isArray(res.data) ? res.data : [];
                setItems(list);
                setTotalCount(list.length);
            }
        } catch (err) {
            toast.error('Gagal memuat jadwal pemeliharaan & kalibrasi.');
        } finally {
            setLoading(false);
        }
    };

    const asetOptions = useMemo(() => {
        return asetList.map(a => ({
            value: String(a.id),
            label: `${a.kode_aset} — ${a.deskripsi}`,
            subtext: `${a.unit_nama || '-'} • ${a.ruangan_nama || a.lokasi_teks || '-'}${a.perlu_kalibrasi ? ' • Wajib Kalibrasi' : ''}`,
        }));
    }, [asetList]);

    const teknisiDropdownOptions = useMemo(() => [
        ...teknisiOptions,
        {
            value: '__MANUAL__',
            label: 'Vendor / Lembaga Eksternal (Ketik Manual)',
            subtext: 'Ketik manual jika dilaksanakan BPFK atau vendor pihak ketiga',
            isSpecial: true,
        },
    ], [teknisiOptions]);

    const isKnownTeknisiName = (val) => {
        const clean = (val || '').trim().toLowerCase();
        return !clean || teknisiOptions.some(opt => opt.value.toLowerCase() === clean);
    };

    const openCreateModal = (presetAsset = null, presetJenis = 'preventif') => {
        setEditItem(null);
        setTeknisiModeForm('select');
        setFormData({
            aset: presetAsset ? String(presetAsset.id) : '',
            jenis_kegiatan: presetJenis,
            judul: presetAsset
                ? `${presetJenis === 'kalibrasi' ? 'Kalibrasi Berkala' : 'Pemeliharaan Preventif'} ${presetAsset.deskripsi}`
                : '',
            interval_bulan: presetJenis === 'kalibrasi' ? '12' : '6',
            tanggal_jadwal: new Date().toISOString().slice(0, 10),
            status: 'terjadwal',
            pelaksana: '',
            catatan: '',
        });
        setIsFormOpen(true);
    };

    const openEditModal = (item) => {
        setEditItem(item);
        setTeknisiModeForm(isKnownTeknisiName(item.pelaksana) ? 'select' : 'manual');
        setFormData({
            aset: String(item.aset),
            jenis_kegiatan: item.jenis_kegiatan,
            judul: item.judul || '',
            interval_bulan: String(item.interval_bulan ?? 0),
            tanggal_jadwal: item.tanggal_jadwal || '',
            status: item.status || 'terjadwal',
            pelaksana: item.pelaksana || '',
            catatan: item.catatan || '',
        });
        setIsFormOpen(true);
    };

    const handleSaveForm = async (e) => {
        e.preventDefault();
        if (!formData.aset || !formData.tanggal_jadwal) {
            toast.error('Aset dan tanggal jadwal wajib diisi.');
            return;
        }
        setSavingForm(true);
        try {
            const payload = {
                aset: Number(formData.aset),
                jenis_kegiatan: formData.jenis_kegiatan,
                judul: formData.judul.trim(),
                interval_bulan: Number(formData.interval_bulan || 0),
                tanggal_jadwal: formData.tanggal_jadwal,
                pelaksana: formData.pelaksana.trim(),
                catatan: formData.catatan.trim(),
            };
            if (editItem) {
                payload.status = formData.status;
                await api.patch(`/aset/pemeliharaan/${editItem.id}/`, payload);
                toast.success(`Jadwal ${editItem.nomor_jadwal} berhasil diperbarui.`);
            } else {
                const res = await api.post('/aset/pemeliharaan/', payload);
                toast.success(`Jadwal ${res.data?.nomor_jadwal || ''} berhasil dibuat.`);
            }
            setIsFormOpen(false);
            loadSchedules();
            loadRingkasan();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.aset || d?.tanggal_jadwal || d?.detail || 'Gagal menyimpan jadwal pemeliharaan.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingForm(false);
        }
    };

    const openFinishModal = (item) => {
        setFinishTarget(item);
        setTeknisiModeFinish(isKnownTeknisiName(item.pelaksana) ? 'select' : 'manual');
        setFinishForm({
            tanggal_pelaksanaan: new Date().toISOString().slice(0, 10),
            hasil: 'laik',
            pelaksana: item.pelaksana || '',
            nomor_sertifikat: item.nomor_sertifikat || '',
            catatan: '',
            buat_jadwal_berikutnya: Number(item.interval_bulan || 0) > 0,
            simpan_ke_dokumen: item.jenis_kegiatan === 'kalibrasi',
        });
        setFinishBiayaRaw('');
        setFinishBiayaDisplay('');
        setFinishFile(null);
    };

    const handleFinishSubmit = async (e) => {
        e.preventDefault();
        if (!finishTarget) return;
        setSavingFinish(true);
        try {
            const fd = new FormData();
            fd.append('tanggal_pelaksanaan', finishForm.tanggal_pelaksanaan || '');
            fd.append('hasil', finishForm.hasil);
            fd.append('pelaksana', finishForm.pelaksana.trim());
            fd.append('nomor_sertifikat', finishForm.nomor_sertifikat.trim());
            fd.append('biaya', finishBiayaRaw || '0');
            fd.append('catatan', finishForm.catatan.trim());
            fd.append('buat_jadwal_berikutnya', finishForm.buat_jadwal_berikutnya ? 'true' : 'false');
            fd.append('simpan_ke_dokumen', finishForm.simpan_ke_dokumen ? 'true' : 'false');
            if (finishFile) {
                fd.append('lampiran', finishFile);
            }

            const res = await api.post(`/aset/pemeliharaan/${finishTarget.id}/selesaikan/`, fd, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            const nextNo = res.data?.jadwal_berikutnya?.nomor_jadwal;
            toast.success(
                nextNo
                    ? `Kegiatan selesai dicatat. Jadwal siklus berikutnya (${nextNo}) otomatis dibuat.`
                    : `Pelaksanaan ${finishTarget.nomor_jadwal} berhasil diselesaikan.`
            );
            setFinishTarget(null);
            loadSchedules();
            loadRingkasan();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.lampiran || d?.hasil || d?.detail || 'Gagal menyelesaikan pemeliharaan.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingFinish(false);
        }
    };

    const handleDelete = async (item) => {
        if (!window.confirm(`Hapus jadwal ${item.nomor_jadwal} (${item.judul})?`)) return;
        try {
            await api.delete(`/aset/pemeliharaan/${item.id}/`);
            toast.success(`Jadwal ${item.nomor_jadwal} berhasil dihapus.`);
            loadSchedules();
            loadRingkasan();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal menghapus jadwal.');
        }
    };

    const getDueTone = (item) => {
        if (item.status === 'selesai') return 'emerald';
        if (item.status === 'dibatalkan') return 'amber';
        if (item.status_jatuh_tempo === 'terlambat') return 'rose';
        if (item.status_jatuh_tempo === 'segera') return 'amber';
        return 'sky';
    };

    const getDueBadgeText = (item) => {
        if (item.status === 'selesai') return item.hasil_label || 'Selesai';
        if (item.status === 'dibatalkan') return 'Dibatalkan';
        if (item.status_jatuh_tempo === 'terlambat') {
            return `Terlambat ${Math.abs(item.sisa_hari || 0)} hari`;
        }
        if (item.status_jatuh_tempo === 'segera') {
            return item.sisa_hari === 0 ? 'Jatuh tempo hari ini' : `${item.sisa_hari} hari lagi`;
        }
        return item.status_label;
    };

    return (
        <div className="aset-container">
            <div className="aset-header">
                <div className="aset-title-area">
                    <h1>Pemeliharaan Preventif &amp; Kalibrasi Berkala</h1>
                    <p className="aset-subtitle">
                        Penjadwalan perawatan rutin, kalibrasi alat kesehatan, pengingat jatuh tempo, dan arsip sertifikat kalibrasi.
                    </p>
                </div>
                <div className="aset-actions">
                    {canManageSchedule && (
                        <button
                            type="button"
                            className="btn-aset btn-aset-primary"
                            onClick={() => openCreateModal(null, 'preventif')}
                        >
                            <Plus size={14} strokeWidth={1.75} /> Tambah Jadwal
                        </button>
                    )}
                </div>
            </div>

            {/* Stat-Bar */}
            <div className="aset-stat-bar is-four">
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Jadwal Terlambat</span>
                    <div className={`aset-stat-val${Number(summary?.overdue_count || 0) > 0 ? ' is-danger' : ''}`}>
                        {Number(summary?.overdue_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">jadwal</span>
                    </div>
                    <span className="aset-stat-sub">Melewati tanggal rencana</span>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Jatuh Tempo ≤ 30 Hari</span>
                    <div className={`aset-stat-val${Number(summary?.due_soon_count || 0) > 0 ? ' is-warning' : ''}`}>
                        {Number(summary?.due_soon_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">jadwal</span>
                    </div>
                    <span className="aset-stat-sub">Perlu segera ditindaklanjuti</span>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Jadwal Aktif</span>
                    <div className="aset-stat-val">
                        {Number(summary?.terjadwal_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">jadwal</span>
                    </div>
                    <span className="aset-stat-sub">Terjadwal &amp; dalam proses</span>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Selesai Dilaksanakan</span>
                    <div className="aset-stat-val is-success">
                        {Number(summary?.selesai_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">jadwal</span>
                    </div>
                    <span className="aset-stat-sub">Tercatat di riwayat aset</span>
                </div>
            </div>

            {/* Peringatan Aset Wajib Kalibrasi Belum Terjadwal */}
            {Number(summary?.kalibrasi_tanpa_jadwal_count || 0) > 0 && (
                <div className="aset-verif-banner" style={{ marginTop: '14px', flexDirection: 'column', alignItems: 'stretch', gap: '10px' }}>
                    <div className="aset-verif-banner-text">
                        <strong>Perhatian Keselamatan Alat (BAB VIII Pedoman):</strong>{' '}
                        Terdapat <strong>{summary.kalibrasi_tanpa_jadwal_count}</strong> aset bertanda <em>Wajib Kalibrasi</em> yang aktif namun belum memiliki jadwal kalibrasi berkala.
                    </div>
                    {canManageSchedule && Array.isArray(summary.aset_wajib_kalibrasi_unscheduled) && summary.aset_wajib_kalibrasi_unscheduled.length > 0 && (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                            {summary.aset_wajib_kalibrasi_unscheduled.slice(0, 6).map(a => (
                                <button
                                    key={a.id}
                                    type="button"
                                    className="btn-aset btn-aset-secondary"
                                    style={{ height: '28px', minHeight: '28px', padding: '0 10px', fontSize: '11.5px' }}
                                    onClick={() => openCreateModal(a, 'kalibrasi')}
                                    title={`Buat jadwal kalibrasi untuk ${a.kode_aset} (${a.unit_nama})`}
                                >
                                    <Plus size={12} /> {a.kode_aset} — {a.deskripsi}
                                </button>
                            ))}
                        </div>
                    )}
                </div>
            )}

            {/* Filter Bar */}
            <div className="aset-filter-bar" style={{ marginTop: '16px' }}>
                <div className="aset-search-input-wrapper">
                    <Search size={14} className="aset-search-icon" />
                    <input
                        type="text"
                        className="aset-search-input"
                        placeholder="Cari nomor jadwal, kode aset, nama barang, no. sertifikat..."
                        value={search}
                        onChange={e => { setSearch(e.target.value); setPage(1); }}
                    />
                </div>
                <select
                    className="aset-select"
                    value={filterJenis}
                    onChange={e => { setFilterJenis(e.target.value); setPage(1); }}
                >
                    <option value="">Semua Jenis Kegiatan</option>
                    {JENIS_KEGIATAN_OPTIONS.map(o => (
                        <option key={o.value} value={o.value}>{o.label}</option>
                    ))}
                </select>
                <AsetMultiSelect
                    options={STATUS_OPTIONS}
                    selected={filterStatus}
                    onChange={(next) => { setFilterStatus(next); setPage(1); }}
                    placeholder="Semua Status"
                    title="Filter Status (Multi-pilih)"
                    countLabel="Status Dipilih"
                />
                <select
                    className="aset-select"
                    value={filterJatuhTempo}
                    onChange={e => { setFilterJatuhTempo(e.target.value); setPage(1); }}
                >
                    <option value="">Semua Jatuh Tempo</option>
                    <option value="terlambat">Terlambat</option>
                    <option value="segera">Jatuh Tempo ≤ 30 Hari</option>
                </select>
                {canFilterUnits && (
                    <select
                        className="aset-select"
                        value={filterUnit}
                        onChange={e => { setFilterUnit(e.target.value); setPage(1); }}
                    >
                        <option value="">Semua Unit</option>
                        {units.map(u => (
                            <option key={u.id} value={u.id}>{u.nama}</option>
                        ))}
                    </select>
                )}
            </div>

            {/* Tabel Jadwal */}
            <div className="aset-table-borderless">
                <table className="aset-table-stripe">
                    <thead>
                        <tr>
                            <th style={{ width: '125px' }}>No. Jadwal</th>
                            <th>Aset &amp; Unit</th>
                            <th>Jenis &amp; Kegiatan</th>
                            <th style={{ width: '125px' }}>Tanggal Jadwal</th>
                            <th style={{ width: '165px' }}>Status / Jatuh Tempo</th>
                            <th>Pelaksana / Sertifikat</th>
                            <th className="aset-col-aksi" style={{ width: '125px' }}>Aksi</th>
                        </tr>
                    </thead>
                    <tbody>
                        {loading ? (
                            <tr>
                                <td colSpan={7} style={{ textAlign: 'center', padding: '32px' }} className="aset-cell-muted">
                                    Memuat jadwal pemeliharaan...
                                </td>
                            </tr>
                        ) : items.length === 0 ? (
                            <tr>
                                <td colSpan={7} style={{ textAlign: 'center', padding: '36px' }} className="aset-cell-muted">
                                    Belum ada jadwal pemeliharaan preventif atau kalibrasi sesuai filter.
                                </td>
                            </tr>
                        ) : (
                            items.map(item => (
                                <tr key={item.id}>
                                    <td className="aset-code-cell">{item.nomor_jadwal}</td>
                                    <td>
                                        <div className="aset-cell-title">{item.aset_kode} — {item.aset_nama}</div>
                                        <div className="aset-cell-sub">{item.aset_unit_nama} • {item.aset_ruangan_nama || '—'}</div>
                                    </td>
                                    <td>
                                        <div className="aset-cell-title">{item.judul}</div>
                                        <div className="aset-cell-sub">
                                            {item.jenis_kegiatan_label}
                                            {Number(item.interval_bulan) > 0 ? ` • Tiap ${item.interval_bulan} bln` : ' • Sekali'}
                                        </div>
                                    </td>
                                    <td>
                                        <div style={{ fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{item.tanggal_jadwal}</div>
                                        {item.tanggal_pelaksanaan && (
                                            <div className="aset-cell-sub">Laksana: {item.tanggal_pelaksanaan}</div>
                                        )}
                                    </td>
                                    <td>
                                        <span className={`aset-status-text ${getDueTone(item)}`}>
                                            <span className="aset-status-dot" />
                                            <span>{getDueBadgeText(item)}</span>
                                        </span>
                                    </td>
                                    <td>
                                        <div className="aset-cell-title">{item.pelaksana || '—'}</div>
                                        <div className="aset-cell-sub">
                                            {item.nomor_sertifikat ? `No: ${item.nomor_sertifikat}` : ''}
                                            {item.lampiran && (
                                                <a
                                                    href={resolveMediaUrl(item.lampiran)}
                                                    target="_blank"
                                                    rel="noreferrer"
                                                    style={{ color: '#38bdf8', marginLeft: item.nomor_sertifikat ? '8px' : 0, display: 'inline-flex', alignItems: 'center', gap: '3px' }}
                                                >
                                                    File <ExternalLink size={11} />
                                                </a>
                                            )}
                                        </div>
                                    </td>
                                    <td className="aset-col-aksi">
                                        <div style={{ display: 'inline-flex', gap: '4px' }}>
                                            {canManageSchedule && ['terjadwal', 'dalam_proses'].includes(item.status) && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action is-success"
                                                    onClick={() => openFinishModal(item)}
                                                    title="Catat Pelaksanaan & Selesaikan"
                                                >
                                                    <CheckCircle2 size={14} />
                                                </button>
                                            )}
                                            {canManageSchedule && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action"
                                                    onClick={() => openEditModal(item)}
                                                    title="Edit Jadwal"
                                                >
                                                    <Edit3 size={14} />
                                                </button>
                                            )}
                                            {isAsetAdmin && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action is-danger"
                                                    onClick={() => handleDelete(item)}
                                                    title="Hapus Jadwal"
                                                >
                                                    <Trash2 size={14} />
                                                </button>
                                            )}
                                        </div>
                                    </td>
                                </tr>
                            ))
                        )}
                    </tbody>
                </table>
            </div>

            {totalCount > 0 && (
                <SimplePagination
                    className="aset-pagination"
                    page={page}
                    pageSize={pageSize}
                    total={totalCount}
                    onPageChange={setPage}
                    onPageSizeChange={(sz) => { setPageSize(sz); setPage(1); }}
                />
            )}

            {/* Modal Buat / Edit Jadwal */}
            {isFormOpen && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingForm && setIsFormOpen(false)}>
                    <div className="aset-modal-content" style={{ maxWidth: '600px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>{editItem ? `Edit Jadwal: ${editItem.nomor_jadwal}` : 'Buat Jadwal Preventif / Kalibrasi'}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingForm && setIsFormOpen(false)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleSaveForm}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Pilih Aset Terverifikasi *</label>
                                    <SearchableSelect
                                        options={asetOptions}
                                        value={formData.aset}
                                        onChange={val => setFormData({ ...formData, aset: val })}
                                        placeholder="-- Cari kode atau nama aset --"
                                        searchPlaceholder="Ketik kode atau nama barang..."
                                        disabled={Boolean(editItem)}
                                        required
                                    />
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Jenis Kegiatan *</label>
                                        <select
                                            className="aset-form-select"
                                            value={formData.jenis_kegiatan}
                                            onChange={e => setFormData({ ...formData, jenis_kegiatan: e.target.value })}
                                            required
                                        >
                                            {JENIS_KEGIATAN_OPTIONS.map(o => (
                                                <option key={o.value} value={o.value}>{o.label}</option>
                                            ))}
                                        </select>
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Judul Kegiatan *</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Misal: Kalibrasi Tahunan / Servis Filter AC"
                                            value={formData.judul}
                                            onChange={e => setFormData({ ...formData, judul: e.target.value })}
                                            required
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-grid-3">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Jadwal *</label>
                                        <DateField
                                            value={formData.tanggal_jadwal}
                                            onChange={val => setFormData({ ...formData, tanggal_jadwal: val })}
                                            placeholder="Pilih tanggal..."
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Interval Siklus (Bulan)</label>
                                        <input
                                            type="number"
                                            min="0"
                                            className="aset-form-input"
                                            placeholder="0 = sekali saja"
                                            value={formData.interval_bulan}
                                            onChange={e => setFormData({ ...formData, interval_bulan: e.target.value })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Pelaksana / Vendor</label>
                                        <SearchableSelect
                                            options={teknisiDropdownOptions}
                                            value={teknisiModeForm === 'manual' ? '__MANUAL__' : formData.pelaksana}
                                            onChange={(val) => {
                                                if (val === '__MANUAL__') {
                                                    setTeknisiModeForm('manual');
                                                    setFormData(prev => ({ ...prev, pelaksana: '' }));
                                                } else {
                                                    setTeknisiModeForm('select');
                                                    setFormData(prev => ({ ...prev, pelaksana: val || '' }));
                                                }
                                            }}
                                            placeholder="-- Pilih Teknisi IPSRS / Elektromedis --"
                                            searchPlaceholder="Cari nama teknisi IPSRS atau Elektromedis..."
                                            countUnit="teknisi"
                                            minDropdownWidth={320}
                                        />
                                        {teknisiModeForm === 'manual' && (
                                            <div style={{ marginTop: '8px' }}>
                                                <input
                                                    type="text"
                                                    className="aset-form-input"
                                                    placeholder="Ketik nama vendor / BPFK / lembaga eksternal..."
                                                    value={formData.pelaksana}
                                                    onChange={e => setFormData({ ...formData, pelaksana: e.target.value })}
                                                    autoFocus
                                                />
                                            </div>
                                        )}
                                    </div>
                                </div>
                                {editItem && (
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Status Jadwal</label>
                                        <select
                                            className="aset-form-select"
                                            value={formData.status}
                                            onChange={e => setFormData({ ...formData, status: e.target.value })}
                                        >
                                            {STATUS_OPTIONS.map(o => (
                                                <option key={o.value} value={o.value}>{o.label}</option>
                                            ))}
                                        </select>
                                    </div>
                                )}
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Catatan Rencana (Opsional)</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        value={formData.catatan}
                                        onChange={e => setFormData({ ...formData, catatan: e.target.value })}
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setIsFormOpen(false)} disabled={savingForm}>
                                    Batal
                                </button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingForm}>
                                    {savingForm ? 'Menyimpan...' : 'Simpan Jadwal'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Selesaikan Pelaksanaan */}
            {finishTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingFinish && setFinishTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '560px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Selesaikan: {finishTarget.nomor_jadwal}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingFinish && setFinishTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleFinishSubmit}>
                            <div className="aset-modal-body">
                                <div className="aset-detail-section" style={{ marginBottom: '14px' }}>
                                    <div style={{ fontWeight: 600 }}>{finishTarget.aset_kode} — {finishTarget.aset_nama}</div>
                                    <div style={{ fontSize: '12px', color: 'var(--gdg-muted)', marginTop: '2px' }}>
                                        {finishTarget.jenis_kegiatan_label} • {finishTarget.judul}
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Pelaksanaan *</label>
                                        <DateField
                                            value={finishForm.tanggal_pelaksanaan}
                                            onChange={val => setFinishForm({ ...finishForm, tanggal_pelaksanaan: val })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Hasil Pemeriksaan / Kalibrasi *</label>
                                        <select
                                            className="aset-form-select"
                                            value={finishForm.hasil}
                                            onChange={e => setFinishForm({ ...finishForm, hasil: e.target.value })}
                                            required
                                        >
                                            {HASIL_OPTIONS.map(o => (
                                                <option key={o.value} value={o.value}>{o.label}</option>
                                            ))}
                                        </select>
                                    </div>
                                </div>
                                {finishForm.hasil === 'tidak_laik' && (
                                    <div style={{
                                        padding: '10px 12px',
                                        borderRadius: '6px',
                                        border: '1px solid rgba(244, 63, 94, 0.35)',
                                        background: 'rgba(244, 63, 94, 0.08)',
                                        color: '#fda4af',
                                        fontSize: '12px',
                                        marginBottom: '12px',
                                        display: 'flex',
                                        gap: '8px',
                                        alignItems: 'center',
                                    }}>
                                        <AlertTriangle size={15} style={{ flexShrink: 0 }} />
                                        <span>Sesuai Pedoman Keselamatan Pasien, status operasional aset akan otomatis diubah menjadi <strong>Tidak Digunakan</strong>.</span>
                                    </div>
                                )}
                                <div className="aset-form-grid-3">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Pelaksana / Lembaga</label>
                                        <SearchableSelect
                                            options={teknisiDropdownOptions}
                                            value={teknisiModeFinish === 'manual' ? '__MANUAL__' : finishForm.pelaksana}
                                            onChange={(val) => {
                                                if (val === '__MANUAL__') {
                                                    setTeknisiModeFinish('manual');
                                                    setFinishForm(prev => ({ ...prev, pelaksana: '' }));
                                                } else {
                                                    setTeknisiModeFinish('select');
                                                    setFinishForm(prev => ({ ...prev, pelaksana: val || '' }));
                                                }
                                            }}
                                            placeholder="-- Pilih Teknisi IPSRS / Elektromedis --"
                                            searchPlaceholder="Cari nama teknisi IPSRS atau Elektromedis..."
                                            countUnit="teknisi"
                                            minDropdownWidth={320}
                                        />
                                        {teknisiModeFinish === 'manual' && (
                                            <div style={{ marginTop: '8px' }}>
                                                <input
                                                    type="text"
                                                    className="aset-form-input"
                                                    placeholder="Ketik nama vendor / BPFK / lembaga..."
                                                    value={finishForm.pelaksana}
                                                    onChange={e => setFinishForm({ ...finishForm, pelaksana: e.target.value })}
                                                    autoFocus
                                                />
                                            </div>
                                        )}
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nomor Sertifikat / BA</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Opsional"
                                            value={finishForm.nomor_sertifikat}
                                            onChange={e => setFinishForm({ ...finishForm, nomor_sertifikat: e.target.value })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Biaya (Rp)</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Rp 0"
                                            value={finishBiayaDisplay}
                                            onChange={e => {
                                                const { display, raw } = handleRupiahInputChange(e.target.value);
                                                setFinishBiayaDisplay(display);
                                                setFinishBiayaRaw(raw);
                                            }}
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Lampiran Sertifikat / Berita Acara (PDF / Foto)</label>
                                    <input
                                        type="file"
                                        className="aset-form-input"
                                        accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.xls,.xlsx"
                                        onChange={async e => {
                                            const inputEl = e.target;
                                            const rawFile = inputEl.files?.[0];
                                            if (!rawFile) { setFinishFile(null); return; }
                                            const { file, error } = await prepareAsetImageFile(rawFile, { allowDocument: true });
                                            if (error || !file) { toast.error(error || 'File tidak valid.'); inputEl.value = ''; return; }
                                            setFinishFile(file);
                                        }}
                                    />
                                    <AsetFileMetaInfo file={finishFile} asCard />
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Catatan Pelaksanaan</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        value={finishForm.catatan}
                                        onChange={e => setFinishForm({ ...finishForm, catatan: e.target.value })}
                                    />
                                </div>
                                <div style={{ display: 'grid', gap: '8px', fontSize: '12.5px' }}>
                                    {Number(finishTarget.interval_bulan || 0) > 0 && (
                                        <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
                                            <input
                                                type="checkbox"
                                                checked={finishForm.buat_jadwal_berikutnya}
                                                onChange={e => setFinishForm({ ...finishForm, buat_jadwal_berikutnya: e.target.checked })}
                                            />
                                            <span>Otomatis buat jadwal siklus berikutnya (+{finishTarget.interval_bulan} bulan)</span>
                                        </label>
                                    )}
                                    {finishTarget.jenis_kegiatan === 'kalibrasi' && (
                                        <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer' }}>
                                            <input
                                                type="checkbox"
                                                checked={finishForm.simpan_ke_dokumen}
                                                onChange={e => setFinishForm({ ...finishForm, simpan_ke_dokumen: e.target.checked })}
                                            />
                                            <span>Otomatis arsipkan lampiran sertifikat ke Dokumen Aset</span>
                                        </label>
                                    )}
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setFinishTarget(null)} disabled={savingFinish}>
                                    Batal
                                </button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingFinish}>
                                    {savingFinish ? 'Menyimpan...' : 'Selesaikan & Simpan'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}
        </div>
    );
}
