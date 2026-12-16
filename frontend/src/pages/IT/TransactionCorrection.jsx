import React, { useEffect, useMemo, useState } from 'react';
import {
    AlertTriangle, ArrowRightLeft, Bed, Calendar, CheckSquare, Edit,
    FileText, Lock, Microscope, Pill, Search, ShieldAlert, Square,
    Stethoscope, Syringe, TestTube, Trash, Unlock, Wrench, X, Zap
} from 'lucide-react';
import api from '../../api/axiosConfig';
import { useToast } from '../../context/ToastContext';
import './ITCenter.css';

const formatRupiah = (number) => (
    new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR' }).format(Number(number || 0))
);

const formatDate = (dateString) => {
    if (!dateString) return '-';
    return new Date(dateString).toLocaleString('id-ID', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
    });
};

const formatDateShort = (ymd) => {
    if (!ymd) return '-';
    const parts = ymd.split('-');
    if (parts.length !== 3) return ymd;
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Ags', 'Sep', 'Okt', 'Nov', 'Des'];
    const mIdx = parseInt(parts[1], 10) - 1;
    return `${parts[2]} ${months[mIdx] || parts[1]} ${parts[0]}`;
};

const getYmd = (dateStr) => (dateStr ? String(dateStr).slice(0, 10) : '');
const toDatetimeInput = (dateStr) => (dateStr ? String(dateStr).split('.')[0].replace(' ', 'T').slice(0, 19) : '');
const itemKey = (table, itemNo) => `${table}::${itemNo}`;

export default function TransactionCorrection() {
    const toast = useToast();
    const [searchQuery, setSearchQuery] = useState('');
    const [searchResults, setSearchResults] = useState([]);
    const [isSearching, setIsSearching] = useState(false);

    const [noKunj, setNoKunj] = useState(null);
    const [patientData, setPatientData] = useState(null);
    const [isLoadingDetail, setIsLoadingDetail] = useState(false);
    const [dateFilter, setDateFilter] = useState('ALL');
    const [selectedMap, setSelectedMap] = useState({});
    const [lastMovedTarget, setLastMovedTarget] = useState(null);

    // Modals state
    const [isDateModalOpen, setIsDateModalOpen] = useState(false);
    const [dateForm, setDateForm] = useState({ table: '', item_no: '', new_date: '' });

    const [isMoveModalOpen, setIsMoveModalOpen] = useState(false);
    const [moveItemsList, setMoveItemsList] = useState([]); // [{ table, item_no, label, amount, tgl }]
    const [targetKunjInput, setTargetKunjInput] = useState('');
    const [targetPreview, setTargetPreview] = useState(null);
    const [targetPreviewError, setTargetPreviewError] = useState('');
    const [isLoadingPreview, setIsLoadingPreview] = useState(false);
    const [isMoving, setIsMoving] = useState(false);

    const [isQtyModalOpen, setIsQtyModalOpen] = useState(false);
    const [qtyForm, setQtyForm] = useState({ table: '', item_no: '', name: '', new_qty: 1 });

    const handleSearch = async (e) => {
        e.preventDefault();
        if (!searchQuery.trim()) return;
        setIsSearching(true);
        try {
            const res = await api.get(`/it/transaction-correction/search/?q=${encodeURIComponent(searchQuery.trim())}`);
            setSearchResults(res.data);
            if (res.data.length === 1) {
                loadDetail(res.data[0].no);
            }
        } catch (err) {
            toast.error('Gagal mencari data');
        } finally {
            setIsSearching(false);
        }
    };

    const loadDetail = async (no, keepMovedTarget = false) => {
        setIsLoadingDetail(true);
        try {
            const res = await api.get(`/it/transaction-correction/detail/?no_kunj=${encodeURIComponent(no)}`);
            setPatientData(res.data);
            setNoKunj(no);
            setSearchResults([]);
            setSelectedMap({});
            setDateFilter('ALL');
            if (!keepMovedTarget) setLastMovedTarget(null);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal memuat detail kunjungan');
        } finally {
            setIsLoadingDetail(false);
        }
    };

    // Debounced preview lookup for Move Modal target visit
    useEffect(() => {
        if (!isMoveModalOpen) return undefined;
        const trimmed = targetKunjInput.trim();
        if (trimmed.length < 6) {
            setTargetPreview(null);
            setTargetPreviewError('');
            return undefined;
        }
        const timer = setTimeout(async () => {
            setIsLoadingPreview(true);
            setTargetPreviewError('');
            try {
                const res = await api.get(`/it/transaction-correction/preview/?no_kunj=${encodeURIComponent(trimmed)}`);
                setTargetPreview(res.data);
            } catch (err) {
                setTargetPreview(null);
                setTargetPreviewError(err.response?.data?.error || 'Kunjungan tujuan tidak ditemukan');
            } finally {
                setIsLoadingPreview(false);
            }
        }, 350);
        return () => clearTimeout(timer);
    }, [targetKunjInput, isMoveModalOpen]);

    // Flatten all movable items for date counts & batch selection
    const allMovableItems = useMemo(() => {
        if (!patientData) return [];
        const items = [];
        const pushList = (arr, table, getLabel, getNo = (r) => r.no) => {
            (arr || []).forEach((r) => {
                items.push({
                    table,
                    item_no: getNo(r),
                    label: getLabel(r),
                    amount: Number(r.total || 0),
                    tgl: r.tgl || '',
                    ymd: getYmd(r.tgl),
                });
            });
        };
        pushList(patientData.jasa, 'jasa', (r) => r.uraian || r.id_jasa);
        pushList(patientData.tindakan, 'tindakan', (r) => r.uraian || r.id_tindakan);
        (patientData.farmasi || []).forEach((fh) => {
            const emb = (fh.items || []).reduce((acc, it) => acc + Number(it.embalace || 0), 0);
            items.push({
                table: 'farmasi',
                item_no: fh.no_resep,
                label: `Resep ${fh.no_resep} (${(fh.items || []).length} obat)`,
                amount: Number(fh.total || 0) + emb,
                tgl: fh.tgl || '',
                ymd: getYmd(fh.tgl),
            });
        });
        pushList(patientData.farmasi_lain, 'farmasi_item', (r) => `${r.nama_barang || r.id_brg} (${r.nama_ruang || 'OK/Unit'})`);
        pushList(patientData.adm, 'adm', (r) => r.uraian || r.kode);
        pushList(patientData.bhp, 'bhp', (r) => r.uraian || r.id_bhp);
        pushList(patientData.lab, 'lab', (r) => `Order Lab ${r.no_lab}`, (r) => r.no_lab);
        pushList(patientData.rad, 'rad', (r) => `Order Rad ${r.no_rad}`, (r) => r.no_rad);
        pushList(patientData.kamar, 'kamar', (r) => r.kelas || 'Biaya Kamar');
        pushList(patientData.alat, 'alat', (r) => r.uraian || 'Alat Medis');
        pushList(patientData.lainnya, 'lainnya', (r) => r.uraian || 'Lain-lain');
        return items;
    }, [patientData]);

    const dateGroups = useMemo(() => {
        const counts = {};
        allMovableItems.forEach((it) => {
            if (!it.ymd) return;
            counts[it.ymd] = (counts[it.ymd] || 0) + 1;
        });
        return Object.entries(counts).sort((a, b) => a[0].localeCompare(b[0]));
    }, [allMovableItems]);

    const visibleMovableItems = useMemo(() => (
        dateFilter === 'ALL'
            ? allMovableItems
            : allMovableItems.filter((it) => it.ymd === dateFilter)
    ), [allMovableItems, dateFilter]);

    const selectedList = useMemo(() => Object.values(selectedMap), [selectedMap]);
    const selectedTotal = useMemo(
        () => selectedList.reduce((acc, it) => acc + Number(it.amount || 0), 0),
        [selectedList],
    );

    const toggleItemSelect = (item) => {
        const key = itemKey(item.table, item.item_no);
        setSelectedMap((prev) => {
            const next = { ...prev };
            if (next[key]) delete next[key];
            else next[key] = item;
            return next;
        });
    };

    const selectAllVisible = () => {
        const next = { ...selectedMap };
        visibleMovableItems.forEach((it) => {
            next[itemKey(it.table, it.item_no)] = it;
        });
        setSelectedMap(next);
    };

    const openMoveModal = (items) => {
        setMoveItemsList(items);
        setTargetKunjInput('');
        setTargetPreview(null);
        setTargetPreviewError('');
        setIsMoveModalOpen(true);
    };

    const filterByDate = (rows) => {
        if (!rows) return [];
        if (dateFilter === 'ALL') return rows;
        return rows.filter((r) => getYmd(r.tgl) === dateFilter);
    };

    const handleUpdateDate = async (e) => {
        e.preventDefault();
        if (!window.confirm(`Yakin mengubah tanggal item ${dateForm.item_no}?`)) return;
        try {
            const res = await api.post('/it/transaction-correction/update-date/', {
                ...dateForm,
                no_kunj: noKunj,
            });
            toast.success(res.data.message);
            setIsDateModalOpen(false);
            loadDetail(noKunj);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal mengubah tanggal');
        }
    };

    const handleUpdateQty = async (e) => {
        e.preventDefault();
        if (!window.confirm(`Yakin mengubah Qty untuk ${qtyForm.name || qtyForm.item_no} menjadi ${qtyForm.new_qty}?`)) return;
        try {
            const res = await api.post('/it/transaction-correction/update-qty/', {
                ...qtyForm,
                no_kunj: noKunj,
            });
            toast.success(res.data.message);
            setIsQtyModalOpen(false);
            loadDetail(noKunj);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal mengubah qty');
        }
    };

    const handleBatchSync = async () => {
        if (!patientData?.pasien?.tgl_masuk) return;
        const targetDate = patientData.pasien.tgl_masuk.split('.')[0];
        const targetYMD = targetDate.split('T')[0].slice(0, 10);

        const items = allMovableItems
            .filter((it) => it.ymd && it.ymd !== targetYMD && it.table !== 'kamar')
            .map((it) => ({ table: it.table, item_no: it.item_no }));

        if (items.length === 0) {
            toast.info('Semua tanggal item sudah sesuai dengan tanggal masuk.');
            return;
        }
        if (!window.confirm(`Yakin menyamakan tanggal ${items.length} item ke ${targetDate}?`)) return;

        try {
            const res = await api.post('/it/transaction-correction/batch-sync-date/', {
                no_kunj: noKunj,
                target_date: targetDate,
                items,
            });
            toast.success(res.data.message);
            loadDetail(noKunj);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal sinkronisasi tanggal');
        }
    };

    const handleExecuteMove = async (e) => {
        e.preventDefault();
        const dest = targetKunjInput.trim();
        if (!dest || moveItemsList.length === 0) return;
        if (dest === String(noKunj)) {
            toast.error('Kunjungan asal dan tujuan tidak boleh sama');
            return;
        }
        const rmMismatch = targetPreview && targetPreview.noreg !== patientData?.pasien?.noreg;
        const confirmMsg = rmMismatch
            ? `PERHATIAN: No. RM tujuan (${targetPreview.noreg} - ${targetPreview.nama}) BERBEDA dengan kunjungan asal (${patientData?.pasien?.noreg})!\n\nYakin memindahkan ${moveItemsList.length} item ke ${dest}?`
            : `Yakin memindahkan ${moveItemsList.length} item billing ke kunjungan ${dest}?`;
        if (!window.confirm(confirmMsg)) return;

        setIsMoving(true);
        try {
            const res = await api.post('/it/transaction-correction/move-item/', {
                old_kunj: noKunj,
                target_kunj: dest,
                items: moveItemsList.map((it) => ({ table: it.table, item_no: it.item_no })),
            });
            toast.success(res.data.message);
            setIsMoveModalOpen(false);
            setLastMovedTarget(dest);
            await loadDetail(noKunj, true);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal memindahkan billing');
        } finally {
            setIsMoving(false);
        }
    };

    const handleToggleLock = async (currentStatus) => {
        const newStatus = currentStatus === 1 ? 0 : 1;
        const statusText = newStatus === 1 ? 'Kunci (Tutup)' : 'Buka Kunci';
        if (!window.confirm(`Yakin ingin ${statusText} billing ini?`)) return;

        try {
            const res = await api.post('/it/transaction-correction/toggle-lock/', {
                no_kunj: noKunj,
                new_status: newStatus,
            });
            toast.success(res.data.message);
            loadDetail(noKunj);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal mengubah status lock');
        }
    };

    const handleDeleteItem = async (table, itemNo) => {
        if (!window.confirm(`HAPUS ITEM: Yakin menghapus ${itemNo} secara permanen? Aksi ini akan mengubah subtotal billing.`)) return;
        try {
            const res = await api.post('/it/transaction-correction/delete-item/', {
                table,
                item_no: itemNo,
                no_kunj: noKunj,
            });
            toast.success(res.data.message);
            loadDetail(noKunj);
        } catch (err) {
            toast.error(err.response?.data?.error || 'Gagal menghapus item');
        }
    };

    const renderTable = (headers, rows, renderRow, emptyMessage) => {
        if (!rows || rows.length === 0) {
            return <div className="tc-empty-box">{emptyMessage}</div>;
        }
        return (
            <div className="tc-table-wrapper">
                <table className="tc-table">
                    <thead>
                        <tr>
                            {headers.map((h, i) => <th key={i}>{h}</th>)}
                        </tr>
                    </thead>
                    <tbody>
                        {rows.map((row, i) => renderRow(row, i))}
                    </tbody>
                </table>
            </div>
        );
    };

    const renderRowCheckbox = (table, rowNo, label, amount, tgl) => {
        const key = itemKey(table, rowNo);
        const checked = Boolean(selectedMap[key]);
        return (
            <input
                type="checkbox"
                checked={checked}
                onChange={() => toggleItemSelect({ table, item_no: rowNo, label, amount, tgl, ymd: getYmd(tgl) })}
                title="Pilih untuk pindah massal"
                style={{ width: '16px', height: '16px', cursor: 'pointer', accentColor: '#4f46e5' }}
            />
        );
    };

    const renderStandardActions = ({ table, rowNo, label, amount, tgl, name, qty, allowQty = false, allowDelete = true, dateEditable = true }) => (
        <div style={{ display: 'flex', gap: '6px', flexWrap: 'nowrap' }}>
            <button
                type="button"
                className="tc-action-btn move"
                onClick={() => openMoveModal([{ table, item_no: rowNo, label, amount, tgl, ymd: getYmd(tgl) }])}
                title="Pindah ke kunjungan lain"
            >
                <ArrowRightLeft size={13} /> Pindah
            </button>
            {dateEditable && (
                <button
                    type="button"
                    className="tc-action-btn edit"
                    onClick={() => {
                        setDateForm({ table, item_no: rowNo, new_date: toDatetimeInput(tgl) });
                        setIsDateModalOpen(true);
                    }}
                    title="Ubah Tanggal"
                >
                    <Calendar size={13} />
                </button>
            )}
            {allowQty && (
                <button
                    type="button"
                    className="tc-action-btn edit"
                    onClick={() => {
                        setQtyForm({ table, item_no: rowNo, new_qty: qty, name: name || label });
                        setIsQtyModalOpen(true);
                    }}
                    title="Ubah Qty"
                >
                    <Edit size={13} />
                </button>
            )}
            {allowDelete && (
                <button
                    type="button"
                    className="tc-action-btn delete"
                    onClick={() => handleDeleteItem(table, rowNo)}
                    title="Hapus"
                >
                    <Trash size={13} />
                </button>
            )}
        </div>
    );

    const totalBillingSum = useMemo(() => {
        const p = patientData?.pasien;
        if (!p) return 0;
        return ['adm', 'jasa', 'farmasi', 'tindakan', 'bhp', 'fisio', 'lab', 'lab_pa', 'rad', 'kamar', 'alat', 'lainnya', 'ambulan']
            .reduce((acc, k) => acc + Number(p[k] || 0), 0);
    }, [patientData]);

    const moveModalTotal = useMemo(
        () => moveItemsList.reduce((acc, it) => acc + Number(it.amount || 0), 0),
        [moveItemsList],
    );

    const pillKeys = ['adm', 'jasa', 'farmasi', 'tindakan', 'bhp', 'fisio', 'lab', 'rad', 'kamar', 'alat', 'lainnya'];

    return (
        <div className="pc-page it-page" style={{ paddingBottom: '80px' }}>
            <section className="pc-hero" style={{ marginBottom: '24px' }}>
                <div className="pc-hero-main">
                    <div>
                        <div className="pc-eyebrow">
                            <Wrench size={15} /> Utilitas IT & SIMRS
                        </div>
                        <h1 className="pc-title">Koreksi Data Transaksi</h1>
                        <p className="pc-subtitle">
                            Koreksi tanggal, ubah qty, dan pindahkan item billing antar kunjungan (Jasa, Tindakan, Farmasi, BHP, Adm, Lab, Rad, Kamar, Alat, Lainnya) langsung ke database legacy rssams.
                        </p>
                    </div>
                </div>
            </section>

            {/* Search Section */}
            <div className="pc-section-card" style={{ padding: '24px', marginBottom: '24px' }}>
                <form onSubmit={handleSearch} style={{ display: 'flex', gap: '12px' }}>
                    <div style={{ flex: 1, position: 'relative' }}>
                        <Search size={18} style={{ position: 'absolute', left: '12px', top: '11px', color: '#94a3b8' }} />
                        <input
                            type="text"
                            className="pc-input"
                            style={{ paddingLeft: '38px', height: '40px' }}
                            placeholder="Masukkan No. Kunjungan, No. RM, atau Nama Pasien"
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                        />
                    </div>
                    <button type="submit" className="pc-btn-primary" style={{ height: '40px' }} disabled={isSearching}>
                        {isSearching ? 'Mencari...' : 'Cari Data'}
                    </button>
                </form>

                {searchResults.length > 0 && (
                    <div style={{ marginTop: '16px', border: '1px solid #cbd5e1', borderRadius: '10px', overflow: 'hidden' }}>
                        {searchResults.map((res) => (
                            <div
                                key={res.no}
                                className="tc-search-row"
                                style={{ padding: '12px 16px', borderBottom: '1px solid #e2e8f0', cursor: 'pointer' }}
                                onClick={() => loadDetail(res.no)}
                            >
                                <div style={{ fontWeight: 600 }}>{res.no} - {res.nama}</div>
                                <div className="tc-muted" style={{ fontSize: '12px' }}>RM: {res.noreg} | Masuk: {formatDate(res.tgl_masuk)}</div>
                            </div>
                        ))}
                    </div>
                )}
            </div>

            {isLoadingDetail && <div className="tc-muted" style={{ padding: '40px', textAlign: 'center' }}>Memuat detail kunjungan...</div>}

            {patientData?.pasien && (
                <>
                    {/* Patient Header */}
                    <div className="pc-section-card" style={{ padding: '24px', marginBottom: '20px' }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '16px', marginBottom: '20px' }}>
                            <div>
                                <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap', marginBottom: '4px' }}>
                                    <h2 className="tc-patient-title" style={{ fontSize: '20px', fontWeight: 700, margin: 0 }}>
                                        {patientData.pasien.nama}
                                    </h2>
                                    <span style={{ padding: '2px 8px', background: '#4f46e5', color: '#fff', borderRadius: '12px', fontSize: '12px', fontWeight: 600 }}>
                                        RM: {patientData.pasien.noreg}
                                    </span>
                                    {patientData.pasien.cek === 1 ? (
                                        <span style={{ padding: '2px 8px', background: '#fee2e2', color: '#b91c1c', borderRadius: '12px', fontSize: '12px', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: '4px' }} title="Kasir sudah tutup transaksi ini">
                                            <Lock size={12} /> Terkunci
                                        </span>
                                    ) : (
                                        <span style={{ padding: '2px 8px', background: '#dcfce7', color: '#15803d', borderRadius: '12px', fontSize: '12px', fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: '4px' }}>
                                            <Unlock size={12} /> Terbuka
                                        </span>
                                    )}
                                </div>
                                <div className="tc-patient-sub" style={{ fontSize: '13.5px', display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
                                    <span><strong>No. Kunj:</strong> {patientData.pasien.no}</span>
                                    <span><strong>SEP:</strong> {patientData.pasien.no_sep || '-'}</span>
                                    <span><strong>Penjamin:</strong> {patientData.pasien.pembiayaan}</span>
                                </div>
                            </div>
                            <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                                {lastMovedTarget && (
                                    <button
                                        type="button"
                                        className="pc-btn-sm b"
                                        onClick={() => loadDetail(lastMovedTarget)}
                                        title="Lihat billing kunjungan tujuan"
                                    >
                                        <ArrowRightLeft size={14} /> Buka Kunj. {lastMovedTarget}
                                    </button>
                                )}
                                <button type="button" className="pc-btn-secondary" onClick={() => handleToggleLock(patientData.pasien.cek)}>
                                    {patientData.pasien.cek === 1 ? <Unlock size={14} /> : <Lock size={14} />}
                                    {patientData.pasien.cek === 1 ? 'Buka Kunci' : 'Tutup Kunci'}
                                </button>
                                <button type="button" className="pc-btn-primary" style={{ background: '#0284c7', borderColor: '#0284c7' }} onClick={handleBatchSync}>
                                    <Zap size={14} /> Sync ke Tgl Masuk
                                </button>
                            </div>
                        </div>

                        <div className="tc-patient-meta-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '16px', padding: '14px 16px', borderRadius: '10px', border: '1px solid #e2e8f0' }}>
                            <div><div className="tc-muted" style={{ fontSize: '12px' }}>Tgl Masuk</div><div style={{ fontWeight: 600 }}>{formatDate(patientData.pasien.tgl_masuk)}</div></div>
                            <div><div className="tc-muted" style={{ fontSize: '12px' }}>Tgl Keluar</div><div style={{ fontWeight: 600 }}>{formatDate(patientData.pasien.tgl_keluar)}</div></div>
                            <div><div className="tc-muted" style={{ fontSize: '12px' }}>Kelas</div><div style={{ fontWeight: 600 }}>{patientData.pasien.kelas_nama || '-'}</div></div>
                            <div><div className="tc-muted" style={{ fontSize: '12px' }}>DPJP</div><div style={{ fontWeight: 600 }}>{patientData.pasien.dpjp || '-'}</div></div>
                        </div>

                        {/* Summary Bar */}
                        <div style={{ marginTop: '16px', display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                            {pillKeys.map((k) => (
                                Number(patientData.pasien[k] || 0) > 0 || ['adm', 'jasa', 'farmasi', 'tindakan', 'bhp', 'lab', 'rad', 'kamar'].includes(k)
                            ) && (
                                <div key={k} className="tc-summary-pill">
                                    <span className="label">{k}:</span>
                                    <span className="val">{formatRupiah(patientData.pasien[k] || 0)}</span>
                                </div>
                            ))}
                            <div className="tc-summary-pill total">
                                <span className="label">TOTAL BILLING:</span>
                                <span className="val">{formatRupiah(totalBillingSum)}</span>
                            </div>
                            <div className="tc-summary-pill">
                                <span className="label">JMLBYR:</span>
                                <span className="val">{formatRupiah(patientData.pasien.jmlbyr || 0)}</span>
                            </div>
                        </div>

                        {/* Date Filter & Quick Select Bar */}
                        {dateGroups.length > 0 && (
                            <div className="tc-date-filter-bar">
                                <div className="tc-date-pills">
                                    <span className="tc-muted" style={{ fontSize: '12px', fontWeight: 600, marginRight: '4px' }}>Filter Tgl Item:</span>
                                    <button
                                        type="button"
                                        className={`tc-date-pill ${dateFilter === 'ALL' ? 'active' : ''}`}
                                        onClick={() => setDateFilter('ALL')}
                                    >
                                        Semua ({allMovableItems.length})
                                    </button>
                                    {dateGroups.map(([ymd, cnt]) => (
                                        <button
                                            key={ymd}
                                            type="button"
                                            className={`tc-date-pill ${dateFilter === ymd ? 'active' : ''}`}
                                            onClick={() => setDateFilter(ymd)}
                                        >
                                            {formatDateShort(ymd)} ({cnt})
                                        </button>
                                    ))}
                                </div>
                                {visibleMovableItems.length > 0 && (
                                    <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                                        <button type="button" className="pc-btn-sm n" onClick={selectAllVisible}>
                                            <CheckSquare size={13} /> Pilih Tampil ({visibleMovableItems.length})
                                        </button>
                                        {dateFilter !== 'ALL' && (
                                            <button type="button" className="pc-btn-sm p" onClick={() => openMoveModal(visibleMovableItems)}>
                                                <ArrowRightLeft size={13} /> Pindah Semua Tgl {formatDateShort(dateFilter)} ({visibleMovableItems.length})
                                            </button>
                                        )}
                                    </div>
                                )}
                            </div>
                        )}
                    </div>

                    {/* Sticky Batch Action Bar when items selected */}
                    {selectedList.length > 0 && (
                        <div className="tc-batch-bar">
                            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                                <CheckSquare size={18} />
                                <span style={{ fontWeight: 700, fontSize: '13.5px' }}>
                                    {selectedList.length} item dipilih • Total {formatRupiah(selectedTotal)}
                                </span>
                            </div>
                            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                                <button
                                    type="button"
                                    className="pc-btn-sm n"
                                    onClick={() => setSelectedMap({})}
                                >
                                    <X size={13} /> Bersihkan
                                </button>
                                <button
                                    type="button"
                                    className="pc-btn-sm"
                                    style={{ background: '#f97316', borderColor: '#ea580c', color: '#fff' }}
                                    onClick={() => openMoveModal(selectedList)}
                                >
                                    <ArrowRightLeft size={13} /> Pindah ke Kunjungan Lain ({selectedList.length})
                                </button>
                            </div>
                        </div>
                    )}

                    {/* Section: Biaya Jasa */}
                    <div className="pc-section-card" style={{ padding: '24px', marginBottom: '24px' }}>
                        <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                            <Stethoscope size={18} color="#0284c7" /> Biaya Jasa
                        </h3>
                        {renderTable(
                            ['', 'Tanggal', 'Kode / ID', 'Uraian Jasa', 'Petugas', 'Tarif', 'Qty', 'Total', 'Aksi'],
                            filterByDate(patientData.jasa),
                            (row, i) => (
                                <tr key={row.no || i}>
                                    <td style={{ width: '32px' }}>{renderRowCheckbox('jasa', row.no, row.uraian || row.id_jasa, row.total, row.tgl)}</td>
                                    <td>{formatDate(row.tgl)}</td>
                                    <td>
                                        <span style={{ fontWeight: 600 }}>{row.no}</span>
                                        {row.no_old && <div className="tc-muted" style={{ fontSize: '11px' }}>Asal: {row.no_old}</div>}
                                    </td>
                                    <td>{row.uraian}</td>
                                    <td>{row.nama_petugas || '-'}</td>
                                    <td>{formatRupiah(row.harga)}</td>
                                    <td>{row.qty}</td>
                                    <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                    <td>
                                        {renderStandardActions({
                                            table: 'jasa', rowNo: row.no, label: row.uraian || row.id_jasa,
                                            amount: row.total, tgl: row.tgl, qty: row.qty, allowQty: true,
                                        })}
                                    </td>
                                </tr>
                            ),
                            'Tidak ada biaya jasa.',
                        )}
                    </div>

                    {/* Section: Biaya Tindakan */}
                    <div className="pc-section-card" style={{ padding: '24px', marginBottom: '24px' }}>
                        <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                            <Syringe size={18} color="#e11d48" /> Biaya Tindakan
                        </h3>
                        {renderTable(
                            ['', 'Mulai', 'Kode / ID', 'Uraian', 'Operator', 'Tarif', 'Qty', 'Total', 'Aksi'],
                            filterByDate(patientData.tindakan),
                            (row, i) => (
                                <tr key={row.no || i}>
                                    <td style={{ width: '32px' }}>{renderRowCheckbox('tindakan', row.no, row.uraian || row.id_tindakan, row.total, row.tgl)}</td>
                                    <td>{formatDate(row.tgl)}</td>
                                    <td>
                                        <span style={{ fontWeight: 600 }}>{row.no}</span>
                                        {row.no_old && <div className="tc-muted" style={{ fontSize: '11px' }}>Asal: {row.no_old}</div>}
                                    </td>
                                    <td>{row.uraian}</td>
                                    <td>{row.nama_petugas || '-'}</td>
                                    <td>{formatRupiah(row.harga)}</td>
                                    <td style={{ fontWeight: 600 }}>{row.qty}</td>
                                    <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                    <td>
                                        {renderStandardActions({
                                            table: 'tindakan', rowNo: row.no, label: row.uraian || row.id_tindakan,
                                            amount: row.total, tgl: row.tgl, name: row.uraian, qty: row.qty, allowQty: true,
                                        })}
                                    </td>
                                </tr>
                            ),
                            'Tidak ada biaya tindakan.',
                        )}
                    </div>

                    {/* Section: Biaya Farmasi */}
                    <div className="pc-section-card" style={{ padding: '24px', marginBottom: '24px' }}>
                        <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                            <Pill size={18} color="#16a34a" /> Biaya Farmasi
                        </h3>
                        {filterByDate(patientData.farmasi).length === 0 && filterByDate(patientData.farmasi_lain).length === 0 ? (
                            <div className="tc-empty-box">Tidak ada biaya farmasi.</div>
                        ) : (
                            <>
                                {filterByDate(patientData.farmasi).map((resep, ri) => {
                                    const totEmb = (resep.items || []).reduce((acc, it) => acc + Number(it.embalace || 0), 0);
                                    const grandResep = Number(resep.total || 0) + totEmb;
                                    return (
                                        <div key={resep.no_resep || ri} className="tc-card-inner" style={{ border: '1px solid #cbd5e1', borderRadius: '10px', marginBottom: '16px', overflow: 'hidden' }}>
                                            <div className="tc-card-inner-head" style={{ padding: '12px 16px', borderBottom: '1px solid #e2e8f0', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '10px' }}>
                                                <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                                                    {renderRowCheckbox('farmasi', resep.no_resep, `Resep ${resep.no_resep}`, grandResep, resep.tgl)}
                                                    <span style={{ fontWeight: 700 }}>{resep.no_resep}</span>
                                                    <span className="tc-muted" style={{ fontSize: '13px' }}>{formatDate(resep.tgl)}</span>
                                                </div>
                                                <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                                                    <span style={{ marginRight: '8px', fontSize: '13px', fontWeight: 700 }}>
                                                        Total: {formatRupiah(grandResep)}
                                                        {totEmb > 0 && <span className="tc-muted" style={{ fontWeight: 500, fontSize: '11.5px', marginLeft: '6px' }}>(Embalace {formatRupiah(totEmb)})</span>}
                                                    </span>
                                                    <button
                                                        type="button"
                                                        className="tc-action-btn edit"
                                                        onClick={() => {
                                                            setDateForm({ table: 'farmasi', item_no: resep.no_resep, new_date: toDatetimeInput(resep.tgl) });
                                                            setIsDateModalOpen(true);
                                                        }}
                                                    >
                                                        <Edit size={13} /> Tanggal
                                                    </button>
                                                    <button
                                                        type="button"
                                                        className="tc-action-btn move"
                                                        onClick={() => openMoveModal([{ table: 'farmasi', item_no: resep.no_resep, label: `Resep ${resep.no_resep} (${(resep.items || []).length} item)`, amount: grandResep, tgl: resep.tgl, ymd: getYmd(resep.tgl) }])}
                                                    >
                                                        <ArrowRightLeft size={13} /> Pindah Resep
                                                    </button>
                                                </div>
                                            </div>
                                            <div style={{ padding: '12px 16px' }}>
                                                {renderTable(
                                                    ['ID', 'Nama Obat', 'Qty', 'Satuan', 'Harga', 'Embalace', 'Total', 'Aksi'],
                                                    resep.items,
                                                    (row, i) => (
                                                        <tr key={row.no || i}>
                                                            <td>{row.no}</td>
                                                            <td>
                                                                {row.nama_barang}
                                                                {String(row.ok_bpjs || '').toUpperCase() === 'Y' && (
                                                                    <span className="tc-badge-sub" title="Obat Kronis / tidak masuk kunjung.farmasi">Kronis</span>
                                                                )}
                                                            </td>
                                                            <td style={{ fontWeight: 600 }}>{row.qty}</td>
                                                            <td>{row.satuan}</td>
                                                            <td>{formatRupiah(row.harga)}</td>
                                                            <td>{formatRupiah(row.embalace)}</td>
                                                            <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                                            <td>
                                                                <div style={{ display: 'flex', gap: '6px' }}>
                                                                    <button
                                                                        type="button"
                                                                        className="tc-action-btn edit"
                                                                        onClick={() => {
                                                                            setQtyForm({ table: 'farmasi_item', item_no: row.no, new_qty: row.qty, name: row.nama_barang });
                                                                            setIsQtyModalOpen(true);
                                                                        }}
                                                                        title="Ubah Qty"
                                                                    >
                                                                        <Edit size={13} />
                                                                    </button>
                                                                    <button
                                                                        type="button"
                                                                        className="tc-action-btn delete"
                                                                        onClick={() => handleDeleteItem('farmasi_item', row.no)}
                                                                        title="Hapus Item Obat"
                                                                    >
                                                                        <Trash size={13} />
                                                                    </button>
                                                                </div>
                                                            </td>
                                                        </tr>
                                                    ),
                                                    'Kosong',
                                                )}
                                            </div>
                                        </div>
                                    );
                                })}

                                {/* Non-APT direct OK / Unit Pharmacy items */}
                                {filterByDate(patientData.farmasi_lain).length > 0 && (
                                    <div style={{ marginTop: '12px' }}>
                                        <div className="tc-muted" style={{ fontSize: '12.5px', fontWeight: 700, marginBottom: '8px' }}>
                                            Item Farmasi / BHP Ruang Langsung (Non-Resep APT):
                                        </div>
                                        {renderTable(
                                            ['', 'Tanggal', 'ID', 'Nama Barang', 'Ruang', 'Qty', 'Harga', 'Total', 'Aksi'],
                                            filterByDate(patientData.farmasi_lain),
                                            (row, i) => (
                                                <tr key={row.no || i}>
                                                    <td style={{ width: '32px' }}>{renderRowCheckbox('farmasi_item', row.no, row.nama_barang || row.no, row.total, row.tgl)}</td>
                                                    <td>{formatDate(row.tgl)}</td>
                                                    <td style={{ fontWeight: 600 }}>{row.no}</td>
                                                    <td>{row.nama_barang || row.id_brg}</td>
                                                    <td>{row.nama_ruang || row.id_ruang || '-'}</td>
                                                    <td>{row.qty} {row.satuan}</td>
                                                    <td>{formatRupiah(row.harga)}</td>
                                                    <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                                    <td>
                                                        {renderStandardActions({
                                                            table: 'farmasi_item', rowNo: row.no, label: row.nama_barang || row.no,
                                                            amount: row.total, tgl: row.tgl, name: row.nama_barang, qty: row.qty, allowQty: true,
                                                        })}
                                                    </td>
                                                </tr>
                                            ),
                                            'Tidak ada item non-resep.',
                                        )}
                                    </div>
                                )}
                            </>
                        )}
                    </div>

                    {/* Section: Biaya Administrasi & BHP */}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '24px', marginBottom: '24px' }}>
                        <div className="pc-section-card" style={{ padding: '24px' }}>
                            <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                <FileText size={18} color="#475569" /> Biaya Administrasi
                            </h3>
                            {renderTable(
                                ['', 'Tanggal', 'ID', 'Uraian', 'Harga', 'Aksi'],
                                filterByDate(patientData.adm),
                                (row, i) => (
                                    <tr key={row.no || i}>
                                        <td style={{ width: '32px' }}>{renderRowCheckbox('adm', row.no, row.uraian || row.kode, row.total, row.tgl)}</td>
                                        <td>{formatDate(row.tgl)}</td>
                                        <td style={{ fontWeight: 600 }}>{row.no}</td>
                                        <td>{row.uraian}</td>
                                        <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                        <td>
                                            {renderStandardActions({
                                                table: 'adm', rowNo: row.no, label: row.uraian || row.kode,
                                                amount: row.total, tgl: row.tgl, qty: row.qty, allowQty: true,
                                            })}
                                        </td>
                                    </tr>
                                ),
                                'Tidak ada biaya adm.',
                            )}
                        </div>

                        <div className="pc-section-card" style={{ padding: '24px' }}>
                            <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                <Wrench size={18} color="#d97706" /> Biaya BHP
                            </h3>
                            {renderTable(
                                ['', 'Tanggal', 'ID', 'Uraian', 'Qty', 'Total', 'Aksi'],
                                filterByDate(patientData.bhp),
                                (row, i) => (
                                    <tr key={row.no || i}>
                                        <td style={{ width: '32px' }}>{renderRowCheckbox('bhp', row.no, row.uraian || row.id_bhp, row.total, row.tgl)}</td>
                                        <td>{formatDate(row.tgl)}</td>
                                        <td style={{ fontWeight: 600 }}>{row.no}</td>
                                        <td>{row.uraian}</td>
                                        <td>{row.qty}</td>
                                        <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                        <td>
                                            {renderStandardActions({
                                                table: 'bhp', rowNo: row.no, label: row.uraian || row.id_bhp,
                                                amount: row.total, tgl: row.tgl, name: row.uraian, qty: row.qty, allowQty: true,
                                            })}
                                        </td>
                                    </tr>
                                ),
                                'Tidak ada biaya BHP.',
                            )}
                        </div>
                    </div>

                    {/* Section: Penunjang (Lab & Rad) */}
                    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '24px', marginBottom: '24px' }}>
                        <div className="pc-section-card" style={{ padding: '24px' }}>
                            <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                <TestTube size={18} color="#8b5cf6" /> Laboratorium
                            </h3>
                            {renderTable(
                                ['', 'Tgl Order', 'No Lab & Item', 'Total', 'Aksi'],
                                filterByDate(patientData.lab),
                                (row, i) => (
                                    <tr key={row.no_lab || i}>
                                        <td style={{ width: '32px' }}>{renderRowCheckbox('lab', row.no_lab, `Lab ${row.no_lab}`, row.total, row.tgl)}</td>
                                        <td>{formatDate(row.tgl)}</td>
                                        <td>
                                            <div style={{ fontWeight: 600 }}>{row.no_lab}</div>
                                            {row.items?.length > 0 && (
                                                <div className="tc-muted" style={{ fontSize: '11.5px', marginTop: '2px' }}>
                                                    {row.items.map((it) => it.uraian).filter(Boolean).join(', ')}
                                                </div>
                                            )}
                                        </td>
                                        <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                        <td>
                                            {renderStandardActions({
                                                table: 'lab', rowNo: row.no_lab, label: `Order Lab ${row.no_lab}`,
                                                amount: row.total, tgl: row.tgl, allowDelete: true,
                                            })}
                                        </td>
                                    </tr>
                                ),
                                'Tidak ada order Lab.',
                            )}
                        </div>

                        <div className="pc-section-card" style={{ padding: '24px' }}>
                            <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                <Microscope size={18} color="#ec4899" /> Radiologi
                            </h3>
                            {renderTable(
                                ['', 'Tgl Order', 'No Rad & Item', 'Total', 'Aksi'],
                                filterByDate(patientData.rad),
                                (row, i) => (
                                    <tr key={row.no_rad || i}>
                                        <td style={{ width: '32px' }}>{renderRowCheckbox('rad', row.no_rad, `Rad ${row.no_rad}`, row.total, row.tgl)}</td>
                                        <td>{formatDate(row.tgl)}</td>
                                        <td>
                                            <div style={{ fontWeight: 600 }}>{row.no_rad}</div>
                                            {row.items?.length > 0 && (
                                                <div className="tc-muted" style={{ fontSize: '11.5px', marginTop: '2px' }}>
                                                    {row.items.map((it) => it.uraian).filter(Boolean).join(', ')}
                                                </div>
                                            )}
                                        </td>
                                        <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                        <td>
                                            {renderStandardActions({
                                                table: 'rad', rowNo: row.no_rad, label: `Order Rad ${row.no_rad}`,
                                                amount: row.total, tgl: row.tgl, allowDelete: true,
                                            })}
                                        </td>
                                    </tr>
                                ),
                                'Tidak ada order Rad.',
                            )}
                        </div>
                    </div>

                    {/* Section: Kamar, Alat & Lain-lain */}
                    <div className="pc-section-card" style={{ padding: '24px', marginBottom: '24px' }}>
                        <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                            <Bed size={18} color="#0f766e" /> Biaya Kamar & Perawatan
                        </h3>
                        {renderTable(
                            ['', 'Tgl Masuk', 'Tgl Keluar', 'ID', 'Kelas / Uraian', 'Hari', 'Tarif', 'Total', 'Aksi'],
                            filterByDate(patientData.kamar),
                            (row, i) => (
                                <tr key={row.no || i}>
                                    <td style={{ width: '32px' }}>{renderRowCheckbox('kamar', row.no, row.kelas || 'Biaya Kamar', row.total, row.tgl)}</td>
                                    <td>{formatDateShort(getYmd(row.tgl))}</td>
                                    <td>{formatDateShort(getYmd(row.tgl_keluar))}</td>
                                    <td style={{ fontWeight: 600 }}>{row.no}</td>
                                    <td>{row.kelas}</td>
                                    <td>{row.qty}</td>
                                    <td>{formatRupiah(row.harga)}</td>
                                    <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                    <td>
                                        {renderStandardActions({
                                            table: 'kamar', rowNo: row.no, label: row.kelas || 'Biaya Kamar',
                                            amount: row.total, tgl: row.tgl, qty: row.qty, allowQty: true,
                                        })}
                                    </td>
                                </tr>
                            ),
                            'Tidak ada biaya kamar.',
                        )}
                    </div>

                    {(filterByDate(patientData.alat).length > 0 || filterByDate(patientData.lainnya).length > 0 || dateFilter === 'ALL') && (
                        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: '24px', marginBottom: '24px' }}>
                            <div className="pc-section-card" style={{ padding: '24px' }}>
                                <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                    <Wrench size={18} color="#2563eb" /> Biaya Alat Medis
                                </h3>
                                {renderTable(
                                    ['', 'Tanggal', 'ID', 'Nama Alat', 'Qty', 'Total', 'Aksi'],
                                    filterByDate(patientData.alat),
                                    (row, i) => (
                                        <tr key={row.no || i}>
                                            <td style={{ width: '32px' }}>{renderRowCheckbox('alat', row.no, row.uraian, row.total, row.tgl)}</td>
                                            <td>{formatDate(row.tgl)}</td>
                                            <td style={{ fontWeight: 600 }}>{row.no}</td>
                                            <td>{row.uraian}</td>
                                            <td>{row.qty}</td>
                                            <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                            <td>
                                                {renderStandardActions({
                                                    table: 'alat', rowNo: row.no, label: row.uraian,
                                                    amount: row.total, tgl: row.tgl, qty: row.qty, allowQty: true,
                                                })}
                                            </td>
                                        </tr>
                                    ),
                                    'Tidak ada biaya alat.',
                                )}
                            </div>

                            <div className="pc-section-card" style={{ padding: '24px' }}>
                                <h3 style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '16px', margin: '0 0 16px' }}>
                                    <FileText size={18} color="#7c3aed" /> Biaya Lain-lain (Sewa Alat / Implan)
                                </h3>
                                {renderTable(
                                    ['', 'Tanggal', 'ID', 'Uraian', 'Qty', 'Total', 'Aksi'],
                                    filterByDate(patientData.lainnya),
                                    (row, i) => (
                                        <tr key={row.no || i}>
                                            <td style={{ width: '32px' }}>{renderRowCheckbox('lainnya', row.no, row.uraian, row.total, row.tgl)}</td>
                                            <td>{formatDate(row.tgl)}</td>
                                            <td style={{ fontWeight: 600 }}>{row.no}</td>
                                            <td>{row.uraian}</td>
                                            <td>{row.qty}</td>
                                            <td style={{ fontWeight: 600 }}>{formatRupiah(row.total)}</td>
                                            <td>
                                                {renderStandardActions({
                                                    table: 'lainnya', rowNo: row.no, label: row.uraian,
                                                    amount: row.total, tgl: row.tgl, qty: row.qty, allowQty: true,
                                                })}
                                            </td>
                                        </tr>
                                    ),
                                    'Tidak ada biaya lain-lain.',
                                )}
                            </div>
                        </div>
                    )}
                </>
            )}

            {/* Modal: Ubah Tanggal */}
            {isDateModalOpen && (
                <div style={{ position: 'fixed', inset: 0, background: 'rgba(15, 23, 42, 0.5)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div className="tc-modal-surface" style={{ width: '420px' }}>
                        <h3 style={{ margin: '0 0 16px', fontSize: '16px', fontWeight: 700 }}>Ubah Tanggal Item</h3>
                        <div className="tc-modal-box">
                            <div>Tabel: <strong>{dateForm.table}</strong></div>
                            <div style={{ marginTop: '4px' }}>No Item: <strong>{dateForm.item_no}</strong></div>
                        </div>
                        <form onSubmit={handleUpdateDate}>
                            <div className="pc-form-group" style={{ marginBottom: '20px' }}>
                                <label className="pc-label">Tanggal & Jam Baru</label>
                                <input
                                    type="datetime-local"
                                    className="pc-input"
                                    value={dateForm.new_date}
                                    onChange={(e) => setDateForm({ ...dateForm, new_date: e.target.value })}
                                    step="1"
                                    required
                                />
                            </div>
                            <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
                                <button type="button" className="pc-btn-secondary" onClick={() => setIsDateModalOpen(false)}>Batal</button>
                                <button type="submit" className="pc-btn-primary">Simpan</button>
                            </div>
                        </form>
                    </div>
                </div>
            )}

            {/* Modal: Pindah Kunjungan (Single atau Multi-Item semua jenis billing) */}
            {isMoveModalOpen && (
                <div style={{ position: 'fixed', inset: 0, background: 'rgba(15, 23, 42, 0.5)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div className="tc-modal-surface">
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
                            <h3 style={{ margin: 0, fontSize: '16px', fontWeight: 700 }}>
                                Pindah Billing ke Kunjungan Lain ({moveItemsList.length} Item)
                            </h3>
                            <button type="button" className="pc-btn-sm n" onClick={() => setIsMoveModalOpen(false)}><X size={14} /></button>
                        </div>

                        <div className="tc-modal-box" style={{ maxHeight: '170px', overflowY: 'auto' }}>
                            <div className="tc-muted" style={{ fontSize: '11.5px', marginBottom: '6px' }}>
                                Dari kunjungan asal: <strong>{noKunj}</strong> ({patientData?.pasien?.nama})
                            </div>
                            {moveItemsList.map((it) => (
                                <div key={itemKey(it.table, it.item_no)} style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', padding: '5px 0', borderBottom: '1px dashed #cbd5e1' }}>
                                    <div>
                                        <span style={{ fontWeight: 700, textTransform: 'uppercase', fontSize: '11px', color: '#6d28d9' }}>[{it.table}]</span>{' '}
                                        <span style={{ fontWeight: 600 }}>{it.item_no}</span> — {it.label}
                                    </div>
                                    <div style={{ fontWeight: 700, whiteSpace: 'nowrap' }}>{formatRupiah(it.amount)}</div>
                                </div>
                            ))}
                            <div style={{ display: 'flex', justifyContent: 'space-between', paddingTop: '8px', fontWeight: 700 }}>
                                <span>Total Nominal Dipindah:</span>
                                <span>{formatRupiah(moveModalTotal)}</span>
                            </div>
                        </div>

                        <form onSubmit={handleExecuteMove}>
                            <div className="pc-form-group" style={{ marginBottom: '12px' }}>
                                <label className="pc-label">No. Kunjungan Tujuan</label>
                                <input
                                    type="text"
                                    className="pc-input"
                                    placeholder="Contoh: 26065074"
                                    value={targetKunjInput}
                                    onChange={(e) => setTargetKunjInput(e.target.value)}
                                    required
                                    autoFocus
                                />
                            </div>

                            {isLoadingPreview && <div className="tc-muted" style={{ fontSize: '12px', marginBottom: '12px' }}>Mengecek kunjungan tujuan...</div>}
                            {targetPreviewError && (
                                <div style={{ marginBottom: '12px', padding: '10px 12px', borderRadius: '8px', background: '#fef2f2', border: '1px solid #fecaca', color: '#b91c1c', fontSize: '12.5px' }}>
                                    {targetPreviewError}
                                </div>
                            )}
                            {targetPreview && (
                                <div className="tc-modal-box" style={{ borderColor: targetPreview.noreg === patientData?.pasien?.noreg ? '#86efac' : '#fcd34d', background: targetPreview.noreg === patientData?.pasien?.noreg ? '#f0fdf4' : '#fffbeb', color: '#0f172a' }}>
                                    <div style={{ fontWeight: 700, marginBottom: '4px' }}>
                                        Tujuan: {targetPreview.no} — {targetPreview.nama} (RM {targetPreview.noreg})
                                    </div>
                                    <div style={{ fontSize: '12px', color: '#475569' }}>
                                        Masuk: {formatDate(targetPreview.tgl_masuk)} | SEP: {targetPreview.no_sep || '-'} | {targetPreview.pembiayaan}
                                    </div>
                                    {targetPreview.noreg !== patientData?.pasien?.noreg && (
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginTop: '6px', color: '#b45309', fontWeight: 700, fontSize: '12px' }}>
                                            <AlertTriangle size={14} /> Perhatian: No. RM pasien tujuan berbeda dengan asal!
                                        </div>
                                    )}
                                    {targetPreview.cek === 1 && (
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', marginTop: '6px', color: '#b91c1c', fontWeight: 700, fontSize: '12px' }}>
                                            <ShieldAlert size={14} /> Kunjungan tujuan berstatus Terkunci (cek=1).
                                        </div>
                                    )}
                                </div>
                            )}

                            <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', marginTop: '16px' }}>
                                <button type="button" className="pc-btn-secondary" onClick={() => setIsMoveModalOpen(false)} disabled={isMoving}>Batal</button>
                                <button
                                    type="submit"
                                    className="pc-btn-primary"
                                    style={{ background: '#7c3aed', borderColor: '#7c3aed' }}
                                    disabled={isMoving || !targetPreview || targetKunjInput.trim() === String(noKunj)}
                                >
                                    {isMoving ? 'Memindahkan...' : `Pindahkan (${moveItemsList.length} Item)`}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            )}

            {/* Modal: Ubah Qty */}
            {isQtyModalOpen && (
                <div style={{ position: 'fixed', inset: 0, background: 'rgba(15, 23, 42, 0.5)', backdropFilter: 'blur(5px)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
                    <div className="tc-modal-surface" style={{ width: '420px' }}>
                        <h3 style={{ margin: '0 0 16px', fontSize: '16px', fontWeight: 700 }}>Ubah Jumlah (Qty)</h3>
                        <div className="tc-modal-box">
                            <div className="tc-muted" style={{ fontSize: '12px' }}>Item:</div>
                            <div style={{ fontWeight: 700, marginTop: '2px' }}>{qtyForm.name || qtyForm.item_no}</div>
                            <div className="tc-muted" style={{ fontSize: '11px', marginTop: '4px' }}>Tabel: {qtyForm.table} (ID: {qtyForm.item_no})</div>
                        </div>
                        <form onSubmit={handleUpdateQty}>
                            <div className="pc-form-group" style={{ marginBottom: '20px' }}>
                                <label className="pc-label">Jumlah / Qty Baru</label>
                                <input
                                    type="number"
                                    step="any"
                                    min="0.01"
                                    className="pc-input"
                                    placeholder="Contoh: 1"
                                    value={qtyForm.new_qty}
                                    onChange={(e) => setQtyForm({ ...qtyForm, new_qty: e.target.value })}
                                    required
                                    autoFocus
                                />
                            </div>
                            <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end' }}>
                                <button type="button" className="pc-btn-secondary" onClick={() => setIsQtyModalOpen(false)}>Batal</button>
                                <button type="submit" className="pc-btn-primary">Simpan</button>
                            </div>
                        </form>
                    </div>
                </div>
            )}
        </div>
    );
}
