import React, { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import {
    Trash2,
    Plus,
    Search,
    ClipboardCheck,
    CheckCircle2,
    ShieldAlert,
    Printer,
    XCircle,
    Ban,
    Eye,
    X,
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
    getAccessibleUnitIds,
} from './asetPermissions';
import { prepareAsetImageFile } from './asetFormat';
import AsetFileMetaInfo from './AsetFileMetaInfo';
import './Aset.css';

const ALASAN_OPTIONS = [
    { value: 'rusak_berat', label: 'Rusak Berat & Tidak Ekonomis Diperbaiki' },
    { value: 'tidak_berfungsi', label: 'Sudah Tidak Dapat Digunakan Sesuai Fungsinya' },
    { value: 'tidak_dibutuhkan', label: 'Tidak Lagi Dibutuhkan Operasional RS' },
    { value: 'hilang_musnah', label: 'Hilang / Musnah Berdasarkan Pemeriksaan' },
    { value: 'usang_teknologi', label: 'Perkembangan Teknologi / Perlu Penggantian' },
    { value: 'habis_masa_manfaat', label: 'Habis Masa Manfaat & Tidak Layak Digunakan' },
];

const METODE_OPTIONS = [
    { value: 'pemusnahan', label: 'Pemusnahan / Afkir Fisik' },
    { value: 'limbah_b3', label: 'Pemusnahan Khusus / Limbah B3 Medis-Elektronik' },
    { value: 'penjualan', label: 'Penjualan / Lelang Aset' },
    { value: 'hibah_keluar', label: 'Hibah / Penyerahan Keluar' },
    { value: 'hapus_hilang', label: 'Penghapusan Administratif (Hilang)' },
];

const STATUS_OPTIONS = [
    { value: 'menunggu_penilaian', label: 'Menunggu Penilaian Tim' },
    { value: 'dinilai_tim', label: 'Dinilai Tim (Menunggu Persetujuan)' },
    { value: 'disetujui_direktur', label: 'Disetujui (Siap Eksekusi)' },
    { value: 'selesai', label: 'Selesai (Dihapuskan / Afkir)' },
    { value: 'ditolak', label: 'Ditolak' },
    { value: 'dibatalkan', label: 'Dibatalkan' },
];

const escapeHtml = (val) => String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

const formatIndoDate = (val) => {
    if (!val) return '-';
    const d = new Date(`${String(val).slice(0, 10)}T00:00:00`);
    if (Number.isNaN(d.getTime())) return String(val);
    return d.toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric' });
};

const formatRp = (val) => {
    if (val === null || val === undefined || val === '') return '-';
    return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(Number(val) || 0);
};

function openPrintShell({ title, docHeading, nomor, bodyHtml }) {
    const printWindow = window.open('', '', 'width=920,height=780');
    if (!printWindow) return;
    const origin = window.location.origin;
    printWindow.document.write(`
        <!DOCTYPE html>
        <html>
            <head>
                <meta charset="utf-8">
                <title>${escapeHtml(title)}</title>
                <style>
                    @page { size: A4 portrait; margin: 14mm 16mm; }
                    * { box-sizing: border-box; }
                    body { font-family: "Segoe UI", Arial, sans-serif; color: #000; margin: 0; padding: 8px; font-size: 10pt; line-height: 1.45; }
                    .kop { display: flex; align-items: center; gap: 14px; padding-bottom: 8px; }
                    .kop img { width: 56px; height: 56px; object-fit: contain; }
                    .kop-center { flex: 1; text-align: center; }
                    .kop-title { font-size: 13pt; font-weight: 800; text-transform: uppercase; letter-spacing: 0.4px; }
                    .kop-sub { font-size: 9.5pt; font-weight: 700; margin-top: 2px; }
                    .kop-addr { font-size: 8.5pt; color: #333; margin-top: 2px; }
                    .divider { border-top: 2.5px solid #000; border-bottom: 1px solid #000; height: 4px; margin-bottom: 14px; }
                    .doc-title { text-align: center; margin-bottom: 14px; }
                    .doc-title h2 { margin: 0; font-size: 12pt; text-decoration: underline; text-transform: uppercase; }
                    .doc-title .no { font-size: 9.5pt; margin-top: 3px; font-weight: 600; }
                    table.info { width: 100%; border-collapse: collapse; margin: 10px 0 14px; }
                    table.info th, table.info td { border: 1px solid #222; padding: 6px 8px; font-size: 9.5pt; vertical-align: top; text-align: left; }
                    table.info th { background: #f3f4f6; width: 28%; font-weight: 600; }
                    .signs { display: flex; justify-content: space-between; gap: 16px; margin-top: 26px; text-align: center; font-size: 9.5pt; }
                    .sign-col { flex: 1; }
                    .sign-space { height: 56px; }
                    .sign-line { font-weight: 700; text-decoration: underline; }
                    .note { margin-top: 16px; font-size: 8.5pt; color: #444; border-top: 1px dashed #999; padding-top: 6px; }
                </style>
            </head>
            <body>
                <div class="kop">
                    <img src="${origin}/logo.png" alt="Logo RS" onerror="this.style.display='none'" />
                    <div class="kop-center">
                        <div class="kop-title">RUMAH SAKIT SIAGA AL-MUNAWWARAH SAMARINDA</div>
                        <div class="kop-sub">BAGIAN UMUM / TIM PENGHAPUSAN ASET</div>
                        <div class="kop-addr">Jl. Ramania No. 3 Samarinda, Kalimantan Timur 75123 &bull; Telp: (0541) 743000</div>
                    </div>
                </div>
                <div class="divider"></div>
                <div class="doc-title">
                    <h2>${escapeHtml(docHeading)}</h2>
                    <div class="no">Nomor: ${escapeHtml(nomor)}</div>
                </div>
                ${bodyHtml}
                <script>window.onload = function() { window.print(); window.close(); };</script>
            </body>
        </html>
    `);
    printWindow.document.close();
}

function printFormulirUsulanPenghapusan(item) {
    openPrintShell({
        title: `Formulir Usulan Penghapusan ${item.nomor_penghapusan}`,
        docHeading: 'FORMULIR USULAN PENGHAPUSAN ASET RUMAH SAKIT',
        nomor: item.nomor_penghapusan,
        bodyHtml: `
            <p>Dengan ini diajukan usulan penghapusan/pelepasan aset sesuai Pedoman Manajemen Aset (PER/RSSAMS/Dir/XI/2026) dengan data sebagai berikut:</p>
            <table class="info">
                <tr><th>Kode &amp; Nama Aset</th><td><strong>${escapeHtml(item.aset_kode)}</strong> — ${escapeHtml(item.aset_nama)}</td></tr>
                <tr><th>Merek / Spesifikasi</th><td>${escapeHtml(item.aset_merk || '-')} / ${escapeHtml(item.aset_spesifikasi || '-')} (S/N: ${escapeHtml(item.aset_nomor_seri || '-')})</td></tr>
                <tr><th>Unit / Lokasi Tercatat</th><td>${escapeHtml(item.aset_unit_nama || '-')} (${escapeHtml(item.aset_lokasi || '-')})</td></tr>
                <tr><th>Kondisi Saat Usulan</th><td>Grade ${escapeHtml(item.kondisi_saat_usulan)} (${escapeHtml(item.kondisi_saat_usulan_pedoman)})</td></tr>
                <tr><th>Tanggal Usulan</th><td>${escapeHtml(formatIndoDate(item.tanggal_usulan))}</td></tr>
                <tr><th>Alasan Penghapusan</th><td>${escapeHtml(item.alasan_label)}</td></tr>
                <tr><th>Uraian Pertimbangan</th><td>${escapeHtml(item.uraian_alasan)}</td></tr>
                <tr><th>Usulan Metode / Limbah B3</th><td>${escapeHtml(item.metode_label)}${item.perlu_limbah_b3 ? ' (Memerlukan Prosedur Limbah B3 / Keselamatan)' : ''}</td></tr>
                ${item.harga_perolehan_snapshot !== null ? `<tr><th>Harga Perolehan / Nilai Buku</th><td>Perolehan: ${escapeHtml(formatRp(item.harga_perolehan_snapshot))} | Nilai Buku: ${escapeHtml(formatRp(item.nilai_buku_snapshot))}</td></tr>` : ''}
                ${item.tim_penilai ? `<tr><th>Hasil Penilaian Tim</th><td>${escapeHtml(item.tim_penilai)} (${escapeHtml(formatIndoDate(item.tanggal_penilaian))}) — ${escapeHtml(item.catatan_penilaian || '-')}${item.catatan_limbah_b3 ? `<br/>Prosedur B3: ${escapeHtml(item.catatan_limbah_b3)}` : ''}</td></tr>` : ''}
            </table>
            <div class="signs">
                <div class="sign-col">
                    <div>Pengusul (Unit Terkait),</div>
                    <div class="sign-space"></div>
                    <div class="sign-line">${escapeHtml(item.diajukan_oleh_nama || '........................................')}</div>
                </div>
                <div class="sign-col">
                    <div>Ketua Tim Penilai / Bagian Umum,</div>
                    <div class="sign-space"></div>
                    <div class="sign-line">${escapeHtml(item.dinilai_oleh_nama || '........................................')}</div>
                </div>
            </div>
            <div class="note">* Dokumen #14 Pedoman Manajemen Aset RS Siaga Al Munawwarah Samarinda.</div>
        `,
    });
}

function printBaPenghapusan(item) {
    openPrintShell({
        title: `Berita Acara Penghapusan ${item.nomor_penghapusan}`,
        docHeading: 'BERITA ACARA PENGHAPUSAN / PEMUSNAHAN ASET',
        nomor: item.nomor_penghapusan,
        bodyHtml: `
            <p>
                Berdasarkan persetujuan Direktur RS Siaga Al Munawwarah Samarinda Nomor SK <strong>${escapeHtml(item.nomor_sk_persetujuan || '-')}</strong>
                tanggal ${escapeHtml(formatIndoDate(item.tanggal_persetujuan))}, telah dilaksanakan penghapusan aset dengan rincian sebagai berikut:
            </p>
            <table class="info">
                <tr><th>Kode &amp; Nama Aset</th><td><strong>${escapeHtml(item.aset_kode)}</strong> — ${escapeHtml(item.aset_nama)}</td></tr>
                <tr><th>Merek / S/N</th><td>${escapeHtml(item.aset_merk || '-')} / ${escapeHtml(item.aset_nomor_seri || '-')}</td></tr>
                <tr><th>Unit / Lokasi</th><td>${escapeHtml(item.aset_unit_nama || '-')} (${escapeHtml(item.aset_lokasi || '-')})</td></tr>
                <tr><th>Alasan &amp; Kondisi</th><td>${escapeHtml(item.alasan_label)} — Kondisi ${escapeHtml(item.kondisi_saat_usulan_pedoman)}</td></tr>
                <tr><th>Metode &amp; Tanggal Eksekusi</th><td>${escapeHtml(item.metode_label)} pada ${escapeHtml(formatIndoDate(item.tanggal_pelaksanaan))}</td></tr>
                <tr><th>Pelaksana Penghapusan</th><td>${escapeHtml(item.pelaksana_penghapusan || item.dieksekusi_oleh_nama || '-')}</td></tr>
                ${item.perlu_limbah_b3 ? `<tr><th>Penanganan Limbah B3</th><td>No. Manifest: ${escapeHtml(item.nomor_manifest_b3 || '-')} | Catatan: ${escapeHtml(item.catatan_limbah_b3 || '-')}</td></tr>` : ''}
                ${item.harga_perolehan_snapshot !== null ? `<tr><th>Nilai Finansial Tercatat</th><td>Harga Perolehan: ${escapeHtml(formatRp(item.harga_perolehan_snapshot))} | Akumulasi Penyusutan: ${escapeHtml(formatRp(item.akumulasi_penyusutan_snapshot))} | Nilai Buku: ${escapeHtml(formatRp(item.nilai_buku_snapshot))}${item.nilai_hasil_pelepasan !== null ? ` | Hasil Pelepasan: ${escapeHtml(formatRp(item.nilai_hasil_pelepasan))}` : ''}</td></tr>` : ''}
                <tr><th>Catatan Pelaksanaan</th><td>${escapeHtml(item.catatan_pelaksanaan || '-')}</td></tr>
            </table>
            <div class="signs">
                <div class="sign-col">
                    <div>Tim Penghapusan / Pelaksana,</div>
                    <div class="sign-space"></div>
                    <div class="sign-line">${escapeHtml(item.pelaksana_penghapusan || item.dieksekusi_oleh_nama || '........................................')}</div>
                </div>
                <div class="sign-col">
                    <div>Bagian Umum / Keuangan,</div>
                    <div class="sign-space"></div>
                    <div class="sign-line">${escapeHtml(item.dinilai_oleh_nama || '........................................')}</div>
                </div>
                <div class="sign-col">
                    <div>Mengetahui, Direktur RS,</div>
                    <div class="sign-space"></div>
                    <div class="sign-line">${escapeHtml(item.nama_penyetuju || 'Dr. dr. H. M. Sadik Sahil, M.Kes, M.K.M')}</div>
                </div>
            </div>
            <div class="note">* Dokumen #15 Pedoman Manajemen Aset — Berita Acara resmi sebagai dasar pembaruan daftar inventaris dan pencatatan akuntansi penghapusan aset.</div>
        `,
    });
}

function getStatusTone(status) {
    if (status === 'selesai') return { bg: 'rgba(16, 185, 129, 0.14)', color: '#34d399', border: 'rgba(16, 185, 129, 0.35)' };
    if (status === 'disetujui_direktur') return { bg: 'rgba(56, 189, 248, 0.14)', color: '#38bdf8', border: 'rgba(56, 189, 248, 0.35)' };
    if (status === 'dinilai_tim') return { bg: 'rgba(99, 102, 241, 0.14)', color: '#a5b4fc', border: 'rgba(99, 102, 241, 0.35)' };
    if (status === 'menunggu_penilaian') return { bg: 'rgba(245, 158, 11, 0.14)', color: '#fbbf24', border: 'rgba(245, 158, 11, 0.35)' };
    return { bg: 'rgba(244, 63, 94, 0.14)', color: '#fb7185', border: 'rgba(244, 63, 94, 0.35)' };
}

export default function AsetPenghapusan() {
    const { user } = useAuth();
    const toast = useToast();

    const isAsetAdmin = isAsetManagerUser(user);
    const isFinancialViewer = isFinancialViewerUser(user);
    const accessibleUnitIds = getAccessibleUnitIds(user);
    const canFilterUnits = Boolean(
        isAsetAdmin || isFinancialViewer || (Array.isArray(accessibleUnitIds) && accessibleUnitIds.length > 1)
    );

    const [units, setUnits] = useState([]);
    const [verifiedAssets, setVerifiedAssets] = useState([]);
    const [items, setItems] = useState([]);
    const [ringkasan, setRingkasan] = useState(null);
    const [loading, setLoading] = useState(false);

    // Filters
    const [q, setQ] = useState('');
    const [filterStatus, setFilterStatus] = useState([]);
    const [filterAlasan, setFilterAlasan] = useState('');
    const [filterMetode, setFilterMetode] = useState('');
    const [filterUnit, setFilterUnit] = useState('');
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(15);
    const [total, setTotal] = useState(0);

    // Create modal
    const [isCreateOpen, setIsCreateOpen] = useState(false);
    const [savingCreate, setSavingCreate] = useState(false);
    const [createForm, setCreateForm] = useState({
        aset: '',
        tanggal_usulan: new Date().toISOString().slice(0, 10),
        alasan: 'rusak_berat',
        metode_penghapusan: 'pemusnahan',
        perlu_limbah_b3: false,
        uraian_alasan: '',
    });

    // Workflow modals
    const [detailTarget, setDetailTarget] = useState(null);
    const [nilaiTarget, setNilaiTarget] = useState(null);
    const [nilaiForm, setNilaiForm] = useState({
        tim_penilai: '',
        tanggal_penilaian: new Date().toISOString().slice(0, 10),
        metode_penghapusan: 'pemusnahan',
        perlu_limbah_b3: false,
        nilai_taksiran: '',
        catatan_penilaian: '',
        catatan_limbah_b3: '',
    });
    const [setujuiTarget, setSetujuiTarget] = useState(null);
    const [setujuiForm, setSetujuiForm] = useState({
        nomor_sk_persetujuan: '',
        nama_penyetuju: 'Dr. dr. H. M. Sadik Sahil, M.Kes, M.K.M',
        tanggal_persetujuan: new Date().toISOString().slice(0, 10),
        catatan_persetujuan: '',
    });
    const [eksekusiTarget, setEksekusiTarget] = useState(null);
    const [eksekusiForm, setEksekusiForm] = useState({
        tanggal_pelaksanaan: new Date().toISOString().slice(0, 10),
        pelaksana_penghapusan: '',
        nomor_manifest_b3: '',
        nilai_hasil_pelepasan: '',
        catatan_pelaksanaan: '',
        simpan_ke_dokumen: true,
    });
    const [eksekusiFile, setEksekusiFile] = useState(null);
    const [tolakTarget, setTolakTarget] = useState(null);
    const [tolakReason, setTolakReason] = useState('');
    const [savingAction, setSavingAction] = useState(false);

    useBodyScrollLock(
        Boolean(isCreateOpen || detailTarget || nilaiTarget || setujuiTarget || eksekusiTarget || tolakTarget),
        () => {
            if (savingCreate || savingAction) return;
            setIsCreateOpen(false);
            setDetailTarget(null);
            setNilaiTarget(null);
            setSetujuiTarget(null);
            setEksekusiTarget(null);
            setTolakTarget(null);
        }
    );

    useEffect(() => {
        loadMasterOptions();
    }, []);

    useEffect(() => {
        loadItems();
    }, [page, pageSize, q, filterStatus, filterAlasan, filterMetode, filterUnit]);

    const loadMasterOptions = async () => {
        try {
            const [uRes, aRes, rRes] = await Promise.all([
                api.get('/users/units/'),
                api.get('/aset/aset/', { params: { status_verifikasi: 'terverifikasi' } }),
                api.get('/aset/penghapusan/ringkasan/'),
            ]);
            setUnits(uRes.data.results || uRes.data || []);
            setVerifiedAssets(aRes.data.results || aRes.data || []);
            setRingkasan(rRes.data);
        } catch (err) {
            console.error('Gagal memuat data master penghapusan', err);
        }
    };

    const refreshRingkasan = async () => {
        try {
            const res = await api.get('/aset/penghapusan/ringkasan/');
            setRingkasan(res.data);
        } catch {
            // silent
        }
    };

    const loadItems = async () => {
        setLoading(true);
        try {
            const params = { page, page_size: pageSize };
            if (q.trim()) params.q = q.trim();
            if (filterStatus.length > 0) params.status = filterStatus.join(',');
            if (filterAlasan) params.alasan = filterAlasan;
            if (filterMetode) params.metode = filterMetode;
            if (filterUnit) params.unit = filterUnit;
            const res = await api.get('/aset/penghapusan/', { params });
            const list = res.data.results || res.data || [];
            setItems(list);
            setTotal(res.data.count ?? list.length);
        } catch (err) {
            toast.error('Gagal memuat daftar usulan penghapusan aset.');
        } finally {
            setLoading(false);
        }
    };

    const disposableAssetOptions = useMemo(() => {
        return verifiedAssets
            .filter(a => !['afkir', 'dijual', 'dipinjamkan'].includes(a.status_aset))
            .filter(a => isAsetAdmin || !Array.isArray(accessibleUnitIds) || accessibleUnitIds.includes(a.unit))
            .map(a => ({
                value: String(a.id),
                label: `${a.kode_aset} — ${a.deskripsi} (${a.unit_nama || '-'})`,
            }));
    }, [verifiedAssets, isAsetAdmin, accessibleUnitIds]);

    const selectedCreateAsset = useMemo(
        () => verifiedAssets.find(a => String(a.id) === String(createForm.aset)),
        [verifiedAssets, createForm.aset]
    );

    const handleAssetPick = (val) => {
        const found = verifiedAssets.find(a => String(a.id) === String(val));
        const isAlkes = Boolean(found && String(found.kategori_kode || '').toUpperCase().startsWith('AM'));
        setCreateForm(prev => ({
            ...prev,
            aset: val,
            metode_penghapusan: isAlkes ? 'limbah_b3' : prev.metode_penghapusan,
            perlu_limbah_b3: isAlkes || prev.metode_penghapusan === 'limbah_b3',
        }));
    };

    const handleCreate = async (e) => {
        e.preventDefault();
        if (!createForm.aset || !createForm.uraian_alasan.trim()) {
            toast.error('Pilih aset dan isi uraian alasan penghapusan.');
            return;
        }
        setSavingCreate(true);
        try {
            const res = await api.post('/aset/penghapusan/', {
                aset: Number(createForm.aset),
                tanggal_usulan: createForm.tanggal_usulan,
                alasan: createForm.alasan,
                metode_penghapusan: createForm.metode_penghapusan,
                perlu_limbah_b3: createForm.perlu_limbah_b3 || createForm.metode_penghapusan === 'limbah_b3',
                uraian_alasan: createForm.uraian_alasan.trim(),
            });
            toast.success(`Usulan penghapusan ${res.data.nomor_penghapusan} berhasil dikirim.`);
            setIsCreateOpen(false);
            loadItems();
            refreshRingkasan();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.aset || d?.detail || 'Gagal mengirim usulan penghapusan.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingCreate(false);
        }
    };

    const handleNilaiSubmit = async (e) => {
        e.preventDefault();
        if (!nilaiTarget) return;
        setSavingAction(true);
        try {
            await api.post(`/aset/penghapusan/${nilaiTarget.id}/nilai/`, {
                tim_penilai: nilaiForm.tim_penilai.trim(),
                tanggal_penilaian: nilaiForm.tanggal_penilaian,
                metode_penghapusan: nilaiForm.metode_penghapusan,
                perlu_limbah_b3: nilaiForm.perlu_limbah_b3 || nilaiForm.metode_penghapusan === 'limbah_b3',
                nilai_taksiran: nilaiForm.nilai_taksiran !== '' ? nilaiForm.nilai_taksiran : null,
                catatan_penilaian: nilaiForm.catatan_penilaian.trim(),
                catatan_limbah_b3: nilaiForm.catatan_limbah_b3.trim(),
            });
            toast.success(`Penilaian tim untuk ${nilaiTarget.nomor_penghapusan} tersimpan.`);
            setNilaiTarget(null);
            loadItems();
            refreshRingkasan();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.catatan_limbah_b3 || d?.detail || 'Gagal menyimpan penilaian tim.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingAction(false);
        }
    };

    const handleSetujuiSubmit = async (e) => {
        e.preventDefault();
        if (!setujuiTarget) return;
        setSavingAction(true);
        try {
            await api.post(`/aset/penghapusan/${setujuiTarget.id}/setujui/`, {
                nomor_sk_persetujuan: setujuiForm.nomor_sk_persetujuan.trim(),
                nama_penyetuju: setujuiForm.nama_penyetuju.trim(),
                tanggal_persetujuan: setujuiForm.tanggal_persetujuan,
                catatan_persetujuan: setujuiForm.catatan_persetujuan.trim(),
            });
            toast.success(`Usulan ${setujuiTarget.nomor_penghapusan} disetujui.`);
            setSetujuiTarget(null);
            loadItems();
            refreshRingkasan();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal menyimpan persetujuan Direktur.');
        } finally {
            setSavingAction(false);
        }
    };

    const handleEksekusiSubmit = async (e) => {
        e.preventDefault();
        if (!eksekusiTarget) return;
        setSavingAction(true);
        try {
            const fd = new FormData();
            if (eksekusiForm.tanggal_pelaksanaan) fd.append('tanggal_pelaksanaan', eksekusiForm.tanggal_pelaksanaan);
            fd.append('pelaksana_penghapusan', eksekusiForm.pelaksana_penghapusan.trim());
            fd.append('nomor_manifest_b3', eksekusiForm.nomor_manifest_b3.trim());
            if (eksekusiForm.nilai_hasil_pelepasan !== '') fd.append('nilai_hasil_pelepasan', eksekusiForm.nilai_hasil_pelepasan);
            fd.append('catatan_pelaksanaan', eksekusiForm.catatan_pelaksanaan.trim());
            fd.append('simpan_ke_dokumen', eksekusiForm.simpan_ke_dokumen ? 'true' : 'false');
            if (eksekusiFile) fd.append('dokumen_bukti', eksekusiFile);

            await api.post(`/aset/penghapusan/${eksekusiTarget.id}/eksekusi/`, fd, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            toast.success(`Penghapusan ${eksekusiTarget.nomor_penghapusan} selesai dieksekusi & status master aset diperbarui.`);
            setEksekusiTarget(null);
            loadItems();
            loadMasterOptions();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal mengeksekusi penghapusan aset.');
        } finally {
            setSavingAction(false);
        }
    };

    const handleTolakSubmit = async (e) => {
        e.preventDefault();
        if (!tolakTarget || !tolakReason.trim()) return;
        setSavingAction(true);
        try {
            await api.post(`/aset/penghapusan/${tolakTarget.id}/tolak/`, {
                catatan_persetujuan: tolakReason.trim(),
            });
            toast.success(`Usulan ${tolakTarget.nomor_penghapusan} ditolak.`);
            setTolakTarget(null);
            loadItems();
            refreshRingkasan();
        } catch (err) {
            toast.error(err.response?.data?.catatan_persetujuan || err.response?.data?.detail || 'Gagal menolak usulan.');
        } finally {
            setSavingAction(false);
        }
    };

    const handleCancel = async (item) => {
        if (!window.confirm(`Batalkan usulan penghapusan ${item.nomor_penghapusan}?`)) return;
        try {
            await api.post(`/aset/penghapusan/${item.id}/batalkan/`);
            toast.success(`Usulan ${item.nomor_penghapusan} dibatalkan.`);
            loadItems();
            refreshRingkasan();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal membatalkan usulan.');
        }
    };

    return (
        <div className="aset-container">
            <div className="aset-header">
                <div className="aset-title-area">
                    <h1>Penghapusan &amp; Afkir Aset</h1>
                    <p className="aset-subtitle">
                        Alur usulan penghapusan, penilaian tim, prosedur limbah B3 Alkes, persetujuan Direktur, eksekusi pelepasan, serta cetak Formulir &amp; Berita Acara.
                    </p>
                </div>
                <div className="aset-actions">
                    <button
                        type="button"
                        className="btn-aset btn-aset-primary"
                        onClick={() => {
                            setCreateForm({
                                aset: '',
                                tanggal_usulan: new Date().toISOString().slice(0, 10),
                                alasan: 'rusak_berat',
                                metode_penghapusan: 'pemusnahan',
                                perlu_limbah_b3: false,
                                uraian_alasan: '',
                            });
                            setIsCreateOpen(true);
                        }}
                    >
                        <Plus size={14} strokeWidth={1.75} /> Usulkan Penghapusan Aset
                    </button>
                </div>
            </div>

            {/* KPI Strip */}
            <div className="aset-stat-bar is-four" style={{ marginBottom: '16px' }}>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Menunggu Penilaian Tim</span>
                    <div className={`aset-stat-val${Number(ringkasan?.menunggu_penilaian_count || 0) > 0 ? ' is-warning' : ''}`}>
                        {Number(ringkasan?.menunggu_penilaian_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">usulan</span>
                    </div>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Menunggu Persetujuan</span>
                    <div className="aset-stat-val">
                        {Number(ringkasan?.dinilai_tim_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">usulan</span>
                    </div>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Siap Eksekusi (Disetujui)</span>
                    <div className={`aset-stat-val${Number(ringkasan?.disetujui_direktur_count || 0) > 0 ? ' is-warning' : ''}`}>
                        {Number(ringkasan?.disetujui_direktur_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">aset</span>
                    </div>
                </div>
                <div className="aset-stat-cell">
                    <span className="aset-stat-label">Dihapuskan Tahun Ini</span>
                    <div className="aset-stat-val is-success">
                        {Number(ringkasan?.selesai_tahun_ini_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">aset</span>
                    </div>
                    {isFinancialViewer && ringkasan?.total_nilai_buku_dihapus_tahun_ini != null && (
                        <span className="aset-stat-sub">Nilai buku: {formatRp(ringkasan?.total_nilai_buku_dihapus_tahun_ini)}</span>
                    )}
                </div>
            </div>

            {/* Filter Bar */}
            <div className="aset-filter-bar">
                <div className="aset-search-input-wrapper">
                    <Search size={14} className="aset-search-icon" />
                    <input
                        type="text"
                        className="aset-search-input"
                        placeholder="Cari nomor HPS, kode aset, nama barang, atau nomor SK..."
                        value={q}
                        onChange={e => { setQ(e.target.value); setPage(1); }}
                    />
                </div>
                <AsetMultiSelect
                    options={STATUS_OPTIONS}
                    selected={filterStatus}
                    onChange={(next) => { setFilterStatus(next); setPage(1); }}
                    placeholder="Semua Status"
                    title="Filter Status (Multi-pilih)"
                    countLabel="Status Dipilih"
                />
                <select className="aset-select" value={filterAlasan} onChange={e => { setFilterAlasan(e.target.value); setPage(1); }}>
                    <option value="">Semua Alasan</option>
                    {ALASAN_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <select className="aset-select" value={filterMetode} onChange={e => { setFilterMetode(e.target.value); setPage(1); }}>
                    <option value="">Semua Metode</option>
                    {METODE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                {canFilterUnits && (
                    <select className="aset-select" value={filterUnit} onChange={e => { setFilterUnit(e.target.value); setPage(1); }}>
                        <option value="">Semua Unit</option>
                        {units.map(u => <option key={u.id} value={u.id}>{u.nama}</option>)}
                    </select>
                )}
            </div>

            {/* Table */}
            <div className="aset-table-borderless">
                <table className="aset-table-stripe">
                    <thead>
                        <tr>
                            <th style={{ width: '130px' }}>No. Usulan</th>
                            <th>Aset</th>
                            <th>Alasan &amp; Metode</th>
                            <th style={{ width: '130px' }}>Tanggal</th>
                            <th style={{ width: '185px' }}>Status</th>
                            <th className="aset-col-aksi" style={{ width: '215px' }}>Aksi</th>
                        </tr>
                    </thead>
                    <tbody>
                        {loading ? (
                            <tr><td colSpan={6} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">Memuat daftar usulan penghapusan...</td></tr>
                        ) : items.length === 0 ? (
                            <tr><td colSpan={6} style={{ textAlign: 'center', padding: '34px' }} className="aset-cell-muted">Belum ada usulan penghapusan / pemusnahan aset.</td></tr>
                        ) : items.map(item => {
                            const tone = getStatusTone(item.status);
                            return (
                                <tr key={item.id}>
                                    <td className="aset-code-cell">
                                        <div>{item.nomor_penghapusan}</div>
                                        {item.perlu_limbah_b3 && (
                                            <span style={{ fontSize: '10px', color: '#fbbf24', fontWeight: 600 }}>Limbah B3</span>
                                        )}
                                    </td>
                                    <td>
                                        <div className="aset-cell-title">{item.aset_kode} — {item.aset_nama}</div>
                                        <div className="aset-cell-sub">
                                            {item.aset_unit_nama || '-'} ({item.aset_lokasi || '-'}) &bull; Kondisi {item.kondisi_saat_usulan_pedoman}
                                        </div>
                                    </td>
                                    <td>
                                        <div className="aset-cell-title" style={{ fontSize: '12.5px' }}>{item.alasan_label}</div>
                                        <div className="aset-cell-sub">
                                            {item.metode_label}
                                            {item.nilai_buku_snapshot !== null ? ` • NBV: ${formatRp(item.nilai_buku_snapshot)}` : ''}
                                        </div>
                                    </td>
                                    <td>
                                        <div>{formatIndoDate(item.tanggal_usulan)}</div>
                                        {item.tanggal_pelaksanaan && (
                                            <div className="aset-cell-sub">Eksekusi: {formatIndoDate(item.tanggal_pelaksanaan)}</div>
                                        )}
                                    </td>
                                    <td>
                                        <span style={{
                                            display: 'inline-flex',
                                            padding: '3px 9px',
                                            borderRadius: '999px',
                                            fontSize: '11px',
                                            fontWeight: 600,
                                            background: tone.bg,
                                            color: tone.color,
                                            border: `1px solid ${tone.border}`,
                                        }}>
                                            {item.status_label}
                                        </span>
                                    </td>
                                    <td className="aset-col-aksi">
                                        <div style={{ display: 'flex', gap: '5px', flexWrap: 'wrap' }}>
                                            <button
                                                type="button"
                                                className="btn-aset btn-aset-secondary"
                                                style={{ padding: '4px 7px', fontSize: '11px' }}
                                                onClick={() => setDetailTarget(item)}
                                                title="Detail riwayat penghapusan"
                                            >
                                                <Eye size={13} />
                                            </button>

                                            {isAsetAdmin && item.status === 'menunggu_penilaian' && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-primary"
                                                    style={{ padding: '4px 8px', fontSize: '11px' }}
                                                    onClick={() => {
                                                        setNilaiTarget(item);
                                                        setNilaiForm({
                                                            tim_penilai: user?.full_name || user?.nama || '',
                                                            tanggal_penilaian: new Date().toISOString().slice(0, 10),
                                                            metode_penghapusan: item.metode_penghapusan,
                                                            perlu_limbah_b3: item.perlu_limbah_b3,
                                                            nilai_taksiran: '',
                                                            catatan_penilaian: '',
                                                            catatan_limbah_b3: '',
                                                        });
                                                    }}
                                                >
                                                    <ClipboardCheck size={12} /> Nilai
                                                </button>
                                            )}

                                            {isAsetAdmin && item.status === 'dinilai_tim' && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-primary"
                                                    style={{ padding: '4px 8px', fontSize: '11px' }}
                                                    onClick={() => {
                                                        setSetujuiTarget(item);
                                                        setSetujuiForm({
                                                            nomor_sk_persetujuan: '',
                                                            nama_penyetuju: 'Dr. dr. H. M. Sadik Sahil, M.Kes, M.K.M',
                                                            tanggal_persetujuan: new Date().toISOString().slice(0, 10),
                                                            catatan_persetujuan: '',
                                                        });
                                                    }}
                                                >
                                                    <CheckCircle2 size={12} /> Setujui
                                                </button>
                                            )}

                                            {isAsetAdmin && item.status === 'disetujui_direktur' && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-primary"
                                                    style={{ padding: '4px 8px', fontSize: '11px', background: '#059669' }}
                                                    onClick={() => {
                                                        setEksekusiTarget(item);
                                                        setEksekusiForm({
                                                            tanggal_pelaksanaan: new Date().toISOString().slice(0, 10),
                                                            pelaksana_penghapusan: user?.full_name || user?.nama || '',
                                                            nomor_manifest_b3: '',
                                                            nilai_hasil_pelepasan: '',
                                                            catatan_pelaksanaan: '',
                                                            simpan_ke_dokumen: true,
                                                        });
                                                        setEksekusiFile(null);
                                                    }}
                                                >
                                                    <Trash2 size={12} /> Eksekusi
                                                </button>
                                            )}

                                            {isAsetAdmin && (item.status === 'menunggu_penilaian' || item.status === 'dinilai_tim') && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-secondary"
                                                    style={{ padding: '4px 7px', fontSize: '11px', color: '#fb7185' }}
                                                    onClick={() => { setTolakTarget(item); setTolakReason(''); }}
                                                    title="Tolak usulan"
                                                >
                                                    <XCircle size={13} />
                                                </button>
                                            )}

                                            {item.status === 'menunggu_penilaian' && (isAsetAdmin || item.diajukan_oleh === user?.id) && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-secondary"
                                                    style={{ padding: '4px 7px', fontSize: '11px' }}
                                                    onClick={() => handleCancel(item)}
                                                    title="Batalkan usulan"
                                                >
                                                    <Ban size={13} />
                                                </button>
                                            )}

                                            {item.status !== 'dibatalkan' && item.status !== 'ditolak' && (
                                                <button
                                                    type="button"
                                                    className="btn-aset btn-aset-secondary"
                                                    style={{ padding: '4px 7px', fontSize: '11px' }}
                                                    onClick={() => item.status === 'selesai' ? printBaPenghapusan(item) : printFormulirUsulanPenghapusan(item)}
                                                    title={item.status === 'selesai' ? 'Cetak BA Penghapusan (Doc #15)' : 'Cetak Formulir Usulan (Doc #14)'}
                                                >
                                                    <Printer size={13} />
                                                </button>
                                            )}
                                        </div>
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                </table>
            </div>

            {total > 0 && (
                <SimplePagination
                    className="aset-pagination"
                    page={page}
                    pageSize={pageSize}
                    total={total}
                    onPageChange={setPage}
                    onPageSizeChange={(sz) => { setPageSize(sz); setPage(1); }}
                />
            )}

            {/* Modal Buat Usulan Penghapusan */}
            {isCreateOpen && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingCreate && setIsCreateOpen(false)}>
                    <div className="aset-modal-content" style={{ maxWidth: '600px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Usulkan Penghapusan / Pemusnahan Aset</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingCreate && setIsCreateOpen(false)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleCreate}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Pilih Aset Terverifikasi *</label>
                                    <SearchableSelect
                                        options={disposableAssetOptions}
                                        value={createForm.aset}
                                        onChange={handleAssetPick}
                                        placeholder="-- Cari kode atau nama aset --"
                                        searchPlaceholder="Ketik kode / nama aset..."
                                        required
                                    />
                                    {selectedCreateAsset && (
                                        <div style={{ fontSize: '11.5px', color: 'var(--gdg-muted)', marginTop: '4px' }}>
                                            Unit: <strong>{selectedCreateAsset.unit_nama}</strong> ({selectedCreateAsset.ruangan_nama || selectedCreateAsset.lokasi_teks || '-'}) &bull; Kondisi: <strong>{selectedCreateAsset.kondisi_pedoman || selectedCreateAsset.status_kelayakan}</strong>
                                        </div>
                                    )}
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Usulan *</label>
                                        <DateField
                                            value={createForm.tanggal_usulan}
                                            onChange={val => setCreateForm({ ...createForm, tanggal_usulan: val })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Alasan Penghapusan *</label>
                                        <select
                                            className="aset-form-select"
                                            value={createForm.alasan}
                                            onChange={e => setCreateForm({ ...createForm, alasan: e.target.value })}
                                        >
                                            {ALASAN_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                                        </select>
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Usulan Metode Penghapusan *</label>
                                    <select
                                        className="aset-form-select"
                                        value={createForm.metode_penghapusan}
                                        onChange={e => {
                                            const m = e.target.value;
                                            setCreateForm(prev => ({
                                                ...prev,
                                                metode_penghapusan: m,
                                                perlu_limbah_b3: m === 'limbah_b3' ? true : prev.perlu_limbah_b3,
                                            }));
                                        }}
                                    >
                                        {METODE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                                    </select>
                                </div>
                                <label style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '12px', fontSize: '12.5px', cursor: 'pointer' }}>
                                    <input
                                        type="checkbox"
                                        checked={createForm.perlu_limbah_b3}
                                        onChange={e => setCreateForm({ ...createForm, perlu_limbah_b3: e.target.checked })}
                                    />
                                    <span>Memerlukan prosedur limbah B3 / keselamatan khusus (wajib untuk Alat Kesehatan &amp; limbah elektronik)</span>
                                </label>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Uraian Pertimbangan &amp; Kondisi Fisik *</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={3}
                                        value={createForm.uraian_alasan}
                                        onChange={e => setCreateForm({ ...createForm, uraian_alasan: e.target.value })}
                                        placeholder="Jelaskan kerusakan, hasil inspeksi teknisi, atau alasan aset diusulkan dihapuskan..."
                                        required
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setIsCreateOpen(false)} disabled={savingCreate}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingCreate}>
                                    {savingCreate ? 'Mengirim...' : 'Kirim Usulan Penghapusan'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Penilaian Tim */}
            {nilaiTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingAction && setNilaiTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '580px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Penilaian Tim Penghapusan — {nilaiTarget.nomor_penghapusan}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingAction && setNilaiTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleNilaiSubmit}>
                            <div className="aset-modal-body">
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nama / Tim Penilai</label>
                                        <input type="text" className="aset-form-input" value={nilaiForm.tim_penilai} onChange={e => setNilaiForm({ ...nilaiForm, tim_penilai: e.target.value })} />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Penilaian</label>
                                        <DateField value={nilaiForm.tanggal_penilaian} onChange={val => setNilaiForm({ ...nilaiForm, tanggal_penilaian: val })} />
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Metode Final Rekomendasi</label>
                                        <select
                                            className="aset-form-select"
                                            value={nilaiForm.metode_penghapusan}
                                            onChange={e => setNilaiForm({ ...nilaiForm, metode_penghapusan: e.target.value, perlu_limbah_b3: e.target.value === 'limbah_b3' ? true : nilaiForm.perlu_limbah_b3 })}
                                        >
                                            {METODE_OPTIONS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                                        </select>
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nilai Taksiran Sisa (Rp, Opsional)</label>
                                        <input type="number" min={0} className="aset-form-input" value={nilaiForm.nilai_taksiran} onChange={e => setNilaiForm({ ...nilaiForm, nilai_taksiran: e.target.value })} placeholder="0 jika dimusnahkan" />
                                    </div>
                                </div>
                                <label style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '10px', fontSize: '12.5px', cursor: 'pointer' }}>
                                    <input
                                        type="checkbox"
                                        checked={nilaiForm.perlu_limbah_b3}
                                        onChange={e => setNilaiForm({ ...nilaiForm, perlu_limbah_b3: e.target.checked })}
                                    />
                                    <span>Memerlukan prosedur limbah B3 / keselamatan khusus</span>
                                </label>
                                {nilaiForm.perlu_limbah_b3 && (
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Catatan Penanganan Limbah B3 / Keselamatan *</label>
                                        <textarea
                                            className="aset-form-input"
                                            rows={2}
                                            value={nilaiForm.catatan_limbah_b3}
                                            onChange={e => setNilaiForm({ ...nilaiForm, catatan_limbah_b3: e.target.value })}
                                            placeholder="Wajib diisi: jelaskan pihak ketiga B3 berizin / pemusnahan komponen elektronik-medis..."
                                            required
                                        />
                                    </div>
                                )}
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Catatan Hasil Penilaian Tim</label>
                                    <textarea className="aset-form-input" rows={2} value={nilaiForm.catatan_penilaian} onChange={e => setNilaiForm({ ...nilaiForm, catatan_penilaian: e.target.value })} />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setNilaiTarget(null)} disabled={savingAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingAction}>Simpan Hasil Penilaian</button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Persetujuan Direktur */}
            {setujuiTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingAction && setSetujuiTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '520px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Persetujuan Direktur — {setujuiTarget.nomor_penghapusan}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingAction && setSetujuiTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleSetujuiSubmit}>
                            <div className="aset-modal-body">
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nomor SK / Surat Persetujuan</label>
                                        <input type="text" className="aset-form-input" value={setujuiForm.nomor_sk_persetujuan} onChange={e => setSetujuiForm({ ...setujuiForm, nomor_sk_persetujuan: e.target.value })} placeholder="Contoh: SK/RSSAMS/DIR/01/2026" />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Persetujuan</label>
                                        <DateField value={setujuiForm.tanggal_persetujuan} onChange={val => setSetujuiForm({ ...setujuiForm, tanggal_persetujuan: val })} />
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Nama Pejabat Penyetuju</label>
                                    <input type="text" className="aset-form-input" value={setujuiForm.nama_penyetuju} onChange={e => setSetujuiForm({ ...setujuiForm, nama_penyetuju: e.target.value })} />
                                </div>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Catatan Persetujuan</label>
                                    <textarea className="aset-form-input" rows={2} value={setujuiForm.catatan_persetujuan} onChange={e => setSetujuiForm({ ...setujuiForm, catatan_persetujuan: e.target.value })} />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setSetujuiTarget(null)} disabled={savingAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingAction}>Catat Persetujuan Direktur</button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Eksekusi Penghapusan */}
            {eksekusiTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingAction && setEksekusiTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '560px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Eksekusi Penghapusan — {eksekusiTarget.nomor_penghapusan}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingAction && setEksekusiTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleEksekusiSubmit}>
                            <div className="aset-modal-body">
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Pelaksanaan *</label>
                                        <DateField value={eksekusiForm.tanggal_pelaksanaan} onChange={val => setEksekusiForm({ ...eksekusiForm, tanggal_pelaksanaan: val })} />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Pelaksana / Tim Penghapusan</label>
                                        <input type="text" className="aset-form-input" value={eksekusiForm.pelaksana_penghapusan} onChange={e => setEksekusiForm({ ...eksekusiForm, pelaksana_penghapusan: e.target.value })} />
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nomor Manifest Limbah B3 (Jika Ada)</label>
                                        <input type="text" className="aset-form-input" value={eksekusiForm.nomor_manifest_b3} onChange={e => setEksekusiForm({ ...eksekusiForm, nomor_manifest_b3: e.target.value })} />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nilai Hasil Pelepasan / Lelang (Rp)</label>
                                        <input type="number" min={0} className="aset-form-input" value={eksekusiForm.nilai_hasil_pelepasan} onChange={e => setEksekusiForm({ ...eksekusiForm, nilai_hasil_pelepasan: e.target.value })} />
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Upload Berita Acara / Foto Bukti Pemusnahan</label>
                                    <input
                                        type="file"
                                        accept="image/*,.pdf"
                                        className="aset-form-input"
                                        onChange={async e => {
                                            const inputEl = e.target;
                                            const rawFile = inputEl.files?.[0];
                                            if (!rawFile) { setEksekusiFile(null); return; }
                                            const { file, error } = await prepareAsetImageFile(rawFile, { allowDocument: true });
                                            if (error || !file) { toast.error(error || 'File tidak valid.'); inputEl.value = ''; return; }
                                            setEksekusiFile(file);
                                        }}
                                    />
                                    <AsetFileMetaInfo file={eksekusiFile} asCard />
                                </div>
                                <label style={{ display: 'flex', gap: '8px', alignItems: 'center', marginBottom: '10px', fontSize: '12.5px', cursor: 'pointer' }}>
                                    <input
                                        type="checkbox"
                                        checked={eksekusiForm.simpan_ke_dokumen}
                                        onChange={e => setEksekusiForm({ ...eksekusiForm, simpan_ke_dokumen: e.target.checked })}
                                    />
                                    <span>Arsipkan file bukti otomatis ke Dokumen &amp; Arsip Aset</span>
                                </label>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Catatan Pelaksanaan</label>
                                    <textarea className="aset-form-input" rows={2} value={eksekusiForm.catatan_pelaksanaan} onChange={e => setEksekusiForm({ ...eksekusiForm, catatan_pelaksanaan: e.target.value })} />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setEksekusiTarget(null)} disabled={savingAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingAction}>Finalisasi Eksekusi Penghapusan</button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Tolak */}
            {tolakTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingAction && setTolakTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '460px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Tolak Usulan — {tolakTarget.nomor_penghapusan}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingAction && setTolakTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleTolakSubmit}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Alasan Penolakan *</label>
                                    <textarea className="aset-form-input" rows={3} value={tolakReason} onChange={e => setTolakReason(e.target.value)} required />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setTolakTarget(null)} disabled={savingAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingAction}>Tolak Usulan</button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Detail Penghapusan */}
            {detailTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => setDetailTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '620px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Detail Penghapusan — {detailTarget.nomor_penghapusan}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => setDetailTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <div className="aset-modal-body" style={{ display: 'flex', flexDirection: 'column', gap: '10px', fontSize: '13px' }}>
                            <div><strong>Aset:</strong> {detailTarget.aset_kode} — {detailTarget.aset_nama} ({detailTarget.aset_unit_nama})</div>
                            <div><strong>Status:</strong> {detailTarget.status_label}</div>
                            <div><strong>Alasan:</strong> {detailTarget.alasan_label} — {detailTarget.uraian_alasan}</div>
                            <div><strong>Metode:</strong> {detailTarget.metode_label}{detailTarget.perlu_limbah_b3 ? ' (Prosedur B3)' : ''}</div>
                            {detailTarget.nilai_buku_snapshot !== null && (
                                <div><strong>Snapshot Finansial:</strong> Perolehan {formatRp(detailTarget.harga_perolehan_snapshot)} | Nilai Buku {formatRp(detailTarget.nilai_buku_snapshot)}</div>
                            )}
                            {detailTarget.tim_penilai && (
                                <div><strong>Penilaian Tim:</strong> {detailTarget.tim_penilai} ({formatIndoDate(detailTarget.tanggal_penilaian)}) — {detailTarget.catatan_penilaian || '-'}</div>
                            )}
                            {detailTarget.catatan_limbah_b3 && (
                                <div><strong>Prosedur Limbah B3:</strong> {detailTarget.catatan_limbah_b3}</div>
                            )}
                            {detailTarget.tanggal_persetujuan && (
                                <div><strong>Persetujuan:</strong> {detailTarget.nama_penyetuju} (SK: {detailTarget.nomor_sk_persetujuan || '-'}, {formatIndoDate(detailTarget.tanggal_persetujuan)})</div>
                            )}
                            {detailTarget.tanggal_pelaksanaan && (
                                <div><strong>Eksekusi:</strong> {formatIndoDate(detailTarget.tanggal_pelaksanaan)} oleh {detailTarget.pelaksana_penghapusan || detailTarget.dieksekusi_oleh_nama || '-'} {detailTarget.nomor_manifest_b3 ? `• Manifest B3: ${detailTarget.nomor_manifest_b3}` : ''}</div>
                            )}
                            {detailTarget.dokumen_bukti && (
                                <div>
                                    <a href={detailTarget.dokumen_bukti} target="_blank" rel="noreferrer" className="btn-aset btn-aset-secondary" style={{ display: 'inline-flex', marginTop: '4px' }}>
                                        Unduh Dokumen Bukti
                                    </a>
                                </div>
                            )}
                        </div>
                        <div className="aset-modal-footer">
                            {detailTarget.status !== 'dibatalkan' && detailTarget.status !== 'ditolak' && (
                                <button
                                    type="button"
                                    className="btn-aset btn-aset-secondary"
                                    onClick={() => detailTarget.status === 'selesai' ? printBaPenghapusan(detailTarget) : printFormulirUsulanPenghapusan(detailTarget)}
                                >
                                    <Printer size={14} /> {detailTarget.status === 'selesai' ? 'Cetak BA Penghapusan' : 'Cetak Formulir Usulan'}
                                </button>
                            )}
                            <button type="button" className="btn-aset btn-aset-primary" onClick={() => setDetailTarget(null)}>Tutup</button>
                        </div>
                    </div>
                </div>,
                document.body
            )}
        </div>
    );
}
