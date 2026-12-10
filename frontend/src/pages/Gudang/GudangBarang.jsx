import { useEffect, useState, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import {
    Plus,
    Search,
    RefreshCw,
    Pencil,
    Eye,
    Package,
    X,
    Check,
    AlertCircle,
    Layers,
    FileSpreadsheet,
    Boxes,
    Download,
    Upload,
    Trash2,
    AlertTriangle,
    ChevronDown
} from 'lucide-react';
import * as XLSX from 'xlsx';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { SimplePagination } from '../../utils/pagination.jsx';
import './Gudang.css';

export default function GudangBarang({ heroActionsTarget = null }) {
    const navigate = useNavigate();
    const { user } = useAuth();
    const toast = useToast();

    const canDeleteBarang = Boolean(
        user?.is_superuser ||
        (['wakil_direktur', 'direktur'].includes(user?.role) && (user?.is_logistik || user?.view_logistik))
    );

    const [loading, setLoading] = useState(false);
    const [saving, setSaving] = useState(false);
    const [barangList, setBarangList] = useState([]);
    const [totalCount, setTotalCount] = useState(0);
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(10);

    const [golonganList, setGolonganList] = useState([]);
    const [satuanList, setSatuanList] = useState([]);

    const [selectedGolongan, setSelectedGolongan] = useState('');
    const [selectedStatusStok, setSelectedStatusStok] = useState('');
    const [searchQuery, setSearchQuery] = useState('');

    const totalSemuaBarang = useMemo(() => {
        const sum = golonganList.reduce((acc, g) => acc + (Number(g.total_barang) || 0), 0);
        return sum > 0 ? sum : totalCount;
    }, [golonganList, totalCount]);

    // Modals
    const [showModalForm, setShowModalForm] = useState(false);
    const [isEditMode, setIsEditMode] = useState(false);
    const [showDetailModal, setShowDetailModal] = useState(false);
    const [selectedBarang, setSelectedBarang] = useState(null);
    const [showDeleteModal, setShowDeleteModal] = useState(false);
    const [barangToDelete, setBarangToDelete] = useState(null);
    const [deleting, setDeleting] = useState(false);

    // Form state
    const [formData, setFormData] = useState({
        id: null,
        kode: '',
        nama: '',
        merk: '',
        golongan_id: '',
        satuan_dasar_id: '',
        stok_minimum: 0,
        kemasan_list: []
    });

    const currentSatuanKode = useMemo(() => {
        const found = satuanList.find(s => String(s.id) === String(formData.satuan_dasar_id));
        return found?.kode || 'Satuan Dasar';
    }, [satuanList, formData.satuan_dasar_id]);

    // Inline quick add satuan state
    const [showAddSatuan, setShowAddSatuan] = useState(false);
    const [newSatuanKode, setNewSatuanKode] = useState('');
    const [newSatuanNama, setNewSatuanNama] = useState('');

    const fetchGolongan = async () => {
        try {
            const res = await api.get('/gudang/golongan/');
            setGolonganList(res.data?.results || res.data || []);
        } catch (err) {
            console.error('Failed to fetch golongan', err);
        }
    };

    const fetchSatuan = async () => {
        try {
            const res = await api.get('/gudang/satuan/');
            setSatuanList(res.data?.results || res.data || []);
        } catch (err) {
            console.error('Failed to fetch satuan', err);
        }
    };

    const fetchBarang = async () => {
        setLoading(true);
        try {
            const params = {
                page,
                page_size: pageSize,
                search: searchQuery,
            };
            if (selectedGolongan) {
                params.golongan = selectedGolongan;
            }
            if (selectedStatusStok) {
                params.status_stok = selectedStatusStok;
            }
            const res = await api.get('/gudang/barang/', { params });
            const data = res.data;
            if (Array.isArray(data)) {
                setBarangList(data);
                setTotalCount(data.length);
            } else {
                setBarangList(data.results || []);
                setTotalCount(data.count || 0);
            }
        } catch (err) {
            console.error('Failed to load barang', err);
            toast.error('Gagal memuat daftar barang.');
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        fetchGolongan();
        fetchSatuan();
    }, []);

    useEffect(() => {
        fetchBarang();
    }, [page, pageSize, selectedGolongan, selectedStatusStok, searchQuery]);

    const handleOpenCreate = () => {
        setIsEditMode(false);
        setFormData({
            id: null,
            kode: '',
            nama: '',
            merk: '',
            golongan_id: golonganList[0]?.id || '',
            satuan_dasar_id: satuanList.find(s => s.kode === 'PCS')?.id || satuanList[0]?.id || '',
            stok_minimum: 0,
            kemasan_list: []
        });
        setShowModalForm(true);
    };

    const handleOpenEdit = (barang) => {
        setIsEditMode(true);
        setFormData({
            id: barang.id,
            kode: barang.kode,
            nama: barang.nama,
            merk: barang.merk || '',
            golongan_id: barang.golongan?.id || '',
            satuan_dasar_id: barang.satuan_dasar?.id || '',
            stok_minimum: barang.stok_minimum || 0,
            kemasan_list: (barang.kemasan_list || []).map(k => ({
                nama_kemasan: k.nama_kemasan,
                isi_per_kemasan: k.isi_per_kemasan,
                is_default_beli: k.is_default_beli
            }))
        });
        setShowModalForm(true);
    };

    const handleOpenDetail = (barang) => {
        setSelectedBarang(barang);
        setShowDetailModal(true);
    };

    const handleOpenDelete = (barang) => {
        setBarangToDelete(barang);
        setShowDeleteModal(true);
    };

    const handleConfirmDelete = async () => {
        if (!barangToDelete) return;
        setDeleting(true);
        try {
            await api.delete(`/gudang/barang/${barangToDelete.id}/`);
            toast.success(`Barang [${barangToDelete.kode}] "${barangToDelete.nama}" berhasil dihapus.`);
            setShowDeleteModal(false);
            setBarangToDelete(null);
            fetchBarang();
            fetchGolongan();
        } catch (err) {
            console.error('Delete barang error', err);
            const msg = err.response?.data?.detail || err.response?.data?.error || 'Gagal menghapus barang.';
            toast.error(String(msg));
        } finally {
            setDeleting(false);
        }
    };

    const handleAddKemasanRow = () => {
        setFormData(prev => ({
            ...prev,
            kemasan_list: [
                ...prev.kemasan_list,
                { nama_kemasan: 'BOX', isi_per_kemasan: 10, is_default_beli: prev.kemasan_list.length === 0 }
            ]
        }));
    };

    const handleRemoveKemasanRow = (index) => {
        setFormData(prev => ({
            ...prev,
            kemasan_list: prev.kemasan_list.filter((_, i) => i !== index)
        }));
    };

    const handleKemasanChange = (index, field, value) => {
        setFormData(prev => {
            const updated = [...prev.kemasan_list];
            updated[index] = { ...updated[index], [field]: value };
            return { ...prev, kemasan_list: updated };
        });
    };

    const handleQuickAddSatuan = async (e) => {
        e.preventDefault();
        const kode = newSatuanKode.trim().toUpperCase();
        if (!kode) {
            toast.error('Kode satuan wajib diisi.');
            return;
        }
        try {
            const res = await api.post('/gudang/satuan/quick_create/', {
                kode,
                nama: newSatuanNama.trim() || kode
            });
            toast.success(`Satuan ${kode} berhasil ditambahkan.`);
            await fetchSatuan();
            setFormData(prev => ({ ...prev, satuan_dasar_id: res.data.id }));
            setShowAddSatuan(false);
            setNewSatuanKode('');
            setNewSatuanNama('');
        } catch (err) {
            toast.error('Gagal menambahkan satuan baru.');
        }
    };

    const handleSubmitForm = async (e) => {
        e.preventDefault();
        if (!formData.nama.trim()) {
            toast.error('Nama barang wajib diisi.');
            return;
        }
        if (!formData.golongan_id) {
            toast.error('Golongan barang wajib dipilih.');
            return;
        }
        if (!formData.satuan_dasar_id) {
            toast.error('Satuan dasar wajib dipilih.');
            return;
        }

        setSaving(true);
        try {
            if (isEditMode) {
                await api.put(`/gudang/barang/${formData.id}/`, formData);
                toast.success('Barang berhasil diperbarui.');
            } else {
                await api.post('/gudang/barang/', formData);
                toast.success('Barang baru berhasil ditambahkan.');
            }
            setShowModalForm(false);
            fetchBarang();
        } catch (err) {
            console.error('Save barang error', err);
            const data = err.response?.data;
            let msg = 'Gagal menyimpan barang.';
            if (data?.detail) {
                msg = data.detail;
            } else if (typeof data === 'object' && data !== null) {
                const firstKey = Object.keys(data)[0];
                const firstVal = data[firstKey];
                const cleanVal = Array.isArray(firstVal) ? firstVal.join(', ') : firstVal;
                msg = firstKey ? `${firstKey}: ${cleanVal}` : cleanVal;
            }
            toast.error(String(msg));
        } finally {
            setSaving(false);
        }
    };

    const handleDownloadTemplate = () => {
        const sampleRows = [
            {
                KODE_GOLONGAN: 'B1',
                KODE_BARANG: 'B1-0001',
                NAMA_BARANG: 'KERTAS HVS A4 70 GSM',
                MERK: 'SIDU',
                SATUAN_DASAR: 'RIM',
                MIN_STOK: 10,
                KEMASAN_BELI: 'BOX',
                ISI_KEMASAN: 5
            },
            {
                KODE_GOLONGAN: 'B1',
                KODE_BARANG: 'B1-0002',
                NAMA_BARANG: 'PULPEN GEL HITAM 0.5MM',
                MERK: 'STANDARD',
                SATUAN_DASAR: 'PCS',
                MIN_STOK: 50,
                KEMASAN_BELI: 'LUSIN',
                ISI_KEMASAN: 12
            },
            {
                KODE_GOLONGAN: 'B4',
                KODE_BARANG: 'B4-0001',
                NAMA_BARANG: 'SABUN CUCI PIRING 800ML',
                MERK: 'SUNLIGHT',
                SATUAN_DASAR: 'BTL',
                MIN_STOK: 5,
                KEMASAN_BELI: 'DUS',
                ISI_KEMASAN: 12
            }
        ];

        const ws = XLSX.utils.json_to_sheet(sampleRows);
        const wb = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(wb, ws, 'Template_Barang');
        XLSX.writeFile(wb, 'Template_Katalog_Barang_Logistik_v2.xlsx');
        toast.success('Template Excel berhasil diunduh.');
    };

    const handleImportExcel = (e) => {
        const file = e.target.files?.[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = async (evt) => {
            try {
                const bstr = evt.target.result;
                const wb = XLSX.read(bstr, { type: 'binary' });
                const wsname = wb.SheetNames[0];
                const ws = wb.Sheets[wsname];
                const data = XLSX.utils.sheet_to_json(ws);

                if (!data || !data.length) {
                    toast.error('File Excel kosong atau format tidak sesuai.');
                    return;
                }

                const items = data.map(row => ({
                    golongan: row.KODE_GOLONGAN || row.golongan || 'B1',
                    kode: row.KODE_BARANG || row.kode || '',
                    nama: row.NAMA_BARANG || row.nama || '',
                    merk: row.MERK || row.merk || '',
                    satuan_dasar: row.SATUAN_DASAR || row.satuan || 'PCS',
                    stok_minimum: Number(row.MIN_STOK || row.stok_minimum || 0),
                    kemasan: row.KEMASAN_BELI || row.kemasan || '',
                    isi_kemasan: Number(row.ISI_KEMASAN || row.isi || 0)
                })).filter(it => it.nama.trim().length > 0);

                if (!items.length) {
                    toast.error('Tidak ada baris barang yang valid (Nama barang wajib diisi).');
                    return;
                }

                setLoading(true);
                const res = await api.post('/gudang/barang/import_batch/', { items });
                toast.success(res.data.message || `Berhasil mengimpor ${res.data.count} barang.`);
                fetchBarang();
            } catch (err) {
                console.error('Import excel error', err);
                toast.error(err.response?.data?.error || 'Gagal membaca atau mengimpor file Excel.');
            } finally {
                setLoading(false);
                e.target.value = '';
            }
        };
        reader.readAsBinaryString(file);
    };

    const actionButtons = (
        <>
            <button
                type="button"
                className="gdg-btn-stripe secondary"
                onClick={handleDownloadTemplate}
                title="Unduh format spreadsheet untuk impor masal"
            >
                <Download size={14} strokeWidth={1.75} /> Unduh Template Excel
            </button>
            <label className="gdg-btn-stripe secondary" style={{ cursor: 'pointer', margin: 0 }}>
                <Upload size={14} strokeWidth={1.75} /> Import File Excel
                <input
                    type="file"
                    accept=".xlsx, .xls, .csv"
                    onChange={handleImportExcel}
                    style={{ display: 'none' }}
                />
            </label>
            <button
                type="button"
                className="gdg-btn-stripe secondary"
                onClick={fetchBarang}
                disabled={loading}
            >
                <RefreshCw size={14} strokeWidth={1.75} className={loading ? 'gdg-spin' : ''} /> Refresh
            </button>
            <button
                type="button"
                className="gdg-btn-stripe primary"
                onClick={handleOpenCreate}
            >
                <Plus size={14} strokeWidth={1.75} /> Tambah Barang
            </button>
        </>
    );

    return (
        <div className="gdg-dash-root">
            {heroActionsTarget
                ? createPortal(actionButtons, heroActionsTarget)
                : (
                    <div className="gdg-brg-fallback-actions">
                        {actionButtons}
                    </div>
                )}

            <section className="gdg-dash-section">
                {/* SEARCH & FILTER TOOLBAR */}
                <div className="gdg-brg-toolbar">
                    <div className="gdg-brg-toolbar-left">
                        <div className="gdg-dash-search">
                            <Search size={14} strokeWidth={1.75} className="gdg-dash-search-icon" />
                            <input
                                type="text"
                                placeholder="Cari kode material, nama barang, merk..."
                                value={searchQuery}
                                onChange={(e) => { setSearchQuery(e.target.value); setPage(1); }}
                            />
                        </div>

                        <div className="gdg-ks-select-wrap">
                            <select
                                value={selectedGolongan}
                                onChange={(e) => { setSelectedGolongan(e.target.value); setPage(1); }}
                                className="gdg-ks-select gdg-brg-select"
                            >
                                <option value="">Semua Golongan ({totalSemuaBarang})</option>
                                {golonganList.map((g) => (
                                    <option key={g.id} value={String(g.id)}>
                                        {g.kode} - {g.nama} {g.total_barang !== undefined ? `(${g.total_barang})` : ''}
                                    </option>
                                ))}
                            </select>
                            <ChevronDown size={14} strokeWidth={1.75} className="gdg-ks-select-chevron" />
                        </div>

                        <div className="gdg-ks-select-wrap">
                            <select
                                value={selectedStatusStok}
                                onChange={(e) => { setSelectedStatusStok(e.target.value); setPage(1); }}
                                className="gdg-ks-select gdg-brg-select"
                                aria-label="Filter status stok"
                            >
                                <option value="">Semua Status Stok</option>
                                <option value="habis_atau_minimum">Stok Habis / Di Bawah Minimum</option>
                                <option value="habis">Stok Habis (0)</option>
                                <option value="dibawah_minimum">Di Bawah / Batas Minimum</option>
                                <option value="aman">Stok Aman (Di Atas Buffer)</option>
                            </select>
                            <ChevronDown size={14} strokeWidth={1.75} className="gdg-ks-select-chevron" />
                        </div>

                        {(searchQuery || selectedGolongan || selectedStatusStok) && (
                            <button
                                type="button"
                                className="gdg-btn-stripe secondary"
                                onClick={() => {
                                    setSearchQuery('');
                                    setSelectedGolongan('');
                                    setSelectedStatusStok('');
                                    setPage(1);
                                }}
                                title="Reset pencarian dan filter"
                            >
                                <X size={14} strokeWidth={1.75} /> Reset
                            </button>
                        )}
                    </div>

                    <span className="gdg-brg-total-hint">
                        Total {totalCount.toLocaleString('id-ID')} barang aktif
                    </span>
                </div>

                {/* BARANG BORDERLESS TABLE */}
                <div className="gdg-table-wrap gdg-table-borderless">
                    <table className="gdg-table gdg-table-stripe">
                        <thead>
                            <tr>
                                <th>Kode</th>
                                <th>Nama Barang</th>
                                <th>Golongan</th>
                                <th>Satuan Dasar</th>
                                <th>Kemasan Pembelian</th>
                                <th>Merk</th>
                                <th style={{ textAlign: 'right' }}>Stok Fisik</th>
                                <th style={{ textAlign: 'right' }}>Min. Buffer</th>
                                <th style={{ textAlign: 'right' }}>Aksi</th>
                            </tr>
                        </thead>
                        <tbody>
                            {loading ? (
                                <tr>
                                    <td colSpan="9" className="gdg-table-empty">
                                        Memuat data barang...
                                    </td>
                                </tr>
                            ) : barangList.length === 0 ? (
                                <tr>
                                    <td colSpan="9" className="gdg-table-empty">
                                        Tidak ada barang yang cocok dengan pencarian atau filter.
                                    </td>
                                </tr>
                            ) : (
                                barangList.map((b) => {
                                    const isLowStock = Number(b.stok_saat_ini || 0) <= Number(b.stok_minimum || 0);
                                    return (
                                        <tr key={b.id}>
                                            <td className="gdg-code-cell">
                                                {b.kode}
                                            </td>
                                            <td>
                                                <div className="gdg-unit-name">{b.nama}</div>
                                                {b.legacy_id_brg && (
                                                    <div className="gdg-unit-by">
                                                        Ref ID Legacy: #{b.legacy_id_brg}
                                                    </div>
                                                )}
                                            </td>
                                            <td className="gdg-brg-golongan-cell">
                                                {b.golongan?.kode || '-'}
                                            </td>
                                            <td className="gdg-brg-unit-cell">
                                                {b.satuan_dasar?.kode || '-'}
                                            </td>
                                            <td className="gdg-cell-muted">
                                                {b.kemasan_list && b.kemasan_list.length > 0 ? (
                                                    b.kemasan_list.map((k, idx) => (
                                                        <span key={idx} className="gdg-brg-kemasan-item" title={`1 ${k.nama_kemasan} = ${k.isi_per_kemasan} ${b.satuan_dasar?.kode}`}>
                                                            {idx > 0 ? ', ' : ''}{k.nama_kemasan} ({Number(k.isi_per_kemasan)} {b.satuan_dasar?.kode})
                                                        </span>
                                                    ))
                                                ) : (
                                                    <span>1 {b.satuan_dasar?.kode}</span>
                                                )}
                                            </td>
                                            <td className="gdg-cell-muted">{b.merk || '—'}</td>
                                            <td className={`gdg-num-cell gdg-brg-stock${isLowStock ? ' is-low' : ''}`} style={{ textAlign: 'right' }}>
                                                {Number(b.stok_saat_ini || 0).toLocaleString('id-ID')} {b.satuan_dasar?.kode}
                                            </td>
                                            <td className="gdg-num-cell gdg-cell-muted" style={{ textAlign: 'right' }}>
                                                {Number(b.stok_minimum || 0).toLocaleString('id-ID')} {b.satuan_dasar?.kode}
                                            </td>
                                            <td style={{ textAlign: 'right' }}>
                                                <div className="gdg-brg-row-actions">
                                                    <button
                                                        type="button"
                                                        className="gdg-brg-icon-btn"
                                                        onClick={() => handleOpenDetail(b)}
                                                        title="Lihat Detail & Riwayat"
                                                        aria-label="Lihat Detail & Riwayat"
                                                    >
                                                        <Eye size={14} strokeWidth={1.75} />
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="gdg-brg-icon-btn"
                                                        onClick={() => handleOpenEdit(b)}
                                                        title="Edit Barang"
                                                        aria-label="Edit Barang"
                                                    >
                                                        <Pencil size={14} strokeWidth={1.75} />
                                                    </button>
                                                    {canDeleteBarang && (
                                                        <button
                                                            type="button"
                                                            className="gdg-brg-icon-btn danger"
                                                            onClick={() => handleOpenDelete(b)}
                                                            title="Hapus Barang"
                                                            aria-label="Hapus Barang"
                                                        >
                                                            <Trash2 size={14} strokeWidth={1.75} />
                                                        </button>
                                                    )}
                                                </div>
                                            </td>
                                        </tr>
                                    );
                                })
                            )}
                        </tbody>
                    </table>
                </div>

                {/* PAGINATION */}
                <SimplePagination
                    className="gdg-dash-pagination"
                    page={page}
                    pageSize={pageSize}
                    total={totalCount}
                    onPageChange={setPage}
                    onPageSizeChange={setPageSize}
                />
            </section>

            {/* MODAL FORM TAMBAH / EDIT BARANG */}
            {showModalForm && createPortal(
                <div className="gdg-modal-backdrop" onClick={() => setShowModalForm(false)}>
                    <div className="gdg-modal" onClick={(e) => e.stopPropagation()}>
                        <div className="gdg-modal-head">
                            <div className="gdg-modal-header-text">
                                <h3>{isEditMode ? 'Edit Master Barang' : 'Tambah Master Barang Baru'}</h3>
                                <p>
                                    {isEditMode
                                        ? `Perbarui spesifikasi & konversi kemasan [${formData.kode || ''}]`
                                        : 'Lengkapi spesifikasi barang, golongan, satuan dasar, dan konversi multi-kemasan.'}
                                </p>
                            </div>
                            <button
                                type="button"
                                className="gdg-brg-icon-btn"
                                onClick={() => setShowModalForm(false)}
                                title="Tutup Modal"
                                aria-label="Tutup Modal"
                            >
                                <X size={16} strokeWidth={1.75} />
                            </button>
                        </div>

                        <form onSubmit={handleSubmitForm}>
                            <div className="gdg-modal-body">
                                <div className="gdg-form-group">
                                    <label>Nama Barang *</label>
                                    <input
                                        type="text"
                                        placeholder="Contoh: KERTAS HVS A4 70GR"
                                        value={formData.nama}
                                        onChange={(e) => setFormData({ ...formData, nama: e.target.value })}
                                        required
                                    />
                                </div>

                                <div className="gdg-form-row">
                                    <div className="gdg-form-group">
                                        <label>Golongan Barang *</label>
                                        <select
                                            value={formData.golongan_id}
                                            onChange={(e) => setFormData({ ...formData, golongan_id: e.target.value })}
                                            required
                                        >
                                            <option value="">-- Pilih Golongan --</option>
                                            {golonganList.map((g) => (
                                                <option key={g.id} value={g.id}>
                                                    {g.kode} - {g.nama}
                                                </option>
                                            ))}
                                        </select>
                                    </div>

                                    <div className="gdg-form-group">
                                        <label>Merk / Brand</label>
                                        <input
                                            type="text"
                                            placeholder="Contoh: SIDU, KENKO, JOYKO"
                                            value={formData.merk}
                                            onChange={(e) => setFormData({ ...formData, merk: e.target.value })}
                                        />
                                    </div>
                                </div>

                                <div className="gdg-form-row">
                                    <div className="gdg-form-group">
                                        <div className="gdg-form-label-row">
                                            <label>Satuan Terkecil (Dasar) *</label>
                                            <button
                                                type="button"
                                                onClick={() => setShowAddSatuan(!showAddSatuan)}
                                                className="gdg-mini-link"
                                            >
                                                {showAddSatuan ? 'Tutup Form' : '+ Satuan Baru'}
                                            </button>
                                        </div>
                                        <select
                                            value={formData.satuan_dasar_id}
                                            onChange={(e) => setFormData({ ...formData, satuan_dasar_id: e.target.value })}
                                            required
                                        >
                                            <option value="">-- Pilih Satuan Dasar --</option>
                                            {satuanList.map((s) => (
                                                <option key={s.id} value={s.id}>
                                                    {s.kode} - {s.nama}
                                                </option>
                                            ))}
                                        </select>
                                    </div>

                                    <div className="gdg-form-group">
                                        <div className="gdg-form-label-row">
                                            <label>Batas Minimum (Buffer Stock)</label>
                                        </div>
                                        <div className="gdg-input-group">
                                            <input
                                                type="number"
                                                min="0"
                                                step="1"
                                                value={formData.stok_minimum}
                                                onChange={(e) => setFormData({ ...formData, stok_minimum: e.target.value })}
                                                placeholder="0"
                                            />
                                            <span className="gdg-input-suffix">{currentSatuanKode}</span>
                                        </div>
                                    </div>
                                </div>

                                {/* QUICK INLINE ADD SATUAN */}
                                {showAddSatuan && (
                                    <div className="gdg-quick-add-box">
                                        <div className="gdg-quick-add-title">
                                            Tambah Satuan Baku Baru ke Master Satuan:
                                        </div>
                                        <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                                            <input
                                                type="text"
                                                placeholder="Kode (contoh: TUBE)"
                                                value={newSatuanKode}
                                                onChange={(e) => setNewSatuanKode(e.target.value.toUpperCase())}
                                                className="gdg-inline-input"
                                                style={{ width: '130px', textTransform: 'uppercase' }}
                                            />
                                            <input
                                                type="text"
                                                placeholder="Nama Satuan (mis: Tube / Pasta)"
                                                value={newSatuanNama}
                                                onChange={(e) => setNewSatuanNama(e.target.value)}
                                                className="gdg-inline-input"
                                                style={{ flex: 1 }}
                                            />
                                            <button
                                                type="button"
                                                onClick={handleQuickAddSatuan}
                                                className="gdg-btn-stripe primary"
                                            >
                                                Simpan Satuan
                                            </button>
                                        </div>
                                    </div>
                                )}

                                {/* PACKAGING CONVERSIONS PANEL */}
                                <div className="gdg-conversion-panel">
                                    <div className="gdg-conversion-head">
                                        <div>
                                            <div className="gdg-conversion-head-title">
                                                Kemasan Pembelian & Faktor Konversi
                                            </div>
                                            <p className="gdg-conversion-head-desc">
                                                Digunakan saat faktur pembelian memakai satuan lebih besar. Contoh: 1 KARTON = 10 {currentSatuanKode}.
                                            </p>
                                        </div>
                                        <button
                                            type="button"
                                            className="gdg-btn-stripe secondary"
                                            style={{ height: '32px', minHeight: '32px', padding: '0 12px', fontSize: '12.5px', whiteSpace: 'nowrap' }}
                                            onClick={handleAddKemasanRow}
                                        >
                                            <Plus size={13} strokeWidth={1.75} /> Tambah Kemasan
                                        </button>
                                    </div>

                                    {formData.kemasan_list.length === 0 ? (
                                        <div className="gdg-conversion-empty">
                                            Belum ada konversi kemasan (opsional). Klik <strong>+ Tambah Kemasan</strong> jika barang ini biasa dibeli per Karton/Box/Pack.
                                        </div>
                                    ) : (
                                        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                                            {formData.kemasan_list.map((k, index) => (
                                                <div key={index} className="gdg-conversion-row">
                                                    <span style={{ fontSize: '0.8rem', fontWeight: 500, color: '#64748b', whiteSpace: 'nowrap' }}>
                                                        1 Kemasan:
                                                    </span>
                                                    <input
                                                        type="text"
                                                        placeholder="mis: BOX / KARTON"
                                                        value={k.nama_kemasan}
                                                        onChange={(e) => handleKemasanChange(index, 'nama_kemasan', e.target.value.toUpperCase())}
                                                        className="gdg-inline-input"
                                                        style={{ flex: 1, minWidth: '110px', textTransform: 'uppercase' }}
                                                    />
                                                    <span className="gdg-conversion-eq">=</span>
                                                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                                                        <input
                                                            type="number"
                                                            min="1"
                                                            step="1"
                                                            placeholder="Isi"
                                                            value={k.isi_per_kemasan}
                                                            onChange={(e) => handleKemasanChange(index, 'isi_per_kemasan', e.target.value)}
                                                            className="gdg-inline-input"
                                                            style={{ width: '75px', textAlign: 'center' }}
                                                        />
                                                        <span className="gdg-satuan-badge" style={{ fontSize: '0.78rem', whiteSpace: 'nowrap' }}>
                                                            {currentSatuanKode}
                                                        </span>
                                                    </div>
                                                    <button
                                                        type="button"
                                                        className="gdg-brg-icon-btn danger"
                                                        onClick={() => handleRemoveKemasanRow(index)}
                                                        title="Hapus kemasan"
                                                        aria-label="Hapus kemasan"
                                                    >
                                                        <X size={14} strokeWidth={1.75} />
                                                    </button>
                                                </div>
                                            ))}
                                        </div>
                                    )}
                                </div>
                            </div>

                            <div className="gdg-modal-foot">
                                <button
                                    type="button"
                                    className="gdg-btn-stripe secondary"
                                    style={{ padding: '0 16px' }}
                                    onClick={() => setShowModalForm(false)}
                                    disabled={saving}
                                >
                                    Batal
                                </button>
                                <button
                                    type="submit"
                                    className="gdg-btn-stripe primary"
                                    style={{ padding: '0 16px' }}
                                    disabled={saving}
                                >
                                    {saving ? (
                                        <>
                                            <RefreshCw size={14} strokeWidth={1.75} className="gdg-spin" />
                                            <span>Menyimpan...</span>
                                        </>
                                    ) : (
                                        <>
                                            <Check size={14} strokeWidth={1.75} />
                                            <span>{isEditMode ? 'Simpan Perubahan' : 'Simpan Barang'}</span>
                                        </>
                                    )}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* MODAL DETAIL BARANG */}
            {showDetailModal && selectedBarang && createPortal(
                <div className="gdg-modal-backdrop" onClick={() => setShowDetailModal(false)}>
                    <div className="gdg-modal" onClick={(e) => e.stopPropagation()}>
                        <div className="gdg-modal-head">
                            <div>
                                <h3 style={{ fontSize: '1.2rem' }}>{selectedBarang.nama}</h3>
                                <p style={{ color: '#38bdf8', fontFamily: 'monospace', margin: '4px 0 0 0' }}>
                                    Kode: {selectedBarang.kode} {selectedBarang.legacy_id_brg && `(Legacy ID: #${selectedBarang.legacy_id_brg})`}
                                </p>
                            </div>
                            <button className="gdg-btn soft" style={{ padding: '6px' }} onClick={() => setShowDetailModal(false)}>
                                <X size={16} />
                            </button>
                        </div>

                        <div className="gdg-modal-body">
                            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '16px' }}>
                                <div>
                                    <span className="gdg-detail-label">Golongan</span>
                                    <div className="gdg-detail-val">
                                        {selectedBarang.golongan?.kode} - {selectedBarang.golongan?.nama}
                                    </div>
                                </div>
                                <div>
                                    <span className="gdg-detail-label">Merk / Brand</span>
                                    <div className="gdg-detail-val">
                                        {selectedBarang.merk || '-'}
                                    </div>
                                </div>
                                <div>
                                    <span className="gdg-detail-label">Satuan Dasar</span>
                                    <div className="gdg-satuan-badge" style={{ marginTop: '2px' }}>
                                        {selectedBarang.satuan_dasar?.kode} ({selectedBarang.satuan_dasar?.nama})
                                    </div>
                                </div>
                                <div>
                                    <span className="gdg-detail-label">Batas Stok Minimum</span>
                                    <div className="gdg-detail-val">
                                        {selectedBarang.stok_minimum} {selectedBarang.satuan_dasar?.kode}
                                    </div>
                                </div>
                                <div>
                                    <span className="gdg-detail-label">Stok Fisik Tersedia</span>
                                    <div style={{ fontWeight: 700, fontSize: '1.2rem', color: selectedBarang.stok_saat_ini > 0 ? '#34d399' : '#f43f5e', marginTop: '2px' }}>
                                        {selectedBarang.stok_saat_ini} {selectedBarang.satuan_dasar?.kode}
                                    </div>
                                </div>
                                <div>
                                    <span className="gdg-detail-label">Nilai Rata-rata Unit</span>
                                    <div className="gdg-detail-val">
                                        Rp {Number(selectedBarang.nilai_rata_rata || 0).toLocaleString('id-ID')} / {selectedBarang.satuan_dasar?.kode}
                                    </div>
                                </div>
                            </div>

                            <div className="gdg-detail-divider">
                                <span className="gdg-detail-section-title">
                                    Daftar Kemasan Beli yang Terdaftar
                                </span>
                                {selectedBarang.kemasan_list && selectedBarang.kemasan_list.length > 0 ? (
                                    <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '10px' }}>
                                        {selectedBarang.kemasan_list.map((k, i) => (
                                            <div key={i} className="gdg-detail-box">
                                                <strong>{k.nama_kemasan}</strong>
                                                <span className="gdg-code-cell">1 {k.nama_kemasan} = {Number(k.isi_per_kemasan)} {selectedBarang.satuan_dasar?.kode}</span>
                                            </div>
                                        ))}
                                    </div>
                                ) : (
                                    <p className="gdg-cell-muted" style={{ marginTop: '6px' }}>
                                        Belum ada variasi kemasan. Default: 1 {selectedBarang.satuan_dasar?.kode}.
                                    </p>
                                )}
                            </div>
                        </div>

                        <div className="gdg-modal-foot">
                            <button
                                type="button"
                                className="gdg-btn primary"
                                onClick={() => {
                                    setShowDetailModal(false);
                                    navigate(`/gudang/kartu-stok?barang=${selectedBarang.id}`);
                                }}
                            >
                                Buka Kartu Stok & Riwayat →
                            </button>
                        </div>
                    </div>
                </div>,
                document.body
            )}

            {/* MODAL KONFIRMASI HAPUS BARANG */}
            {showDeleteModal && barangToDelete && createPortal(
                <div className="gdg-modal-backdrop" onClick={() => !deleting && setShowDeleteModal(false)}>
                    <div className="gdg-modal" style={{ maxWidth: '480px' }} onClick={(e) => e.stopPropagation()}>
                        <div className="gdg-modal-head">
                            <div className="gdg-modal-header-content">
                                <div
                                    className="gdg-modal-header-icon"
                                    style={{
                                        background: 'rgba(244, 63, 94, 0.15)',
                                        color: '#e11d48'
                                    }}
                                >
                                    <AlertTriangle size={20} />
                                </div>
                                <div className="gdg-modal-header-text">
                                    <h3>Hapus Master Barang?</h3>
                                    <p>Kode: {barangToDelete.kode}</p>
                                </div>
                            </div>
                            <button
                                type="button"
                                className="gdg-btn soft"
                                style={{ width: '32px', height: '32px', padding: 0, justifyContent: 'center' }}
                                onClick={() => !deleting && setShowDeleteModal(false)}
                                disabled={deleting}
                            >
                                <X size={16} />
                            </button>
                        </div>

                        <div className="gdg-modal-body" style={{ padding: '20px 24px' }}>
                            <p style={{ margin: 0, fontSize: '0.92rem', lineHeight: '1.6' }}>
                                Apakah Anda yakin ingin menghapus barang{' '}
                                <strong>[{barangToDelete.kode}] {barangToDelete.nama}</strong> dari katalog master?
                            </p>

                            {Number(barangToDelete.stok_saat_ini || 0) > 0 && (
                                <div
                                    style={{
                                        marginTop: '12px',
                                        padding: '10px 14px',
                                        borderRadius: '8px',
                                        background: 'rgba(244, 63, 94, 0.08)',
                                        border: '1px solid rgba(244, 63, 94, 0.3)',
                                        fontSize: '0.84rem',
                                        color: '#e11d48'
                                    }}
                                >
                                    <strong>Perhatian:</strong> Barang ini masih memiliki stok tercatat sebesar{' '}
                                    <strong>{Number(barangToDelete.stok_saat_ini || 0).toLocaleString('id-ID')} {barangToDelete.satuan_dasar?.kode}</strong>.{' '}
                                    Menghapus barang ini akan ikut menghapus saldo stok awal tersebut.
                                </div>
                            )}

                            <div
                                style={{
                                    marginTop: '12px',
                                    padding: '10px 14px',
                                    borderRadius: '8px',
                                    background: 'rgba(245, 158, 11, 0.08)',
                                    border: '1px solid rgba(245, 158, 11, 0.25)',
                                    fontSize: '0.84rem',
                                    color: '#b45309'
                                }}
                            >
                                Catatan: Barang yang sudah tercatat pada transaksi operasional (PO, Penerimaan, Permintaan, atau Pengeluaran Unit) otomatis dilindungi dan tidak dapat dihapus.
                            </div>
                        </div>

                        <div className="gdg-modal-foot">
                            <button
                                type="button"
                                className="gdg-btn soft"
                                onClick={() => setShowDeleteModal(false)}
                                disabled={deleting}
                            >
                                Batal
                            </button>
                            <button
                                type="button"
                                className="gdg-btn danger"
                                onClick={handleConfirmDelete}
                                disabled={deleting}
                            >
                                <Trash2 size={15} />
                                {deleting ? 'Menghapus...' : 'Ya, Hapus Barang'}
                            </button>
                        </div>
                    </div>
                </div>,
                document.body
            )}
        </div>
    );
}

