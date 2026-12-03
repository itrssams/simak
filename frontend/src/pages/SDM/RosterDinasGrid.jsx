import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { createPortal } from 'react-dom';
import api from '../../api/axiosConfig';
import { useToast } from '../../context/ToastContext';
import {
  Calendar,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Check,
  Download,
  Copy,
  RefreshCw,
  Search,
  Filter,
  CheckCircle2,
  Clock,
  User,
  Building2,
  X,
  AlertCircle,
  HelpCircle,
  Moon,
  Sun,
  FileSpreadsheet,
  Upload
} from 'lucide-react';
import './RosterDinasGrid.css';
import SdmPagination from './SdmPagination';

const NAMA_BULAN = [
  'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
  'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'
];

const KELOMPOK_LABELS = {
  UMUM: 'Medis & Umum',
  CS: 'Cleaning Service (CS)',
  SECURITY_DRIVER: 'Security & Driver',
  MITRA: 'Mitra & Kerohanian',
};

const JENIS_KOREKSI_OPTIONS = [
  { value: 'manual', label: 'Koreksi Manual SDM' },
  { value: 'tukar_shift', label: 'Tukar Shift (Hari Sama)' },
  { value: 'tukar_hari', label: 'Tukar Hari Libur / Off' },
  { value: 'ganti_jaga', label: 'Ganti Jaga / Backup' },
  { value: 'izin', label: 'Izin (I / IP / IS / IM)' },
  { value: 'sakit', label: 'Sakit (S)' },
  { value: 'cuti', label: 'Cuti (CT / CM / CL / Cap)' },
];

const SHIFT_DEFAULT_COLORS = {
  P: '#10b981',
  P1: '#3b82f6',
  P2: '#06b6d4',
  PR: '#14b8a6',
  PB: '#14b8a6',
  PS: '#65a30d',
  S: '#d97706',
  SM: '#ea580c',
  M: '#7c3aed',
  L: '#475569',
  CT: '#ec4899',
  SA: '#dc2626',
  I: '#f43f5e',
  IP: '#e11d48',
  IS: '#e11d48',
  IM: '#e11d48',
  ST: '#6366f1',
};

function getShiftColor(shift) {
  if (!shift) return '#3b82f6';
  const raw = (shift.warna || '').trim();
  if (raw) return raw;
  const kode = String(shift.kode || '').trim().toUpperCase();
  if (SHIFT_DEFAULT_COLORS[kode]) return SHIFT_DEFAULT_COLORS[kode];
  return shift.is_libur ? '#475569' : '#3b82f6';
}

function resolveMatrixCell(rawCell, shiftsMeta) {
  if (!rawCell) return null;
  if (rawCell.shift_id !== undefined) return rawCell;
  if (rawCell.s === undefined) return null;
  const meta = shiftsMeta?.[String(rawCell.s)];
  if (!meta) return null;
  const masterMeta = rawCell.m ? shiftsMeta?.[String(rawCell.m)] : null;
  return {
    id: rawCell.id,
    shift_id: meta.id,
    kode: meta.kode,
    nama: meta.nama,
    warna: meta.warna,
    is_overnight: meta.is_overnight,
    is_libur: meta.is_libur,
    jam_masuk: meta.jam_masuk,
    jam_pulang: meta.jam_pulang,
    batas_tepat_waktu: meta.batas_tepat_waktu,
    catatan: rawCell.c || '',
    sumber: rawCell.k ? 'koreksi' : 'master',
    shift_master_id: masterMeta ? masterMeta.id : null,
    shift_master_kode: masterMeta ? masterMeta.kode : null,
    shift_master_nama: masterMeta ? masterMeta.nama : null,
    koreksi_id: rawCell.kid || null,
    jenis_koreksi: rawCell.jk || null,
    jenis_koreksi_label: rawCell.jkl || null,
    alasan: rawCell.al || '',
  };
}

function getKelompokPegawai(pegawai) {
  if (!pegawai) return 'UMUM';
  if (pegawai.kelompok) return pegawai.kelompok;
  if (['CS', 'SECURITY_DRIVER', 'MITRA'].includes(pegawai.kategori)) {
    return pegawai.kategori;
  }
  return 'UMUM';
}

export default function RosterDinasGrid({ hasSdmAccess = true, activeShifts = [] }) {
  const { showToast } = useToast();

  // Selected Month & Year (Default to October 2026 where imported data lives)
  const [bulan, setBulan] = useState(10);
  const [tahun, setTahun] = useState(2026);
  const [viewMode, setViewMode] = useState('final'); // 'final' | 'master'
  const [legendKelompok, setLegendKelompok] = useState('UMUM');

  // Filters & Search
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedUnit, setSelectedUnit] = useState('');
  const [unitDropdownOpen, setUnitDropdownOpen] = useState(false);
  const [unitSearchQuery, setUnitSearchQuery] = useState('');
  const unitDropdownRef = useRef(null);
  const unitSearchInputRef = useRef(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(15);

  useEffect(() => {
    if (!unitDropdownOpen) return undefined;
    const handleOutside = (e) => {
      if (unitDropdownRef.current && !unitDropdownRef.current.contains(e.target)) {
        setUnitDropdownOpen(false);
        setUnitSearchQuery('');
      }
    };
    const handleEsc = (e) => {
      if (e.key === 'Escape') {
        setUnitDropdownOpen(false);
        setUnitSearchQuery('');
      }
    };
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEsc);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEsc);
    };
  }, [unitDropdownOpen]);

  useEffect(() => {
    if (unitDropdownOpen) {
      setTimeout(() => unitSearchInputRef.current?.focus(), 0);
    }
  }, [unitDropdownOpen]);

  useEffect(() => { setPage(1); }, [bulan, tahun, selectedUnit, searchQuery, viewMode]);

  // Matrix Data State
  const [matrixData, setMatrixData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  // Cell Editor Modal State
  const [selectedCell, setSelectedCell] = useState(null); // { pegawai, day, dateStr, currentShift }
  const [savingCell, setSavingCell] = useState(false);
  const [resettingCell, setResettingCell] = useState(false);
  const [selectedShiftId, setSelectedShiftId] = useState(null);
  const [selectedJenisKoreksi, setSelectedJenisKoreksi] = useState('manual');
  const [cellCatatan, setCellCatatan] = useState('');

  // Copy Month Modal State
  const [isCopyModalOpen, setIsCopyModalOpen] = useState(false);
  const [copyForm, setCopyForm] = useState({
    from_bulan: 10,
    from_tahun: 2026,
    to_bulan: 11,
    to_tahun: 2026,
    unit: '',
    overwrite: true,
  });
  const [copyingMonth, setCopyingMonth] = useState(false);

  // Import Excel Master Modal State
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [importFile, setImportFile] = useState(null);
  const [importOverwrite, setImportOverwrite] = useState(true);
  const [importPreview, setImportPreview] = useState(null);
  const [importLoadingPreview, setImportLoadingPreview] = useState(false);
  const [importingExcel, setImportingExcel] = useState(false);
  const [importError, setImportError] = useState('');

  // Master Shifts Lookup
  const [masterShifts, setMasterShifts] = useState(activeShifts || []);

  // Fetch shifts if not provided
  useEffect(() => {
    if (!activeShifts || activeShifts.length === 0) {
      api.get('/sdm/shift/?is_active=true')
        .then(res => {
          const list = Array.isArray(res.data) ? res.data : (res.data.results || []);
          setMasterShifts(list);
        })
        .catch(err => console.error('Error fetching master shifts:', err));
    } else {
      setMasterShifts(activeShifts);
    }
  }, [activeShifts]);

  // Fetch Monthly Matrix Data (sekali per bulan/tahun/mode; filter unit & search berjalan instan di client)
  const fetchMatrix = useCallback(async () => {
    setLoading(true);
    try {
      const params = {
        bulan,
        tahun,
        mode: viewMode,
        compact: '1',
      };

      const res = await api.get('/sdm/roster/matrix/', { params });
      setMatrixData(res.data);
    } catch (err) {
      console.error('Error fetching roster matrix:', err);
      showToast('Gagal memuat jadwal dinas bulanan.', 'error');
    } finally {
      setLoading(false);
    }
  }, [bulan, tahun, viewMode, showToast]);

  useEffect(() => {
    fetchMatrix();
  }, [fetchMatrix, refreshKey]);

  // Navigation handlers
  const handlePrevMonth = () => {
    if (bulan === 1) {
      setBulan(12);
      setTahun(prev => prev - 1);
    } else {
      setBulan(prev => prev - 1);
    }
  };

  const handleNextMonth = () => {
    if (bulan === 12) {
      setBulan(1);
      setTahun(prev => prev + 1);
    } else {
      setBulan(prev => prev + 1);
    }
  };

  const shiftsMetaMap = useMemo(() => matrixData?.shifts_meta || {}, [matrixData]);

  // Distinct units (dedup case-insensitive seperti KEBIDANAN / Kebidanan) + jumlah staf per unit
  const { distinctUnits, unitCountsMap } = useMemo(() => {
    const labelByKey = new Map();
    const counts = new Map();
    (matrixData?.pegawai_rows || []).forEach(p => {
      const raw = String(p.unit_kerja || '').trim();
      if (!raw || raw === '-') return;
      const key = raw.toLowerCase();
      counts.set(key, (counts.get(key) || 0) + 1);
      if (!labelByKey.has(key)) {
        labelByKey.set(key, raw);
      } else {
        // Prefer Title/Mixed case over ALL CAPS when both exist
        const prev = labelByKey.get(key);
        if (prev === prev.toUpperCase() && raw !== raw.toUpperCase()) {
          labelByKey.set(key, raw);
        }
      }
    });
    const sorted = Array.from(labelByKey.values()).sort((a, b) =>
      a.localeCompare(b, 'id', { sensitivity: 'base' })
    );
    return { distinctUnits: sorted, unitCountsMap: counts };
  }, [matrixData]);

  const filteredUnitOptions = useMemo(() => {
    const q = unitSearchQuery.trim().toLowerCase();
    if (!q) return distinctUnits;
    return distinctUnits.filter(u => u.toLowerCase().includes(q));
  }, [distinctUnits, unitSearchQuery]);

  // Client-side exact unit filter & instant search (0ms, tanpa re-fetch API)
  const filteredPegawaiRows = useMemo(() => {
    const rows = matrixData?.pegawai_rows || [];
    const unitNeedle = selectedUnit.trim().toLowerCase();
    const qNeedle = searchQuery.trim().toLowerCase();
    if (!unitNeedle && !qNeedle) return rows;

    return rows.filter(p => {
      if (unitNeedle) {
        const pUnit = String(p.unit_kerja || '').trim().toLowerCase();
        if (pUnit !== unitNeedle) return false;
      }
      if (qNeedle) {
        const hay = `${p.nama || ''} ${p.pin || ''} ${p.unit_kerja || ''} ${p.jabatan || ''}`.toLowerCase();
        if (!hay.includes(qNeedle)) return false;
      }
      return true;
    });
  }, [matrixData, selectedUnit, searchQuery]);

  // Handle Cell Click to Open Shift Picker
  const handleCellClick = (pegawai, dayMeta) => {
    if (!hasSdmAccess) return;
    const currentShift = resolveMatrixCell(pegawai.shifts[String(dayMeta.day)], shiftsMetaMap);
    setSelectedCell({
      pegawai,
      day: dayMeta.day,
      dayName: dayMeta.day_name,
      dateStr: dayMeta.date_str,
      currentShift,
    });
    setSelectedShiftId(currentShift ? currentShift.shift_id : null);
    setSelectedJenisKoreksi(currentShift?.jenis_koreksi || 'manual');
    setCellCatatan(currentShift ? (currentShift.alasan || currentShift.catatan || '') : '');
  };

  // Save Selected Shift for Single Cell
  const handleSaveCell = async () => {
    if (!selectedCell || !selectedShiftId) {
      showToast('Pilih pola shift terlebih dahulu.', 'warning');
      return;
    }

    setSavingCell(true);
    try {
      const payload = {
        pegawai_id: selectedCell.pegawai.id,
        tanggal: selectedCell.dateStr,
        shift_id: selectedShiftId,
        catatan: cellCatatan,
        mode: viewMode,
        jenis: selectedJenisKoreksi,
      };

      await api.post('/sdm/roster/update_cell/', payload);

      showToast(
        viewMode === 'master'
          ? `Jadwal Master ${selectedCell.pegawai.nama} tgl ${selectedCell.day} diperbarui!`
          : `Koreksi Jadwal ${selectedCell.pegawai.nama} tgl ${selectedCell.day} disimpan!`,
        'success'
      );
      setSelectedCell(null);
      setRefreshKey(prev => prev + 1);
    } catch (err) {
      console.error('Error updating shift cell:', err);
      showToast(err.response?.data?.detail || 'Gagal menyimpan perubahan shift.', 'error');
    } finally {
      setSavingCell(false);
    }
  };

  // Reset Cell to Master
  const handleResetCell = async () => {
    if (!selectedCell) return;
    setResettingCell(true);
    try {
      await api.post('/sdm/roster/reset_cell/', {
        pegawai_id: selectedCell.pegawai.id,
        tanggal: selectedCell.dateStr,
      });
      showToast(`Jadwal ${selectedCell.pegawai.nama} tgl ${selectedCell.day} dikembalikan ke Jadwal Master.`, 'success');
      setSelectedCell(null);
      setRefreshKey(prev => prev + 1);
    } catch (err) {
      console.error('Error resetting shift cell:', err);
      showToast(err.response?.data?.detail || 'Gagal mereset ke jadwal master.', 'error');
    } finally {
      setResettingCell(false);
    }
  };

  // Copy Month Handler
  const handleCopyMonthSubmit = async (e) => {
    e.preventDefault();
    setCopyingMonth(true);
    try {
      const res = await api.post('/sdm/roster/copy_month/', copyForm);
      showToast(res.data.detail || 'Jadwal dinas berhasil disalin!', 'success');
      setIsCopyModalOpen(false);
      setBulan(copyForm.to_bulan);
      setTahun(copyForm.to_tahun);
      setRefreshKey(prev => prev + 1);
    } catch (err) {
      console.error('Error copying roster month:', err);
      showToast(err.response?.data?.detail || 'Gagal menyalin jadwal dinas.', 'error');
    } finally {
      setCopyingMonth(false);
    }
  };

  // Export to Excel (.xlsx)
  const handleExportExcel = () => {
    const params = new URLSearchParams({
      bulan: String(bulan),
      tahun: String(tahun),
    });
    if (selectedUnit) params.append('unit', selectedUnit);
    if (searchQuery) params.append('search', searchQuery);

    const downloadUrl = `/api/sdm/roster/export_excel/?${params.toString()}`;
    window.open(downloadUrl, '_blank');
  };

  // Run dry-run preview for Excel MASTER sheet
  const runImportDryRun = async (file, overwriteVal) => {
    if (!file) return;
    setImportLoadingPreview(true);
    setImportError('');
    setImportPreview(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('dry_run', 'true');
      fd.append('overwrite', String(overwriteVal));
      const res = await api.post('/sdm/roster/import_master_excel/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setImportPreview(res.data);
    } catch (err) {
      setImportError(err.response?.data?.detail || 'Gagal membaca sheet MASTER dari file Excel.');
    } finally {
      setImportLoadingPreview(false);
    }
  };

  const handleOpenImportModal = () => {
    setImportFile(null);
    setImportOverwrite(true);
    setImportPreview(null);
    setImportError('');
    setIsImportModalOpen(true);
  };

  const handleImportFileChange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setImportFile(file);
    runImportDryRun(file, importOverwrite);
  };

  const handleToggleImportOverwrite = (e) => {
    const nextVal = e.target.checked;
    setImportOverwrite(nextVal);
    if (importFile) {
      runImportDryRun(importFile, nextVal);
    }
  };

  const handleImportSubmit = async (e) => {
    e.preventDefault();
    if (!importFile) {
      showToast('Pilih file Excel (.xlsm / .xlsx) terlebih dahulu.', 'warning');
      return;
    }
    setImportingExcel(true);
    setImportError('');
    try {
      const fd = new FormData();
      fd.append('file', importFile);
      fd.append('dry_run', 'false');
      fd.append('overwrite', String(importOverwrite));
      const res = await api.post('/sdm/roster/import_master_excel/', fd, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      showToast(res.data.detail || 'Jadwal Master berhasil diimpor dari Excel!', 'success');
      if (res.data.bulan) setBulan(res.data.bulan);
      if (res.data.tahun) setTahun(res.data.tahun);
      setViewMode('master');
      setIsImportModalOpen(false);
      setRefreshKey(prev => prev + 1);
    } catch (err) {
      setImportError(err.response?.data?.detail || 'Gagal mengimpor Jadwal Master dari Excel.');
    } finally {
      setImportingExcel(false);
    }
  };

  // Shifts filtered for the selected employee's kelompok in the modal
  const modalFilteredShifts = useMemo(() => {
    if (!selectedCell?.pegawai) return masterShifts;
    const kel = getKelompokPegawai(selectedCell.pegawai);
    return masterShifts.filter(s => s.kelompok === kel);
  }, [masterShifts, selectedCell]);

  // Shifts for dynamic legend bar based on selected legendKelompok
  const legendShifts = useMemo(() => {
    return masterShifts.filter(s => s.kelompok === legendKelompok);
  }, [masterShifts, legendKelompok]);

  // Compact shift code legend in toolbar center
  const toolbarLegendItems = useMemo(() => {
    const coreDefs = [
      { kode: 'P', label: 'Pagi', fallbackColor: '#10b981' },
      { kode: 'P1', label: 'Non-Shift', fallbackColor: '#3b82f6' },
      { kode: 'P2', label: 'Sabtu', fallbackColor: '#06b6d4' },
      { kode: 'S', label: 'Siang', fallbackColor: '#d97706' },
      { kode: 'M', label: 'Malam', fallbackColor: '#7c3aed' },
      { kode: 'L', label: 'Libur', fallbackColor: '#475569' },
      { kode: 'CT', label: 'Cuti', fallbackColor: '#ec4899' },
      { kode: 'I', label: 'Izin', fallbackColor: '#f43f5e' },
    ];
    return coreDefs.map((def) => {
      const found =
        legendShifts.find((s) => String(s.kode || '').toUpperCase() === def.kode) ||
        masterShifts.find((s) => String(s.kode || '').toUpperCase() === def.kode);
      const timeHint = found
        ? found.is_libur
          ? found.nama
          : `${found.nama} (${found.jam_masuk ? found.jam_masuk.substring(0, 5) : '-'}–${found.jam_pulang ? found.jam_pulang.substring(0, 5) : '-'})`
        : def.label;
      return {
        kode: def.kode,
        label: def.label,
        color: found ? getShiftColor(found) : def.fallbackColor,
        title: timeHint,
      };
    });
  }, [legendShifts, masterShifts]);

  return (
    <div className="roster-grid-container">
      {/* ════════════════ TOOLBAR & CONTROLS ════════════════ */}
      <div className="roster-toolbar">
        <div className="roster-toolbar-left">
          {/* Mode Toggle: Jadwal Berjalan (Final) vs Jadwal Master */}
          {hasSdmAccess && (
            <div className="roster-mode-toggle" title="Pilih layer jadwal yang ditampilkan">
              <button
                type="button"
                className={`roster-mode-btn ${viewMode === 'final' ? 'active' : ''}`}
                onClick={() => setViewMode('final')}
              >
                Jadwal Final
              </button>
              <button
                type="button"
                className={`roster-mode-btn ${viewMode === 'master' ? 'active is-master' : ''}`}
                onClick={() => setViewMode('master')}
              >
                Master
              </button>
            </div>
          )}

          {/* Month / Year Navigator */}
          <div className="roster-month-nav">
            <button
              type="button"
              className="roster-month-btn"
              onClick={handlePrevMonth}
              title="Bulan Sebelumnya"
            >
              <ChevronLeft size={16} />
            </button>
            <div className="roster-month-title">
              {NAMA_BULAN[bulan - 1]} {tahun}
            </div>
            <button
              type="button"
              className="roster-month-btn"
              onClick={handleNextMonth}
              title="Bulan Berikutnya"
            >
              <ChevronRight size={16} />
            </button>
          </div>

          {/* Quick Jump to October 2026 */}
          {(bulan !== 10 || tahun !== 2026) && (
            <button
              type="button"
              className="btn-secondary-sdm"
              onClick={() => {
                setBulan(10);
                setTahun(2026);
              }}
            >
              <Calendar size={14} style={{ marginRight: '6px' }} />
              Ke Data Roster Okt 2026
            </button>
          )}

          {/* Unit Filter (Custom Sleek Dropdown) */}
          <div className="roster-unit-dropdown" ref={unitDropdownRef}>
            <button
              type="button"
              className={`roster-unit-trigger ${unitDropdownOpen ? 'is-open' : ''} ${selectedUnit ? 'has-value' : ''}`}
              onClick={() => setUnitDropdownOpen(prev => !prev)}
              aria-expanded={unitDropdownOpen}
              aria-haspopup="listbox"
              title={selectedUnit || 'Semua Unit Kerja RS'}
            >
              <Building2 size={14} className="roster-unit-trigger-icon" />
              <span className="roster-unit-trigger-label">
                {selectedUnit || 'Semua Unit Kerja'}
              </span>
              {selectedUnit ? (
                <span
                  role="button"
                  tabIndex={-1}
                  className="roster-unit-clear"
                  title="Tampilkan semua unit"
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedUnit('');
                  }}
                >
                  <X size={13} />
                </span>
              ) : (
                <ChevronDown size={14} className={`roster-unit-chevron ${unitDropdownOpen ? 'is-open' : ''}`} />
              )}
            </button>

            {unitDropdownOpen && (
              <div className="roster-unit-menu" role="listbox">
                <div className="roster-unit-search-wrap">
                  <Search size={13} className="roster-unit-search-icon" />
                  <input
                    ref={unitSearchInputRef}
                    type="text"
                    className="roster-unit-search-input"
                    placeholder="Cari unit kerja..."
                    value={unitSearchQuery}
                    onChange={(e) => setUnitSearchQuery(e.target.value)}
                  />
                  {unitSearchQuery && (
                    <button
                      type="button"
                      className="roster-search-clear"
                      onClick={() => setUnitSearchQuery('')}
                      title="Bersihkan"
                    >
                      <X size={12} />
                    </button>
                  )}
                </div>

                <div className="roster-unit-list">
                  {!unitSearchQuery.trim() && (
                    <button
                      type="button"
                      role="option"
                      aria-selected={!selectedUnit}
                      className={`roster-unit-option ${!selectedUnit ? 'is-selected' : ''}`}
                      onClick={() => {
                        setSelectedUnit('');
                        setUnitDropdownOpen(false);
                        setUnitSearchQuery('');
                      }}
                    >
                      <span className="roster-unit-option-name">Semua Unit Kerja RS</span>
                      <span className="roster-unit-option-right">
                        <span className="roster-unit-count">{matrixData?.pegawai_rows?.length || 0}</span>
                        {!selectedUnit && <Check size={13} className="roster-unit-check" />}
                      </span>
                    </button>
                  )}

                  {filteredUnitOptions.length === 0 ? (
                    <div className="roster-unit-empty">Unit tidak ditemukan</div>
                  ) : (
                    filteredUnitOptions.map(unit => {
                      const isSel = selectedUnit.trim().toLowerCase() === unit.trim().toLowerCase();
                      const count = unitCountsMap.get(unit.toLowerCase()) || 0;
                      return (
                        <button
                          key={unit}
                          type="button"
                          role="option"
                          aria-selected={isSel}
                          className={`roster-unit-option ${isSel ? 'is-selected' : ''}`}
                          onClick={() => {
                            setSelectedUnit(unit);
                            setUnitDropdownOpen(false);
                            setUnitSearchQuery('');
                          }}
                        >
                          <span className="roster-unit-option-name" title={unit}>{unit}</span>
                          <span className="roster-unit-option-right">
                            <span className="roster-unit-count">{count}</span>
                            {isSel && <Check size={13} className="roster-unit-check" />}
                          </span>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Search Input */}
          <div className="filter-input roster-search-box">
            <Search size={14} />
            <input
              type="text"
              placeholder="Cari Staf / PIN..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
            {searchQuery && (
              <button
                type="button"
                className="roster-search-clear"
                onClick={() => setSearchQuery('')}
                title="Bersihkan pencarian"
              >
                <X size={13} />
              </button>
            )}
          </div>
        </div>

        {/* Compact Shift Legend (Center of Toolbar) */}
        <div className="roster-toolbar-legend" aria-label="Legenda singkat kode shift">
          {toolbarLegendItems.map((it) => (
            <span
              key={it.kode}
              className="roster-toolbar-legend-chip"
              title={it.title}
            >
              <span
                className="roster-toolbar-legend-dot"
                style={{ backgroundColor: it.color }}
              />
              <strong>{it.kode}</strong>
              <span>{it.label}</span>
            </span>
          ))}
        </div>

        <div className="roster-toolbar-right">
          {hasSdmAccess && (
            <button
              type="button"
              className="btn-secondary-sdm"
              onClick={handleOpenImportModal}
              title="Import Jadwal Master dari sheet MASTER file Excel (.xlsm / .xlsx)"
            >
              <Upload size={14} style={{ marginRight: '6px' }} />
              Import Excel
            </button>
          )}

          {hasSdmAccess && (
            <button
              type="button"
              className="btn-secondary-sdm"
              onClick={() => setIsCopyModalOpen(true)}
              title="Salin Jadwal Master dari bulan lain"
            >
              <Copy size={14} style={{ marginRight: '6px' }} />
              Salin Master
            </button>
          )}

          <button
            type="button"
            className="btn-secondary-sdm"
            onClick={handleExportExcel}
            title="Download Jadwal Dinas Bulanan (Final, Master & Koreksi) format Excel (.xlsx)"
          >
            <FileSpreadsheet size={14} style={{ marginRight: '6px' }} />
            Export Excel
          </button>

          <button
            type="button"
            className="btn-secondary-sdm"
            onClick={() => setRefreshKey(prev => prev + 1)}
            disabled={loading}
            style={{ width: '36px', padding: 0, justifyContent: 'center' }}
            title="Segarkan data jadwal"
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
          </button>
        </div>
      </div>

      {/* ════════════════ INTERACTIVE ROSTER TABLE GRID ════════════════ */}
      <div className="roster-table-wrapper">
        {loading && !matrixData ? (
          <div style={{ padding: '60px 20px', textAlign: 'center', color: '#64748b' }}>
            <RefreshCw size={28} className="spin" style={{ margin: '0 auto 12px auto', display: 'block' }} />
            <p style={{ fontWeight: '600' }}>Memuat jadwal dinas bulanan...</p>
          </div>
        ) : !matrixData || filteredPegawaiRows.length === 0 ? (
          <div style={{ padding: '50px 20px', textAlign: 'center', color: '#64748b' }}>
            <AlertCircle size={32} style={{ margin: '0 auto 10px auto', display: 'block', color: '#94a3b8' }} />
            <p style={{ fontWeight: '600', fontSize: '14px' }}>
              {(matrixData?.pegawai_rows?.length || 0) > 0
                ? 'Tidak ada staf yang sesuai dengan filter unit / pencarian.'
                : 'Belum ada jadwal dinas pada periode ini.'}
            </p>
            {(matrixData?.pegawai_rows?.length || 0) === 0 && (
              <>
                <p style={{ fontSize: '12px', marginTop: '4px' }}>
                  Import jadwal dari sheet <strong>MASTER</strong> Excel SDM atau klik "Salin Master" untuk menduplikasi dari bulan lain.
                </p>
                {hasSdmAccess && (
                  <div style={{ marginTop: '12px', display: 'inline-flex', gap: '8px' }}>
                    <button
                      type="button"
                      className="btn-primary-sdm"
                      onClick={handleOpenImportModal}
                    >
                      <Upload size={14} style={{ marginRight: '6px' }} />
                      Import Excel Master
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        ) : (
          <table className="roster-table">
            <thead>
              <tr>
                <th className="col-sticky-no">No</th>
                <th className="col-sticky-pin">PIN</th>
                <th className="col-sticky-name">Nama Pegawai RS</th>
                {matrixData.days.map(d => (
                  <th
                    key={d.day}
                    className={`col-day ${d.is_sunday ? 'is-sunday' : d.is_weekend ? 'is-saturday' : ''}`}
                    title={`${d.day_name}, ${d.date_str}`}
                  >
                    <div>{d.day}</div>
                    <div style={{ fontSize: '9px', fontWeight: 'normal', opacity: 0.85 }}>
                      {d.day_name.substring(0, 3)}
                    </div>
                  </th>
                ))}
                <th className="col-stat col-stat-kerja" title="Total Hari Kerja">Kerja</th>
                <th className="col-stat col-stat-libur" title="Total Hari Libur">Libur</th>
              </tr>
            </thead>
            <tbody>
              {(pageSize === 'all' ? filteredPegawaiRows : filteredPegawaiRows.slice((page - 1) * pageSize, page * pageSize)).map((pegawai, pIdx) => {
                const rowNum = (pageSize === 'all' ? 0 : (page - 1) * pageSize) + pIdx + 1;
                const subText = pegawai.unit_kerja && pegawai.jabatan && pegawai.jabatan !== pegawai.unit_kerja
                  ? `${pegawai.unit_kerja} • ${pegawai.jabatan}`
                  : (pegawai.unit_kerja || pegawai.jabatan || '-');
                return (
                  <tr key={pegawai.id}>
                    <td className="col-sticky-no">
                      <span className="roster-row-num">{rowNum}</span>
                    </td>
                    <td className="col-sticky-pin">
                      <span className="roster-pin-code">
                        {pegawai.pin || '-'}
                      </span>
                    </td>
                    <td className="col-sticky-name">
                      <div className="roster-emp-name" title={pegawai.nama}>
                        {pegawai.nama}
                      </div>
                      <div className="roster-emp-role" title={subText}>
                        {subText}
                      </div>
                    </td>

                    {/* Day Cells 1 to 31 */}
                    {matrixData.days.map(d => {
                      const shift = resolveMatrixCell(pegawai.shifts[String(d.day)], shiftsMetaMap);
                      const isKoreksi = viewMode === 'final' && shift?.sumber === 'koreksi';
                      let cellTooltip = `${pegawai.nama}\n${d.day_name}, ${d.day} ${NAMA_BULAN[bulan - 1]} ${tahun}`;
                      if (shift) {
                        cellTooltip += `\nShift: ${shift.kode} - ${shift.nama} (${shift.jam_masuk || '-'} - ${shift.jam_pulang || '-'})`;
                        if (isKoreksi) {
                          cellTooltip += `\n⚡ Koreksi: Master ${shift.shift_master_kode || '-'} → Final ${shift.kode}`;
                          if (shift.jenis_koreksi_label) {
                            cellTooltip += ` (${shift.jenis_koreksi_label}${shift.alasan ? ` — ${shift.alasan}` : ''})`;
                          }
                        } else if (shift.catatan) {
                          cellTooltip += `\nCatatan: ${shift.catatan}`;
                        }
                      } else {
                        cellTooltip += `\nKlik untuk atur shift`;
                      }

                      return (
                        <td
                          key={d.day}
                          className={`col-day-cell ${d.is_sunday ? 'is-sunday-cell' : ''} ${isKoreksi ? 'is-koreksi-cell' : ''}`}
                          onClick={() => handleCellClick(pegawai, d)}
                          title={cellTooltip}
                        >
                          {shift ? (
                            <div
                              className={`roster-shift-pill ${shift.is_libur ? 'is-libur' : ''} ${isKoreksi ? 'is-koreksi' : ''}`}
                              style={{
                                background: getShiftColor(shift),
                              }}
                            >
                              {shift.kode}
                              {isKoreksi && <span className="roster-koreksi-dot" />}
                            </div>
                          ) : (
                            <span className="roster-empty-cell">-</span>
                          )}
                        </td>
                      );
                    })}

                    {/* Sticky Row Statistics (Right) */}
                    <td className="col-stat col-stat-kerja">
                      <span className="roster-stat-pill kerja">
                        {pegawai.stats?.total_kerja || 0}
                      </span>
                    </td>
                    <td className="col-stat col-stat-libur">
                      <span className="roster-stat-pill libur">
                        {pegawai.stats?.total_libur || 0}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
      {matrixData && filteredPegawaiRows.length > 0 && (
        <SdmPagination
          totalItems={filteredPegawaiRows.length}
          page={page}
          setPage={setPage}
          pageSize={pageSize}
          setPageSize={setPageSize}
          label="staf"
        />
      )}

      {/* ════════════════ DYNAMIC SHIFT LEGEND BAR (DI BAWAH TABEL) ════════════════ */}
      <div className="roster-legend-bar">
        <div className="roster-legend-list">
          <span className="roster-legend-title">Legenda Shift:</span>
          <select
            value={legendKelompok}
            onChange={(e) => setLegendKelompok(e.target.value)}
            className="roster-legend-group-select"
            title="Pilih kelompok pola shift untuk ditampilkan di legenda"
          >
            {Object.entries(KELOMPOK_LABELS).map(([k, lbl]) => (
              <option key={k} value={k}>{lbl}</option>
            ))}
          </select>

          {legendShifts.map(s => (
            <div key={s.id} className="roster-legend-item" title={s.nama}>
              <div
                className="roster-legend-color-dot"
                style={{ background: getShiftColor(s) }}
              />
              <span>
                <strong>{s.kode}</strong>{' '}
                {s.is_libur
                  ? `(${s.nama})`
                  : `(${s.jam_masuk ? s.jam_masuk.substring(0, 5) : '-'} - ${s.jam_pulang ? s.jam_pulang.substring(0, 5) : '-'})`}
              </span>
            </div>
          ))}
        </div>

        {viewMode === 'final' && (
          <div className="roster-legend-meta">
            <span className="roster-legend-koreksi-badge" title="Sel dengan titik kuning menandakan ada perubahan dari Jadwal Master (Tukar Shift / Izin / Koreksi)">
              <span className="roster-koreksi-dot-inline" />
              Koreksi / Tukar Shift: <strong>{matrixData?.summary?.total_koreksi || 0}</strong> sel
            </span>
          </div>
        )}
      </div>

      {/* ════════════════ SHIFT PICKER MODAL ════════════════ */}
      {selectedCell && createPortal(
        <div className="roster-modal-backdrop" onClick={() => setSelectedCell(null)}>
          <div className="roster-modal-content" onClick={(e) => e.stopPropagation()}>
            <div className="roster-modal-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <Clock size={20} style={{ color: '#3b82f6' }} />
                <div>
                  <div className="roster-modal-title">
                    {viewMode === 'master' ? 'Ubah Jadwal Dasar (Master)' : 'Koreksi Jadwal Berjalan (Final)'}
                  </div>
                  <div style={{ fontSize: '12px', color: '#64748b' }}>
                    {selectedCell.pegawai.nama} ({selectedCell.pegawai.unit_kerja}) • Kelompok:{' '}
                    <strong>{KELOMPOK_LABELS[getKelompokPegawai(selectedCell.pegawai)]}</strong>
                  </div>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setSelectedCell(null)}
                className="roster-modal-close-btn"
              >
                <X size={18} />
              </button>
            </div>

            <div className="roster-modal-body">
              <div className="roster-modal-info-box">
                <div>
                  <strong>Tanggal:</strong> {selectedCell.dayName}, {selectedCell.day} {NAMA_BULAN[bulan - 1]} {tahun}
                </div>
                {selectedCell.currentShift && (
                  <div style={{ marginTop: '4px' }}>
                    <strong>Shift Aktif ({viewMode === 'master' ? 'Master' : 'Final'}):</strong>{' '}
                    <span style={{ color: getShiftColor(selectedCell.currentShift), fontWeight: '700' }}>
                      {selectedCell.currentShift.kode} - {selectedCell.currentShift.nama}
                    </span>{' '}
                    ({selectedCell.currentShift.jam_masuk || '-'} s/d {selectedCell.currentShift.jam_pulang || '-'})
                  </div>
                )}
                {viewMode === 'final' && selectedCell.currentShift?.sumber === 'koreksi' && (
                  <div className="roster-koreksi-alert">
                    ⚡ <strong>Sel ini hasil Koreksi / Tukar Shift:</strong> Jadwal Master awal adalah{' '}
                    <strong>{selectedCell.currentShift.shift_master_kode || 'Kosong'}</strong>
                    {selectedCell.currentShift.jenis_koreksi_label ? ` (${selectedCell.currentShift.jenis_koreksi_label})` : ''}
                  </div>
                )}
              </div>

              <div>
                <label className="roster-modal-label">
                  Pilih Pola Shift ({KELOMPOK_LABELS[getKelompokPegawai(selectedCell.pegawai)]}):
                </label>
                <div className="roster-shift-options-grid">
                  {modalFilteredShifts.map(s => {
                    const isSelected = selectedShiftId === s.id;
                    return (
                      <button
                        key={s.id}
                        type="button"
                        className={`roster-shift-option-btn ${isSelected ? 'selected' : ''}`}
                        onClick={() => setSelectedShiftId(s.id)}
                      >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%' }}>
                          <span
                            style={{
                              background: getShiftColor(s),
                              color: '#fff',
                              padding: '2px 8px',
                              borderRadius: '4px',
                              fontWeight: '800',
                              fontSize: '11px'
                            }}
                          >
                            {s.kode}
                          </span>
                          {isSelected && <CheckCircle2 size={16} style={{ color: '#2563eb' }} />}
                        </div>
                        <div className="roster-shift-opt-name">
                          {s.nama}
                        </div>
                        <div className="roster-shift-opt-time">
                          {s.is_libur ? 'Libur / Non-Hadir' : `${s.jam_masuk ? s.jam_masuk.substring(0, 5) : ''} - ${s.jam_pulang ? s.jam_pulang.substring(0, 5) : ''}`}
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              {viewMode === 'final' && (
                <div>
                  <label className="roster-modal-label">
                    Jenis Koreksi Jadwal:
                  </label>
                  <select
                    value={selectedJenisKoreksi}
                    onChange={(e) => setSelectedJenisKoreksi(e.target.value)}
                    className="roster-modal-input"
                  >
                    {JENIS_KOREKSI_OPTIONS.map(opt => (
                      <option key={opt.value} value={opt.value}>{opt.label}</option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <label className="roster-modal-label">
                  {viewMode === 'master' ? 'Catatan Master (Opsional):' : 'Alasan / Keterangan Koreksi:'}
                </label>
                <input
                  type="text"
                  placeholder={viewMode === 'master' ? 'Catatan jadwal dasar...' : 'Misal: Tukar shift dengan rekan, izin mendadak, dll.'}
                  value={cellCatatan}
                  onChange={(e) => setCellCatatan(e.target.value)}
                  className="roster-modal-input"
                />
              </div>
            </div>

            <div className="roster-modal-footer" style={{ justifyContent: 'space-between' }}>
              <div>
                {viewMode === 'final' && selectedCell.currentShift?.sumber === 'koreksi' && (
                  <button
                    type="button"
                    className="btn-secondary-sdm"
                    style={{ color: '#d97706', borderColor: '#fcd34d' }}
                    onClick={handleResetCell}
                    disabled={resettingCell || savingCell}
                  >
                    {resettingCell ? 'Mereset...' : `Reset ke Master (${selectedCell.currentShift.shift_master_kode || '-'})`}
                  </button>
                )}
              </div>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className="btn-secondary-sdm"
                  onClick={() => setSelectedCell(null)}
                  disabled={savingCell || resettingCell}
                >
                  Batal
                </button>
                <button
                  type="button"
                  className="btn-primary-sdm"
                  onClick={handleSaveCell}
                  disabled={savingCell || resettingCell || !selectedShiftId}
                >
                  {savingCell ? 'Menyimpan...' : viewMode === 'master' ? 'Simpan Master' : 'Simpan Koreksi'}
                </button>
              </div>
            </div>
          </div>
        </div>,
        document.body
      )}

      {/* ════════════════ SALIN BULAN MODAL ════════════════ */}
      {isCopyModalOpen && createPortal(
        <div className="roster-modal-backdrop" onClick={() => setIsCopyModalOpen(false)}>
          <div className="roster-modal-content" onClick={(e) => e.stopPropagation()}>
            <form onSubmit={handleCopyMonthSubmit}>
              <div className="roster-modal-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <Copy size={20} style={{ color: '#3b82f6' }} />
                  <div>
                    <div className="roster-modal-title">Salin Jadwal Master Dari Bulan Lain</div>
                    <div style={{ fontSize: '12px', color: '#64748b' }}>
                      Duplikasi susunan Jadwal Master staf lalu bangun ulang Jadwal Final otomatis
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setIsCopyModalOpen(false)}
                  className="roster-modal-close-btn"
                >
                  <X size={18} />
                </button>
              </div>

              <div className="roster-modal-body">
                <div className="roster-copy-period-grid">
                  {/* Source Month/Year */}
                  <div className="roster-copy-period-card">
                    <label className="roster-modal-label">
                      Sumber Master (Dari):
                    </label>
                    <div className="roster-copy-select-row">
                      <select
                        value={copyForm.from_bulan}
                        onChange={(e) => setCopyForm({ ...copyForm, from_bulan: parseInt(e.target.value) })}
                        className="roster-modal-input"
                      >
                        {NAMA_BULAN.map((m, idx) => (
                          <option key={idx + 1} value={idx + 1}>{m}</option>
                        ))}
                      </select>
                      <select
                        value={copyForm.from_tahun}
                        onChange={(e) => setCopyForm({ ...copyForm, from_tahun: parseInt(e.target.value) })}
                        className="roster-modal-input"
                      >
                        {[2025, 2026, 2027].map(y => (
                          <option key={y} value={y}>{y}</option>
                        ))}
                      </select>
                    </div>
                  </div>

                  {/* Target Month/Year */}
                  <div className="roster-copy-period-card">
                    <label className="roster-modal-label">
                      Tujuan Master (Ke):
                    </label>
                    <div className="roster-copy-select-row">
                      <select
                        value={copyForm.to_bulan}
                        onChange={(e) => setCopyForm({ ...copyForm, to_bulan: parseInt(e.target.value) })}
                        className="roster-modal-input"
                      >
                        {NAMA_BULAN.map((m, idx) => (
                          <option key={idx + 1} value={idx + 1}>{m}</option>
                        ))}
                      </select>
                      <select
                        value={copyForm.to_tahun}
                        onChange={(e) => setCopyForm({ ...copyForm, to_tahun: parseInt(e.target.value) })}
                        className="roster-modal-input"
                      >
                        {[2025, 2026, 2027].map(y => (
                          <option key={y} value={y}>{y}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                </div>

                <div>
                  <label className="roster-modal-label">
                    Batasi Unit Kerja Tertentu (Opsional):
                  </label>
                  <select
                    value={copyForm.unit}
                    onChange={(e) => setCopyForm({ ...copyForm, unit: e.target.value })}
                    className="roster-modal-input"
                  >
                    <option value="">Seluruh Unit Kerja Rumah Sakit (Semua Staf)</option>
                    {distinctUnits.map(unit => (
                      <option key={unit} value={unit}>{unit}</option>
                    ))}
                  </select>
                </div>

                <label htmlFor="overwrite-check" className="roster-overwrite-banner">
                  <input
                    type="checkbox"
                    id="overwrite-check"
                    checked={copyForm.overwrite}
                    onChange={(e) => setCopyForm({ ...copyForm, overwrite: e.target.checked })}
                  />
                  <span>
                    Timpa Jadwal Master yang sudah ada di bulan tujuan jika ada bentrok
                  </span>
                </label>
              </div>

              <div className="roster-modal-footer">
                <button
                  type="button"
                  className="btn-secondary-sdm"
                  onClick={() => setIsCopyModalOpen(false)}
                  disabled={copyingMonth}
                >
                  Batal
                </button>
                <button
                  type="submit"
                  className="btn-primary-sdm"
                  disabled={copyingMonth}
                >
                  {copyingMonth ? 'Menyalin Master...' : 'Mulai Salin Master'}
                </button>
              </div>
            </form>
          </div>
        </div>,
        document.body
      )}
      {/* ════════════════ IMPORT EXCEL MASTER MODAL ════════════════ */}
      {isImportModalOpen && createPortal(
        <div className="roster-modal-backdrop" onClick={() => !importingExcel && setIsImportModalOpen(false)}>
          <div className="roster-modal-content" style={{ maxWidth: '620px' }} onClick={(e) => e.stopPropagation()}>
            <form onSubmit={handleImportSubmit}>
              <div className="roster-modal-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                  <Upload size={20} style={{ color: '#635bff' }} />
                  <div>
                    <div className="roster-modal-title">Import Jadwal Master dari Excel</div>
                    <div style={{ fontSize: '12px', color: '#64748b' }}>
                      Membaca sheet <strong>MASTER</strong> (.xlsm / .xlsx) lalu menyinkronkan ke Jadwal Final
                    </div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => !importingExcel && setIsImportModalOpen(false)}
                  className="roster-modal-close-btn"
                >
                  <X size={18} />
                </button>
              </div>

              <div className="roster-modal-body">
                <label className="roster-import-dropzone">
                  <input
                    type="file"
                    accept=".xlsx,.xlsm"
                    onChange={handleImportFileChange}
                    style={{ display: 'none' }}
                    disabled={importingExcel || importLoadingPreview}
                  />
                  <FileSpreadsheet size={24} style={{ color: '#635bff' }} />
                  <div style={{ fontWeight: 700, fontSize: '13px' }}>
                    {importFile ? importFile.name : 'Klik untuk pilih file Excel Jadwal Dinas (.xlsm / .xlsx)'}
                  </div>
                  <div style={{ fontSize: '11.5px', opacity: 0.78 }}>
                    {importFile
                      ? `${(importFile.size / 1024).toFixed(1)} KB • Klik untuk ganti file`
                      : 'Contoh: 1. ABSENSI BULAN Oktober 2026.xlsm (otomatis membaca sheet MASTER)'}
                  </div>
                </label>

                {importLoadingPreview && (
                  <div className="roster-modal-info-box" style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                    <RefreshCw size={15} className="spin" style={{ color: '#635bff' }} />
                    <span>Membaca dan memvalidasi sheet MASTER...</span>
                  </div>
                )}

                {importError && (
                  <div className="roster-import-error">
                    <AlertCircle size={16} style={{ flexShrink: 0, marginTop: '1px' }} />
                    <span>{importError}</span>
                  </div>
                )}

                {importPreview && !importLoadingPreview && (
                  <>
                    <div className="roster-import-meta-bar">
                      <span>
                        Sheet: <strong>{importPreview.sheet_name}</strong>
                      </span>
                      <span>
                        Periode Terdeteksi:{' '}
                        <strong>
                          {NAMA_BULAN[(importPreview.bulan || 1) - 1]} {importPreview.tahun}
                        </strong>{' '}
                        ({importPreview.total_days} hari)
                      </span>
                    </div>

                    <div className="roster-import-stats">
                      <div className="roster-import-stat-card">
                        <span className="roster-import-stat-label">Pegawai Cocok</span>
                        <span className="roster-import-stat-value">{importPreview.matched_pegawai_count}</span>
                      </div>
                      <div className="roster-import-stat-card">
                        <span className="roster-import-stat-label">Sel Shift Valid</span>
                        <span className="roster-import-stat-value">{importPreview.total_valid_cells}</span>
                      </div>
                      <div className="roster-import-stat-card">
                        <span className="roster-import-stat-label">Akan Ditambah</span>
                        <span className="roster-import-stat-value" style={{ color: '#10b981' }}>
                          {importPreview.will_create_count}
                        </span>
                      </div>
                      <div className="roster-import-stat-card">
                        <span className="roster-import-stat-label">
                          {importOverwrite ? 'Diperbarui' : 'Dilewati'}
                        </span>
                        <span className="roster-import-stat-value" style={{ color: importOverwrite ? '#3b82f6' : '#64748b' }}>
                          {importOverwrite ? importPreview.will_update_count : importPreview.will_skip_count}
                        </span>
                      </div>
                    </div>

                    {importPreview.shift_breakdown && Object.keys(importPreview.shift_breakdown).length > 0 && (
                      <div>
                        <div className="roster-modal-label" style={{ marginBottom: '6px' }}>
                          Distribusi Kode Shift di Sheet MASTER:
                        </div>
                        <div className="roster-import-shifts-row">
                          {Object.entries(importPreview.shift_breakdown).map(([kode, count]) => (
                            <span
                              key={kode}
                              className="roster-import-shift-chip"
                              style={{ background: getShiftColor({ kode }) }}
                            >
                              <span>{kode}</span>
                              <span style={{ opacity: 0.9, fontWeight: 500 }}>({count})</span>
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {(importPreview.unmatched_pegawai_count > 0 || importPreview.invalid_cells_count > 0) && (
                      <div className="roster-import-warnings">
                        {importPreview.unmatched_pegawai_count > 0 && (
                          <div style={{ marginBottom: importPreview.invalid_cells_count > 0 ? '6px' : 0 }}>
                            <strong>{importPreview.unmatched_pegawai_count} pegawai tidak ditemukan di Data Pegawai RS:</strong>{' '}
                            {importPreview.unmatched_pegawai.slice(0, 6).map(u => `${u.nama} (${u.pin})`).join(', ')}
                            {importPreview.unmatched_pegawai_count > 6 ? ', ...' : ''}
                          </div>
                        )}
                        {importPreview.invalid_cells_count > 0 && (
                          <div>
                            <strong>{importPreview.invalid_cells_count} sel dilewati (kode shift tidak dikenal):</strong>{' '}
                            {importPreview.invalid_cells
                              .slice(0, 6)
                              .map(c => `${c.nama} [${c.tanggal}: "${c.kode}"]`)
                              .join(', ')}
                            {importPreview.invalid_cells_count > 6 ? ', ...' : ''}
                          </div>
                        )}
                      </div>
                    )}
                  </>
                )}

                <label htmlFor="import-overwrite-check" className="roster-overwrite-banner">
                  <input
                    type="checkbox"
                    id="import-overwrite-check"
                    checked={importOverwrite}
                    onChange={handleToggleImportOverwrite}
                    disabled={importingExcel || importLoadingPreview}
                  />
                  <span>
                    Timpa Jadwal Master yang sudah ada di bulan tersebut jika kode shift berbeda (Koreksi/Tukar Shift tetap dipertahankan)
                  </span>
                </label>
              </div>

              <div className="roster-modal-footer">
                <button
                  type="button"
                  className="btn-secondary-sdm"
                  onClick={() => setIsImportModalOpen(false)}
                  disabled={importingExcel}
                >
                  Batal
                </button>
                <button
                  type="submit"
                  className="btn-primary-sdm"
                  disabled={
                    !importFile ||
                    importLoadingPreview ||
                    importingExcel ||
                    Boolean(importError) ||
                    !importPreview
                  }
                >
                  {importingExcel ? 'Mengimpor...' : 'Mulai Import Master'}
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

