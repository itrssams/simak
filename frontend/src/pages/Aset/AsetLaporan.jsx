import React, { useState, useEffect, useMemo, useRef } from 'react';
import { Printer, Download, FileSpreadsheet } from 'lucide-react';
import * as XLSX from 'xlsx';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import './Aset.css';

const escapeHtml = (val) => String(val ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');

function printEvaluasiTahunan(evaluasi, formatRpFn) {
    const printWindow = window.open('', '', 'width=960,height=780');
    if (!printWindow || !evaluasi) return;
    const origin = window.location.origin;
    const p = evaluasi.portofolio || {};
    const pm = evaluasi.pemeliharaan || {};
    const pb = evaluasi.perbaikan || {};
    const sirk = evaluasi.sirkulasi_penghapusan || {};
    const risikoRows = (evaluasi.matriks_risiko || []).map((r, i) => `
        <tr>
            <td style="text-align:center;">${i + 1}</td>
            <td><strong>${escapeHtml(r.risiko)}</strong><br/><span style="font-size:8.5pt;color:#444;">${escapeHtml(r.indikator)}</span></td>
            <td style="text-align:center;font-weight:700;">${Number(r.jumlah || 0)}</td>
            <td style="text-align:center;text-transform:uppercase;font-weight:700;">${escapeHtml(r.level)}</td>
            <td>${escapeHtml(r.pengendalian)}</td>
        </tr>
    `).join('');
    const rekomRows = (evaluasi.rekomendasi || []).map((rec, i) => `<li>${escapeHtml(rec)}</li>`).join('');

    printWindow.document.write(`
        <!DOCTYPE html>
        <html>
            <head>
                <meta charset="utf-8">
                <title>Laporan Evaluasi Manajemen Aset Tahun ${escapeHtml(evaluasi.tahun)}</title>
                <style>
                    @page { size: A4 portrait; margin: 13mm 15mm; }
                    * { box-sizing: border-box; }
                    body { font-family: "Segoe UI", Arial, sans-serif; color: #000; margin: 0; padding: 8px; font-size: 9.5pt; line-height: 1.4; }
                    .kop { display: flex; align-items: center; gap: 14px; padding-bottom: 8px; }
                    .kop img { width: 56px; height: 56px; object-fit: contain; }
                    .kop-center { flex: 1; text-align: center; }
                    .kop-title { font-size: 13pt; font-weight: 800; text-transform: uppercase; }
                    .kop-sub { font-size: 9.5pt; font-weight: 700; margin-top: 2px; }
                    .kop-addr { font-size: 8.5pt; color: #333; margin-top: 2px; }
                    .divider { border-top: 2.5px solid #000; border-bottom: 1px solid #000; height: 4px; margin-bottom: 12px; }
                    .doc-title { text-align: center; margin-bottom: 12px; }
                    .doc-title h2 { margin: 0; font-size: 12pt; text-decoration: underline; text-transform: uppercase; }
                    .doc-title .sub { font-size: 9.5pt; margin-top: 3px; font-weight: 600; }
                    h3.sec { font-size: 10pt; margin: 12px 0 6px; text-transform: uppercase; }
                    table { width: 100%; border-collapse: collapse; margin-bottom: 10px; }
                    th, td { border: 1px solid #222; padding: 5px 7px; font-size: 9pt; vertical-align: top; text-align: left; }
                    th { background: #e5e7eb; font-weight: 700; }
                    .signs { display: flex; justify-content: space-between; gap: 20px; margin-top: 24px; text-align: center; font-size: 9.5pt; page-break-inside: avoid; }
                    .sign-col { flex: 1; }
                    .sign-space { height: 54px; }
                    .sign-line { font-weight: 700; text-decoration: underline; }
                    .note { margin-top: 14px; font-size: 8pt; color: #444; border-top: 1px dashed #999; padding-top: 5px; }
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
                    <h2>LAPORAN EVALUASI MANAJEMEN ASET TAHUNAN</h2>
                    <div class="sub">Periode Evaluasi: Tahun ${escapeHtml(evaluasi.tahun)} &bull; Posisi Data: ${escapeHtml(evaluasi.generated_at)}</div>
                </div>

                <h3 class="sec">I. Ringkasan Portofolio &amp; Kinerja Utama (KPI)</h3>
                <table>
                    <tr><th>Total Aset Terverifikasi</th><td>${Number(p.total_terverifikasi || 0)} unit (Aktif: ${Number(p.aktif || 0)}, Dipinjam: ${Number(p.dipinjamkan || 0)}, Idle: ${Number(p.tidak_digunakan || 0)}, Afkir/Dijual/Hilang: ${Number(p.afkir_dijual_hilang || 0)})</td></tr>
                    <tr><th>Kelayakan Fisik Operasional</th><td>Baik: ${Number(p.kondisi_baik || 0)} (${Number(p.persen_kondisi_baik || 0)}%) &bull; Rusak Ringan: ${Number(p.kondisi_rusak_ringan || 0)} &bull; Rusak Berat: ${Number(p.kondisi_rusak_berat || 0)}</td></tr>
                    <tr><th>Nilai Finansial (PMK 72/2023)</th><td>Perolehan: ${escapeHtml(formatRpFn(p.total_harga_perolehan))} &bull; Akum. Penyusutan: ${escapeHtml(formatRpFn(p.total_akumulasi_penyusutan))} &bull; Nilai Buku: ${escapeHtml(formatRpFn(p.total_nilai_buku))}</td></tr>
                    <tr><th>Kepatuhan Pemeliharaan &amp; Kalibrasi</th><td>Preventif: ${Number(pm.pm_selesai_tahun || 0)}/${Number(pm.pm_total_tahun || 0)} (${Number(pm.kepatuhan_pm_persen || 0)}%) &bull; Kalibrasi Alkes: ${Number(pm.kalibrasi_terjadwal_atau_selesai || 0)}/${Number(pm.wajib_kalibrasi_total || 0)} (${Number(pm.kepatuhan_kalibrasi_persen || 0)}%) &bull; Overdue: ${Number(pm.pm_overdue_aktif || 0)}</td></tr>
                    <tr><th>Perbaikan Korektif</th><td>Tiket Tahun ${escapeHtml(evaluasi.tahun)}: ${Number(pb.total_tiket_tahun || 0)} (Selesai: ${Number(pb.selesai_tahun || 0)}, Rata-rata: ${Number(pb.rata_rata_hari_selesai || 0)} hari) &bull; Biaya Riil: ${escapeHtml(formatRpFn(pb.total_biaya_perbaikan_tahun))}</td></tr>
                    <tr><th>Mutasi, Peminjaman &amp; Penghapusan</th><td>Mutasi Selesai: ${Number(sirk.mutasi_selesai_tahun || 0)} &bull; Peminjaman: ${Number(sirk.peminjaman_total_tahun || 0)} (Terlambat Aktif: ${Number(sirk.peminjaman_terlambat_aktif || 0)}) &bull; Penghapusan Selesai: ${Number(sirk.penghapusan_selesai_tahun || 0)} (${escapeHtml(formatRpFn(sirk.nilai_buku_dihapus_tahun))})</td></tr>
                </table>

                <h3 class="sec">II. Matriks Pengendalian Risiko Aset (BAB VIII Pedoman)</h3>
                <table>
                    <thead>
                        <tr>
                            <th style="width:30px;text-align:center;">No</th>
                            <th>Risiko &amp; Indikator</th>
                            <th style="width:60px;text-align:center;">Jumlah</th>
                            <th style="width:75px;text-align:center;">Level</th>
                            <th>Upaya Pengendalian</th>
                        </tr>
                    </thead>
                    <tbody>${risikoRows}</tbody>
                </table>

                <h3 class="sec">III. Rekomendasi Tindak Lanjut Tahun Berikutnya</h3>
                <ol style="margin:4px 0 12px 18px;padding:0;">${rekomRows}</ol>

                <div class="signs">
                    <div class="sign-col">
                        <div>Disusun Oleh,</div>
                        <div style="font-weight:700;">Kepala Bagian Umum / Koordinator Aset</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">........................................</div>
                    </div>
                    <div class="sign-col">
                        <div>Mengetahui / Menyetujui,</div>
                        <div style="font-weight:700;">Direktur RS Siaga Al-Munawwarah</div>
                        <div class="sign-space"></div>
                        <div class="sign-line">Dr. dr. H. M. Sadik Sahil, M.Kes, M.K.M</div>
                    </div>
                </div>
                <div class="note">* Dokumen #16 Pedoman Manajemen Aset (PER/RSSAMS/Dir/XI/2026) — Laporan Evaluasi Manajemen Aset Tahunan SIMAK.</div>
                <script>window.onload = function() { window.print(); window.close(); };</script>
            </body>
        </html>
    `);
    printWindow.document.close();
}

const mapKelayakanToPedoman = (grade) => {
    if (grade === 'A' || grade === 'B') return 'Baik';
    if (grade === 'C' || grade === 'D') return 'Rusak Ringan';
    if (grade === 'E') return 'Rusak Berat';
    return 'Baik';
};

export default function AsetLaporan() {
    const { user } = useAuth();
    const [tab, setTab] = useState('rekap'); // 'rekap' | 'kir'

    // Rekap State
    const [tahun, setTahun] = useState(new Date().getFullYear());
    const [assets, setAssets] = useState([]);
    const [loading, setLoading] = useState(false);

    // KIR State
    const [ruanganList, setRuanganList] = useState([]);
    const [selectedRuanganId, setSelectedRuanganId] = useState('');
    const [kirAssets, setKirAssets] = useState([]);
    const [loadingKir, setLoadingKir] = useState(false);
    const kirPrintRef = useRef(null);

    // Evaluasi KPI Tahunan State
    const [evaluasi, setEvaluasi] = useState(null);
    const [loadingEvaluasi, setLoadingEvaluasi] = useState(false);

    useEffect(() => {
        loadRekap();
        loadEvaluasi();
        loadRuanganList();
    }, [tahun]);

    useEffect(() => {
        if (selectedRuanganId) {
            loadKirAssets(selectedRuanganId);
        } else {
            setKirAssets([]);
        }
    }, [selectedRuanganId]);

    const loadRekap = async () => {
        setLoading(true);
        try {
            const res = await api.get('/aset/aset/', {
                params: { status_verifikasi: 'terverifikasi', tahun_laporan: tahun },
            });
            setAssets(res.data.results || res.data || []);
        } catch (err) {
            console.error('Failed to load assets for report', err);
        } finally {
            setLoading(false);
        }
    };

    const loadEvaluasi = async () => {
        setLoadingEvaluasi(true);
        try {
            const res = await api.get('/aset/aset/evaluasi-tahunan/', {
                params: { tahun },
            });
            setEvaluasi(res.data);
        } catch (err) {
            console.error('Failed to load annual asset evaluation', err);
        } finally {
            setLoadingEvaluasi(false);
        }
    };

    const handleExportEvaluasiExcel = () => {
        if (!evaluasi) return;
        const p = evaluasi.portofolio || {};
        const pm = evaluasi.pemeliharaan || {};
        const pb = evaluasi.perbaikan || {};
        const sirk = evaluasi.sirkulasi_penghapusan || {};
        const kpiRows = [
            { Kategori: 'Portofolio', Indikator: 'Total Aset Terverifikasi', Nilai: p.total_terverifikasi || 0 },
            { Kategori: 'Portofolio', Indikator: 'Aset Operasional Kondisi Baik (%)', Nilai: `${p.persen_kondisi_baik || 0}%` },
            { Kategori: 'Finansial', Indikator: 'Total Harga Perolehan (Rp)', Nilai: p.total_harga_perolehan || 0 },
            { Kategori: 'Finansial', Indikator: 'Akumulasi Penyusutan (Rp)', Nilai: p.total_akumulasi_penyusutan || 0 },
            { Kategori: 'Finansial', Indikator: 'Nilai Buku Bersih (Rp)', Nilai: p.total_nilai_buku || 0 },
            { Kategori: 'Pemeliharaan', Indikator: 'Kepatuhan Preventif (%)', Nilai: `${pm.kepatuhan_pm_persen || 0}%` },
            { Kategori: 'Pemeliharaan', Indikator: 'Kepatuhan Kalibrasi Alkes (%)', Nilai: `${pm.kepatuhan_kalibrasi_persen || 0}%` },
            { Kategori: 'Perbaikan', Indikator: 'Total Tiket / Rata-rata Hari Selesai', Nilai: `${pb.total_tiket_tahun || 0} tiket / ${pb.rata_rata_hari_selesai || 0} hari` },
            { Kategori: 'Perbaikan', Indikator: 'Total Biaya Perbaikan (Rp)', Nilai: pb.total_biaya_perbaikan_tahun || 0 },
            { Kategori: 'Sirkulasi & Hapus', Indikator: 'Mutasi Selesai / Peminjaman / Penghapusan Selesai', Nilai: `${sirk.mutasi_selesai_tahun || 0} / ${sirk.peminjaman_total_tahun || 0} / ${sirk.penghapusan_selesai_tahun || 0}` },
        ];
        const riskRows = (evaluasi.matriks_risiko || []).map((r, i) => ({
            No: i + 1,
            Risiko: r.risiko,
            Indikator: r.indikator,
            Jumlah: r.jumlah,
            Level: String(r.level || '').toUpperCase(),
            Pengendalian: r.pengendalian,
        }));
        const recRows = (evaluasi.rekomendasi || []).map((text, i) => ({ No: i + 1, Rekomendasi: text }));
        const wb = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(kpiRows), 'Ringkasan KPI');
        XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(riskRows), 'Matriks Risiko');
        XLSX.utils.book_append_sheet(wb, XLSX.utils.json_to_sheet(recRows), 'Rekomendasi');
        XLSX.writeFile(wb, `Evaluasi_Manajemen_Aset_${evaluasi.tahun}.xlsx`);
    };

    const loadRuanganList = async () => {
        try {
            const res = await api.get('/aset/ruangan/');
            const list = res.data.results || res.data || [];
            setRuanganList(list);
            if (list.length > 0 && !selectedRuanganId) {
                setSelectedRuanganId(list[0].id);
            }
        } catch (err) {
            console.error('Failed to load ruangan list', err);
        }
    };

    const loadKirAssets = async (ruanganId) => {
        setLoadingKir(true);
        try {
            const res = await api.get('/aset/aset/', {
                params: { ruangan_id: ruanganId, status_verifikasi: 'terverifikasi' },
            });
            setKirAssets(res.data.results || res.data || []);
        } catch (err) {
            console.error('Failed to load KIR assets', err);
        } finally {
            setLoadingKir(false);
        }
    };

    const formatRp = (val) => {
        if (val === null || val === undefined) return '-';
        return new Intl.NumberFormat('id-ID', { style: 'currency', currency: 'IDR', maximumFractionDigits: 0 }).format(val);
    };

    // Calculate grouping for Rekap
    const rekapByKategori = () => {
        const groups = {};
        assets.forEach(a => {
            const kat = a.kategori_nama || 'Lainnya';
            if (!groups[kat]) {
                groups[kat] = {
                    kategori: kat,
                    count: 0,
                    baik: 0,
                    rusak_ringan: 0,
                    rusak_berat: 0,
                    total_harga: 0,
                    akumulasi_penyusutan: 0,
                    nilai_buku: 0,
                };
            }
            groups[kat].count += 1;
            const kondisiPed = a.kondisi_pedoman || mapKelayakanToPedoman(a.status_kelayakan);
            if (kondisiPed === 'Baik') groups[kat].baik += 1;
            else if (kondisiPed === 'Rusak Ringan') groups[kat].rusak_ringan += 1;
            else groups[kat].rusak_berat += 1;
            if (a.harga_perolehan) groups[kat].total_harga += Number(a.harga_perolehan);
            if (a.penyusutan?.akumulasi_penyusutan) groups[kat].akumulasi_penyusutan += Number(a.penyusutan.akumulasi_penyusutan);
            if (a.penyusutan?.nilai_buku) groups[kat].nilai_buku += Number(a.penyusutan.nilai_buku);
        });
        return Object.values(groups);
    };

    const exportRekapExcel = () => {
        const rows = rekapByKategori().map((r, i) => ({
            'No': i + 1,
            'Kategori Aset': r.kategori,
            'Jumlah Unit': r.count,
            'Baik (A/B)': r.baik,
            'Rusak Ringan (C/D)': r.rusak_ringan,
            'Rusak Berat (E)': r.rusak_berat,
            'Total Harga Perolehan (Rp)': r.total_harga,
            [`Akumulasi Penyusutan s/d ${tahun} (Rp)`]: r.akumulasi_penyusutan,
            [`Nilai Buku Bersih per 31 Des ${tahun} (Rp)`]: r.nilai_buku,
        }));
        const ws = XLSX.utils.json_to_sheet(rows);
        const wb = XLSX.utils.book_new();
        XLSX.utils.book_append_sheet(wb, ws, `Rekap_Penyusutan_${tahun}`);
        XLSX.writeFile(wb, `Laporan_Penyusutan_Aset_${tahun}.xlsx`);
    };

    const handlePrintKIR = () => {
        const content = kirPrintRef.current;
        if (!content) return;
        const printWindow = window.open('', '', 'width=950,height=800');
        printWindow.document.write(`
            <!DOCTYPE html>
            <html>
                <head>
                    <meta charset="utf-8">
                    <title>KIR - ${selectedRoom?.nama || 'Ruangan'}</title>
                    <style>
                        @page {
                            size: A4 portrait;
                            margin: 12mm 15mm 15mm 15mm;
                        }
                        * {
                            box-sizing: border-box;
                        }
                        body {
                            font-family: "Segoe UI", Arial, Helvetica, sans-serif;
                            color: #000;
                            margin: 0;
                            padding: 10px;
                            font-size: 10pt;
                            -webkit-print-color-adjust: exact;
                            print-color-adjust: exact;
                        }
                        .kir-header {
                            display: flex;
                            align-items: center;
                            gap: 16px;
                            margin-bottom: 8px;
                        }
                        .kir-logo {
                            width: 60px;
                            height: 60px;
                            object-fit: contain;
                        }
                        .kir-header-center {
                            flex: 1;
                            text-align: center;
                        }
                        .kir-inst-title {
                            font-size: 14pt;
                            font-weight: 800;
                            letter-spacing: 0.5px;
                            color: #000;
                            text-transform: uppercase;
                        }
                        .kir-inst-sub {
                            font-size: 9pt;
                            font-weight: 700;
                            color: #222;
                            margin-top: 2px;
                        }
                        .kir-inst-address {
                            font-size: 8pt;
                            color: #444;
                            margin-top: 2px;
                        }
                        .kir-divider-double {
                            border-top: 2.5px solid #000;
                            border-bottom: 1px solid #000;
                            height: 3px;
                            margin-bottom: 14px;
                        }
                        .kir-doc-title-area {
                            text-align: center;
                            margin-bottom: 14px;
                        }
                        .kir-title {
                            font-size: 13pt;
                            font-weight: 800;
                            text-transform: uppercase;
                            margin: 0;
                            letter-spacing: 1px;
                            color: #000;
                        }
                        .kir-doc-number {
                            font-size: 8.5pt;
                            color: #444;
                            margin-top: 2px;
                        }
                        .kir-meta-grid {
                            display: flex;
                            justify-content: space-between;
                            background: #f8fafc;
                            border: 1px solid #cbd5e1;
                            border-radius: 4px;
                            padding: 8px 12px;
                            margin-bottom: 14px;
                            font-size: 8.5pt;
                        }
                        .kir-meta-col {
                            display: flex;
                            flex-direction: column;
                            gap: 3px;
                        }
                        .kir-meta-row {
                            display: flex;
                        }
                        .kir-meta-label {
                            width: 140px;
                            color: #475569;
                        }
                        .kir-meta-val {
                            color: #000;
                            font-weight: 600;
                        }
                        table.kir-table {
                            width: 100%;
                            border-collapse: collapse;
                            font-size: 8.5pt;
                            margin-bottom: 20px;
                        }
                        table.kir-table th, table.kir-table td {
                            border: 1px solid #000;
                            padding: 6px 8px;
                            text-align: left;
                        }
                        table.kir-table th {
                            background-color: #f1f5f9 !important;
                            text-align: center;
                            font-weight: 700;
                            font-size: 8pt;
                            color: #000;
                        }
                        table.kir-table td {
                            color: #000;
                        }
                        .kir-grade-badge {
                            display: inline-block;
                            padding: 2px 6px;
                            border-radius: 3px;
                            font-weight: 700;
                            font-size: 8pt;
                            border: 1px solid #444;
                        }
                        .kir-sign-area {
                            display: flex;
                            justify-content: space-between;
                            margin-top: 30px;
                            font-size: 9pt;
                            page-break-inside: avoid;
                        }
                        .kir-sign-col {
                            text-align: center;
                            width: 240px;
                        }
                        .kir-sign-space {
                            height: 60px;
                        }
                        .kir-sign-name {
                            font-weight: bold;
                        }
                        .kir-sign-nip {
                            font-size: 8pt;
                            color: #333;
                            margin-top: 2px;
                        }
                        .kir-footer-notes {
                            margin-top: 30px;
                            font-size: 7.5pt;
                            color: #555;
                            font-style: italic;
                            border-top: 1px dashed #aaa;
                            padding-top: 6px;
                        }
                    </style>
                </head>
                <body>
                    ${content.innerHTML}
                    <script>
                        window.onload = function() {
                            window.print();
                            window.close();
                        };
                    </script>
                </body>
            </html>
        `);
        printWindow.document.close();
    };

    const selectedRoom = ruanganList.find(r => String(r.id) === String(selectedRuanganId));
    const kirUnitNames = [...new Set(kirAssets.map(a => a.unit_nama).filter(Boolean))];
    const kirUnitLabel = kirUnitNames.length > 0 ? kirUnitNames.join(', ') : 'Lintas Unit / Umum';
    const rekapData = rekapByKategori();

    // Grand total untuk Rekapitulasi
    const grandTotals = useMemo(() => {
        return rekapData.reduce((acc, row) => ({
            count: acc.count + (row.count || 0),
            baik: acc.baik + (row.baik || 0),
            rusak_ringan: acc.rusak_ringan + (row.rusak_ringan || 0),
            rusak_berat: acc.rusak_berat + (row.rusak_berat || 0),
            total_harga: acc.total_harga + (row.total_harga || 0),
            akumulasi_penyusutan: acc.akumulasi_penyusutan + (row.akumulasi_penyusutan || 0),
            nilai_buku: acc.nilai_buku + (row.nilai_buku || 0),
        }), { count: 0, baik: 0, rusak_ringan: 0, rusak_berat: 0, total_harga: 0, akumulasi_penyusutan: 0, nilai_buku: 0 });
    }, [rekapData]);

    return (
        <div className="aset-container">
            <div className="aset-header">
                <div className="aset-title-area">
                    <h1>Laporan &amp; Kartu Inventaris Ruangan (KIR)</h1>
                    <p className="aset-subtitle">
                        Rekapitulasi beban penyusutan fiskal &amp; dokumen inventaris resmi ruangan RS
                    </p>
                </div>
            </div>

            {/* Tabs */}
            <div className="aset-tabs">
                <button
                    type="button"
                    className={`aset-tab-btn ${tab === 'rekap' ? 'active' : ''}`}
                    onClick={() => setTab('rekap')}
                >
                    Rekapitulasi Penyusutan per Kategori
                </button>
                <button
                    type="button"
                    className={`aset-tab-btn ${tab === 'kir' ? 'active' : ''}`}
                    onClick={() => setTab('kir')}
                >
                    Cetak Kartu Inventaris Ruangan (KIR)
                </button>
                <button
                    type="button"
                    className={`aset-tab-btn ${tab === 'evaluasi' ? 'active' : ''}`}
                    onClick={() => setTab('evaluasi')}
                >
                    Evaluasi KPI Tahunan
                </button>
            </div>

            {/* TAB 1: REKAPITULASI PENYUSUTAN */}
            {tab === 'rekap' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                    {/* Ringkasan Eksekutif Finansial Aset — Flat Horizontal Stat-Bar (4 Metrik) */}
                    <div className="aset-stat-bar is-four">
                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Total Unit Aset</span>
                            <div className="aset-stat-val">
                                {Number(grandTotals.count || 0).toLocaleString('id-ID')} <span className="aset-stat-unit">unit</span>
                            </div>
                            <span className="aset-stat-sub">Terdata dalam {rekapData.length} kategori aktif</span>
                        </div>

                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Total Nilai Perolehan</span>
                            <div className="aset-stat-val">
                                {formatRp(grandTotals.total_harga)}
                            </div>
                            <span className="aset-stat-sub">Harga perolehan awal aset RS</span>
                        </div>

                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Akumulasi Penyusutan</span>
                            <div className="aset-stat-val is-warning">
                                {formatRp(grandTotals.akumulasi_penyusutan)}
                            </div>
                            <span className="aset-stat-sub">Beban penyusutan per 31 Des {tahun} (PMK 72/2023)</span>
                        </div>

                        <div className="aset-stat-cell">
                            <span className="aset-stat-label">Nilai Buku Bersih (NBV)</span>
                            <div className="aset-stat-val is-success">
                                {formatRp(grandTotals.nilai_buku)}
                            </div>
                            <span className="aset-stat-sub">Sisa nilai buku di neraca RS</span>
                        </div>
                    </div>

                    <div className="aset-filter-bar" style={{ justifyContent: 'space-between' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <span className="aset-cell-muted" style={{ fontSize: '13px', fontWeight: 500 }}>Posisi Tahun Pajak:</span>
                            <select
                                className="aset-select"
                                value={tahun}
                                onChange={e => setTahun(Number(e.target.value))}
                            >
                                {[2024, 2025, 2026, 2027, 2028, 2029, 2030].map(y => (
                                    <option key={y} value={y}>{y}</option>
                                ))}
                            </select>
                        </div>
                        <button type="button" className="btn-aset btn-aset-primary" onClick={exportRekapExcel}>
                            <Download size={14} strokeWidth={1.75} /> Download Rekap Excel
                        </button>
                    </div>

                    <div className="aset-table-borderless">
                        <table className="aset-table-stripe">
                            <thead>
                                <tr>
                                    <th style={{ width: '45px' }}>No</th>
                                    <th>Kategori Aset</th>
                                    <th>Jumlah Unit</th>
                                    <th>Baik (A/B)</th>
                                    <th>Rusak Ringan (C/D)</th>
                                    <th>Rusak Berat (E)</th>
                                    <th>Total Nilai Perolehan</th>
                                    <th>Akumulasi Penyusutan</th>
                                    <th style={{ textAlign: 'right' }}>Nilai Buku Bersih (NBV)</th>
                                </tr>
                            </thead>
                            <tbody>
                                {loading ? (
                                    <tr>
                                        <td colSpan={9} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">
                                            Menghitung rekapitulasi...
                                        </td>
                                    </tr>
                                ) : rekapData.length === 0 ? (
                                    <tr>
                                        <td colSpan={9} style={{ textAlign: 'center', padding: '30px' }} className="aset-cell-muted">
                                            Tidak ada data perolehan aset.
                                        </td>
                                    </tr>
                                ) : (
                                    rekapData.map((row, idx) => (
                                        <tr key={row.kategori}>
                                            <td className="aset-num-cell aset-cell-muted" style={{ fontSize: '12px' }}>{idx + 1}</td>
                                            <td className="aset-cell-title">{row.kategori}</td>
                                            <td className="aset-num-cell">{Number(row.count || 0).toLocaleString('id-ID')} unit</td>
                                            <td className="aset-num-cell is-success">{row.baik}</td>
                                            <td className="aset-num-cell is-warning">{row.rusak_ringan}</td>
                                            <td className="aset-num-cell" style={{ color: row.rusak_berat > 0 ? '#f87171' : 'var(--gdg-muted)' }}>{row.rusak_berat}</td>
                                            <td className="aset-num-cell" style={{ fontWeight: 500 }}>{formatRp(row.total_harga)}</td>
                                            <td className="aset-num-cell is-warning">{formatRp(row.akumulasi_penyusutan)}</td>
                                            <td className="aset-num-cell is-success" style={{ textAlign: 'right' }}>{formatRp(row.nilai_buku)}</td>
                                        </tr>
                                    ))
                                )}
                            </tbody>
                            {rekapData.length > 0 && (
                                <tfoot>
                                    <tr className="aset-table-total-row">
                                        <td colSpan={2} style={{ textAlign: 'right' }}>
                                            TOTAL KESELURUHAN:
                                        </td>
                                        <td className="aset-num-cell">
                                            {Number(grandTotals.count || 0).toLocaleString('id-ID')} unit
                                        </td>
                                        <td className="aset-num-cell is-success">{grandTotals.baik}</td>
                                        <td className="aset-num-cell is-warning">{grandTotals.rusak_ringan}</td>
                                        <td className="aset-num-cell">{grandTotals.rusak_berat}</td>
                                        <td className="aset-num-cell">
                                            {formatRp(grandTotals.total_harga)}
                                        </td>
                                        <td className="aset-num-cell is-warning">
                                            {formatRp(grandTotals.akumulasi_penyusutan)}
                                        </td>
                                        <td className="aset-num-cell is-success" style={{ textAlign: 'right' }}>
                                            {formatRp(grandTotals.nilai_buku)}
                                        </td>
                                    </tr>
                                </tfoot>
                            )}
                        </table>
                    </div>
                </div>
            )}

            {/* TAB 2: CETAK KIR RUANGAN */}
            {tab === 'kir' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                    <div className="aset-filter-bar" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
                            <span className="aset-cell-muted" style={{ fontSize: '13px', fontWeight: 500 }}>Pilih Ruangan:</span>
                            <select
                                className="aset-select"
                                value={selectedRuanganId}
                                onChange={e => setSelectedRuanganId(e.target.value)}
                                style={{ minWidth: '280px', maxWidth: '380px' }}
                            >
                                {ruanganList.map(r => (
                                    <option key={r.id} value={r.id}>
                                        {r.nama}{r.lantai_gedung ? ` • ${r.lantai_gedung}` : ''}
                                    </option>
                                ))}
                            </select>
                            <span className="aset-cell-muted" style={{ fontSize: '13px', fontVariantNumeric: 'tabular-nums' }}>
                                <strong style={{ color: 'var(--gdg-text)', fontWeight: 600 }}>{kirAssets.length}</strong> unit aset terdata
                            </span>
                        </div>
                        <button type="button" className="btn-aset btn-aset-primary" onClick={handlePrintKIR} disabled={kirAssets.length === 0}>
                            <Printer size={14} strokeWidth={1.75} /> Cetak Lembar KIR
                        </button>
                    </div>

                    {/* Lembar KIR Preview */}
                    <div className="kir-paper-wrapper">
                        <div className="kir-sheet" ref={kirPrintRef}>
                            {/* Kop Surat Rumah Sakit */}
                            <div className="kir-header">
                                <img
                                    src="/logo.png"
                                    alt="Logo RS"
                                    className="kir-logo"
                                    onError={e => { e.currentTarget.style.display = 'none'; }}
                                />
                                <div className="kir-header-center">
                                    <div className="kir-inst-title">RUMAH SAKIT SIAGA AL-MUNAWWARAH</div>
                                    <div className="kir-inst-sub">INSTALASI PEMELIHARAAN SARANA &amp; PRASARANA RUMAH SAKIT (IPSRS)</div>
                                    <div className="kir-inst-address">Jl. Ramania No. 3 Samarinda, Kalimantan Timur 75123 &bull; Telp: (0541) 743000</div>
                                </div>
                            </div>
                            <div className="kir-divider-double"></div>

                            {/* Judul Dokumen KIR */}
                            <div className="kir-doc-title-area">
                                <h2 className="kir-title">KARTU INVENTARIS RUANGAN (KIR)</h2>
                                <div className="kir-doc-number">
                                    NOMOR REGISTRASI: <strong>KIR/{selectedRoom?.nama?.replace(/\s+/g, '-').toUpperCase() || 'R'}/{new Date().getFullYear()}</strong>
                                </div>
                            </div>

                            {/* Metadata Ruangan */}
                            <div className="kir-meta-grid">
                                <div className="kir-meta-col">
                                    <div className="kir-meta-row">
                                        <span className="kir-meta-label">Nama Ruangan</span>
                                        <span className="kir-meta-val">: <strong>{selectedRoom?.nama || '-'}</strong></span>
                                    </div>
                                    <div className="kir-meta-row">
                                        <span className="kir-meta-label">Lantai / Gedung</span>
                                        <span className="kir-meta-val">: {selectedRoom?.lantai_gedung || '-'}</span>
                                    </div>
                                </div>
                                <div className="kir-meta-col">
                                    <div className="kir-meta-row">
                                        <span className="kir-meta-label">Unit Penanggung Jawab</span>
                                        <span className="kir-meta-val">: <strong>{kirUnitLabel}</strong></span>
                                    </div>
                                    <div className="kir-meta-row">
                                        <span className="kir-meta-label">Tanggal Cetak</span>
                                        <span className="kir-meta-val">: {new Date().toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric' })}</span>
                                    </div>
                                </div>
                            </div>

                            {/* Tabel Daftar Barang Fisik */}
                            <table className="kir-table aset-kir-table-clean">
                                <thead>
                                    <tr>
                                        <th style={{ width: '32px' }}>NO</th>
                                        <th style={{ width: '130px' }}>KODE ASET</th>
                                        <th>NAMA BARANG / DESKRIPSI</th>
                                        <th>MERK / SPESIFIKASI</th>
                                        <th style={{ width: '90px' }}>KONDISI</th>
                                        <th>CATATAN / TINDAK LANJUT</th>
                                    </tr>
                                </thead>
                                <tbody>
                                    {kirAssets.length === 0 ? (
                                        <tr>
                                            <td colSpan={6} style={{ textAlign: 'center', padding: '24px', color: '#64748b', fontStyle: 'italic' }}>
                                                Tidak ada inventaris barang fisik yang terdaftar di ruangan ini.
                                            </td>
                                        </tr>
                                    ) : (
                                        kirAssets.map((item, idx) => (
                                            <tr key={item.id}>
                                                <td style={{ textAlign: 'center', fontWeight: 'bold' }}>{idx + 1}</td>
                                                <td style={{ fontFamily: 'monospace', fontWeight: 'bold' }}>{item.kode_aset}</td>
                                                <td style={{ fontWeight: '600' }}>{item.deskripsi}</td>
                                                <td>{item.merk || '-'} {item.spesifikasi ? `(${item.spesifikasi})` : ''}</td>
                                                <td style={{ textAlign: 'center' }}>
                                                    <span className={`kir-grade-badge grade-${item.status_kelayakan || 'A'}`}>
                                                        Grade {item.status_kelayakan || 'A'} ({item.kondisi_pedoman || mapKelayakanToPedoman(item.status_kelayakan)})
                                                    </span>
                                                </td>
                                                <td>{item.rekomendasi_tindakan || item.catatan || '-'}</td>
                                            </tr>
                                        ))
                                    )}
                                </tbody>
                            </table>

                            {/* Kolom Tanda Tangan */}
                            <div className="kir-sign-area">
                                <div className="kir-sign-col">
                                    <div>Mengetahui,</div>
                                    <div style={{ fontWeight: 'bold', marginTop: '3px' }}>Kepala Seksi Umum &amp; Sarpras</div>
                                    <div className="kir-sign-space"></div>
                                    <div className="kir-sign-name">( ............................................................ )</div>
                                    <div className="kir-sign-nip">NIP. ....................................................</div>
                                </div>
                                <div className="kir-sign-col">
                                    <div>Samarinda, {new Date().toLocaleDateString('id-ID', { day: 'numeric', month: 'long', year: 'numeric' })}</div>
                                    <div style={{ fontWeight: 'bold', marginTop: '3px' }}>Penanggung Jawab Ruangan</div>
                                    <div className="kir-sign-space"></div>
                                    <div className="kir-sign-name">( ............................................................ )</div>
                                    <div className="kir-sign-nip">NIP. ....................................................</div>
                                </div>
                            </div>

                            {/* Catatan Kaki Dokumen */}
                            <div className="kir-footer-notes">
                                * Catatan: Lembar Kartu Inventaris Ruangan (KIR) ini wajib dipasang pada dinding/pintu ruangan terkait. Apabila terjadi mutasi lokasi barang atau kerusakan fisik, segera laporkan melalui SIMAK Aset.
                            </div>
                        </div>
                    </div>
                </div>
            )}

            {/* TAB 3: EVALUASI KPI MANAJEMEN ASET TAHUNAN */}
            {tab === 'evaluasi' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
                    <div className="aset-filter-bar" style={{ justifyContent: 'space-between' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                            <span className="aset-cell-muted" style={{ fontSize: '13px', fontWeight: 500 }}>Tahun Evaluasi:</span>
                            <select
                                className="aset-select"
                                value={tahun}
                                onChange={e => setTahun(Number(e.target.value))}
                            >
                                {[2024, 2025, 2026, 2027, 2028, 2029, 2030].map(y => (
                                    <option key={y} value={y}>{y}</option>
                                ))}
                            </select>
                        </div>
                        <div style={{ display: 'flex', gap: '8px' }}>
                            <button
                                type="button"
                                className="btn-aset btn-aset-secondary"
                                onClick={handleExportEvaluasiExcel}
                                disabled={loadingEvaluasi || !evaluasi}
                            >
                                <FileSpreadsheet size={14} /> Export Excel
                            </button>
                            <button
                                type="button"
                                className="btn-aset btn-aset-primary"
                                onClick={() => printEvaluasiTahunan(evaluasi, formatRp)}
                                disabled={loadingEvaluasi || !evaluasi}
                            >
                                <Printer size={14} /> Cetak Laporan Evaluasi Tahunan
                            </button>
                        </div>
                    </div>

                    {loadingEvaluasi || !evaluasi ? (
                        <div style={{ padding: '40px', textAlign: 'center' }} className="aset-cell-muted">
                            Menghitung indikator kinerja manajemen aset tahun {tahun}...
                        </div>
                    ) : (
                        <>
                            <div className="aset-stat-bar is-four">
                                <div className="aset-stat-cell">
                                    <span className="aset-stat-label">Kondisi Baik Operasional</span>
                                    <div className={`aset-stat-val${Number(evaluasi.portofolio?.persen_kondisi_baik || 0) >= 85 ? ' is-success' : ' is-warning'}`}>
                                        {Number(evaluasi.portofolio?.persen_kondisi_baik || 0)}%
                                    </div>
                                    <span className="aset-stat-sub">
                                        {evaluasi.portofolio?.kondisi_baik || 0} Baik / {evaluasi.portofolio?.kondisi_rusak_ringan || 0} RR / {evaluasi.portofolio?.kondisi_rusak_berat || 0} RB
                                    </span>
                                </div>
                                <div className="aset-stat-cell">
                                    <span className="aset-stat-label">Perbaikan Selesai</span>
                                    <div className={`aset-stat-val${Number(evaluasi.perbaikan?.aktif_saat_ini || 0) === 0 ? ' is-success' : ' is-warning'}`}>
                                        {Number(evaluasi.perbaikan?.selesai_tahun || 0)} / {Number(evaluasi.perbaikan?.total_tiket_tahun || 0)}
                                    </div>
                                    <span className="aset-stat-sub">
                                        Rata-rata {Number(evaluasi.perbaikan?.rata_rata_hari_selesai || 0)} hari &bull; {evaluasi.perbaikan?.aktif_saat_ini || 0} aktif
                                    </span>
                                </div>
                                <div className="aset-stat-cell">
                                    <span className="aset-stat-label">Kepatuhan Kalibrasi Alkes</span>
                                    <div className={`aset-stat-val${Number(evaluasi.pemeliharaan?.kepatuhan_kalibrasi_persen || 0) >= 90 ? ' is-success' : ' is-warning'}`}>
                                        {Number(evaluasi.pemeliharaan?.kepatuhan_kalibrasi_persen || 0)}%
                                    </div>
                                    <span className="aset-stat-sub">
                                        {evaluasi.pemeliharaan?.kalibrasi_terjadwal_atau_selesai || 0} / {evaluasi.pemeliharaan?.wajib_kalibrasi_total || 0} alat wajib kalibrasi
                                    </span>
                                </div>
                                <div className="aset-stat-cell">
                                    <span className="aset-stat-label">Kepatuhan Preventif (PM)</span>
                                    <div className={`aset-stat-val${Number(evaluasi.pemeliharaan?.kepatuhan_pm_persen || 0) >= 85 ? ' is-success' : ' is-warning'}`}>
                                        {Number(evaluasi.pemeliharaan?.kepatuhan_pm_persen || 0)}%
                                    </div>
                                    <span className="aset-stat-sub">
                                        {evaluasi.pemeliharaan?.pm_selesai_tahun || 0} / {evaluasi.pemeliharaan?.pm_total_tahun || 0} jadwal ({evaluasi.pemeliharaan?.pm_overdue_aktif || 0} lewat tempo)
                                    </span>
                                </div>
                            </div>

                            <div className="aset-table-borderless">
                                <table className="aset-table-stripe">
                                    <thead>
                                        <tr>
                                            <th>Aspek Evaluasi</th>
                                            <th>Ringkasan Realisasi Tahun {evaluasi.tahun}</th>
                                            <th style={{ width: '240px' }}>Nilai / Keterangan</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr>
                                            <td><strong>Portofolio &amp; Nilai Buku</strong></td>
                                            <td>{evaluasi.portofolio?.total_terverifikasi || 0} aset terverifikasi (Aktif: {evaluasi.portofolio?.aktif || 0}, Dipinjam: {evaluasi.portofolio?.dipinjamkan || 0}, Idle: {evaluasi.portofolio?.tidak_digunakan || 0})</td>
                                            <td>Nilai Buku: <strong>{formatRp(evaluasi.portofolio?.total_nilai_buku)}</strong></td>
                                        </tr>
                                        <tr>
                                            <td><strong>Pemeliharaan Korektif (Perbaikan)</strong></td>
                                            <td>{evaluasi.perbaikan?.total_tiket_tahun || 0} tiket masuk &bull; {evaluasi.perbaikan?.selesai_tahun || 0} selesai ({evaluasi.perbaikan?.aktif_saat_ini || 0} aktif)</td>
                                            <td>Rata-rata: <strong>{evaluasi.perbaikan?.rata_rata_hari_selesai || 0} hari</strong> &bull; {formatRp(evaluasi.perbaikan?.total_biaya_perbaikan_tahun)}</td>
                                        </tr>
                                        <tr>
                                            <td><strong>Sirkulasi Mutasi &amp; Peminjaman</strong></td>
                                            <td>Mutasi selesai: {evaluasi.sirkulasi_penghapusan?.mutasi_selesai_tahun || 0} &bull; Total peminjaman: {evaluasi.sirkulasi_penghapusan?.peminjaman_total_tahun || 0}</td>
                                            <td>Terlambat Kembali: <strong>{evaluasi.sirkulasi_penghapusan?.peminjaman_terlambat_aktif || 0} transaksi</strong></td>
                                        </tr>
                                        <tr>
                                            <td><strong>Penghapusan &amp; Afkir Tahunan</strong></td>
                                            <td>{evaluasi.sirkulasi_penghapusan?.penghapusan_selesai_tahun || 0} aset diselesaikan proses penghapusannya pada tahun {evaluasi.tahun}</td>
                                            <td>NBV Dihapus: <strong>{formatRp(evaluasi.sirkulasi_penghapusan?.nilai_buku_dihapus_tahun)}</strong></td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>

                            <div className="aset-table-borderless">
                                <table className="aset-table-stripe">
                                    <thead>
                                        <tr>
                                            <th style={{ width: '210px' }}>Risiko Aset (BAB VIII)</th>
                                            <th>Indikator</th>
                                            <th style={{ width: '90px', textAlign: 'center' }}>Jumlah</th>
                                            <th style={{ width: '105px', textAlign: 'center' }}>Level</th>
                                            <th>Upaya Pengendalian</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        {(evaluasi.matriks_risiko || []).map((r, idx) => {
                                            const badgeColor = r.level === 'tinggi' ? '#fb7185' : (r.level === 'sedang' ? '#fbbf24' : '#34d399');
                                            const badgeBg = r.level === 'tinggi' ? 'rgba(244,63,94,0.14)' : (r.level === 'sedang' ? 'rgba(245,158,11,0.14)' : 'rgba(16,185,129,0.14)');
                                            return (
                                                <tr key={idx}>
                                                    <td><strong>{r.risiko}</strong></td>
                                                    <td>{r.indikator}</td>
                                                    <td style={{ textAlign: 'center', fontWeight: 700 }}>{r.jumlah}</td>
                                                    <td style={{ textAlign: 'center' }}>
                                                        <span style={{ display: 'inline-block', padding: '2px 8px', borderRadius: '999px', fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: badgeColor, background: badgeBg }}>
                                                            {r.level}
                                                        </span>
                                                    </td>
                                                    <td>{r.pengendalian}</td>
                                                </tr>
                                            );
                                        })}
                                    </tbody>
                                </table>
                            </div>

                            <div style={{ padding: '14px 16px', borderRadius: '10px', background: 'rgba(15, 23, 42, 0.55)', border: '1px solid rgba(148,163,184,0.18)' }}>
                                <div style={{ fontWeight: 700, marginBottom: '8px', fontSize: '13.5px' }}>
                                    Rekomendasi Tindak Lanjut Manajemen Aset Tahun {evaluasi.tahun}
                                </div>
                                <ol style={{ margin: '0 0 0 18px', padding: 0, display: 'flex', flexDirection: 'column', gap: '4px', fontSize: '13px' }}>
                                    {(evaluasi.rekomendasi || []).map((rec, i) => (
                                        <li key={i}>{rec}</li>
                                    ))}
                                </ol>
                            </div>
                        </>
                    )}
                </div>
            )}
        </div>
    );
}

