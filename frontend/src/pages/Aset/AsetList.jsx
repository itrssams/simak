import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { useLocation } from 'react-router-dom';
import {
    Search,
    Plus,
    Download,
    Eye,
    CheckCircle,
    Edit3,
    Trash2,
    QrCode,
    Wrench,
    Lock,
    Unlock,
    Check,
    XCircle,
    X
} from 'lucide-react';
import * as XLSX from 'xlsx';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { SimplePagination } from '../../utils/pagination';
import DateField from '../../components/DateField';
import './Aset.css';
import AsetFormModal from './AsetFormModal';
import UpdateKelayakanModal from './UpdateKelayakanModal';
import AsetDetailModal from './AsetDetailModal';
import QrLabelModal from './QrLabelModal';
import LaporPerbaikanModal from './LaporPerbaikanModal';
import AsetMultiSelect from './AsetMultiSelect';
import useBodyScrollLock from './useBodyScrollLock';
import { formatRupiahDisplay, handleRupiahInputChange } from './asetFormat';
import {
    isSuperAdminUser,
    isAsetManagerUser,
    canVerifyAsetUser,
    isFinancialViewerUser,
    getUserUnitId,
    getAccessibleUnitIds,
    canAccessAsetUnit,
} from './asetPermissions';

export default function AsetList() {
    const { user } = useAuth();
    const toast = useToast();
    const location = useLocation();

    const isSuperAdmin = isSuperAdminUser(user);
    const isAsetAdmin = isAsetManagerUser(user);
    const canVerifyAset = canVerifyAsetUser(user);
    const isFinancialViewer = isFinancialViewerUser(user);
    const userUnitId = getUserUnitId(user);
    const accessibleUnitIds = getAccessibleUnitIds(user);
    const canFilterUnits = Boolean(
        isAsetAdmin || canVerifyAset || isFinancialViewer || (Array.isArray(accessibleUnitIds) && accessibleUnitIds.length > 1)
    );

    const [assets, setAssets] = useState([]);
    const [units, setUnits] = useState([]);
    const [ruanganList, setRuanganList] = useState([]);
    const [kategoris, setKategoris] = useState([]);
    const [unitRegOpen, setUnitRegOpen] = useState(false);
    const [togglingReg, setTogglingReg] = useState(false);

    const [loading, setLoading] = useState(true);

    // Pagination State
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(10);
    const [totalCount, setTotalCount] = useState(0);

    // Filters from query params or default
    const queryParams = new URLSearchParams(location.search);
    const parseParamList = (key) => {
        const vals = queryParams.getAll(key).flatMap(v => String(v).split(',')).map(v => v.trim()).filter(Boolean);
        return Array.from(new Set(vals));
    };
    const [search, setSearch] = useState(queryParams.get('q') || '');
    const [selectedUnit, setSelectedUnit] = useState(queryParams.get('unit_id') || '');
    const [selectedRuangan, setSelectedRuangan] = useState(queryParams.get('ruangan_id') || '');
    const [selectedKategori, setSelectedKategori] = useState(queryParams.get('kategori_kode') || '');
    const [selectedKelayakan, setSelectedKelayakan] = useState(() => parseParamList('status_kelayakan'));
    const [selectedStatusData, setSelectedStatusData] = useState(() => parseParamList('status_data'));
    const [selectedVerifikasi, setSelectedVerifikasi] = useState(() => parseParamList('status_verifikasi'));

    // Modals
    const [isFormOpen, setIsFormOpen] = useState(false);
    const [editData, setEditData] = useState(null);
    const [kelayakanTarget, setKelayakanTarget] = useState(null);
    const [perbaikanTarget, setPerbaikanTarget] = useState(null);
    const [detailTargetId, setDetailTargetId] = useState(null);
    const [qrTarget, setQrTarget] = useState(null);
    const [selectedQrIds, setSelectedQrIds] = useState([]);
    const [qrBatchPayload, setQrBatchPayload] = useState(null);
    const [loadingQrBatch, setLoadingQrBatch] = useState(false);
    const [rejectTarget, setRejectTarget] = useState(null);
    const [rejectReason, setRejectReason] = useState('');
    const [verifyTarget, setVerifyTarget] = useState(null);
    const [verifyMode, setVerifyMode] = useState('existing');
    const [verifyRuanganId, setVerifyRuanganId] = useState('');
    const [verifyNewRoomName, setVerifyNewRoomName] = useState('');
    const [verifyNewRoomFloor, setVerifyNewRoomFloor] = useState('');
    const [verifyNote, setVerifyNote] = useState('');
    const [verifyBulanPerolehan, setVerifyBulanPerolehan] = useState('');
    const [verifyHargaRaw, setVerifyHargaRaw] = useState('');
    const [verifyHargaDisplay, setVerifyHargaDisplay] = useState('');
    const [savingVerif, setSavingVerif] = useState(false);

    useBodyScrollLock(Boolean(rejectTarget || verifyTarget), () => {
        setRejectTarget(null);
        setVerifyTarget(null);
    });

    useEffect(() => {
        loadFilterOptions();
    }, []);

    useEffect(() => {
        loadAssets();
    }, [page, pageSize, search, selectedUnit, selectedRuangan, selectedKategori, selectedKelayakan, selectedStatusData, selectedVerifikasi]);

    const loadFilterOptions = async () => {
        try {
            const [uRes, rRes, kRes, pRes] = await Promise.all([
                api.get('/users/units/'),
                api.get('/aset/ruangan/'),
                api.get('/aset/kategori/'),
                api.get('/aset/aset/pengaturan/'),
            ]);
            setUnits(uRes.data.results || uRes.data || []);
            setRuanganList(rRes.data.results || rRes.data || []);
            setKategoris(kRes.data.results || kRes.data || []);
            setUnitRegOpen(Boolean(pRes.data?.izinkan_pendaftaran_unit));
        } catch (err) {
            console.error('Failed to load filter options', err);
        }
    };

    const buildFilterParams = () => {
        const params = {};
        if (search) params.q = search;
        if (selectedUnit) params.unit_id = selectedUnit;
        if (selectedRuangan) params.ruangan_id = selectedRuangan;
        if (selectedKategori) params.kategori_kode = selectedKategori;
        if (selectedKelayakan.length > 0) params.status_kelayakan = selectedKelayakan.join(',');
        if (selectedStatusData.length > 0) params.status_data = selectedStatusData.join(',');
        if (selectedVerifikasi.length > 0) params.status_verifikasi = selectedVerifikasi.join(',');
        return params;
    };

    const loadAssets = async () => {
        setLoading(true);
        try {
            const params = {
                ...buildFilterParams(),
                page,
                page_size: pageSize,
            };

            const res = await api.get('/aset/aset/', { params });
            if (res.data && res.data.results) {
                setAssets(res.data.results);
                setTotalCount(res.data.count || 0);
            } else {
                const list = Array.isArray(res.data) ? res.data : [];
                setAssets(list);
                setTotalCount(list.length);
            }
        } catch {
            toast.error('Gagal memuat daftar aset.');
        } finally {
            setLoading(false);
        }
    };

    const handleToggleUnitRegistration = async () => {
        setTogglingReg(true);
        try {
            const res = await api.patch('/aset/aset/pengaturan/', {
                izinkan_pendaftaran_unit: !unitRegOpen,
            });
            const nextOpen = Boolean(res.data?.izinkan_pendaftaran_unit);
            setUnitRegOpen(nextOpen);
            toast.success(
                nextOpen
                    ? 'Pendaftaran aset mandiri untuk seluruh unit sekarang DIBUKA.'
                    : 'Pendaftaran aset mandiri oleh unit sekarang DITUTUP.'
            );
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal mengubah pengaturan pendaftaran unit.');
        } finally {
            setTogglingReg(false);
        }
    };

    const openVerifyModal = (aset) => {
        const activeRooms = ruanganList.filter(r => r.is_active !== false);
        setVerifyTarget(aset);
        setVerifyNote('');
        setVerifyNewRoomFloor('');
        setVerifyNewRoomName(aset.lokasi_teks || '');
        setVerifyBulanPerolehan(aset.bulan_perolehan || '');
        const hasHarga = Number(aset.harga_perolehan) > 0;
        setVerifyHargaRaw(hasHarga ? String(aset.harga_perolehan) : '');
        setVerifyHargaDisplay(hasHarga ? formatRupiahDisplay(aset.harga_perolehan) : '');
        if (aset.ruangan) {
            setVerifyMode('existing');
            setVerifyRuanganId(String(aset.ruangan));
        } else if (activeRooms.length > 0) {
            const matchedRoom = activeRooms.find(
                r => r.nama.toLowerCase() === String(aset.lokasi_teks || '').trim().toLowerCase()
            );
            setVerifyMode('existing');
            setVerifyRuanganId(matchedRoom ? String(matchedRoom.id) : '');
        } else {
            setVerifyMode('create');
            setVerifyRuanganId('');
        }
    };

    const handleSubmitVerify = async (e) => {
        e.preventDefault();
        if (!verifyTarget) return;

        const payload = {
            catatan_verifikasi: verifyNote.trim(),
            bulan_perolehan: verifyBulanPerolehan || '',
            harga_perolehan: verifyHargaRaw || '',
        };
        if (verifyMode === 'create') {
            if (!verifyNewRoomName.trim()) {
                toast.error('Nama master ruangan baru wajib diisi.');
                return;
            }
            payload.buat_ruangan_baru = true;
            payload.nama_ruangan_baru = verifyNewRoomName.trim();
            payload.lantai_gedung = verifyNewRoomFloor.trim();
        } else {
            if (!verifyRuanganId) {
                toast.error('Pilih Ruangan Master atau buat ruangan baru terlebih dahulu.');
                return;
            }
            if (String(verifyRuanganId) !== String(verifyTarget.ruangan || '')) {
                payload.ruangan = verifyRuanganId;
            }
        }

        setSavingVerif(true);
        try {
            const res = await api.post(`/aset/aset/${verifyTarget.id}/verifikasi/`, payload);
            const verifiedKode = res.data?.kode_aset || verifyTarget.kode_aset;
            const kodeInfo = verifiedKode !== verifyTarget.kode_aset
                ? ` (kode disesuaikan ke ${verifiedKode})`
                : '';
            toast.success(`Aset ${verifiedKode} berhasil diverifikasi${kodeInfo}.`);
            setVerifyTarget(null);
            loadAssets();
            if (payload.buat_ruangan_baru) {
                loadFilterOptions();
            }
        } catch (err) {
            const errData = err.response?.data;
            const msg = errData?.ruangan || errData?.nama_ruangan_baru || errData?.bulan_perolehan || errData?.harga_perolehan || errData?.detail || 'Gagal memverifikasi aset.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingVerif(false);
        }
    };

    const handleSubmitReject = async (e) => {
        e.preventDefault();
        if (!rejectTarget) return;
        if (!rejectReason.trim()) {
            toast.error('Mohon isi alasan penolakan / catatan perbaikan untuk unit.');
            return;
        }
        setSavingVerif(true);
        try {
            await api.post(`/aset/aset/${rejectTarget.id}/tolak_verifikasi/`, {
                catatan_verifikasi: rejectReason.trim(),
            });
            toast.success(`Pengajuan ${rejectTarget.kode_aset} dikembalikan ke unit untuk perbaikan data.`);
            setRejectTarget(null);
            setRejectReason('');
            loadAssets();
        } catch (err) {
            toast.error(err.response?.data?.catatan_verifikasi || err.response?.data?.detail || 'Gagal menolak pengajuan aset.');
        } finally {
            setSavingVerif(false);
        }
    };

    const handleDelete = async (aset) => {
        if (!window.confirm(`Hapus data aset ${aset.kode_aset} (${aset.deskripsi})?`)) return;
        try {
            await api.delete(`/aset/aset/${aset.id}/`);
            toast.success(`Aset ${aset.kode_aset} berhasil dihapus.`);
            loadAssets();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal menghapus aset.');
        }
    };

    const exportToExcel = async () => {
        try {
            toast.info('Menyiapkan seluruh data inventaris untuk diekspor...');
            const params = {
                ...buildFilterParams(),
                status_verifikasi: selectedVerifikasi.length > 0 ? selectedVerifikasi.join(',') : 'terverifikasi',
            };

            const res = await api.get('/aset/aset/', { params });
            const allItems = res.data.results || (Array.isArray(res.data) ? res.data : []);

            if (!allItems.length) {
                toast.warning('Tidak ada data aset untuk diekspor.');
                return;
            }

            const exportData = allItems.map((a, idx) => {
                const row = {
                    'No': idx + 1,
                    'Kode Aset': a.kode_aset,
                    'Deskripsi Aset': a.deskripsi,
                    'Merk': a.merk || '-',
                    'Spesifikasi': a.spesifikasi || '-',
                    'Unit Penanggung Jawab': a.unit_nama,
                    'Ruangan / Lokasi': a.lokasi_teks || a.ruangan_nama || '-',
                    'Status Kelayakan': a.status_kelayakan_label,
                    'Status Aset': a.status_aset_label,
                    'Status Data': a.status_data_label,
                    'Rekomendasi Tindakan': a.rekomendasi_tindakan || '-',
                };
                if (isFinancialViewer) {
                    row['Harga Perolehan (Rp)'] = a.harga_perolehan || 0;
                    row['Bulan Perolehan'] = a.bulan_perolehan || '-';
                    row['Kelompok Pajak'] = a.kelompok_nama || '-';
                    row['Akumulasi Penyusutan (Rp)'] = a.penyusutan?.akumulasi_penyusutan || 0;
                    row['Nilai Buku Bersih (Rp)'] = a.penyusutan?.nilai_buku || 0;
                }
                return row;
            });

            const ws = XLSX.utils.json_to_sheet(exportData);
            const wb = XLSX.utils.book_new();
            XLSX.utils.book_append_sheet(wb, ws, 'Daftar Aset');
            XLSX.writeFile(wb, `Daftar_Aset_RSSAMS_${new Date().toISOString().slice(0, 10)}.xlsx`);
            toast.success('File Excel berhasil diunduh.');
        } catch {
            toast.error('Gagal mengekspor file Excel.');
        }
    };

    const formatRp = (val) => {
        if (val === null || val === undefined) return '-';
        return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(val);
    };

    const getKelayakanTone = (grade) => {
        switch (grade) {
            case 'A': return 'emerald';
            case 'B': return 'sky';
            case 'C': return 'amber';
            case 'D': return 'orange';
            case 'E': return 'rose';
            default: return 'slate';
        }
    };

    const formatKelayakanText = (label) => {
        if (!label) return '-';
        return String(label).replace(/\s+-\s+/, ' • ');
    };

    const visibleUnits = accessibleUnitIds === null
        ? units
        : units.filter(u => accessibleUnitIds.includes(Number(u.id)));

    const filteredRuangan = ruanganList;

    const verifyActiveRooms = verifyTarget
        ? ruanganList.filter(r => r.is_active !== false)
        : [];

    const verifiedVisibleIds = assets
        .filter((a) => a.status_verifikasi === 'terverifikasi')
        .map((a) => a.id);

    const allVisibleVerifiedSelected =
        verifiedVisibleIds.length > 0 && verifiedVisibleIds.every((id) => selectedQrIds.includes(id));

    const toggleQrSelect = (id) => {
        setSelectedQrIds((prev) =>
            prev.includes(id) ? prev.filter((itemId) => itemId !== id) : [...prev, id]
        );
    };

    const toggleQrSelectPage = () => {
        if (verifiedVisibleIds.length === 0) return;
        if (allVisibleVerifiedSelected) {
            setSelectedQrIds((prev) => prev.filter((id) => !verifiedVisibleIds.includes(id)));
        } else {
            setSelectedQrIds((prev) => Array.from(new Set([...prev, ...verifiedVisibleIds])));
        }
    };

    const handleOpenBulkQr = async () => {
        setLoadingQrBatch(true);
        try {
            const params = selectedQrIds.length > 0
                ? { ids: selectedQrIds.join(',') }
                : buildFilterParams();
            const res = await api.get('/aset/aset/qr-batch/', { params });
            const items = res.data?.results || [];
            if (!items.length) {
                toast.warning('Tidak ada aset terverifikasi yang cocok untuk dicetak QR.');
                return;
            }
            setQrBatchPayload({
                items,
                skippedUnverified: res.data?.skipped_unverified || 0,
            });
        } catch {
            toast.error('Gagal menyiapkan data cetak QR massal.');
        } finally {
            setLoadingQrBatch(false);
        }
    };

    return (
        <div className="aset-container">
            {/* Header */}
            <div className="aset-header">
                <div className="aset-title-area">
                    <h1>Daftar Inventaris &amp; Aset</h1>
                    <p className="aset-subtitle">
                        {canFilterUnits && !isAsetAdmin && !isFinancialViewer && user?.unit_nama ? (
                            <>Menampilkan inventaris unit &amp; sub-unit <strong>{user.unit_nama}</strong></>
                        ) : !isAsetAdmin && !isFinancialViewer && user?.unit_nama ? (
                            <>Menampilkan inventaris khusus unit <strong>{user.unit_nama}</strong></>
                        ) : (
                            <>Seluruh register inventaris aktif RS SIAGA AL-MUNAWWARAH</>
                        )}
                        {' '}&bull; {totalCount} total aset terdaftar
                    </p>
                </div>
                <div className="aset-actions">
                    {isAsetAdmin && (
                        <button
                            type="button"
                            className={`btn-aset ${unitRegOpen ? 'btn-aset-warning-outline' : 'btn-aset-secondary'}`}
                            onClick={handleToggleUnitRegistration}
                            disabled={togglingReg}
                            title={unitRegOpen
                                ? 'Pendaftaran unit sedang dibuka sementara. Klik untuk menutup.'
                                : 'Pendaftaran unit sedang ditutup. Klik untuk membuka pendaftaran sementara bagi seluruh unit.'}
                        >
                            {unitRegOpen ? <Unlock size={14} strokeWidth={1.75} /> : <Lock size={14} strokeWidth={1.75} />}
                            {unitRegOpen ? 'Pendaftaran Unit: Dibuka' : 'Pendaftaran Unit: Ditutup'}
                        </button>
                    )}
                    {selectedQrIds.length > 0 && (
                        <button
                            type="button"
                            className="btn-aset btn-aset-secondary"
                            onClick={() => setSelectedQrIds([])}
                            title="Kosongkan pilihan QR"
                        >
                            <X size={13} strokeWidth={1.75} /> Reset Pilihan ({selectedQrIds.length})
                        </button>
                    )}
                    <button
                        type="button"
                        className="btn-aset btn-aset-secondary"
                        onClick={handleOpenBulkQr}
                        disabled={loadingQrBatch}
                        title={
                            selectedQrIds.length > 0
                                ? `Cetak label QR untuk ${selectedQrIds.length} aset terpilih`
                                : 'Cetak seluruh label QR aset terverifikasi sesuai filter aktif'
                        }
                    >
                        <QrCode size={14} strokeWidth={1.75} />
                        {loadingQrBatch
                            ? 'Menyiapkan...'
                            : selectedQrIds.length > 0
                                ? `Cetak QR (${selectedQrIds.length})`
                                : 'Cetak QR Massal'}
                    </button>
                    <button type="button" className="btn-aset btn-aset-secondary" onClick={exportToExcel} title="Export ke Excel">
                        <Download size={14} strokeWidth={1.75} /> Export Excel
                    </button>
                    {(isAsetAdmin || (unitRegOpen && userUnitId)) && (
                        <button type="button" className="btn-aset btn-aset-primary" onClick={() => { setEditData(null); setIsFormOpen(true); }}>
                            <Plus size={14} strokeWidth={1.75} /> Tambah Aset
                        </button>
                    )}
                </div>
            </div>

            {/* Filter Bar */}
            <div className="aset-filter-bar">
                {/* Search */}
                <div className="aset-search-input-wrapper">
                    <Search size={14} className="aset-search-icon" />
                    <input
                        type="text"
                        className="aset-search-input"
                        placeholder="Cari kode aset, nama, merk, spek, ruangan..."
                        value={search}
                        onChange={e => { setSearch(e.target.value); setPage(1); }}
                    />
                </div>

                {/* Filter Unit (Admin, Financial Viewer, atau Kasi dengan unit bawahan) */}
                {canFilterUnits && (
                    <select
                        className="aset-select"
                        value={selectedUnit}
                        onChange={e => { setSelectedUnit(e.target.value); setPage(1); }}
                    >
                        <option value="">Semua Unit</option>
                        {visibleUnits.map(u => (
                            <option key={u.id} value={u.id}>{u.nama}</option>
                        ))}
                    </select>
                )}

                {/* Filter Ruangan */}
                <select
                    className="aset-select"
                    value={selectedRuangan}
                    onChange={e => { setSelectedRuangan(e.target.value); setPage(1); }}
                >
                    <option value="">Semua Ruangan</option>
                    {filteredRuangan.map(r => (
                        <option key={r.id} value={r.id}>{r.nama}</option>
                    ))}
                </select>

                {/* Filter Kategori */}
                <select
                    className="aset-select"
                    value={selectedKategori}
                    onChange={e => { setSelectedKategori(e.target.value); setPage(1); }}
                >
                    <option value="">Semua Kategori</option>
                    {kategoris.map(k => (
                        <option key={k.id} value={k.kode}>{k.nama}</option>
                    ))}
                </select>

                {/* Filter Kelayakan */}
                <AsetMultiSelect
                    options={[
                        { value: 'A', label: 'Sangat Layak (A)' },
                        { value: 'B', label: 'Layak (B)' },
                        { value: 'C', label: 'Cukup Layak (C)' },
                        { value: 'D', label: 'Kurang Layak (D)' },
                        { value: 'E', label: 'Tidak Layak (E)' },
                    ]}
                    selected={selectedKelayakan}
                    onChange={(next) => { setSelectedKelayakan(next); setPage(1); }}
                    placeholder="Semua Kelayakan"
                    title="Filter Kelayakan (Multi-pilih)"
                    countLabel="Kelayakan"
                />

                {/* Filter Status Data */}
                {isFinancialViewer && (
                    <AsetMultiSelect
                        options={[
                            { value: 'lengkap', label: 'Data Lengkap' },
                            { value: 'belum_lengkap', label: 'Belum Lengkap' },
                        ]}
                        selected={selectedStatusData}
                        onChange={(next) => { setSelectedStatusData(next); setPage(1); }}
                        placeholder="Semua Status Data"
                        title="Filter Status Data (Multi-pilih)"
                        countLabel="Status Data"
                    />
                )}

                {/* Filter Status Verifikasi */}
                <AsetMultiSelect
                    options={[
                        { value: 'terverifikasi', label: 'Terverifikasi' },
                        { value: 'menunggu_verifikasi', label: 'Menunggu Verifikasi' },
                        { value: 'ditolak', label: 'Ditolak (Perlu Perbaikan)' },
                    ]}
                    selected={selectedVerifikasi}
                    onChange={(next) => { setSelectedVerifikasi(next); setPage(1); }}
                    placeholder="Semua Status Verifikasi"
                    title="Filter Verifikasi (Multi-pilih)"
                    countLabel="Verifikasi"
                />

                {(search || selectedUnit || selectedRuangan || selectedKategori || selectedKelayakan.length > 0 || selectedStatusData.length > 0 || selectedVerifikasi.length > 0) && (
                    <button
                        type="button"
                        className="btn-aset btn-aset-secondary"
                        onClick={() => {
                            setSearch('');
                            setSelectedUnit('');
                            setSelectedRuangan('');
                            setSelectedKategori('');
                            setSelectedKelayakan([]);
                            setSelectedStatusData([]);
                            setSelectedVerifikasi([]);
                            setPage(1);
                        }}
                    >
                        Reset Filter
                    </button>
                )}
            </div>

            {/* Table */}
            <div className="aset-table-borderless">
                <table className="aset-table-stripe">
                    <thead>
                        <tr>
                            <th style={{ width: '36px', textAlign: 'center' }}>
                                <input
                                    type="checkbox"
                                    checked={allVisibleVerifiedSelected}
                                    disabled={verifiedVisibleIds.length === 0}
                                    onChange={toggleQrSelectPage}
                                    title="Pilih semua aset terverifikasi di halaman ini untuk cetak QR massal"
                                    aria-label="Pilih semua aset di halaman ini"
                                />
                            </th>
                            <th style={{ width: '40px' }}>No</th>
                            <th>Kode Aset</th>
                            <th>Deskripsi &amp; Spesifikasi</th>
                            <th>Unit Penanggung Jawab</th>
                            <th>Ruangan / Lokasi</th>
                            <th>Kelayakan Fisik</th>
                            {isFinancialViewer && <th>Harga Beli</th>}
                            {isFinancialViewer && <th>Nilai Buku Bersih</th>}
                            <th className="aset-col-aksi">Aksi</th>
                        </tr>
                    </thead>
                    <tbody>
                        {loading ? (
                            <tr>
                                <td colSpan={isFinancialViewer ? 10 : 8} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">
                                    Memuat daftar aset...
                                </td>
                            </tr>
                        ) : assets.length === 0 ? (
                            <tr>
                                <td colSpan={isFinancialViewer ? 10 : 8} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">
                                    Tidak ada data aset yang cocok dengan filter pencarian.
                                </td>
                            </tr>
                        ) : (
                            assets.map((item, index) => (
                                <tr key={item.id}>
                                    <td style={{ textAlign: 'center' }}>
                                        <input
                                            type="checkbox"
                                            checked={selectedQrIds.includes(item.id)}
                                            disabled={item.status_verifikasi !== 'terverifikasi'}
                                            onChange={() => toggleQrSelect(item.id)}
                                            title={
                                                item.status_verifikasi === 'terverifikasi'
                                                    ? 'Pilih untuk cetak QR massal'
                                                    : 'Hanya aset terverifikasi yang dapat dicetak label QR'
                                            }
                                            aria-label={`Pilih ${item.kode_aset}`}
                                        />
                                    </td>
                                    <td className="aset-num-cell aset-cell-muted" style={{ fontSize: '12px' }}>
                                        {(page - 1) * pageSize + index + 1}
                                    </td>
                                    <td>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                                            <span className="aset-code-mono">
                                                {item.kode_aset}
                                            </span>
                                            {item.status_verifikasi === 'terverifikasi' && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action"
                                                    onClick={() => setQrTarget(item)}
                                                    title="Lihat & Cetak QR"
                                                    aria-label="Lihat dan cetak QR"
                                                >
                                                    <QrCode size={13} />
                                                </button>
                                            )}
                                        </div>
                                        {item.status_verifikasi === 'menunggu_verifikasi' && (
                                            <span className="aset-status-warn-text is-pending">
                                                Menunggu Verifikasi
                                            </span>
                                        )}
                                        {item.status_verifikasi === 'ditolak' && (
                                            <span
                                                className="aset-status-warn-text is-rejected"
                                                title={item.catatan_verifikasi || 'Ditolak oleh Admin Aset'}
                                            >
                                                Ditolak &bull; Perlu Revisi
                                            </span>
                                        )}
                                        {item.status_data === 'belum_lengkap' && (
                                            <span className="aset-status-warn-text">
                                                Belum Lengkap
                                            </span>
                                        )}
                                    </td>
                                    <td>
                                        <div className="aset-cell-title">{item.deskripsi}</div>
                                        <div className="aset-cell-sub">
                                            <span>{item.merk ? `Merek: ${item.merk}` : 'Tanpa Merek'} {item.spesifikasi ? `(${item.spesifikasi})` : ''}</span>
                                            {item.nomor_registrasi && (
                                                <span> &bull; Reg: {item.nomor_registrasi}</span>
                                            )}
                                            {item.perlu_kalibrasi && (
                                                <span> &bull; Wajib Kalibrasi</span>
                                            )}
                                        </div>
                                    </td>
                                    <td>
                                        <span className="aset-cell-title" style={{ fontWeight: 500 }}>{item.unit_nama || '—'}</span>
                                    </td>
                                    <td className="aset-cell-muted">
                                        <div>{item.lokasi_teks || item.ruangan_nama || '—'}</div>
                                        {!item.ruangan && (
                                            <div className="aset-cell-sub" style={{ color: '#f59e0b' }}>
                                                Belum terpetakan ke Master Ruangan
                                            </div>
                                        )}
                                    </td>
                                    <td>
                                        <span className={`aset-status-text ${getKelayakanTone(item.status_kelayakan)}`}>
                                            <span className="aset-status-dot" />
                                            {formatKelayakanText(item.status_kelayakan_label)}
                                        </span>
                                    </td>
                                    {isFinancialViewer && (
                                        <td>
                                            <div className="aset-num-cell" style={{ fontWeight: 500 }}>
                                                {formatRp(item.harga_perolehan)}
                                            </div>
                                            <div className="aset-cell-sub">
                                                {item.bulan_perolehan ? item.bulan_perolehan.slice(0, 7) : '—'}
                                            </div>
                                        </td>
                                    )}
                                    {isFinancialViewer && (
                                        <td>
                                            {item.penyusutan?.is_calculable ? (
                                                <span className="aset-num-cell is-success">
                                                    {formatRp(item.penyusutan.nilai_buku)}
                                                </span>
                                            ) : item.kelompok_disusutkan === false ? (
                                                <span className="aset-cell-muted">Tidak Disusutkan</span>
                                            ) : (
                                                <span className="aset-cell-muted">—</span>
                                            )}
                                        </td>
                                    )}
                                    <td className="aset-col-aksi">
                                        <div style={{ display: 'inline-flex', gap: '2px', alignItems: 'center' }}>
                                            {/* Update Kelayakan & Lapor Perbaikan hanya untuk aset terverifikasi */}
                                            {item.status_verifikasi === 'terverifikasi' && (
                                                <>
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action is-success"
                                                        onClick={() => setKelayakanTarget(item)}
                                                        title="Update Kondisi / Kelayakan"
                                                        aria-label="Update Kondisi"
                                                    >
                                                        <CheckCircle size={14} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action is-warning"
                                                        onClick={() => setPerbaikanTarget(item)}
                                                        title="Lapor Kerusakan / Permintaan Perbaikan"
                                                        aria-label="Lapor Kerusakan"
                                                    >
                                                        <Wrench size={14} />
                                                    </button>
                                                </>
                                            )}

                                            {/* Verifikasi / Tolak oleh Verifikator Aset */}
                                            {canVerifyAset && item.status_verifikasi !== 'terverifikasi' && (
                                                <>
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action is-success"
                                                        onClick={() => openVerifyModal(item)}
                                                        disabled={savingVerif}
                                                        title="Verifikasi & Setujui Aset"
                                                        aria-label="Verifikasi Aset"
                                                    >
                                                        <Check size={14} />
                                                    </button>
                                                    {item.status_verifikasi === 'menunggu_verifikasi' && (
                                                        <button
                                                            type="button"
                                                            className="aset-icon-action is-danger"
                                                            onClick={() => { setRejectTarget(item); setRejectReason(''); }}
                                                            disabled={savingVerif}
                                                            title="Tolak / Kembalikan ke Unit untuk Revisi"
                                                            aria-label="Tolak Pengajuan"
                                                        >
                                                            <XCircle size={14} />
                                                        </button>
                                                    )}
                                                </>
                                            )}

                                            {/* Detail Inspector */}
                                            <button
                                                type="button"
                                                className="aset-icon-action"
                                                onClick={() => setDetailTargetId(item.id)}
                                                title="Lihat Detail & Riwayat"
                                                aria-label="Lihat Detail"
                                            >
                                                <Eye size={14} />
                                            </button>

                                            {/* Edit: Admin selalu boleh; Unit/Kasi pengaju boleh selama masih menunggu_verifikasi / ditolak */}
                                            {(isAsetAdmin || (canAccessAsetUnit(user, item.unit) && ['menunggu_verifikasi', 'ditolak'].includes(item.status_verifikasi))) && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action is-info"
                                                    onClick={() => { setEditData(item); setIsFormOpen(true); }}
                                                    title="Edit Aset"
                                                    aria-label="Edit Aset"
                                                >
                                                    <Edit3 size={14} />
                                                </button>
                                            )}

                                            {/* Hapus: Hanya Super Admin */}
                                            {isSuperAdmin && (
                                                <button
                                                    type="button"
                                                    className="aset-icon-action is-danger"
                                                    onClick={() => handleDelete(item)}
                                                    title="Hapus Aset (Super Admin)"
                                                    aria-label="Hapus Aset"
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

            {/* Pagination Controls */}
            {totalCount > 0 && (
                <SimplePagination
                    className="aset-pagination"
                    page={page}
                    pageSize={pageSize}
                    total={totalCount}
                    onPageChange={setPage}
                    onPageSizeChange={setPageSize}
                />
            )}

            {/* Modal Update Kelayakan */}
            <UpdateKelayakanModal
                aset={kelayakanTarget}
                isOpen={Boolean(kelayakanTarget)}
                onClose={() => setKelayakanTarget(null)}
                onSuccess={() => loadAssets()}
            />

            {/* Modal Lapor Perbaikan */}
            <LaporPerbaikanModal
                aset={perbaikanTarget}
                isOpen={Boolean(perbaikanTarget)}
                onClose={() => setPerbaikanTarget(null)}
                onSuccess={() => loadAssets()}
            />

            {/* Modal Detail Inspector */}
            <AsetDetailModal
                asetId={detailTargetId}
                isOpen={Boolean(detailTargetId)}
                onClose={() => setDetailTargetId(null)}
                isFinancialViewer={isFinancialViewer}
                onOpenQr={(a) => setQrTarget(a)}
            />

            {/* Modal Cetak QR (Satuan / Massal) */}
            <QrLabelModal
                aset={qrTarget}
                asets={qrBatchPayload?.items || null}
                skippedUnverified={qrBatchPayload?.skippedUnverified || 0}
                isOpen={Boolean(qrTarget || qrBatchPayload)}
                onClose={() => {
                    setQrTarget(null);
                    setQrBatchPayload(null);
                }}
            />

            {/* Modal Form Tambah/Edit */}
            <AsetFormModal
                isOpen={isFormOpen}
                initialData={editData}
                onClose={() => { setIsFormOpen(false); setEditData(null); }}
                onSuccess={() => loadAssets()}
            />

            {/* Modal Verifikasi & Pemetaan Ruangan */}
            {verifyTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => setVerifyTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '500px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Verifikasi Aset: {verifyTarget.kode_aset}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => setVerifyTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleSubmitVerify}>
                            <div className="aset-modal-body">
                                <div style={{
                                    padding: '10px 12px',
                                    borderRadius: '8px',
                                    border: '1px solid var(--gdg-border, #334155)',
                                    background: 'rgba(15, 23, 42, 0.35)',
                                    marginBottom: '12px',
                                    fontSize: '12.5px',
                                    display: 'grid',
                                    gap: '4px',
                                }}>
                                    <div><strong>{verifyTarget.deskripsi}</strong> ({verifyTarget.merk || 'Tanpa Merek'})</div>
                                    <div style={{ color: 'var(--gdg-muted)' }}>
                                        Unit: <strong>{verifyTarget.unit_nama}</strong> &bull; Lokasi Akurat: <strong>{verifyTarget.lokasi_teks || '-'}</strong>
                                    </div>
                                </div>

                                {!verifyTarget.ruangan && (
                                    <div style={{
                                        padding: '9px 11px',
                                        borderRadius: '6px',
                                        border: '1px solid rgba(245, 158, 11, 0.35)',
                                        background: 'rgba(245, 158, 11, 0.08)',
                                        color: '#fbbf24',
                                        fontSize: '12px',
                                        marginBottom: '12px',
                                        lineHeight: 1.4,
                                    }}>
                                        Unit menandai ruangan belum ada di daftar. Pilih <strong>Ruangan Master</strong> yang sesuai atau buat ruangan baru sebelum menyetujui.
                                    </div>
                                )}

                                <div className="aset-form-group">
                                    <label className="aset-form-label">Ruangan Master *</label>
                                    <div style={{ display: 'flex', gap: '8px', marginBottom: '8px' }}>
                                        <button
                                            type="button"
                                            className={`btn-aset ${verifyMode === 'existing' ? 'btn-aset-primary' : 'btn-aset-secondary'}`}
                                            onClick={() => setVerifyMode('existing')}
                                            disabled={verifyActiveRooms.length === 0}
                                            style={{ flex: 1, justifyContent: 'center' }}
                                        >
                                            Pilih yang Ada ({verifyActiveRooms.length})
                                        </button>
                                        <button
                                            type="button"
                                            className={`btn-aset ${verifyMode === 'create' ? 'btn-aset-primary' : 'btn-aset-secondary'}`}
                                            onClick={() => setVerifyMode('create')}
                                            style={{ flex: 1, justifyContent: 'center' }}
                                        >
                                            + Buat Master Ruangan Baru
                                        </button>
                                    </div>

                                    {verifyMode === 'existing' ? (
                                        <select
                                            className="aset-form-input"
                                            value={verifyRuanganId}
                                            onChange={e => setVerifyRuanganId(e.target.value)}
                                            required
                                        >
                                            <option value="">-- Pilih Ruangan Master --</option>
                                            {verifyActiveRooms.map(r => (
                                                <option key={r.id} value={r.id}>
                                                    {r.nama}{r.lantai_gedung ? ` (${r.lantai_gedung})` : ''}
                                                </option>
                                            ))}
                                        </select>
                                    ) : (
                                        <div style={{ display: 'grid', gap: '8px' }}>
                                            <input
                                                type="text"
                                                className="aset-form-input"
                                                placeholder="Nama Ruangan Master Baru"
                                                value={verifyNewRoomName}
                                                onChange={e => setVerifyNewRoomName(e.target.value)}
                                                required
                                            />
                                            <input
                                                type="text"
                                                className="aset-form-input"
                                                placeholder="Lantai / Gedung (opsional)"
                                                value={verifyNewRoomFloor}
                                                onChange={e => setVerifyNewRoomFloor(e.target.value)}
                                            />
                                        </div>
                                    )}
                                </div>

                                <div className="aset-form-grid-2" style={{ marginBottom: '12px' }}>
                                    <div className="aset-form-group" style={{ margin: 0 }}>
                                        <label className="aset-form-label">Tanggal Perolehan (Opsional)</label>
                                        <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                                            <DateField
                                                value={verifyBulanPerolehan}
                                                onChange={val => setVerifyBulanPerolehan(val)}
                                                placeholder="Pilih tanggal..."
                                            />
                                            {verifyBulanPerolehan && (
                                                <button
                                                    type="button"
                                                    onClick={() => setVerifyBulanPerolehan('')}
                                                    className="aset-modal-close"
                                                    style={{ position: 'absolute', right: '6px', padding: '2px', opacity: 0.75 }}
                                                    title="Kosongkan tanggal perolehan"
                                                    aria-label="Kosongkan tanggal perolehan"
                                                >
                                                    <X size={13} />
                                                </button>
                                            )}
                                        </div>
                                    </div>
                                    <div className="aset-form-group" style={{ margin: 0 }}>
                                        <label className="aset-form-label">Nominal Perolehan (Rp) (Opsional)</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Rp 0"
                                            value={verifyHargaDisplay}
                                            onChange={e => {
                                                const { display, raw } = handleRupiahInputChange(e.target.value);
                                                setVerifyHargaDisplay(display);
                                                setVerifyHargaRaw(raw);
                                            }}
                                        />
                                    </div>
                                </div>

                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Catatan Verifikasi (Opsional)</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        placeholder="Catatan verifikasi admin aset..."
                                        value={verifyNote}
                                        onChange={e => setVerifyNote(e.target.value)}
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setVerifyTarget(null)} disabled={savingVerif}>
                                    Batal
                                </button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingVerif}>
                                    {savingVerif ? 'Memverifikasi...' : 'Verifikasi & Setujui'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Tolak Pengajuan Pendaftaran Unit */}
            {rejectTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => setRejectTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '460px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Kembalikan Pengajuan: {rejectTarget.kode_aset}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => setRejectTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleSubmitReject}>
                            <div className="aset-modal-body">
                                <p style={{ fontSize: '13px', color: 'var(--gdg-muted)', marginTop: 0 }}>
                                    Tuliskan catatan perbaikan agar unit <strong>{rejectTarget.unit_nama}</strong> dapat memperbarui pengajuan <strong>{rejectTarget.deskripsi}</strong>.
                                </p>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Alasan Penolakan / Catatan Perbaikan *</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={3}
                                        placeholder="Contoh: Mohon lengkapi merek atau perbaiki penamaan ruangan..."
                                        value={rejectReason}
                                        onChange={e => setRejectReason(e.target.value)}
                                        required
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setRejectTarget(null)} disabled={savingVerif}>
                                    Batal
                                </button>
                                <button type="submit" className="btn-aset btn-aset-danger" disabled={savingVerif}>
                                    {savingVerif ? 'Menyimpan...' : 'Tolak & Minta Revisi'}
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
