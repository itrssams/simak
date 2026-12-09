import React, { useState, useEffect, useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useLocation } from 'react-router-dom';
import {
    ArrowLeftRight,
    Plus,
    Search,
    CheckCircle2,
    XCircle,
    Printer,
    RotateCcw,
    Ban,
    X,
    ArrowRight,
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
    getAccessibleUnitIds,
} from './asetPermissions';
import { prepareAsetImageFile } from './asetFormat';
import AsetFileMetaInfo from './AsetFileMetaInfo';
import './Aset.css';

const MUTASI_STATUS_OPTIONS = [
    { value: 'menunggu_verifikasi', label: 'Menunggu Verifikasi' },
    { value: 'disetujui', label: 'Disetujui (Menunggu Serah Terima)' },
    { value: 'selesai', label: 'Selesai (Serah Terima)' },
    { value: 'ditolak', label: 'Ditolak' },
    { value: 'dibatalkan', label: 'Dibatalkan' },
];

const PEMINJAMAN_STATUS_OPTIONS = [
    { value: 'menunggu_persetujuan', label: 'Menunggu Persetujuan' },
    { value: 'dipinjam', label: 'Sedang Dipinjam' },
    { value: 'dikembalikan', label: 'Sudah Dikembalikan' },
    { value: 'ditolak', label: 'Ditolak' },
    { value: 'dibatalkan', label: 'Dibatalkan' },
];

const GRADE_OPTIONS = [
    { value: 'A', label: 'Grade A — Sangat Layak (Baik)' },
    { value: 'B', label: 'Grade B — Layak (Baik)' },
    { value: 'C', label: 'Grade C — Cukup Layak (Rusak Ringan)' },
    { value: 'D', label: 'Grade D — Kurang Layak (Rusak Ringan)' },
    { value: 'E', label: 'Grade E — Tidak Layak (Rusak Berat)' },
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

function printBaDocument({ title, docHeading, nomor, bodyHtml }) {
    const printWindow = window.open('', '', 'width=900,height=780');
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
                    body { font-family: "Segoe UI", Arial, sans-serif; color: #000; margin: 0; padding: 8px; font-size: 10.5pt; line-height: 1.45; }
                    .kop { display: flex; align-items: center; gap: 14px; padding-bottom: 8px; }
                    .kop img { width: 58px; height: 58px; object-fit: contain; }
                    .kop-center { flex: 1; text-align: center; }
                    .kop-title { font-size: 13.5pt; font-weight: 800; text-transform: uppercase; letter-spacing: 0.4px; }
                    .kop-sub { font-size: 9.5pt; font-weight: 700; margin-top: 2px; }
                    .kop-addr { font-size: 8.5pt; color: #333; margin-top: 2px; }
                    .divider { border-top: 2.5px solid #000; border-bottom: 1px solid #000; height: 4px; margin-bottom: 14px; }
                    .doc-title { text-align: center; margin-bottom: 14px; }
                    .doc-title h2 { margin: 0; font-size: 12.5pt; text-decoration: underline; text-transform: uppercase; }
                    .doc-title .no { font-size: 9.5pt; margin-top: 3px; font-weight: 600; }
                    table.info { width: 100%; border-collapse: collapse; margin: 10px 0 14px; }
                    table.info th, table.info td { border: 1px solid #222; padding: 6px 8px; font-size: 10pt; vertical-align: top; text-align: left; }
                    table.info th { background: #f3f4f6; width: 28%; font-weight: 600; }
                    .signs { display: flex; justify-content: space-between; gap: 16px; margin-top: 28px; text-align: center; font-size: 9.5pt; }
                    .sign-col { flex: 1; }
                    .sign-space { height: 58px; }
                    .sign-line { font-weight: 700; text-decoration: underline; }
                    .note { margin-top: 18px; font-size: 8.5pt; color: #444; border-top: 1px dashed #999; padding-top: 6px; }
                </style>
            </head>
            <body>
                <div class="kop">
                    <img src="${origin}/logo.png" alt="Logo RS" onerror="this.style.display='none'" />
                    <div class="kop-center">
                        <div class="kop-title">RUMAH SAKIT SIAGA AL-MUNAWWARAH SAMARINDA</div>
                        <div class="kop-sub">BAGIAN UMUM / KOORDINATOR MANAJEMEN ASET</div>
                        <div class="kop-addr">Jl. Ramania No. 3 Samarinda, Kalimantan Timur 75123 &bull; Telp: (0541) 743000</div>
                    </div>
                </div>
                <div class="divider"></div>
                <div class="doc-title">
                    <h2>${escapeHtml(docHeading)}</h2>
                    <div class="no">Nomor: ${escapeHtml(nomor)}</div>
                </div>
                ${bodyHtml}
                <script>
                    window.onload = function() { window.print(); window.close(); };
                </script>
            </body>
        </html>
    `);
    printWindow.document.close();
}

export default function AsetMutasiPeminjaman() {
    const { user } = useAuth();
    const toast = useToast();
    const location = useLocation();
    const queryParams = new URLSearchParams(location.search);

    const isAsetAdmin = isAsetManagerUser(user);
    const isFinancialViewer = isFinancialViewerUser(user);
    const accessibleUnitIds = getAccessibleUnitIds(user);
    const canFilterUnits = Boolean(
        isAsetAdmin || isFinancialViewer || (Array.isArray(accessibleUnitIds) && accessibleUnitIds.length > 1)
    );

    const initialTab = queryParams.get('tab') === 'peminjaman' ? 'peminjaman' : 'mutasi';
    const [tab, setTab] = useState(initialTab);

    // Master reference data
    const [units, setUnits] = useState([]);
    const [ruanganList, setRuanganList] = useState([]);
    const [verifiedAssets, setVerifiedAssets] = useState([]);

    // ── Mutasi State ──
    const [mutasiList, setMutasiList] = useState([]);
    const [mutasiRingkasan, setMutasiRingkasan] = useState(null);
    const [loadingMutasi, setLoadingMutasi] = useState(false);
    const [mutQ, setMutQ] = useState('');
    const [mutStatus, setMutStatus] = useState([]);
    const [mutUnit, setMutUnit] = useState('');
    const [mutPage, setMutPage] = useState(1);
    const [mutPageSize, setMutPageSize] = useState(15);
    const [mutTotal, setMutTotal] = useState(0);

    // Modal Ajukan Mutasi
    const [isMutFormOpen, setIsMutFormOpen] = useState(false);
    const [savingMutForm, setSavingMutForm] = useState(false);
    const [mutForm, setMutForm] = useState({
        aset: '',
        unit_tujuan: '',
        ruangan_tujuan: '',
        lokasi_tujuan: '',
        tanggal_pengajuan: new Date().toISOString().slice(0, 10),
        penanggung_jawab_asal: '',
        penanggung_jawab_tujuan: '',
        alasan_mutasi: '',
    });

    // Modal Setujui / Serah Terima / Tolak Mutasi
    const [mutApproveTarget, setMutApproveTarget] = useState(null);
    const [mutApproveMode, setMutApproveMode] = useState('setujui'); // 'setujui' | 'serah_terima'
    const [mutApproveForm, setMutApproveForm] = useState({
        catatan_persetujuan: '',
        langsung_selesai: true,
        tanggal_serah_terima: new Date().toISOString().slice(0, 10),
    });
    const [mutFotoFile, setMutFotoFile] = useState(null);
    const [mutRejectTarget, setMutRejectTarget] = useState(null);
    const [mutRejectReason, setMutRejectReason] = useState('');
    const [savingMutAction, setSavingMutAction] = useState(false);

    // ── Peminjaman State ──
    const [pjmList, setPjmList] = useState([]);
    const [pjmRingkasan, setPjmRingkasan] = useState(null);
    const [loadingPjm, setLoadingPjm] = useState(false);
    const [pjmQ, setPjmQ] = useState('');
    const [pjmStatus, setPjmStatus] = useState([]);
    const [pjmTipe, setPjmTipe] = useState('');
    const [pjmTempo, setPjmTempo] = useState(queryParams.get('tempo') || '');
    const [pjmPage, setPjmPage] = useState(1);
    const [pjmPageSize, setPjmPageSize] = useState(15);
    const [pjmTotal, setPjmTotal] = useState(0);

    // Modal Ajukan Peminjaman
    const [isPjmFormOpen, setIsPjmFormOpen] = useState(false);
    const [savingPjmForm, setSavingPjmForm] = useState(false);
    const [pjmForm, setPjmForm] = useState({
        aset: '',
        peminjam_tipe: 'internal',
        unit_peminjam: '',
        nama_peminjam: '',
        kontak_peminjam: '',
        tanggal_pinjam: new Date().toISOString().slice(0, 10),
        tanggal_rencana_kembali: '',
        keperluan: '',
    });

    // Modal Setujui / Tolak / Kembalikan Peminjaman
    const [pjmApproveTarget, setPjmApproveTarget] = useState(null);
    const [pjmApproveNote, setPjmApproveNote] = useState('');
    const [pjmPinjamFile, setPjmPinjamFile] = useState(null);
    const [pjmRejectTarget, setPjmRejectTarget] = useState(null);
    const [pjmRejectReason, setPjmRejectReason] = useState('');
    const [pjmReturnTarget, setPjmReturnTarget] = useState(null);
    const [pjmReturnForm, setPjmReturnForm] = useState({
        tanggal_kembali_aktual: new Date().toISOString().slice(0, 10),
        kondisi_kembali: 'A',
        catatan_kembali: '',
    });
    const [pjmReturnFile, setPjmReturnFile] = useState(null);
    const [savingPjmAction, setSavingPjmAction] = useState(false);

    const anyModalOpen = Boolean(
        isMutFormOpen || mutApproveTarget || mutRejectTarget ||
        isPjmFormOpen || pjmApproveTarget || pjmRejectTarget || pjmReturnTarget
    );
    useBodyScrollLock(anyModalOpen, () => {
        if (!savingMutForm && !savingMutAction && !savingPjmForm && !savingPjmAction) {
            setIsMutFormOpen(false);
            setMutApproveTarget(null);
            setMutRejectTarget(null);
            setIsPjmFormOpen(false);
            setPjmApproveTarget(null);
            setPjmRejectTarget(null);
            setPjmReturnTarget(null);
        }
    });

    useEffect(() => {
        loadMasterOptions();
    }, []);

    useEffect(() => {
        loadMutasi();
    }, [mutPage, mutPageSize, mutQ, mutStatus, mutUnit]);

    useEffect(() => {
        loadPeminjaman();
    }, [pjmPage, pjmPageSize, pjmQ, pjmStatus, pjmTipe, pjmTempo]);

    const loadMasterOptions = async () => {
        try {
            const [uRes, rRes, aRes, mSum, pSum] = await Promise.all([
                api.get('/users/units/'),
                api.get('/aset/ruangan/'),
                api.get('/aset/aset/', { params: { status_verifikasi: 'terverifikasi' } }),
                api.get('/aset/mutasi/ringkasan/'),
                api.get('/aset/peminjaman/ringkasan/'),
            ]);
            setUnits(uRes.data.results || uRes.data || []);
            setRuanganList(rRes.data.results || rRes.data || []);
            setVerifiedAssets(aRes.data.results || aRes.data || []);
            setMutasiRingkasan(mSum.data);
            setPjmRingkasan(pSum.data);
        } catch (err) {
            console.error('Failed to load master data for mutasi/peminjaman', err);
        }
    };

    const refreshAllCounts = async () => {
        try {
            const [aRes, mSum, pSum] = await Promise.all([
                api.get('/aset/aset/', { params: { status_verifikasi: 'terverifikasi' } }),
                api.get('/aset/mutasi/ringkasan/'),
                api.get('/aset/peminjaman/ringkasan/'),
            ]);
            setVerifiedAssets(aRes.data.results || aRes.data || []);
            setMutasiRingkasan(mSum.data);
            setPjmRingkasan(pSum.data);
        } catch (err) {
            console.error('Failed to refresh mutasi/peminjaman counts', err);
        }
    };

    const loadMutasi = async () => {
        setLoadingMutasi(true);
        try {
            const params = { page: mutPage, page_size: mutPageSize };
            if (mutQ.trim()) params.q = mutQ.trim();
            if (mutStatus.length > 0) params.status = mutStatus.join(',');
            if (mutUnit) params.unit_id = mutUnit;
            const res = await api.get('/aset/mutasi/', { params });
            if (res.data && res.data.results) {
                setMutasiList(res.data.results);
                setMutTotal(res.data.count || 0);
            } else {
                const list = Array.isArray(res.data) ? res.data : [];
                setMutasiList(list);
                setMutTotal(list.length);
            }
        } catch {
            toast.error('Gagal memuat daftar mutasi aset.');
        } finally {
            setLoadingMutasi(false);
        }
    };

    const loadPeminjaman = async () => {
        setLoadingPjm(true);
        try {
            const params = { page: pjmPage, page_size: pjmPageSize };
            if (pjmQ.trim()) params.q = pjmQ.trim();
            if (pjmStatus.length > 0) params.status = pjmStatus.join(',');
            if (pjmTipe) params.peminjam_tipe = pjmTipe;
            if (pjmTempo) params.tempo = pjmTempo;
            const res = await api.get('/aset/peminjaman/', { params });
            if (res.data && res.data.results) {
                setPjmList(res.data.results);
                setPjmTotal(res.data.count || 0);
            } else {
                const list = Array.isArray(res.data) ? res.data : [];
                setPjmList(list);
                setPjmTotal(list.length);
            }
        } catch {
            toast.error('Gagal memuat daftar peminjaman aset.');
        } finally {
            setLoadingPjm(false);
        }
    };

    const mutableAsetOptions = useMemo(() => {
        return verifiedAssets
            .filter(a => !['dipinjamkan', 'afkir', 'hilang', 'dijual'].includes(a.status_aset))
            .map(a => ({
                value: String(a.id),
                label: `${a.kode_aset} — ${a.deskripsi}`,
                subtext: `${a.unit_nama || '-'} • ${a.ruangan_nama || a.lokasi_teks || '-'}`,
            }));
    }, [verifiedAssets]);

    const borrowableAsetOptions = useMemo(() => {
        return verifiedAssets
            .filter(a => a.status_aset === 'aktif')
            .map(a => ({
                value: String(a.id),
                label: `${a.kode_aset} — ${a.deskripsi}`,
                subtext: `${a.unit_nama || '-'} • ${a.ruangan_nama || a.lokasi_teks || '-'}`,
            }));
    }, [verifiedAssets]);

    const filteredTargetRooms = useMemo(() => {
        return ruanganList.filter(r => r.is_active !== false);
    }, [ruanganList]);

    const handleMutFileSelect = async (e, setter) => {
        const inputEl = e.target;
        const rawFile = inputEl.files?.[0];
        if (!rawFile) {
            setter(null);
            return;
        }
        const { file, error } = await prepareAsetImageFile(rawFile);
        if (error || !file) {
            toast.error(error || 'Format foto tidak valid.');
            inputEl.value = '';
            setter(null);
            return;
        }
        setter(file);
    };

    const selectedMutAsset = useMemo(
        () => verifiedAssets.find(a => String(a.id) === String(mutForm.aset)) || null,
        [verifiedAssets, mutForm.aset]
    );

    // ── Mutasi Handlers ──
    const handleCreateMutasi = async (e) => {
        e.preventDefault();
        if (!mutForm.aset || !mutForm.unit_tujuan || !mutForm.alasan_mutasi.trim()) {
            toast.error('Aset, unit tujuan, dan alasan mutasi wajib diisi.');
            return;
        }
        setSavingMutForm(true);
        try {
            const payload = {
                aset: Number(mutForm.aset),
                unit_tujuan: Number(mutForm.unit_tujuan),
                ruangan_tujuan: mutForm.ruangan_tujuan ? Number(mutForm.ruangan_tujuan) : null,
                lokasi_tujuan: mutForm.lokasi_tujuan.trim(),
                tanggal_pengajuan: mutForm.tanggal_pengajuan,
                penanggung_jawab_asal: mutForm.penanggung_jawab_asal.trim(),
                penanggung_jawab_tujuan: mutForm.penanggung_jawab_tujuan.trim(),
                alasan_mutasi: mutForm.alasan_mutasi.trim(),
            };
            const res = await api.post('/aset/mutasi/', payload);
            toast.success(`Pengajuan mutasi ${res.data?.nomor_mutasi || ''} berhasil dikirim.`);
            setIsMutFormOpen(false);
            loadMutasi();
            refreshAllCounts();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.aset || d?.unit_tujuan || d?.ruangan_tujuan || d?.detail || 'Gagal mengajukan mutasi aset.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingMutForm(false);
        }
    };

    const handleSubmitMutApprove = async (e) => {
        e.preventDefault();
        if (!mutApproveTarget) return;
        setSavingMutAction(true);
        try {
            const fd = new FormData();
            if (mutApproveMode === 'setujui') {
                fd.append('catatan_persetujuan', mutApproveForm.catatan_persetujuan.trim());
                fd.append('langsung_selesai', mutApproveForm.langsung_selesai ? 'true' : 'false');
            }
            fd.append('tanggal_serah_terima', mutApproveForm.tanggal_serah_terima || '');
            if (mutFotoFile) {
                fd.append('foto_serah_terima', mutFotoFile);
            }
            const endpoint = mutApproveMode === 'setujui'
                ? `/aset/mutasi/${mutApproveTarget.id}/setujui/`
                : `/aset/mutasi/${mutApproveTarget.id}/serah_terima/`;
            const res = await api.post(endpoint, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
            toast.success(
                res.data?.status === 'selesai'
                    ? `Mutasi ${mutApproveTarget.nomor_mutasi} selesai. Lokasi master aset otomatis diperbarui.`
                    : `Mutasi ${mutApproveTarget.nomor_mutasi} disetujui dan menunggu serah terima.`
            );
            setMutApproveTarget(null);
            loadMutasi();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal memproses persetujuan mutasi.');
        } finally {
            setSavingMutAction(false);
        }
    };

    const handleSubmitMutReject = async (e) => {
        e.preventDefault();
        if (!mutRejectTarget || !mutRejectReason.trim()) return;
        setSavingMutAction(true);
        try {
            await api.post(`/aset/mutasi/${mutRejectTarget.id}/tolak/`, {
                catatan_persetujuan: mutRejectReason.trim(),
            });
            toast.success(`Mutasi ${mutRejectTarget.nomor_mutasi} ditolak.`);
            setMutRejectTarget(null);
            loadMutasi();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.catatan_persetujuan || err.response?.data?.detail || 'Gagal menolak mutasi.');
        } finally {
            setSavingMutAction(false);
        }
    };

    const handleCancelMutasi = async (item) => {
        if (!window.confirm(`Batalkan pengajuan mutasi ${item.nomor_mutasi}?`)) return;
        try {
            await api.post(`/aset/mutasi/${item.id}/batalkan/`);
            toast.success(`Mutasi ${item.nomor_mutasi} dibatalkan.`);
            loadMutasi();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal membatalkan mutasi.');
        }
    };

    const printBaMutasi = (m) => {
        const asalStr = `${m.unit_asal_nama}${m.ruangan_asal_nama || m.lokasi_asal ? ` (${m.ruangan_asal_nama || m.lokasi_asal})` : ''}`;
        const tujuanStr = `${m.unit_tujuan_nama}${m.ruangan_tujuan_nama || m.lokasi_tujuan ? ` (${m.ruangan_tujuan_nama || m.lokasi_tujuan})` : ''}`;
        const kondisiStr = `${m.kondisi_saat_mutasi_label || m.kondisi_saat_mutasi} (${m.kondisi_saat_mutasi_pedoman || '-'})`;

        printBaDocument({
            title: `BA Mutasi Aset - ${m.nomor_mutasi}`,
            docHeading: 'FORMULIR & BERITA ACARA MUTASI / PEMINDAHAN ASET',
            nomor: m.nomor_mutasi,
            bodyHtml: `
                <p>Pada tanggal <strong>${escapeHtml(formatIndoDate(m.tanggal_serah_terima || m.tanggal_pengajuan))}</strong>, telah dilakukan pencatatan mutasi / pemindahan barang inventaris RS Siaga Al Munawwarah Samarinda sebagai berikut:</p>
                <table class="info">
                    <tr><th>Kode Inventaris Aset</th><td><strong>${escapeHtml(m.aset_kode)}</strong></td></tr>
                    <tr><th>Nama Barang / Aset</th><td>${escapeHtml(m.aset_nama)}</td></tr>
                    <tr><th>Merek / Spesifikasi</th><td>${escapeHtml([m.aset_merk, m.aset_spesifikasi].filter(Boolean).join(' - ') || '-')}</td></tr>
                    <tr><th>Nomor Seri (S/N)</th><td>${escapeHtml(m.aset_nomor_seri || '-')}</td></tr>
                    <tr><th>Kondisi Fisik</th><td>${escapeHtml(kondisiStr)}</td></tr>
                    <tr><th>Unit / Ruangan Asal</th><td>${escapeHtml(asalStr)}</td></tr>
                    <tr><th>Unit / Ruangan Tujuan</th><td><strong>${escapeHtml(tujuanStr)}</strong></td></tr>
                    <tr><th>Penanggung Jawab</th><td>Asal: ${escapeHtml(m.penanggung_jawab_asal || '-')} &nbsp;|&nbsp; Tujuan: ${escapeHtml(m.penanggung_jawab_tujuan || '-')}</td></tr>
                    <tr><th>Alasan Pemindahan</th><td>${escapeHtml(m.alasan_mutasi)}</td></tr>
                    <tr><th>Status Mutasi</th><td>${escapeHtml(m.status_label)}</td></tr>
                    ${m.catatan_persetujuan ? `<tr><th>Catatan Persetujuan</th><td>${escapeHtml(m.catatan_persetujuan)}</td></tr>` : ''}
                </table>
                <div class="signs">
                    <div class="sign-col">
                        <div>Yang Menyerahkan (Unit Asal),</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(m.penanggung_jawab_asal || m.diajukan_oleh_nama || '........................................')}</div>
                    </div>
                    <div class="sign-col">
                        <div>Yang Menerima (Unit Tujuan),</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(m.penanggung_jawab_tujuan || '........................................')}</div>
                    </div>
                    <div class="sign-col">
                        <div>Mengetahui, Bagian Umum / Aset</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(m.disetujui_oleh_nama || '........................................')}</div>
                    </div>
                </div>
                <div class="note">* Dokumen ini dicetak dari SIMAK Modul Manajemen Aset sesuai Pedoman Manajemen Aset RS Siaga Al Munawwarah Samarinda.</div>
            `,
        });
    };

    // ── Peminjaman Handlers ──
    const handleCreatePeminjaman = async (e) => {
        e.preventDefault();
        if (!pjmForm.aset || !pjmForm.nama_peminjam.trim() || !pjmForm.tanggal_rencana_kembali || !pjmForm.keperluan.trim()) {
            toast.error('Aset, nama peminjam, rencana kembali, dan keperluan wajib diisi.');
            return;
        }
        setSavingPjmForm(true);
        try {
            const payload = {
                aset: Number(pjmForm.aset),
                peminjam_tipe: pjmForm.peminjam_tipe,
                unit_peminjam: pjmForm.peminjam_tipe === 'internal' && pjmForm.unit_peminjam ? Number(pjmForm.unit_peminjam) : null,
                nama_peminjam: pjmForm.nama_peminjam.trim(),
                kontak_peminjam: pjmForm.kontak_peminjam.trim(),
                tanggal_pinjam: pjmForm.tanggal_pinjam,
                tanggal_rencana_kembali: pjmForm.tanggal_rencana_kembali,
                keperluan: pjmForm.keperluan.trim(),
            };
            const res = await api.post('/aset/peminjaman/', payload);
            toast.success(`Pengajuan peminjaman ${res.data?.nomor_peminjaman || ''} berhasil dikirim.`);
            setIsPjmFormOpen(false);
            loadPeminjaman();
            refreshAllCounts();
        } catch (err) {
            const d = err.response?.data;
            const msg = d?.aset || d?.unit_peminjam || d?.tanggal_rencana_kembali || d?.detail || 'Gagal mengajukan peminjaman.';
            toast.error(Array.isArray(msg) ? msg[0] : msg);
        } finally {
            setSavingPjmForm(false);
        }
    };

    const handleApprovePeminjaman = async (e) => {
        e.preventDefault();
        if (!pjmApproveTarget) return;
        setSavingPjmAction(true);
        try {
            const fd = new FormData();
            fd.append('catatan_persetujuan', pjmApproveNote.trim());
            if (pjmPinjamFile) fd.append('foto_pinjam', pjmPinjamFile);
            await api.post(`/aset/peminjaman/${pjmApproveTarget.id}/setujui/`, fd, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            toast.success(`Peminjaman ${pjmApproveTarget.nomor_peminjaman} disetujui. Status aset berubah ke Dipinjamkan.`);
            setPjmApproveTarget(null);
            loadPeminjaman();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal menyetujui peminjaman.');
        } finally {
            setSavingPjmAction(false);
        }
    };

    const handleRejectPeminjaman = async (e) => {
        e.preventDefault();
        if (!pjmRejectTarget || !pjmRejectReason.trim()) return;
        setSavingPjmAction(true);
        try {
            await api.post(`/aset/peminjaman/${pjmRejectTarget.id}/tolak/`, {
                catatan_persetujuan: pjmRejectReason.trim(),
            });
            toast.success(`Peminjaman ${pjmRejectTarget.nomor_peminjaman} ditolak.`);
            setPjmRejectTarget(null);
            loadPeminjaman();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.catatan_persetujuan || err.response?.data?.detail || 'Gagal menolak peminjaman.');
        } finally {
            setSavingPjmAction(false);
        }
    };

    const handleReturnPeminjaman = async (e) => {
        e.preventDefault();
        if (!pjmReturnTarget) return;
        setSavingPjmAction(true);
        try {
            const fd = new FormData();
            fd.append('tanggal_kembali_aktual', pjmReturnForm.tanggal_kembali_aktual || '');
            fd.append('kondisi_kembali', pjmReturnForm.kondisi_kembali);
            fd.append('catatan_kembali', pjmReturnForm.catatan_kembali.trim());
            if (pjmReturnFile) fd.append('foto_kembali', pjmReturnFile);
            await api.post(`/aset/peminjaman/${pjmReturnTarget.id}/kembalikan/`, fd, {
                headers: { 'Content-Type': 'multipart/form-data' },
            });
            toast.success(`Pengembalian ${pjmReturnTarget.nomor_peminjaman} berhasil dicatat.`);
            setPjmReturnTarget(null);
            loadPeminjaman();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal mencatat pengembalian aset.');
        } finally {
            setSavingPjmAction(false);
        }
    };

    const handleCancelPeminjaman = async (item) => {
        if (!window.confirm(`Batalkan pengajuan peminjaman ${item.nomor_peminjaman}?`)) return;
        try {
            await api.post(`/aset/peminjaman/${item.id}/batalkan/`);
            toast.success(`Peminjaman ${item.nomor_peminjaman} dibatalkan.`);
            loadPeminjaman();
            refreshAllCounts();
        } catch (err) {
            toast.error(err.response?.data?.detail || 'Gagal membatalkan peminjaman.');
        }
    };

    const printBaPeminjaman = (p) => {
        const peminjamStr = p.peminjam_tipe === 'internal' && p.unit_peminjam_nama
            ? `${p.nama_peminjam} (${p.unit_peminjam_nama})`
            : `${p.nama_peminjam} (${p.peminjam_tipe_label})`;
        const kondisiAwal = `${p.kondisi_pinjam_label || p.kondisi_pinjam} (${p.kondisi_pinjam_pedoman || '-'})`;
        const kondisiAkhir = p.kondisi_kembali
            ? `${p.kondisi_kembali_label || p.kondisi_kembali} (${p.kondisi_kembali_pedoman || '-'})`
            : '-';

        printBaDocument({
            title: `Formulir Peminjaman Aset - ${p.nomor_peminjaman}`,
            docHeading: 'FORMULIR & BERITA ACARA PEMINJAMAN ASET',
            nomor: p.nomor_peminjaman,
            bodyHtml: `
                <p>Dengan ini tercatat permohonan / pelaksanaan peminjaman barang inventaris RS Siaga Al Munawwarah Samarinda dengan rincian sebagai berikut:</p>
                <table class="info">
                    <tr><th>Kode Inventaris Aset</th><td><strong>${escapeHtml(p.aset_kode)}</strong></td></tr>
                    <tr><th>Nama Barang / Aset</th><td>${escapeHtml(p.aset_nama)}</td></tr>
                    <tr><th>Merek / Spesifikasi</th><td>${escapeHtml([p.aset_merk, p.aset_spesifikasi].filter(Boolean).join(' - ') || '-')}</td></tr>
                    <tr><th>Unit Pemilik Aset</th><td>${escapeHtml(p.unit_pemilik_nama)}</td></tr>
                    <tr><th>Peminjam</th><td><strong>${escapeHtml(peminjamStr)}</strong>${p.kontak_peminjam ? ` &bull; ${escapeHtml(p.kontak_peminjam)}` : ''}</td></tr>
                    <tr><th>Keperluan Peminjaman</th><td>${escapeHtml(p.keperluan)}</td></tr>
                    <tr><th>Tanggal Pinjam</th><td>${escapeHtml(formatIndoDate(p.tanggal_pinjam))}</td></tr>
                    <tr><th>Rencana Kembali</th><td>${escapeHtml(formatIndoDate(p.tanggal_rencana_kembali))}</td></tr>
                    <tr><th>Tanggal Kembali Aktual</th><td>${escapeHtml(p.tanggal_kembali_aktual ? formatIndoDate(p.tanggal_kembali_aktual) : 'Belum dikembalikan')}</td></tr>
                    <tr><th>Kondisi Saat Dipinjam</th><td>${escapeHtml(kondisiAwal)}</td></tr>
                    <tr><th>Kondisi Saat Kembali</th><td>${escapeHtml(kondisiAkhir)}</td></tr>
                    <tr><th>Status</th><td>${escapeHtml(p.status_label)}</td></tr>
                </table>
                <div class="signs">
                    <div class="sign-col">
                        <div>Peminjam / Penerima,</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(p.nama_peminjam)}</div>
                    </div>
                    <div class="sign-col">
                        <div>Unit Pemilik Aset,</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(p.unit_pemilik_nama)}</div>
                    </div>
                    <div class="sign-col">
                        <div>Mengetahui, Bagian Umum / Aset</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">${escapeHtml(p.disetujui_oleh_nama || '........................................')}</div>
                    </div>
                </div>
                <div class="note">* Peminjam bertanggung jawab menjaga keamanan dan kelayakan aset selama masa peminjaman sesuai Pedoman Manajemen Aset RS.</div>
            `,
        });
    };

    const getMutasiTone = (st) => {
        if (st === 'selesai') return 'emerald';
        if (st === 'disetujui') return 'sky';
        if (st === 'menunggu_verifikasi') return 'amber';
        return 'rose';
    };

    const getPjmTone = (item) => {
        if (item.status === 'dikembalikan') return 'emerald';
        if (item.status === 'ditolak' || item.status === 'dibatalkan') return 'rose';
        if (item.status === 'menunggu_persetujuan') return 'amber';
        if (item.status_tempo === 'terlambat') return 'rose';
        if (item.status_tempo === 'segera') return 'amber';
        return 'sky';
    };

    return (
        <div className="aset-container">
            <div className="aset-header">
                <div className="aset-title-area">
                    <h1>Mutasi &amp; Peminjaman Aset</h1>
                    <p className="aset-subtitle">
                        Alur pengajuan, persetujuan, serah terima pemindahan antarunit, peminjaman aset, dan cetak Berita Acara resmi.
                    </p>
                </div>
                <div className="aset-actions">
                    {tab === 'mutasi' ? (
                        <button
                            type="button"
                            className="btn-aset btn-aset-primary"
                            onClick={() => {
                                setMutForm({
                                    aset: '',
                                    unit_tujuan: '',
                                    ruangan_tujuan: '',
                                    lokasi_tujuan: '',
                                    tanggal_pengajuan: new Date().toISOString().slice(0, 10),
                                    penanggung_jawab_asal: '',
                                    penanggung_jawab_tujuan: '',
                                    alasan_mutasi: '',
                                });
                                setIsMutFormOpen(true);
                            }}
                        >
                            <Plus size={14} strokeWidth={1.75} /> Ajukan Mutasi
                        </button>
                    ) : (
                        <button
                            type="button"
                            className="btn-aset btn-aset-primary"
                            onClick={() => {
                                setPjmForm({
                                    aset: '',
                                    peminjam_tipe: 'internal',
                                    unit_peminjam: user?.unit ? String(user.unit?.id || user.unit) : '',
                                    nama_peminjam: user?.full_name || user?.nama || '',
                                    kontak_peminjam: '',
                                    tanggal_pinjam: new Date().toISOString().slice(0, 10),
                                    tanggal_rencana_kembali: '',
                                    keperluan: '',
                                });
                                setIsPjmFormOpen(true);
                            }}
                        >
                            <Plus size={14} strokeWidth={1.75} /> Ajukan Peminjaman
                        </button>
                    )}
                </div>
            </div>

            {/* Tabs */}
            <div className="aset-tabs" style={{ marginBottom: '16px' }}>
                <button
                    type="button"
                    className={`aset-tab-btn ${tab === 'mutasi' ? 'active' : ''}`}
                    onClick={() => setTab('mutasi')}
                >
                    <ArrowLeftRight size={14} /> Mutasi &amp; Pemindahan ({Number(mutasiRingkasan?.menunggu_count || 0) + Number(mutasiRingkasan?.disetujui_count || 0)} aktif)
                </button>
                <button
                    type="button"
                    className={`aset-tab-btn ${tab === 'peminjaman' ? 'active' : ''}`}
                    onClick={() => setTab('peminjaman')}
                >
                    Peminjaman Aset ({Number(pjmRingkasan?.menunggu_count || 0) + Number(pjmRingkasan?.dipinjam_count || 0)} aktif)
                </button>
            </div>

            {/* TAB 1: MUTASI ASET */}
            {tab === 'mutasi' && (
                <div>
                    <div className="aset-stat-bar is-four" style={{ marginBottom: '16px' }}>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Menunggu Verifikasi</span>
                            <div className={`aset-stat-val${Number(mutasiRingkasan?.menunggu_count || 0) > 0 ? ' is-warning' : ''}`}>
                                {Number(mutasiRingkasan?.menunggu_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">pengajuan</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Menunggu Serah Terima</span>
                            <div className="aset-stat-val">
                                {Number(mutasiRingkasan?.disetujui_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">pengajuan</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Mutasi Selesai</span>
                            <div className="aset-stat-val is-success">
                                {Number(mutasiRingkasan?.selesai_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">selesai</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Ditolak</span>
                            <div className="aset-stat-val">
                                {Number(mutasiRingkasan?.ditolak_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">ditolak</span>
                            </div>
                        </div>
                    </div>

                    <div className="aset-filter-bar">
                        <div className="aset-search-input-wrapper">
                            <Search size={14} className="aset-search-icon" />
                            <input
                                type="text"
                                className="aset-search-input"
                                placeholder="Cari nomor mutasi, kode aset, nama barang..."
                                value={mutQ}
                                onChange={e => { setMutQ(e.target.value); setMutPage(1); }}
                            />
                        </div>
                        <AsetMultiSelect
                            options={MUTASI_STATUS_OPTIONS}
                            selected={mutStatus}
                            onChange={(next) => { setMutStatus(next); setMutPage(1); }}
                            placeholder="Semua Status"
                            title="Filter Status Mutasi (Multi-pilih)"
                            countLabel="Status Dipilih"
                        />
                        {canFilterUnits && (
                            <select
                                className="aset-select"
                                value={mutUnit}
                                onChange={e => { setMutUnit(e.target.value); setMutPage(1); }}
                            >
                                <option value="">Semua Unit</option>
                                {units.map(u => (
                                    <option key={u.id} value={u.id}>{u.nama}</option>
                                ))}
                            </select>
                        )}
                    </div>

                    <div className="aset-table-borderless">
                        <table className="aset-table-stripe">
                            <thead>
                                <tr>
                                    <th style={{ width: '125px' }}>No. Mutasi</th>
                                    <th>Aset</th>
                                    <th>Asal <ArrowRight size={11} style={{ verticalAlign: 'middle' }} /> Tujuan</th>
                                    <th style={{ width: '120px' }}>Tanggal</th>
                                    <th style={{ width: '175px' }}>Status</th>
                                    <th className="aset-col-aksi" style={{ width: '145px' }}>Aksi</th>
                                </tr>
                            </thead>
                            <tbody>
                                {loadingMutasi ? (
                                    <tr><td colSpan={6} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">Memuat daftar mutasi...</td></tr>
                                ) : mutasiList.length === 0 ? (
                                    <tr><td colSpan={6} style={{ textAlign: 'center', padding: '34px' }} className="aset-cell-muted">Belum ada pengajuan mutasi aset.</td></tr>
                                ) : mutasiList.map(m => (
                                    <tr key={m.id}>
                                        <td className="aset-code-cell">{m.nomor_mutasi}</td>
                                        <td>
                                            <div className="aset-cell-title">{m.aset_kode} — {m.aset_nama}</div>
                                            <div className="aset-cell-sub">{m.alasan_mutasi}</div>
                                        </td>
                                        <td>
                                            <div className="aset-cell-sub">
                                                <strong>{m.unit_asal_nama}</strong> ({m.ruangan_asal_nama || m.lokasi_asal || '-'})
                                            </div>
                                            <div className="aset-cell-title" style={{ color: '#38bdf8' }}>
                                                &rarr; {m.unit_tujuan_nama} ({m.ruangan_tujuan_nama || m.lokasi_tujuan || '-'})
                                            </div>
                                        </td>
                                        <td>
                                            <div style={{ fontWeight: 600 }}>{m.tanggal_pengajuan}</div>
                                            {m.tanggal_serah_terima && <div className="aset-cell-sub">ST: {m.tanggal_serah_terima}</div>}
                                        </td>
                                        <td>
                                            <span className={`aset-status-text ${getMutasiTone(m.status)}`}>
                                                <span className="aset-status-dot" />
                                                <span>{m.status_label}</span>
                                            </span>
                                        </td>
                                        <td className="aset-col-aksi">
                                            <div style={{ display: 'inline-flex', gap: '4px' }}>
                                                {isAsetAdmin && m.status === 'menunggu_verifikasi' && (
                                                    <>
                                                        <button
                                                            type="button"
                                                            className="aset-icon-action is-success"
                                                            onClick={() => {
                                                                setMutApproveTarget(m);
                                                                setMutApproveMode('setujui');
                                                                setMutApproveForm({
                                                                    catatan_persetujuan: '',
                                                                    langsung_selesai: true,
                                                                    tanggal_serah_terima: new Date().toISOString().slice(0, 10),
                                                                });
                                                                setMutFotoFile(null);
                                                            }}
                                                            title="Verifikasi & Setujui Mutasi"
                                                        >
                                                            <CheckCircle2 size={14} />
                                                        </button>
                                                        <button
                                                            type="button"
                                                            className="aset-icon-action is-danger"
                                                            onClick={() => { setMutRejectTarget(m); setMutRejectReason(''); }}
                                                            title="Tolak Mutasi"
                                                        >
                                                            <XCircle size={14} />
                                                        </button>
                                                    </>
                                                )}
                                                {m.status === 'disetujui' && (
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action is-success"
                                                        onClick={() => {
                                                            setMutApproveTarget(m);
                                                            setMutApproveMode('serah_terima');
                                                            setMutApproveForm({
                                                                catatan_persetujuan: m.catatan_persetujuan || '',
                                                                langsung_selesai: true,
                                                                tanggal_serah_terima: new Date().toISOString().slice(0, 10),
                                                            });
                                                            setMutFotoFile(null);
                                                        }}
                                                        title="Selesaikan Serah Terima"
                                                    >
                                                        <CheckCircle2 size={14} />
                                                    </button>
                                                )}
                                                {['menunggu_verifikasi', 'disetujui'].includes(m.status) && (isAsetAdmin || m.diajukan_oleh === user?.id) && (
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action"
                                                        onClick={() => handleCancelMutasi(m)}
                                                        title="Batalkan"
                                                    >
                                                        <Ban size={14} />
                                                    </button>
                                                )}
                                                <button
                                                    type="button"
                                                    className="aset-icon-action"
                                                    onClick={() => printBaMutasi(m)}
                                                    title="Cetak Formulir / BA Mutasi"
                                                >
                                                    <Printer size={14} />
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>

                    {mutTotal > 0 && (
                        <SimplePagination
                            className="aset-pagination"
                            page={mutPage}
                            pageSize={mutPageSize}
                            total={mutTotal}
                            onPageChange={setMutPage}
                            onPageSizeChange={(sz) => { setMutPageSize(sz); setMutPage(1); }}
                        />
                    )}
                </div>
            )}

            {/* TAB 2: PEMINJAMAN ASET */}
            {tab === 'peminjaman' && (
                <div>
                    <div className="aset-stat-bar is-four" style={{ marginBottom: '16px' }}>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Menunggu Persetujuan</span>
                            <div className={`aset-stat-val${Number(pjmRingkasan?.menunggu_count || 0) > 0 ? ' is-warning' : ''}`}>
                                {Number(pjmRingkasan?.menunggu_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">pengajuan</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Sedang Dipinjam</span>
                            <div className="aset-stat-val">
                                {Number(pjmRingkasan?.dipinjam_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">unit</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Terlambat Kembali</span>
                            <div className={`aset-stat-val${Number(pjmRingkasan?.terlambat_count || 0) > 0 ? ' is-danger' : ''}`}>
                                {Number(pjmRingkasan?.terlambat_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">unit</span>
                            </div>
                        </div>
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Sudah Dikembalikan</span>
                            <div className="aset-stat-val is-success">
                                {Number(pjmRingkasan?.dikembalikan_count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">selesai</span>
                            </div>
                        </div>
                    </div>

                    <div className="aset-filter-bar">
                        <div className="aset-search-input-wrapper">
                            <Search size={14} className="aset-search-icon" />
                            <input
                                type="text"
                                className="aset-search-input"
                                placeholder="Cari nomor pinjam, nama peminjam, kode aset..."
                                value={pjmQ}
                                onChange={e => { setPjmQ(e.target.value); setPjmPage(1); }}
                            />
                        </div>
                        <AsetMultiSelect
                            options={PEMINJAMAN_STATUS_OPTIONS}
                            selected={pjmStatus}
                            onChange={(next) => { setPjmStatus(next); setPjmPage(1); }}
                            placeholder="Semua Status"
                            title="Filter Status Peminjaman (Multi-pilih)"
                            countLabel="Status Dipilih"
                        />
                        <select
                            className="aset-select"
                            value={pjmTipe}
                            onChange={e => { setPjmTipe(e.target.value); setPjmPage(1); }}
                        >
                            <option value="">Internal &amp; Eksternal</option>
                            <option value="internal">Internal (Antar Unit RS)</option>
                            <option value="eksternal">Pihak Luar / Eksternal</option>
                        </select>
                        <select
                            className="aset-select"
                            value={pjmTempo}
                            onChange={e => { setPjmTempo(e.target.value); setPjmPage(1); }}
                        >
                            <option value="">Semua Tempo</option>
                            <option value="terlambat">Terlambat Kembali</option>
                            <option value="segera">Jatuh Tempo ≤ 3 Hari</option>
                        </select>
                    </div>

                    <div className="aset-table-borderless">
                        <table className="aset-table-stripe">
                            <thead>
                                <tr>
                                    <th style={{ width: '125px' }}>No. Pinjam</th>
                                    <th>Aset &amp; Unit Pemilik</th>
                                    <th>Peminjam &amp; Keperluan</th>
                                    <th style={{ width: '150px' }}>Jadwal Pinjam / Kembali</th>
                                    <th style={{ width: '165px' }}>Status / Tempo</th>
                                    <th className="aset-col-aksi" style={{ width: '145px' }}>Aksi</th>
                                </tr>
                            </thead>
                            <tbody>
                                {loadingPjm ? (
                                    <tr><td colSpan={6} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">Memuat daftar peminjaman...</td></tr>
                                ) : pjmList.length === 0 ? (
                                    <tr><td colSpan={6} style={{ textAlign: 'center', padding: '34px' }} className="aset-cell-muted">Belum ada data peminjaman aset.</td></tr>
                                ) : pjmList.map(p => (
                                    <tr key={p.id}>
                                        <td className="aset-code-cell">{p.nomor_peminjaman}</td>
                                        <td>
                                            <div className="aset-cell-title">{p.aset_kode} — {p.aset_nama}</div>
                                            <div className="aset-cell-sub">Pemilik: {p.unit_pemilik_nama}</div>
                                        </td>
                                        <td>
                                            <div className="aset-cell-title">
                                                {p.nama_peminjam} {p.unit_peminjam_nama ? `(${p.unit_peminjam_nama})` : `• ${p.peminjam_tipe_label}`}
                                            </div>
                                            <div className="aset-cell-sub">{p.keperluan}</div>
                                        </td>
                                        <td>
                                            <div style={{ fontWeight: 600 }}>{p.tanggal_pinjam} s/d {p.tanggal_rencana_kembali}</div>
                                            {p.tanggal_kembali_aktual && (
                                                <div className="aset-cell-sub">Kembali: {p.tanggal_kembali_aktual}</div>
                                            )}
                                        </td>
                                        <td>
                                            <span className={`aset-status-text ${getPjmTone(p)}`}>
                                                <span className="aset-status-dot" />
                                                <span>
                                                    {p.status === 'dipinjam' && p.status_tempo === 'terlambat'
                                                        ? `Terlambat ${Math.abs(p.sisa_hari || 0)} hari`
                                                        : p.status_label}
                                                </span>
                                            </span>
                                        </td>
                                        <td className="aset-col-aksi">
                                            <div style={{ display: 'inline-flex', gap: '4px' }}>
                                                {isAsetAdmin && p.status === 'menunggu_persetujuan' && (
                                                    <>
                                                        <button
                                                            type="button"
                                                            className="aset-icon-action is-success"
                                                            onClick={() => {
                                                                setPjmApproveTarget(p);
                                                                setPjmApproveNote('');
                                                                setPjmPinjamFile(null);
                                                            }}
                                                            title="Setujui & Serahkan Pinjaman"
                                                        >
                                                            <CheckCircle2 size={14} />
                                                        </button>
                                                        <button
                                                            type="button"
                                                            className="aset-icon-action is-danger"
                                                            onClick={() => { setPjmRejectTarget(p); setPjmRejectReason(''); }}
                                                            title="Tolak Peminjaman"
                                                        >
                                                            <XCircle size={14} />
                                                        </button>
                                                    </>
                                                )}
                                                {p.status === 'dipinjam' && (
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action is-success"
                                                        onClick={() => {
                                                            setPjmReturnTarget(p);
                                                            setPjmReturnForm({
                                                                tanggal_kembali_aktual: new Date().toISOString().slice(0, 10),
                                                                kondisi_kembali: p.kondisi_pinjam || 'A',
                                                                catatan_kembali: '',
                                                            });
                                                            setPjmReturnFile(null);
                                                        }}
                                                        title="Catat Pengembalian Aset"
                                                    >
                                                        <RotateCcw size={14} />
                                                    </button>
                                                )}
                                                {p.status === 'menunggu_persetujuan' && (isAsetAdmin || p.diajukan_oleh === user?.id) && (
                                                    <button
                                                        type="button"
                                                        className="aset-icon-action"
                                                        onClick={() => handleCancelPeminjaman(p)}
                                                        title="Batalkan"
                                                    >
                                                        <Ban size={14} />
                                                    </button>
                                                )}
                                                <button
                                                    type="button"
                                                    className="aset-icon-action"
                                                    onClick={() => printBaPeminjaman(p)}
                                                    title="Cetak Formulir / BA Peminjaman"
                                                >
                                                    <Printer size={14} />
                                                </button>
                                            </div>
                                        </td>
                                    </tr>
                                ))}
                            </tbody>
                        </table>
                    </div>

                    {pjmTotal > 0 && (
                        <SimplePagination
                            className="aset-pagination"
                            page={pjmPage}
                            pageSize={pjmPageSize}
                            total={pjmTotal}
                            onPageChange={setPjmPage}
                            onPageSizeChange={(sz) => { setPjmPageSize(sz); setPjmPage(1); }}
                        />
                    )}
                </div>
            )}

            {/* Modal Ajukan Mutasi */}
            {isMutFormOpen && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingMutForm && setIsMutFormOpen(false)}>
                    <div className="aset-modal-content" style={{ maxWidth: '620px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Ajukan Mutasi / Pemindahan Aset</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingMutForm && setIsMutFormOpen(false)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleCreateMutasi}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Pilih Aset Terverifikasi *</label>
                                    <SearchableSelect
                                        options={mutableAsetOptions}
                                        value={mutForm.aset}
                                        onChange={val => setMutForm({ ...mutForm, aset: val })}
                                        placeholder="-- Cari kode atau nama aset --"
                                        searchPlaceholder="Ketik kode / nama aset..."
                                        required
                                    />
                                    {selectedMutAsset && (
                                        <div style={{ fontSize: '11.5px', color: 'var(--gdg-muted)', marginTop: '4px' }}>
                                            Lokasi asal: <strong>{selectedMutAsset.unit_nama}</strong> ({selectedMutAsset.ruangan_nama || selectedMutAsset.lokasi_teks || '-'})
                                        </div>
                                    )}
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Unit Tujuan *</label>
                                        <select
                                            className="aset-form-select"
                                            value={mutForm.unit_tujuan}
                                            onChange={e => setMutForm({ ...mutForm, unit_tujuan: e.target.value })}
                                            required
                                        >
                                            <option value="">-- Pilih Unit Tujuan --</option>
                                            {units.map(u => (
                                                <option key={u.id} value={u.id}>{u.nama}</option>
                                            ))}
                                        </select>
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Ruangan Master Tujuan (Opsional)</label>
                                        <select
                                            className="aset-form-select"
                                            value={mutForm.ruangan_tujuan}
                                            onChange={e => {
                                                const rid = e.target.value;
                                                const rObj = filteredTargetRooms.find(r => String(r.id) === String(rid));
                                                setMutForm({
                                                    ...mutForm,
                                                    ruangan_tujuan: rid,
                                                    lokasi_tujuan: rObj ? rObj.nama : mutForm.lokasi_tujuan,
                                                });
                                            }}
                                        >
                                            <option value="">-- Pilih Ruangan Tujuan --</option>
                                            {filteredTargetRooms.map(r => (
                                                <option key={r.id} value={r.id}>
                                                    {r.nama}{r.lantai_gedung ? ` (${r.lantai_gedung})` : ''}
                                                </option>
                                            ))}
                                        </select>
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Keterangan Lokasi Tujuan</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Contoh: Ruang Rawat VIP 2"
                                            value={mutForm.lokasi_tujuan}
                                            onChange={e => setMutForm({ ...mutForm, lokasi_tujuan: e.target.value })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Pengajuan *</label>
                                        <DateField
                                            value={mutForm.tanggal_pengajuan}
                                            onChange={val => setMutForm({ ...mutForm, tanggal_pengajuan: val })}
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Penanggung Jawab Asal</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Nama petugas unit asal"
                                            value={mutForm.penanggung_jawab_asal}
                                            onChange={e => setMutForm({ ...mutForm, penanggung_jawab_asal: e.target.value })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Penanggung Jawab Tujuan</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Nama petugas penerima"
                                            value={mutForm.penanggung_jawab_tujuan}
                                            onChange={e => setMutForm({ ...mutForm, penanggung_jawab_tujuan: e.target.value })}
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Alasan Pemindahan / Mutasi *</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        placeholder="Jelaskan alasan pemindahan unit atau ruangan..."
                                        value={mutForm.alasan_mutasi}
                                        onChange={e => setMutForm({ ...mutForm, alasan_mutasi: e.target.value })}
                                        required
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setIsMutFormOpen(false)} disabled={savingMutForm}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingMutForm}>
                                    {savingMutForm ? 'Mengirim...' : 'Kirim Pengajuan Mutasi'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Setujui / Serah Terima Mutasi */}
            {mutApproveTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingMutAction && setMutApproveTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '500px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>{mutApproveMode === 'setujui' ? `Verifikasi Mutasi: ${mutApproveTarget.nomor_mutasi}` : `Serah Terima: ${mutApproveTarget.nomor_mutasi}`}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingMutAction && setMutApproveTarget(null)}>
                                <X size={18} />
                            </button>
                        </div>
                        <form onSubmit={handleSubmitMutApprove}>
                            <div className="aset-modal-body">
                                <div className="aset-detail-section" style={{ marginBottom: '12px' }}>
                                    <div style={{ fontWeight: 600 }}>{mutApproveTarget.aset_kode} — {mutApproveTarget.aset_nama}</div>
                                    <div style={{ fontSize: '12px', color: 'var(--gdg-muted)', marginTop: '3px' }}>
                                        {mutApproveTarget.unit_asal_nama} &rarr; {mutApproveTarget.unit_tujuan_nama}
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Tanggal Serah Terima</label>
                                    <DateField
                                        value={mutApproveForm.tanggal_serah_terima}
                                        onChange={val => setMutApproveForm({ ...mutApproveForm, tanggal_serah_terima: val })}
                                    />
                                </div>
                                {mutApproveMode === 'setujui' && (
                                    <>
                                        <div className="aset-form-group">
                                            <label className="aset-form-label">Catatan Persetujuan</label>
                                            <textarea
                                                className="aset-form-input"
                                                rows={2}
                                                value={mutApproveForm.catatan_persetujuan}
                                                onChange={e => setMutApproveForm({ ...mutApproveForm, catatan_persetujuan: e.target.value })}
                                            />
                                        </div>
                                        <label style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: '12.5px', marginBottom: '12px', cursor: 'pointer' }}>
                                            <input
                                                type="checkbox"
                                                checked={mutApproveForm.langsung_selesai}
                                                onChange={e => setMutApproveForm({ ...mutApproveForm, langsung_selesai: e.target.checked })}
                                            />
                                            <span>Langsung selesaikan serah terima &amp; pindahkan lokasi master aset sekarang</span>
                                        </label>
                                    </>
                                )}
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Foto Bukti Serah Terima (Opsional)</label>
                                    <input type="file" className="aset-form-input" accept="image/*" onChange={e => handleMutFileSelect(e, setMutFotoFile)} />
                                    <AsetFileMetaInfo file={mutFotoFile} asCard />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setMutApproveTarget(null)} disabled={savingMutAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingMutAction}>
                                    {savingMutAction ? 'Memproses...' : 'Konfirmasi'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Tolak Mutasi */}
            {mutRejectTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingMutAction && setMutRejectTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '460px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Tolak Mutasi: {mutRejectTarget.nomor_mutasi}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingMutAction && setMutRejectTarget(null)}><X size={18} /></button>
                        </div>
                        <form onSubmit={handleSubmitMutReject}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Alasan Penolakan *</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={3}
                                        value={mutRejectReason}
                                        onChange={e => setMutRejectReason(e.target.value)}
                                        required
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setMutRejectTarget(null)} disabled={savingMutAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-danger" disabled={savingMutAction}>
                                    {savingMutAction ? 'Menyimpan...' : 'Tolak Mutasi'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Ajukan Peminjaman */}
            {isPjmFormOpen && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingPjmForm && setIsPjmFormOpen(false)}>
                    <div className="aset-modal-content" style={{ maxWidth: '620px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Ajukan Peminjaman Aset</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingPjmForm && setIsPjmFormOpen(false)}><X size={18} /></button>
                        </div>
                        <form onSubmit={handleCreatePeminjaman}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Pilih Aset Aktif Terverifikasi *</label>
                                    <SearchableSelect
                                        options={borrowableAsetOptions}
                                        value={pjmForm.aset}
                                        onChange={val => setPjmForm({ ...pjmForm, aset: val })}
                                        placeholder="-- Cari kode atau nama aset aktif --"
                                        searchPlaceholder="Ketik kode / nama barang..."
                                        required
                                    />
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Jenis Peminjam *</label>
                                        <select
                                            className="aset-form-select"
                                            value={pjmForm.peminjam_tipe}
                                            onChange={e => setPjmForm({ ...pjmForm, peminjam_tipe: e.target.value })}
                                        >
                                            <option value="internal">Internal (Antar Unit RS)</option>
                                            <option value="eksternal">Pihak Luar / Eksternal</option>
                                        </select>
                                    </div>
                                    {pjmForm.peminjam_tipe === 'internal' && (
                                        <div className="aset-form-group">
                                            <label className="aset-form-label">Unit Peminjam *</label>
                                            <select
                                                className="aset-form-select"
                                                value={pjmForm.unit_peminjam}
                                                onChange={e => setPjmForm({ ...pjmForm, unit_peminjam: e.target.value })}
                                                required
                                            >
                                                <option value="">-- Pilih Unit Peminjam --</option>
                                                {units.map(u => (
                                                    <option key={u.id} value={u.id}>{u.nama}</option>
                                                ))}
                                            </select>
                                        </div>
                                    )}
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Nama Peminjam / PIC *</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            value={pjmForm.nama_peminjam}
                                            onChange={e => setPjmForm({ ...pjmForm, nama_peminjam: e.target.value })}
                                            required
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Jabatan / No. Kontak (Opsional)</label>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="No. HP / ekstensi"
                                            value={pjmForm.kontak_peminjam}
                                            onChange={e => setPjmForm({ ...pjmForm, kontak_peminjam: e.target.value })}
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Pinjam *</label>
                                        <DateField
                                            value={pjmForm.tanggal_pinjam}
                                            onChange={val => setPjmForm({ ...pjmForm, tanggal_pinjam: val })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Rencana Kembali *</label>
                                        <DateField
                                            value={pjmForm.tanggal_rencana_kembali}
                                            onChange={val => setPjmForm({ ...pjmForm, tanggal_rencana_kembali: val })}
                                        />
                                    </div>
                                </div>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Keperluan Peminjaman *</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        value={pjmForm.keperluan}
                                        onChange={e => setPjmForm({ ...pjmForm, keperluan: e.target.value })}
                                        required
                                    />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setIsPjmFormOpen(false)} disabled={savingPjmForm}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingPjmForm}>
                                    {savingPjmForm ? 'Mengirim...' : 'Kirim Pengajuan Pinjam'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Setujui Peminjaman */}
            {pjmApproveTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingPjmAction && setPjmApproveTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '480px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Setujui Peminjaman: {pjmApproveTarget.nomor_peminjaman}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingPjmAction && setPjmApproveTarget(null)}><X size={18} /></button>
                        </div>
                        <form onSubmit={handleApprovePeminjaman}>
                            <div className="aset-modal-body">
                                <div className="aset-detail-section" style={{ marginBottom: '12px' }}>
                                    <div style={{ fontWeight: 600 }}>{pjmApproveTarget.aset_kode} — {pjmApproveTarget.aset_nama}</div>
                                    <div style={{ fontSize: '12px', color: 'var(--gdg-muted)', marginTop: '3px' }}>
                                        Peminjam: {pjmApproveTarget.nama_peminjam} &bull; Kembali: {pjmApproveTarget.tanggal_rencana_kembali}
                                    </div>
                                </div>
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Catatan Persetujuan</label>
                                    <textarea className="aset-form-input" rows={2} value={pjmApproveNote} onChange={e => setPjmApproveNote(e.target.value)} />
                                </div>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Foto Kondisi Saat Dipinjam (Opsional)</label>
                                    <input type="file" className="aset-form-input" accept="image/*" onChange={e => handleMutFileSelect(e, setPjmPinjamFile)} />
                                    <AsetFileMetaInfo file={pjmPinjamFile} asCard />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setPjmApproveTarget(null)} disabled={savingPjmAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingPjmAction}>
                                    {savingPjmAction ? 'Menyetujui...' : 'Setujui & Serahkan'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Tolak Peminjaman */}
            {pjmRejectTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingPjmAction && setPjmRejectTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '460px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Tolak Peminjaman: {pjmRejectTarget.nomor_peminjaman}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingPjmAction && setPjmRejectTarget(null)}><X size={18} /></button>
                        </div>
                        <form onSubmit={handleRejectPeminjaman}>
                            <div className="aset-modal-body">
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Alasan Penolakan *</label>
                                    <textarea className="aset-form-input" rows={3} value={pjmRejectReason} onChange={e => setPjmRejectReason(e.target.value)} required />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setPjmRejectTarget(null)} disabled={savingPjmAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-danger" disabled={savingPjmAction}>
                                    {savingPjmAction ? 'Menyimpan...' : 'Tolak Peminjaman'}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>,
                document.body
            )}

            {/* Modal Catat Pengembalian */}
            {pjmReturnTarget && createPortal(
                <div className="aset-modal-overlay" onClick={() => !savingPjmAction && setPjmReturnTarget(null)}>
                    <div className="aset-modal-content" style={{ maxWidth: '520px' }} onClick={e => e.stopPropagation()}>
                        <div className="aset-modal-header">
                            <h3>Pengembalian Aset: {pjmReturnTarget.nomor_peminjaman}</h3>
                            <button type="button" className="aset-modal-close" onClick={() => !savingPjmAction && setPjmReturnTarget(null)}><X size={18} /></button>
                        </div>
                        <form onSubmit={handleReturnPeminjaman}>
                            <div className="aset-modal-body">
                                <div className="aset-form-grid-2">
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Tanggal Kembali Aktual *</label>
                                        <DateField
                                            value={pjmReturnForm.tanggal_kembali_aktual}
                                            onChange={val => setPjmReturnForm({ ...pjmReturnForm, tanggal_kembali_aktual: val })}
                                        />
                                    </div>
                                    <div className="aset-form-group">
                                        <label className="aset-form-label">Kondisi Saat Dikembalikan *</label>
                                        <select
                                            className="aset-form-select"
                                            value={pjmReturnForm.kondisi_kembali}
                                            onChange={e => setPjmReturnForm({ ...pjmReturnForm, kondisi_kembali: e.target.value })}
                                        >
                                            {GRADE_OPTIONS.map(o => (
                                                <option key={o.value} value={o.value}>{o.label}</option>
                                            ))}
                                        </select>
                                    </div>
                                </div>
                                {pjmReturnForm.kondisi_kembali === 'E' && (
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
                                        <span>Karena kondisi kembali Grade E (Rusak Berat), status aset akan otomatis diubah menjadi <strong>Tidak Digunakan</strong>.</span>
                                    </div>
                                )}
                                <div className="aset-form-group">
                                    <label className="aset-form-label">Catatan Pengembalian (Opsional)</label>
                                    <textarea
                                        className="aset-form-input"
                                        rows={2}
                                        value={pjmReturnForm.catatan_kembali}
                                        onChange={e => setPjmReturnForm({ ...pjmReturnForm, catatan_kembali: e.target.value })}
                                    />
                                </div>
                                <div className="aset-form-group" style={{ marginBottom: 0 }}>
                                    <label className="aset-form-label">Foto Kondisi Saat Kembali (Opsional)</label>
                                    <input type="file" className="aset-form-input" accept="image/*" onChange={e => handleMutFileSelect(e, setPjmReturnFile)} />
                                    <AsetFileMetaInfo file={pjmReturnFile} asCard />
                                </div>
                            </div>
                            <div className="aset-modal-footer">
                                <button type="button" className="btn-aset btn-aset-secondary" onClick={() => setPjmReturnTarget(null)} disabled={savingPjmAction}>Batal</button>
                                <button type="submit" className="btn-aset btn-aset-primary" disabled={savingPjmAction}>
                                    {savingPjmAction ? 'Menyimpan...' : 'Catat Pengembalian'}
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
