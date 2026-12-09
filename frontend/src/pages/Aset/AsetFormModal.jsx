import React, { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { X, Plus, Save, Package, Sparkles, Loader2, Camera, Trash2, Lock, Image as ImageIcon, AlertCircle } from 'lucide-react';
import api from '../../api/axiosConfig';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import DateField from '../../components/DateField';
import SearchableSelect from '../../components/SearchableSelect';
import useBodyScrollLock from './useBodyScrollLock';
import { isAsetManagerUser, getUserUnitId, getAccessibleUnitIds } from './asetPermissions';
import { formatRupiahDisplay, handleRupiahInputChange, prepareAsetImageFile } from './asetFormat';
import './Aset.css';
import resolveMediaUrl from '../../utils/resolveMediaUrl';

const KELAYAKAN_OPTIONS = [
    { value: 'A', label: 'Sangat Layak (A)', subtext: 'Kondisi prima, siap pakai penuh' },
    { value: 'B', label: 'Layak (B)', subtext: 'Berfungsi baik dengan pemakaian normal' },
    { value: 'C', label: 'Cukup Layak (C)', subtext: 'Perlu pemantauan / servis ringan' },
    { value: 'D', label: 'Kurang Layak (D)', subtext: 'Membutuhkan perbaikan signifikan' },
    { value: 'E', label: 'Tidak Layak (E)', subtext: 'Rusak berat / rekomendasi afkir' },
];

const STATUS_ASET_OPTIONS = [
    { value: 'aktif', label: 'Aktif', subtext: 'Aset beroperasi di unit' },
    { value: 'dalam_perbaikan', label: 'Dalam Perbaikan', subtext: 'Sedang ditangani teknisi' },
    { value: 'tidak_digunakan', label: 'Tidak Digunakan', subtext: 'Standby / dihentikan sementara' },
];

const WORKFLOW_LOCKED_STATUSES = ['afkir', 'dijual', 'hilang', 'dipinjamkan'];

const KEPEMILIKAN_OPTIONS = [
    { value: 'milik_rs', label: 'Milik RS', subtext: 'Aset inventaris milik rumah sakit' },
    { value: 'hibah', label: 'Hibah', subtext: 'Penerimaan hibah' },
    { value: 'kso', label: 'KSO', subtext: 'Kerja Sama Operasional' },
];

const UNLISTED_ROOM_VALUE = '__unlisted__';
const AI_SUGGEST_DEBOUNCE_MS = 750;

function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function findBestJenisMatch(item, jenisList) {
    if (!item || !Array.isArray(jenisList) || jenisList.length === 0) return null;

    const itemKode = (item.kode || '').trim().toLowerCase();
    const itemBaseKode = itemKode.split(/[_-]/)[0];
    const itemNama = (item.nama || '').trim().toLowerCase();
    const itemCleanNama = itemNama.replace(/\s*\([^)]*\)\s*/g, ' ').replace(/\s+/g, ' ').trim();
    const itemKat = (item.kategori_kode || item.kategoriKode || '').trim().toLowerCase();

    if (itemKode) {
        const exactKode = jenisList.find(j => (j.kode || '').trim().toLowerCase() === itemKode);
        if (exactKode) return exactKode;
    }
    if (itemBaseKode && itemBaseKode.length >= 2) {
        const baseKodeMatches = jenisList.filter(j => (j.kode || '').trim().toLowerCase() === itemBaseKode);
        if (baseKodeMatches.length === 1) return baseKodeMatches[0];
        if (baseKodeMatches.length > 1 && itemKat) {
            const katMatched = baseKodeMatches.find(j => (j.kategori_kode || '').toLowerCase() === itemKat);
            if (katMatched) return katMatched;
            return baseKodeMatches[0];
        }
    }
    if (itemNama) {
        const exactNama = jenisList.find(j => (j.nama || '').trim().toLowerCase() === itemNama);
        if (exactNama) return exactNama;
    }

    let best = null;
    let bestScore = 0;

    for (const j of jenisList) {
        const jNama = (j.nama || '').trim().toLowerCase();
        if (!jNama || !itemNama) continue;

        let score = 0;
        const sameKat = itemKat && (j.kategori_kode || '').toLowerCase() === itemKat;

        if (itemCleanNama && jNama === itemCleanNama) {
            score = 90;
        } else if (jNama.includes(itemNama) || (itemCleanNama.length >= 3 && jNama.includes(itemCleanNama))) {
            score = 70 + Math.min(itemNama.length, 20);
        } else if (jNama.length <= 3) {
            const boundary = new RegExp(`\\b${escapeRegExp(jNama)}\\b`, 'i');
            if (boundary.test(itemNama)) {
                score = 65 + jNama.length;
            }
        } else if (itemNama.includes(jNama)) {
            score = 60 + Math.min(jNama.length, 20);
        }

        if (score > 0 && sameKat) {
            score += 15;
        }

        if (score > bestScore) {
            bestScore = score;
            best = j;
        }
    }

    return best;
}

const FIELD_ERROR_LABELS = {
    jenis: 'Jenis Barang',
    deskripsi: 'Deskripsi / Nama Barang',
    merk: 'Merek',
    spesifikasi: 'Spesifikasi',
    unit: 'Unit Penanggung Jawab',
    ruangan: 'Ruangan Master',
    lokasi_teks: 'Lokasi Akurat',
    status_kelayakan: 'Tingkat Kelayakan',
    status_aset: 'Status Operasional',
    status_kepemilikan: 'Status Kepemilikan',
    nomor_seri: 'Nomor Seri',
    kode_aset: 'Kode Aset',
    harga_perolehan: 'Harga Perolehan',
    bulan_perolehan: 'Tanggal Perolehan',
    foto_awal: 'Foto Kondisi Awal',
};

function extractFirstErrorText(val) {
    if (typeof val === 'string') return val.trim();
    if (Array.isArray(val)) {
        for (const item of val) {
            const found = extractFirstErrorText(item);
            if (found) return found;
        }
    } else if (val && typeof val === 'object') {
        for (const k of Object.keys(val)) {
            const found = extractFirstErrorText(val[k]);
            if (found) return found;
        }
    }
    return '';
}

function formatAsetSubmitError(err) {
    if (!err?.response) {
        return `Gagal terhubung ke server (${err?.message || 'koneksi terputus'}). Periksa jaringan lalu coba lagi.`;
    }
    const { status, data } = err.response;
    if (status === 413) {
        return 'Ukuran foto terlalu besar untuk diunggah (HTTP 413). Silakan perkecil ukuran foto lalu coba lagi.';
    }
    if (data && typeof data === 'object') {
        const directMsg = extractFirstErrorText(data.detail || data.non_field_errors);
        if (directMsg) return directMsg;
        for (const key of Object.keys(data)) {
            const msg = extractFirstErrorText(data[key]);
            if (msg) {
                const label = FIELD_ERROR_LABELS[key];
                return label && !msg.toLowerCase().includes(label.toLowerCase()) ? `${label}: ${msg}` : msg;
            }
        }
    }
    if (typeof data === 'string') {
        const clean = data.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim();
        if (clean && !/^<!doctype/i.test(data) && clean.length <= 200) {
            return clean;
        }
    }
    if (status >= 500) {
        return `Terjadi kesalahan pada server (HTTP ${status}) saat menyimpan data aset. Silakan coba lagi atau hubungi Admin IT.`;
    }
    return `Gagal menyimpan data aset (HTTP ${status}).`;
}

export default function AsetFormModal({ isOpen, onClose, onSuccess, initialData = null }) {
    const { user } = useAuth();
    const toast = useToast();
    const isEdit = Boolean(initialData);
    const isStatusAsetLocked = Boolean(isEdit && WORKFLOW_LOCKED_STATUSES.includes(initialData?.status_aset));
    const isAsetAdmin = isAsetManagerUser(user);
    const userUnitId = getUserUnitId(user);
    const accessibleUnitIds = getAccessibleUnitIds(user);
    const hasMultiUnitScope = accessibleUnitIds === null || accessibleUnitIds.length > 1;
    const lockUnitToUser = !isAsetAdmin && !hasMultiUnitScope && Boolean(userUnitId);

    // Kunci scroll halaman belakang saat modal pendaftaran aset terbuka
    useBodyScrollLock(isOpen, onClose);

    const [jenisList, setJenisList] = useState([]);
    const [kelompokList, setKelompokList] = useState([]);
    const [unitList, setUnitList] = useState([]);
    const [ruanganList, setRuanganList] = useState([]);

    const [formData, setFormData] = useState({
        kode_aset: '',
        jenis: '',
        deskripsi: '',
        merk: '',
        spesifikasi: '',
        nomor_seri: '',
        nomor_registrasi: '',
        perlu_kalibrasi: false,
        unit: '',
        ruangan: '',
        lokasi_teks: '',
        status_kelayakan: 'A',
        status_aset: 'aktif',
        status_kepemilikan: 'milik_rs',
        bulan_perolehan: '',
        harga_perolehan: '',
        garansi_mulai: '',
        garansi_berakhir: '',
        garansi_penyedia: '',
        kelompok: '',
        masa_manfaat_bulan: '',
        rekomendasi_tindakan: '',
        catatan: '',
    });

    const [hargaDisplay, setHargaDisplay] = useState('');

    const [fotoAwalFile, setFotoAwalFile] = useState(null);
    const [fotoAwalPreview, setFotoAwalPreview] = useState(null);
    const [fotoTerkiniFile, setFotoTerkiniFile] = useState(null);
    const [fotoTerkiniPreview, setFotoTerkiniPreview] = useState(null);

    const fotoAwalInputRef = useRef(null);
    const fotoTerkiniInputRef = useRef(null);

    const [loading, setLoading] = useState(false);
    const [compressingCount, setCompressingCount] = useState(0);
    const [submitError, setSubmitError] = useState('');
    const [showNewRoomBox, setShowNewRoomBox] = useState(false);
    const [newRoomName, setNewRoomName] = useState('');
    const [newRoomFloor, setNewRoomFloor] = useState('');
    const [creatingRoom, setCreatingRoom] = useState(false);
    const [aiEnabled, setAiEnabled] = useState(false);
    const [aiLoading, setAiLoading] = useState(false);
    const [aiSuggestions, setAiSuggestions] = useState([]);
    const [aiSource, setAiSource] = useState('gemini_ai');
    const [showAiPopover, setShowAiPopover] = useState(false);
    const [aiHighlightedIdx, setAiHighlightedIdx] = useState(-1);
    const [autoKodePreview, setAutoKodePreview] = useState('');
    const [previewKodeLoading, setPreviewKodeLoading] = useState(false);
    const [manualKodeMode, setManualKodeMode] = useState(false);
    const aiPopoverRef = useRef(null);
    const deskripsiInputRef = useRef(null);
    const aiAbortRef = useRef(null);
    const aiRequestSeqRef = useRef(0);
    const aiCacheRef = useRef(new Map());
    const suppressedAiQueryRef = useRef('');
    const justEnabledAiRef = useRef(false);

    // Tutup popover rekomendasi AI saat klik di luar
    useEffect(() => {
        const handleClickOutside = (e) => {
            if (aiPopoverRef.current && !aiPopoverRef.current.contains(e.target)) {
                setShowAiPopover(false);
            }
        };
        document.addEventListener('mousedown', handleClickOutside);
        return () => document.removeEventListener('mousedown', handleClickOutside);
    }, []);

    useEffect(() => {
        if (isOpen) {
            loadMasterData();
            if (initialData) {
                setFormData({
                    kode_aset: initialData.kode_aset || '',
                    jenis: initialData.jenis || '',
                    deskripsi: initialData.deskripsi || '',
                    merk: initialData.merk || '',
                    spesifikasi: initialData.spesifikasi || '',
                    nomor_seri: initialData.nomor_seri || '',
                    nomor_registrasi: initialData.nomor_registrasi || '',
                    perlu_kalibrasi: Boolean(initialData.perlu_kalibrasi),
                    unit: initialData.unit || '',
                    ruangan: initialData.ruangan ? initialData.ruangan : (!isAsetAdmin ? UNLISTED_ROOM_VALUE : ''),
                    lokasi_teks: initialData.lokasi_teks || '',
                    status_kelayakan: initialData.status_kelayakan || 'A',
                    status_aset: initialData.status_aset || 'aktif',
                    status_kepemilikan: ['milik_rs', 'hibah', 'kso'].includes(initialData.status_kepemilikan)
                        ? initialData.status_kepemilikan
                        : 'milik_rs',
                    bulan_perolehan: initialData.bulan_perolehan || '',
                    harga_perolehan: initialData.harga_perolehan || '',
                    garansi_mulai: initialData.garansi_mulai || '',
                    garansi_berakhir: initialData.garansi_berakhir || '',
                    garansi_penyedia: initialData.garansi_penyedia || '',
                    kelompok: initialData.kelompok || '',
                    masa_manfaat_bulan: initialData.masa_manfaat_bulan || '',
                    rekomendasi_tindakan: initialData.rekomendasi_tindakan || '',
                    catatan: initialData.catatan || '',
                });
                setHargaDisplay(
                    Number(initialData.harga_perolehan) > 0
                        ? formatRupiahDisplay(initialData.harga_perolehan)
                        : ''
                );
                setFotoAwalPreview(initialData.foto_awal || initialData.foto || null);
                setFotoTerkiniPreview(initialData.foto_terkini || null);
            } else {
                setFormData({
                    kode_aset: '',
                    jenis: '',
                    deskripsi: '',
                    merk: '',
                    spesifikasi: '',
                    nomor_seri: '',
                    nomor_registrasi: '',
                    perlu_kalibrasi: false,
                    unit: (!isAsetAdmin && !hasMultiUnitScope && userUnitId) ? String(userUnitId) : '',
                    ruangan: '',
                    lokasi_teks: '',
                    status_kelayakan: 'A',
                    status_aset: 'aktif',
                    status_kepemilikan: 'milik_rs',
                    bulan_perolehan: '',
                    harga_perolehan: '',
                    garansi_mulai: '',
                    garansi_berakhir: '',
                    garansi_penyedia: '',
                    kelompok: '',
                    masa_manfaat_bulan: '',
                    rekomendasi_tindakan: '',
                    catatan: '',
                });
                setHargaDisplay('');
                setFotoAwalPreview(null);
                setFotoTerkiniPreview(null);
            }
            setFotoAwalFile(null);
            setFotoTerkiniFile(null);
            setSubmitError('');
            setShowNewRoomBox(false);
            setNewRoomName('');
            setNewRoomFloor('');
            setAiEnabled(false);
            setAiLoading(false);
            setShowAiPopover(false);
            setAiSuggestions([]);
            setAiSource('gemini_ai');
            setAiHighlightedIdx(-1);
            suppressedAiQueryRef.current = '';
            justEnabledAiRef.current = false;
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAutoKodePreview('');
            setPreviewKodeLoading(false);
            setManualKodeMode(false);
        }
    }, [isOpen, initialData]);

    const acqYearKey = isAsetAdmin ? (formData.bulan_perolehan || '') : '';
    const editKodeInputsChanged = Boolean(
        isEdit &&
        initialData &&
        (
            String(formData.jenis || '') !== String(initialData.jenis || '') ||
            (isAsetAdmin && (formData.bulan_perolehan || '') !== (initialData.bulan_perolehan || ''))
        )
    );

    useEffect(() => {
        if (!isOpen || manualKodeMode) return;
        if (isEdit && !editKodeInputsChanged) {
            setAutoKodePreview('');
            setPreviewKodeLoading(false);
            return;
        }
        if (!formData.jenis) {
            setAutoKodePreview('');
            setPreviewKodeLoading(false);
            return;
        }

        let cancelled = false;
        const loadPreviewKode = async () => {
            setPreviewKodeLoading(true);
            try {
                const params = { jenis: formData.jenis };
                if (isAsetAdmin && acqYearKey) {
                    params.tahun = acqYearKey;
                }
                if (isEdit && initialData?.id) {
                    params.exclude_id = initialData.id;
                }
                const res = await api.get('/aset/aset/preview-kode/', { params });
                if (!cancelled) {
                    setAutoKodePreview(res.data?.kode_aset || '');
                }
            } catch {
                if (!cancelled) {
                    setAutoKodePreview('');
                }
            } finally {
                if (!cancelled) {
                    setPreviewKodeLoading(false);
                }
            }
        };

        loadPreviewKode();
        return () => {
            cancelled = true;
        };
    }, [isOpen, isEdit, manualKodeMode, editKodeInputsChanged, initialData?.id, formData.jenis, acqYearKey, isAsetAdmin]);

    const loadMasterData = async () => {
        try {
            const [jRes, kRes, uRes, rRes] = await Promise.all([
                api.get('/aset/jenis/'),
                api.get('/aset/kelompok/'),
                api.get('/users/units/'),
                api.get('/aset/ruangan/'),
            ]);
            const loadedRooms = rRes.data.results || rRes.data || [];
            setJenisList(jRes.data.results || jRes.data || []);
            setKelompokList(kRes.data.results || kRes.data || []);
            setUnitList(uRes.data.results || uRes.data || []);
            setRuanganList(loadedRooms);

            if (!initialData && !isAsetAdmin && userUnitId) {
                const hasUnitRooms = loadedRooms.some(
                    r => String(r.unit) === String(userUnitId) && r.is_active !== false
                );
                if (!hasUnitRooms) {
                    setFormData(prev => (!prev.ruangan ? { ...prev, ruangan: UNLISTED_ROOM_VALUE } : prev));
                }
            }
        } catch {
            toast.error('Gagal memuat master data aset.');
        }
    };

    // Saat jenis aset dipilih, OTOMATIS menentukan Kelas Aset & Masa Manfaat
    const handleJenisSelect = (val) => {
        const jObj = jenisList.find(j => String(j.id) === String(val));
        const isMedis = jObj?.kategori_kode === 'AM' ||
            jObj?.kategori_nama?.toLowerCase().includes('medis') ||
            jObj?.kategori_nama?.toLowerCase().includes('alkes');

        setFormData(prev => ({
            ...prev,
            jenis: val,
            deskripsi: prev.deskripsi || jObj?.nama || '',
            kelompok: jObj ? (jObj.kelompok_default || '') : prev.kelompok,
            masa_manfaat_bulan: jObj
                ? (jObj.kelompok_disusutkan === false ? 0 : (jObj.masa_manfaat_bulan ?? 0))
                : prev.masa_manfaat_bulan,
            perlu_kalibrasi: isMedis ? true : prev.perlu_kalibrasi,
        }));
    };

    // Handler input Harga Perolehan dengan format Rupiah otomatis (Rp 1.000.000,00)
    const handleHargaChange = (e) => {
        const { display, raw } = handleRupiahInputChange(e.target.value);
        setHargaDisplay(display);
        setFormData(prev => ({ ...prev, harga_perolehan: raw }));
    };

    const handleUnitSelect = (val) => {
        setFormData(prev => ({
            ...prev,
            unit: val,
        }));
    };

    const handleRuanganSelect = (val) => {
        if (val === UNLISTED_ROOM_VALUE) {
            setFormData(prev => ({
                ...prev,
                ruangan: UNLISTED_ROOM_VALUE,
            }));
            return;
        }
        const rObj = ruanganList.find(r => String(r.id) === String(val));
        setFormData(prev => ({
            ...prev,
            ruangan: val,
            lokasi_teks: prev.lokasi_teks || (rObj ? rObj.nama : ''),
        }));
    };

    const handleCreateRoomInline = async () => {
        const trimmedName = newRoomName.trim();
        if (!trimmedName) {
            toast.error('Nama ruangan baru wajib diisi.');
            return;
        }
        setCreatingRoom(true);
        try {
            const res = await api.post('/aset/ruangan/', {
                nama: trimmedName,
                lantai_gedung: newRoomFloor.trim(),
                is_active: true,
            });
            const created = res.data;
            setRuanganList(prev => [...prev, created]);
            setFormData(prev => ({
                ...prev,
                ruangan: created.id,
                lokasi_teks: prev.lokasi_teks || created.nama,
            }));
            setShowNewRoomBox(false);
            setNewRoomName('');
            setNewRoomFloor('');
            toast.success(`Ruangan "${created.nama}" ditambahkan ke master.`);
        } catch (err) {
            const errData = err.response?.data;
            const msg = errData?.detail || errData?.nama?.[0] || errData?.non_field_errors?.[0] || 'Gagal menambah master ruangan.';
            toast.error(msg);
        } finally {
            setCreatingRoom(false);
        }
    };

    // Hit API Bantuan AI Rekomendasi Alkes & Jenis Aset otomatis saat mengetik
    const fetchAiSuggestions = useCallback(async (rawQuery, { silent = true } = {}) => {
        const query = (rawQuery ?? '').trim();
        if (query.length < 2) {
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAiLoading(false);
            setAiSuggestions([]);
            setAiHighlightedIdx(-1);
            setShowAiPopover(false);
            if (!silent) {
                toast.info('Ketik minimal 2 karakter pada Deskripsi / Nama untuk saran AI otomatis.');
            }
            return;
        }

        const cacheKey = query.toLowerCase();
        const cached = aiCacheRef.current.get(cacheKey);
        if (cached) {
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAiLoading(false);
            setAiSource(cached.source || 'gemini_ai');
            setAiSuggestions(cached.results || []);
            setAiHighlightedIdx(-1);
            setShowAiPopover((cached.results || []).length > 0);
            if (!silent && (cached.results || []).length === 0) {
                toast.info('Tidak ada rekomendasi alkes/aset yang cocok untuk nama tersebut.');
            }
            return;
        }

        aiAbortRef.current?.abort();
        const controller = new AbortController();
        aiAbortRef.current = controller;
        const reqId = ++aiRequestSeqRef.current;

        setAiLoading(true);
        setShowAiPopover(true);
        try {
            const res = await api.get('/aset/jenis/suggest/', {
                params: { q: query },
                signal: controller.signal,
            });
            if (controller.signal.aborted || reqId !== aiRequestSeqRef.current) return;

            const results = res.data?.results || [];
            const source = res.data?.source || 'gemini_ai';
            if (aiCacheRef.current.size >= 50) {
                const oldestKey = aiCacheRef.current.keys().next().value;
                if (oldestKey !== undefined) aiCacheRef.current.delete(oldestKey);
            }
            aiCacheRef.current.set(cacheKey, { source, results });

            setAiSource(source);
            setAiSuggestions(results);
            setAiHighlightedIdx(-1);
            if (results.length === 0) {
                setShowAiPopover(false);
                if (!silent) {
                    toast.info('Tidak ada rekomendasi alkes/aset yang cocok untuk nama tersebut.');
                }
            } else {
                setShowAiPopover(true);
            }
        } catch (err) {
            if (
                controller.signal.aborted ||
                err?.name === 'CanceledError' ||
                err?.code === 'ERR_CANCELED' ||
                reqId !== aiRequestSeqRef.current
            ) {
                return;
            }
            setShowAiPopover(false);
            if (!silent) {
                toast.error('Gagal mengambil rekomendasi AI.');
            }
        } finally {
            if (reqId === aiRequestSeqRef.current) {
                setAiLoading(false);
            }
        }
    }, [toast]);

    // Auto-suggestion saat user mengetik ketika Bantuan AI aktif
    useEffect(() => {
        if (!isOpen || !aiEnabled) {
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAiLoading(false);
            setShowAiPopover(false);
            return undefined;
        }

        const query = (formData.deskripsi || '').trim();
        if (query.length < 2) {
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAiLoading(false);
            setAiSuggestions([]);
            setAiHighlightedIdx(-1);
            setShowAiPopover(false);
            return undefined;
        }

        if (suppressedAiQueryRef.current && query.toLowerCase() === suppressedAiQueryRef.current) {
            return undefined;
        }

        const justEnabled = justEnabledAiRef.current;
        justEnabledAiRef.current = false;

        if (justEnabled || aiCacheRef.current.has(query.toLowerCase())) {
            fetchAiSuggestions(query, { silent: !justEnabled });
            return () => {
                aiAbortRef.current?.abort();
            };
        }

        const timer = setTimeout(() => {
            fetchAiSuggestions(query, { silent: true });
        }, AI_SUGGEST_DEBOUNCE_MS);

        return () => {
            clearTimeout(timer);
            aiAbortRef.current?.abort();
        };
    }, [isOpen, aiEnabled, formData.deskripsi, fetchAiSuggestions]);

    const handleToggleAi = () => {
        const nextEnabled = !aiEnabled;
        suppressedAiQueryRef.current = '';
        setAiHighlightedIdx(-1);

        if (nextEnabled) {
            const currentQuery = (formData.deskripsi || '').trim();
            if (currentQuery.length >= 2) {
                justEnabledAiRef.current = true;
            } else {
                setTimeout(() => deskripsiInputRef.current?.focus(), 0);
            }
        } else {
            justEnabledAiRef.current = false;
            aiAbortRef.current?.abort();
            aiAbortRef.current = null;
            aiRequestSeqRef.current += 1;
            setAiLoading(false);
            setShowAiPopover(false);
        }

        setAiEnabled(nextEnabled);
    };

    const handleSelectAiSuggestion = (item) => {
        const matched = findBestJenisMatch(item, jenisList);
        const suggestedNama = (item.nama || matched?.nama || '').trim();

        suppressedAiQueryRef.current = (suggestedNama || formData.deskripsi || '').trim().toLowerCase();
        setShowAiPopover(false);
        setAiHighlightedIdx(-1);

        if (matched) {
            const isMedis = matched?.kategori_kode === 'AM' ||
                matched?.kategori_nama?.toLowerCase().includes('medis') ||
                matched?.kategori_nama?.toLowerCase().includes('alkes');

            setFormData(prev => ({
                ...prev,
                jenis: matched.id,
                deskripsi: suggestedNama || prev.deskripsi || matched.nama || '',
                kelompok: matched.kelompok_default || '',
                masa_manfaat_bulan: matched.kelompok_disusutkan === false ? 0 : (matched.masa_manfaat_bulan ?? 0),
                perlu_kalibrasi: isMedis ? true : prev.perlu_kalibrasi,
            }));
            toast.success(`Jenis barang diterapkan: ${matched.nama} [${matched.kode}]`);
        } else {
            if (suggestedNama) {
                setFormData(prev => ({ ...prev, deskripsi: suggestedNama }));
            }
            toast.info(`Rekomendasi alkes: ${suggestedNama || item.nama} [${item.kode || '-'}]`);
        }
    };

    const handleFotoChange = async (e, setFile, setPreview, inputRef) => {
        const rawFile = e.target.files?.[0];
        if (!rawFile) return;
        setCompressingCount(c => c + 1);
        try {
            const { file, error } = await prepareAsetImageFile(rawFile);
            if (error || !file) {
                toast.error(error || 'Format foto tidak valid.');
                if (inputRef.current) inputRef.current.value = '';
                return;
            }
            setFile(file);
            setPreview(prev => {
                if (prev && prev.startsWith('blob:')) URL.revokeObjectURL(prev);
                return URL.createObjectURL(file);
            });
        } finally {
            setCompressingCount(c => Math.max(0, c - 1));
        }
    };

    const handleFotoAwalChange = (e) => handleFotoChange(e, setFotoAwalFile, setFotoAwalPreview, fotoAwalInputRef);
    const handleFotoTerkiniChange = (e) => handleFotoChange(e, setFotoTerkiniFile, setFotoTerkiniPreview, fotoTerkiniInputRef);

    const handleRemoveFotoAwal = (e) => {
        e.stopPropagation();
        setFotoAwalFile(null);
        setFotoAwalPreview(null);
        if (fotoAwalInputRef.current) fotoAwalInputRef.current.value = '';
    };

    const handleRemoveFotoTerkini = (e) => {
        e.stopPropagation();
        setFotoTerkiniFile(null);
        setFotoTerkiniPreview(null);
        if (fotoTerkiniInputRef.current) fotoTerkiniInputRef.current.value = '';
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setSubmitError('');

        const failValidation = (msg) => {
            setSubmitError(msg);
            toast.error(msg);
        };

        // Validasi Mandatori Seluruh Kolom Pendaftaran Aset Baru / Edit
        if (!formData.jenis) {
            failValidation('Jenis Barang / Klasifikasi wajib dipilih.');
            return;
        }
        if (!formData.deskripsi.trim()) {
            failValidation('Deskripsi / Nama Barang wajib diisi.');
            return;
        }
        if (!formData.merk.trim()) {
            failValidation('Merek (Merk) wajib diisi.');
            return;
        }
        if (!formData.spesifikasi.trim()) {
            failValidation('Spesifikasi / Kapasitas wajib diisi.');
            return;
        }
        if (!formData.unit) {
            failValidation('Unit Penanggung Jawab wajib dipilih.');
            return;
        }
        if (isAsetAdmin) {
            if (!formData.ruangan || formData.ruangan === UNLISTED_ROOM_VALUE) {
                failValidation('Ruangan Master wajib dipilih (atau tambahkan ruangan baru).');
                return;
            }
        } else if (!formData.ruangan) {
            failValidation('Pilih Ruangan Master atau opsi "+ Ruangan belum ada di daftar".');
            return;
        }
        if (!formData.lokasi_teks.trim()) {
            failValidation('Lokasi Akurat / Keterangan Ruang wajib diisi.');
            return;
        }
        if (!isEdit && !fotoAwalFile) {
            failValidation('Foto Kondisi Awal (Saat Registrasi) wajib diunggah saat pendaftaran aset baru.');
            return;
        }

        setLoading(true);
        try {
            const data = new FormData();
            // Kolom opsional yang boleh dikirim kosong agar dapat direset saat edit
            const textFieldsAllowedBlank = [
                'nomor_seri',
                'nomor_registrasi',
                'garansi_penyedia',
                'rekomendasi_tindakan',
                'catatan',
            ];

            Object.keys(formData).forEach(key => {
                if (key === 'status_aset' && isStatusAsetLocked) {
                    return;
                }
                if (key === 'kode_aset') {
                    // Mode otomatis membiarkan backend men-generate saat simpan agar bebas bentrok antrean
                    if (!isEdit && isAsetAdmin && manualKodeMode && (formData.kode_aset || '').trim()) {
                        data.append('kode_aset', formData.kode_aset.trim());
                    }
                    return;
                }
                if (key === 'bulan_perolehan' || key === 'harga_perolehan') {
                    // Hanya Admin Aset yang boleh mengisi/mengubah tanggal & nominal perolehan
                    if (!isAsetAdmin) return;
                    data.append(key, formData[key] ?? '');
                    return;
                }
                if (key === 'garansi_mulai' || key === 'garansi_berakhir') {
                    data.append(key, formData[key] ?? '');
                    return;
                }
                if (key === 'ruangan') {
                    if (formData.ruangan === UNLISTED_ROOM_VALUE || !formData.ruangan) {
                        data.append('ruangan', '');
                    } else {
                        data.append('ruangan', formData.ruangan);
                    }
                    return;
                }
                if (key === 'perlu_kalibrasi') {
                    data.append('perlu_kalibrasi', formData.perlu_kalibrasi ? 'true' : 'false');
                } else if (textFieldsAllowedBlank.includes(key)) {
                    data.append(key, formData[key] ?? '');
                } else if (formData[key] !== null && formData[key] !== undefined && formData[key] !== '') {
                    data.append(key, formData[key]);
                }
            });

            if (fotoAwalFile) {
                data.append('foto_awal', fotoAwalFile);
            }
            if (fotoTerkiniFile) {
                data.append('foto_terkini', fotoTerkiniFile);
            }

            if (isEdit) {
                const res = await api.patch(`/aset/aset/${initialData.id}/`, data, {
                    headers: { 'Content-Type': 'multipart/form-data' }
                });
                const updatedKode = res.data?.kode_aset;
                const kodeNote = updatedKode && updatedKode !== initialData.kode_aset
                    ? ` (kode disesuaikan ke ${updatedKode})`
                    : '';
                toast.success(
                    isAsetAdmin
                        ? `Data aset berhasil diperbarui${kodeNote}.`
                        : `Perubahan aset berhasil disimpan${kodeNote} dan diajukan ulang untuk verifikasi.`
                );
            } else {
                const res = await api.post('/aset/aset/', data, {
                    headers: { 'Content-Type': 'multipart/form-data' }
                });
                const createdKode = res.data?.kode_aset ? ` (${res.data.kode_aset})` : '';
                toast.success(
                    isAsetAdmin
                        ? `Aset baru${createdKode} berhasil didaftarkan.`
                        : `Pengajuan aset${createdKode} berhasil dikirim dan menunggu verifikasi Admin Aset.`
                );
            }

            if (onSuccess) onSuccess();
            onClose();
        } catch (err) {
            const msg = formatAsetSubmitError(err);
            setSubmitError(msg);
            toast.error(msg);
        } finally {
            setLoading(false);
        }
    };

    // Hitung options SEBELUM early return agar hook order selalu konsisten
    const filteredRuangan = useMemo(() => {
        return ruanganList.filter(r => r.is_active !== false);
    }, [ruanganList]);

    const jenisOptions = useMemo(() => {
        return jenisList.map(j => ({
            value: j.id,
            label: `${j.nama} [${j.kode}]`,
            subtext: `${j.kategori_nama || j.kategori_kode || ''} • Kelas: ${j.kelompok_nama || '-'}${j.kelompok_disusutkan === false ? ' (Tidak Disusutkan)' : ''}`,
        }));
    }, [jenisList]);

    const unitOptions = useMemo(() => {
        const filtered = accessibleUnitIds === null
            ? unitList
            : unitList.filter(u => accessibleUnitIds.includes(Number(u.id)));
        return filtered.map(u => ({
            value: u.id,
            label: u.nama,
            subtext: u.kode ? `Kode: ${u.kode}` : 'Unit RS',
        }));
    }, [unitList, accessibleUnitIds]);

    const ruanganOptions = useMemo(() => {
        const opts = filteredRuangan
            .map(r => ({
                value: r.id,
                label: r.nama,
                subtext: r.lantai_gedung ? `Lantai / Gedung: ${r.lantai_gedung}` : 'Ruangan Master RS',
            }));
        if (!isAsetAdmin) {
            opts.push({
                value: UNLISTED_ROOM_VALUE,
                label: '+ Ruangan belum ada di daftar',
                subtext: 'Tulis nama / letak ruangan di Lokasi Akurat; Admin Aset akan memetakan saat verifikasi',
                isSpecial: true,
            });
        }
        return opts;
    }, [filteredRuangan, isAsetAdmin]);

    if (!isOpen) return null;

    // Temukan objek kelas aset terpilih untuk display read-only
    const selectedJenis = jenisList.find(j => String(j.id) === String(formData.jenis));
    const selectedKelompokId = formData.kelompok || selectedJenis?.kelompok_default;
    const selectedKelompok = kelompokList.find(k => String(k.id) === String(selectedKelompokId));

    return createPortal(
        <div className="aset-modal-overlay">
            <div className="aset-modal-content aset-modal-lg">
                <div className="aset-modal-header">
                    <h3>
                        <Package size={18} color="#6366f1" />
                        {isEdit ? `Edit Aset: ${initialData.kode_aset}` : 'Pendaftaran Aset Baru'}
                    </h3>
                    <button className="aset-modal-close" onClick={onClose}><X size={18} /></button>
                </div>

                <form onSubmit={handleSubmit}>
                    <div className="aset-modal-body">
                        {!isAsetAdmin && initialData?.status_verifikasi === 'ditolak' && (
                            <div className="aset-verif-note is-rejected">
                                <strong>Pengajuan Perlu Perbaikan:</strong>{' '}
                                {initialData.catatan_verifikasi || 'Silakan perbaiki data sesuai catatan Admin Aset dan simpan untuk verifikasi ulang.'}
                            </div>
                        )}
                        {/* Baris 1: Jenis Aset & Kode Aset */}
                        <div className="aset-form-grid-2">
                            <div className="aset-form-group">
                                <label className="aset-form-label">Jenis Barang / Klasifikasi *</label>
                                <SearchableSelect
                                    options={jenisOptions}
                                    value={formData.jenis}
                                    onChange={handleJenisSelect}
                                    placeholder="-- Cari / Pilih Jenis Barang --"
                                    searchPlaceholder="Ketik nama alkes atau kode..."
                                    required
                                />
                            </div>
                            <div className="aset-form-group">
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '5px', minHeight: '20px' }}>
                                    <label className="aset-form-label" style={{ marginBottom: 0, display: 'flex', alignItems: 'center', gap: '4px' }}>
                                        <span>Kode Aset Fisik</span>
                                        {!manualKodeMode && (
                                            <Lock size={11} color="#fbbf24" title="Kode aset dibuat otomatis oleh sistem" />
                                        )}
                                    </label>
                                    {isAsetAdmin && !isEdit && (
                                        <button
                                            type="button"
                                            onClick={() => {
                                                setManualKodeMode(prev => {
                                                    const next = !prev;
                                                    if (!next) {
                                                        setFormData(fd => ({ ...fd, kode_aset: '' }));
                                                    } else if (!formData.kode_aset && autoKodePreview) {
                                                        setFormData(fd => ({ ...fd, kode_aset: autoKodePreview }));
                                                    }
                                                    return next;
                                                });
                                            }}
                                            style={{
                                                background: 'none',
                                                border: 'none',
                                                color: '#818cf8',
                                                fontSize: '11px',
                                                fontWeight: 600,
                                                cursor: 'pointer',
                                                padding: 0,
                                            }}
                                        >
                                            {manualKodeMode ? 'Gunakan Otomatis' : 'Input Manual'}
                                        </button>
                                    )}
                                </div>
                                {isAsetAdmin && manualKodeMode && !isEdit ? (
                                    <input
                                        type="text"
                                        className="aset-form-input"
                                        placeholder="Contoh: AM-USG-2026-0001"
                                        value={formData.kode_aset}
                                        onChange={e => setFormData({ ...formData, kode_aset: e.target.value })}
                                    />
                                ) : (
                                    <div
                                        className="aset-readonly-box"
                                        title={
                                            isEdit && editKodeInputsChanged && autoKodePreview && autoKodePreview !== formData.kode_aset
                                                ? `Kode akan otomatis berubah dari ${formData.kode_aset} menjadi ${autoKodePreview} saat disimpan`
                                                : undefined
                                        }
                                    >
                                        <span style={{
                                            textOverflow: 'ellipsis',
                                            overflow: 'hidden',
                                            whiteSpace: 'nowrap',
                                            marginRight: '8px',
                                            fontFamily: (isEdit ? (autoKodePreview || formData.kode_aset) : autoKodePreview) ? 'monospace' : 'inherit',
                                            opacity: (isEdit ? (autoKodePreview || formData.kode_aset) : autoKodePreview) ? 1 : 0.72,
                                        }}>
                                            {previewKodeLoading
                                                ? 'Menghitung kode...'
                                                : isEdit
                                                    ? (editKodeInputsChanged && autoKodePreview ? autoKodePreview : (formData.kode_aset || '-'))
                                                    : (autoKodePreview || 'Pilih jenis barang terlebih dahulu')}
                                        </span>
                                        {!previewKodeLoading && (
                                            isEdit ? (
                                                editKodeInputsChanged && autoKodePreview && autoKodePreview !== formData.kode_aset ? (
                                                    <span style={{ fontSize: '11px', color: '#fbbf24', fontFamily: 'monospace', flexShrink: 0 }}>
                                                        Akan diperbarui
                                                    </span>
                                                ) : null
                                            ) : autoKodePreview ? (
                                                <span style={{ fontSize: '11px', color: '#0284c7', fontFamily: 'monospace', flexShrink: 0 }}>
                                                    Otomatis
                                                </span>
                                            ) : null
                                        )}
                                    </div>
                                )}
                            </div>
                        </div>

                        {/* Baris 2: Deskripsi, Merek, Spesifikasi */}
                        <div className="aset-form-grid-3" style={{ gridTemplateColumns: '1.25fr 1fr 1fr' }}>
                            <div className="aset-form-group" style={{ position: 'relative' }} ref={aiPopoverRef}>
                                <div className="aset-label-row">
                                    <label className="aset-form-label" title="Deskripsi / Nama Barang">Deskripsi / Nama *</label>
                                    <div style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', flexShrink: 0 }}>
                                        <button
                                            type="button"
                                            role="switch"
                                            aria-checked={aiEnabled}
                                            onClick={handleToggleAi}
                                            style={{
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: '5px',
                                                padding: '1px 6px',
                                                borderRadius: '999px',
                                                fontSize: '10.5px',
                                                fontWeight: 600,
                                                whiteSpace: 'nowrap',
                                                lineHeight: '16px',
                                                background: aiEnabled
                                                    ? 'rgba(139, 92, 246, 0.18)'
                                                    : 'rgba(148, 163, 184, 0.12)',
                                                border: aiEnabled
                                                    ? '1px solid #8b5cf6'
                                                    : '1px solid rgba(148, 163, 184, 0.35)',
                                                color: aiEnabled ? '#c084fc' : '#94a3b8',
                                                cursor: 'pointer',
                                                transition: 'all 0.15s ease',
                                            }}
                                            title={aiEnabled ? 'Matikan Bantuan AI (auto-suggestion aktif saat mengetik)' : 'Aktifkan Bantuan AI untuk saran otomatis saat mengetik'}
                                        >
                                            {aiLoading ? <Loader2 size={10} className="aset-spin" /> : <Sparkles size={10} />}
                                            <span>Bantuan AI</span>
                                            <span style={{
                                                width: '20px',
                                                height: '11px',
                                                borderRadius: '999px',
                                                background: aiEnabled ? '#8b5cf6' : '#475569',
                                                position: 'relative',
                                                display: 'inline-block',
                                                flexShrink: 0,
                                                transition: 'background 0.15s ease',
                                            }}>
                                                <span style={{
                                                    position: 'absolute',
                                                    top: '1.5px',
                                                    left: aiEnabled ? '10.5px' : '1.5px',
                                                    width: '8px',
                                                    height: '8px',
                                                    borderRadius: '50%',
                                                    background: '#ffffff',
                                                    transition: 'left 0.15s ease',
                                                }} />
                                            </span>
                                        </button>
                                    </div>
                                </div>
                                <div style={{ position: 'relative' }}>
                                    <input
                                        ref={deskripsiInputRef}
                                        type="text"
                                        className="aset-form-input"
                                        placeholder={aiEnabled
                                            ? 'Ketik min. 2 karakter untuk saran AI otomatis...'
                                            : 'Contoh: AC Daikin / Tempat Tidur Pasien / USG'}
                                        value={formData.deskripsi}
                                        autoComplete="off"
                                        onChange={e => {
                                            suppressedAiQueryRef.current = '';
                                            setAiHighlightedIdx(-1);
                                            const val = e.target.value;
                                            setFormData(prev => ({ ...prev, deskripsi: val }));
                                        }}
                                        onFocus={() => {
                                            const q = (formData.deskripsi || '').trim();
                                            if (
                                                aiEnabled &&
                                                q.length >= 2 &&
                                                aiSuggestions.length > 0 &&
                                                q.toLowerCase() !== suppressedAiQueryRef.current
                                            ) {
                                                setShowAiPopover(true);
                                            }
                                        }}
                                        onKeyDown={e => {
                                            if (!showAiPopover) return;
                                            if (e.key === 'Escape') {
                                                e.preventDefault();
                                                e.stopPropagation();
                                                setShowAiPopover(false);
                                                setAiHighlightedIdx(-1);
                                            } else if (e.key === 'ArrowDown' && aiSuggestions.length > 0) {
                                                e.preventDefault();
                                                setAiHighlightedIdx(prev => (prev + 1) % aiSuggestions.length);
                                            } else if (e.key === 'ArrowUp' && aiSuggestions.length > 0) {
                                                e.preventDefault();
                                                setAiHighlightedIdx(prev => (prev <= 0 ? aiSuggestions.length - 1 : prev - 1));
                                            } else if (e.key === 'Enter' && aiHighlightedIdx >= 0 && aiSuggestions[aiHighlightedIdx]) {
                                                e.preventDefault();
                                                handleSelectAiSuggestion(aiSuggestions[aiHighlightedIdx]);
                                            }
                                        }}
                                        required
                                    />
                                    {aiEnabled && showAiPopover && (aiLoading || aiSuggestions.length > 0) && (
                                        <div className="aset-autocomplete-dropdown" style={{ zIndex: 9999 }}>
                                            <div className="aset-autocomplete-header">
                                                <span style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                                                    {aiLoading ? (
                                                        <Loader2 size={12} className="aset-spin" color="#a855f7" />
                                                    ) : (
                                                        <Sparkles size={12} color="#a855f7" />
                                                    )}
                                                    {aiLoading
                                                        ? 'Mencari saran AI...'
                                                        : aiSource === 'local_dictionary'
                                                            ? 'Saran Kamus Alkes RS'
                                                            : 'Rekomendasi Cerdas AI'}
                                                </span>
                                                <button
                                                    type="button"
                                                    onMouseDown={e => e.preventDefault()}
                                                    onClick={() => {
                                                        setShowAiPopover(false);
                                                        setAiHighlightedIdx(-1);
                                                    }}
                                                    style={{ background: 'none', border: 'none', color: '#94a3b8', cursor: 'pointer', padding: 0 }}
                                                    title="Tutup saran"
                                                >
                                                    <X size={13} />
                                                </button>
                                            </div>
                                            {aiLoading && aiSuggestions.length === 0 ? (
                                                <div
                                                    style={{
                                                        padding: '10px 12px',
                                                        fontSize: '12px',
                                                        color: '#94a3b8',
                                                        display: 'flex',
                                                        alignItems: 'center',
                                                        gap: '8px',
                                                    }}
                                                >
                                                    <Loader2 size={13} className="aset-spin" color="#a855f7" />
                                                    <span>Menganalisis deskripsi secara otomatis...</span>
                                                </div>
                                            ) : (
                                                aiSuggestions.map((s, idx) => (
                                                    <div
                                                        key={`${s.kode || s.nama || 'ai'}-${idx}`}
                                                        className={`aset-autocomplete-item${idx === aiHighlightedIdx ? ' active' : ''}`}
                                                        onMouseEnter={() => setAiHighlightedIdx(idx)}
                                                        onMouseDown={e => {
                                                            e.preventDefault();
                                                            handleSelectAiSuggestion(s);
                                                        }}
                                                    >
                                                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '8px' }}>
                                                            <span style={{ fontWeight: 600 }}>{s.nama}</span>
                                                            <span style={{ fontSize: '10.5px', color: '#6366f1', fontFamily: 'monospace', flexShrink: 0 }}>
                                                                [{s.kode}] &bull; {s.kategori_kode || ''}
                                                            </span>
                                                        </div>
                                                        {s.penjelasan && (
                                                            <div style={{ fontSize: '10.5px', color: '#94a3b8', marginTop: '2px' }}>
                                                                {s.penjelasan}
                                                            </div>
                                                        )}
                                                    </div>
                                                ))
                                            )}
                                        </div>
                                    )}
                                </div>
                            </div>
                            <div className="aset-form-group">
                                <label className="aset-form-label">Merek (Merk) *</label>
                                <input
                                    type="text"
                                    className="aset-form-input"
                                    placeholder="Contoh: Sharp / Daikin / Philips / Mindray"
                                    value={formData.merk}
                                    onChange={e => setFormData({ ...formData, merk: e.target.value })}
                                    required
                                />
                            </div>
                            <div className="aset-form-group">
                                <label className="aset-form-label">Spesifikasi / Kapasitas *</label>
                                <input
                                    type="text"
                                    className="aset-form-input"
                                    placeholder="Contoh: 2 PK / 32 inch / Electric 3 Crank"
                                    value={formData.spesifikasi}
                                    onChange={e => setFormData({ ...formData, spesifikasi: e.target.value })}
                                    required
                                />
                            </div>
                        </div>

                        {/* Baris 2.5: Nomor Seri, Nomor Registrasi & Toggle Kalibrasi */}
                        <div className="aset-form-section aset-form-grid-3" style={{ padding: '12px', margin: '0 0 14px' }}>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Nomor Seri / S/N <span style={{ fontSize: '11px', opacity: 0.75 }}>(Opsional)</span></label>
                                <input
                                    type="text"
                                    className="aset-form-input"
                                    placeholder="Contoh: SN-829381928"
                                    value={formData.nomor_seri}
                                    onChange={e => setFormData({ ...formData, nomor_seri: e.target.value })}
                                />
                            </div>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">
                                    Nomor Registrasi <span style={{ fontSize: '11px', opacity: 0.75 }}>(Opsional)</span>
                                </label>
                                <input
                                    type="text"
                                    className="aset-form-input"
                                    placeholder="Contoh: AKL / AKD / No. Reg Unit"
                                    value={formData.nomor_registrasi}
                                    onChange={e => setFormData({ ...formData, nomor_registrasi: e.target.value })}
                                />
                            </div>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Perlu Kalibrasi Berkala</label>
                                <div
                                    className={`aset-toggle-box ${formData.perlu_kalibrasi ? 'active' : ''}`}
                                    onClick={() => setFormData(prev => ({ ...prev, perlu_kalibrasi: !prev.perlu_kalibrasi }))}
                                >
                                    <span className="aset-toggle-label">
                                        {formData.perlu_kalibrasi ? '⚡ Wajib Kalibrasi' : 'Tidak Perlu'}
                                    </span>
                                    <div className="aset-toggle-track" title="Klik untuk toggle kalibrasi">
                                        <div className="aset-toggle-thumb" />
                                    </div>
                                </div>
                            </div>
                        </div>

                        {/* Baris 3: Unit, Ruangan, Lokasi Teks */}
                        <div className="aset-form-grid-3">
                            <div className="aset-form-group">
                                <label className="aset-form-label">
                                    Unit Penanggung Jawab * {lockUnitToUser && <Lock size={11} style={{ display: 'inline', marginLeft: 4 }} />}
                                </label>
                                <SearchableSelect
                                    options={unitOptions}
                                    value={formData.unit}
                                    onChange={handleUnitSelect}
                                    placeholder="-- Pilih / Cari Unit --"
                                    searchPlaceholder="Ketik nama unit..."
                                    required
                                    disabled={lockUnitToUser}
                                />
                            </div>
                            <div className="aset-form-group">
                                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '5px', minHeight: '20px' }}>
                                    <label className="aset-form-label" style={{ marginBottom: 0 }}>
                                        Ruangan Master {!isAsetAdmin ? '(atau pilih belum ada)' : '*'}
                                    </label>
                                    {isAsetAdmin && (
                                        <button
                                            type="button"
                                            onClick={() => {
                                                setShowNewRoomBox(prev => !prev);
                                                setNewRoomName(prev => prev || formData.lokasi_teks || '');
                                            }}
                                            style={{
                                                background: 'none',
                                                border: 'none',
                                                color: '#818cf8',
                                                fontSize: '11px',
                                                fontWeight: 600,
                                                cursor: 'pointer',
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: '3px',
                                                padding: 0,
                                            }}
                                        >
                                            <Plus size={12} /> {showNewRoomBox ? 'Tutup' : 'Tambah Ruangan'}
                                        </button>
                                    )}
                                </div>
                                <SearchableSelect
                                    options={ruanganOptions}
                                    value={formData.ruangan}
                                    onChange={handleRuanganSelect}
                                    placeholder="-- Pilih / Cari Ruangan --"
                                    searchPlaceholder="Ketik nama ruangan..."
                                    required
                                />
                                {formData.ruangan === UNLISTED_ROOM_VALUE && (
                                    <div style={{ fontSize: '11px', color: '#f59e0b', marginTop: '4px', lineHeight: 1.35 }}>
                                        Tuliskan nama / letak ruangan di kolom <strong>Lokasi Akurat</strong> di sebelah. Admin Aset akan memetakannya ke Master Ruangan saat verifikasi.
                                    </div>
                                )}
                                {isAsetAdmin && isEdit && !initialData?.ruangan && !formData.ruangan && (
                                    <div style={{ fontSize: '11px', color: '#f59e0b', marginTop: '4px', lineHeight: 1.35 }}>
                                        Pengajuan unit memakai lokasi &ldquo;{initialData?.lokasi_teks || '-'}&rdquo;. Pilih Ruangan Master atau klik <strong>+ Tambah Ruangan</strong>.
                                    </div>
                                )}
                                {isAsetAdmin && showNewRoomBox && (
                                    <div style={{
                                        marginTop: '8px',
                                        padding: '10px',
                                        borderRadius: '6px',
                                        border: '1px solid var(--gdg-border, #334155)',
                                        background: 'rgba(99, 102, 241, 0.06)',
                                        display: 'grid',
                                        gap: '6px',
                                    }}>
                                        <input
                                            type="text"
                                            className="aset-form-input"
                                            placeholder="Nama ruangan baru (mis. Ruang IT)"
                                            value={newRoomName}
                                            onChange={e => setNewRoomName(e.target.value)}
                                        />
                                        <div style={{ display: 'flex', gap: '6px' }}>
                                            <input
                                                type="text"
                                                className="aset-form-input"
                                                placeholder="Lantai / Gedung (opsional)"
                                                value={newRoomFloor}
                                                onChange={e => setNewRoomFloor(e.target.value)}
                                            />
                                            <button
                                                type="button"
                                                className="btn-aset btn-aset-primary"
                                                onClick={handleCreateRoomInline}
                                                disabled={creatingRoom}
                                                style={{ whiteSpace: 'nowrap' }}
                                            >
                                                {creatingRoom ? 'Menyimpan...' : 'Simpan'}
                                            </button>
                                        </div>
                                    </div>
                                )}
                            </div>
                            <div className="aset-form-group">
                                <label className="aset-form-label">Lokasi Akurat / Keterangan Ruang *</label>
                                <input
                                    type="text"
                                    className="aset-form-input"
                                    placeholder="Contoh: Ruang VIP 1 / Nurse Station"
                                    value={formData.lokasi_teks}
                                    onChange={e => setFormData({ ...formData, lokasi_teks: e.target.value })}
                                    required
                                />
                            </div>
                        </div>

                        {/* Baris 4: Kelayakan, Status Aset, Kepemilikan */}
                        <div className="aset-form-grid-3">
                            <div className="aset-form-group">
                                <label className="aset-form-label">Tingkat Kelayakan *</label>
                                <SearchableSelect
                                    options={KELAYAKAN_OPTIONS}
                                    value={formData.status_kelayakan}
                                    onChange={val => setFormData({ ...formData, status_kelayakan: val })}
                                    placeholder="-- Pilih Kelayakan --"
                                    searchPlaceholder="Cari tingkat kelayakan..."
                                    required
                                />
                            </div>
                            <div className="aset-form-group">
                                <label className="aset-form-label" style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                                    <span>Status Operasional *</span>
                                    {isStatusAsetLocked && <Lock size={11} color="#fbbf24" title="Terkunci oleh prosedur modul terkait" />}
                                </label>
                                {isStatusAsetLocked ? (
                                    <>
                                        <div className="aset-readonly-box">
                                            <span>
                                                {initialData?.status_aset_label ||
                                                    (formData.status_aset === 'dipinjamkan'
                                                        ? 'Dipinjamkan'
                                                        : formData.status_aset === 'dijual'
                                                            ? 'Dijual'
                                                            : formData.status_aset === 'hilang'
                                                                ? 'Hilang'
                                                                : 'Afkir / Dihapuskan')}
                                            </span>
                                            <Lock size={12} color="#fbbf24" />
                                        </div>
                                        <small style={{ display: 'block', marginTop: '4px', fontSize: '11px', color: 'var(--gdg-muted)', lineHeight: 1.35 }}>
                                            {formData.status_aset === 'dipinjamkan'
                                                ? 'Dikelola otomatis oleh menu Mutasi & Peminjaman.'
                                                : 'Dikelola oleh prosedur di menu Penghapusan & Afkir.'}
                                        </small>
                                    </>
                                ) : (
                                    <>
                                        <SearchableSelect
                                            options={STATUS_ASET_OPTIONS}
                                            value={formData.status_aset}
                                            onChange={val => setFormData({ ...formData, status_aset: val })}
                                            placeholder="-- Pilih Status Operasional --"
                                            searchPlaceholder="Cari status operasional..."
                                            required
                                        />
                                        <small style={{ display: 'block', marginTop: '4px', fontSize: '11px', color: 'var(--gdg-muted)', lineHeight: 1.35 }}>
                                            Untuk afkir aset, gunakan prosedur di menu Penghapusan &amp; Afkir.
                                        </small>
                                    </>
                                )}
                            </div>
                            <div className="aset-form-group">
                                <label className="aset-form-label">Status Kepemilikan *</label>
                                <SearchableSelect
                                    options={KEPEMILIKAN_OPTIONS}
                                    value={formData.status_kepemilikan}
                                    onChange={val => setFormData({ ...formData, status_kepemilikan: val })}
                                    placeholder="-- Pilih Kepemilikan --"
                                    searchPlaceholder="Cari status kepemilikan..."
                                    required
                                />
                            </div>
                        </div>

                        {/* Baris 5: Finansial & Parameter Penyusutan (KELAS ASET READ ONLY) */}
                        <div className="aset-form-section">
                            <div className="aset-form-section-title">
                                <span>PARAMETER PENYUSUTAN &amp; PAJAK (PMK 72/2023)</span>
                                <span style={{ fontSize: '10.5px', fontWeight: 500, opacity: 0.75, display: 'flex', alignItems: 'center', gap: '4px' }}>
                                    <Lock size={11} />
                                    {isAsetAdmin
                                        ? 'Tanggal & Nominal Khusus Admin Aset • Tahun Tanggal dipakai auto-kode'
                                        : 'Kelas aset otomatis mengikuti Jenis Barang (PMK 72/2023)'}
                                </span>
                            </div>

                            <div style={{ display: 'grid', gridTemplateColumns: isAsetAdmin ? '175px 1.1fr 1.6fr' : '1fr', gap: '12px' }}>
                                {isAsetAdmin && (
                                    <>
                                        <div className="aset-form-group" style={{ margin: 0 }}>
                                            <label
                                                className="aset-form-label"
                                                title="Opsional; tahun dipakai sebagai tahun pada kode aset otomatis"
                                            >
                                                Tanggal Perolehan
                                            </label>
                                            <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                                                <DateField
                                                    value={formData.bulan_perolehan}
                                                    onChange={val => setFormData({ ...formData, bulan_perolehan: val })}
                                                    placeholder="Pilih tanggal..."
                                                />
                                                {formData.bulan_perolehan && (
                                                    <button
                                                        type="button"
                                                        onClick={() => setFormData({ ...formData, bulan_perolehan: '' })}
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
                                            <label
                                                className="aset-form-label"
                                                title="Opsional; nominal harga perolehan aset"
                                            >
                                                Nominal Perolehan (Rp)
                                            </label>
                                            <input
                                                type="text"
                                                className="aset-form-input"
                                                style={{ fontWeight: 600, letterSpacing: '0.02em' }}
                                                placeholder="Rp 0"
                                                value={hargaDisplay}
                                                onChange={handleHargaChange}
                                                title="Masukkan nominal perolehan aset (opsional)"
                                            />
                                        </div>
                                    </>
                                )}
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label" style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
                                        <span>Kelas Aset</span>
                                        <Lock size={11} color="#fbbf24" title="Terkunci (Read-Only) sesuai PMK 72/2023" />
                                    </label>
                                    <div className="aset-readonly-box">
                                        <span style={{ textOverflow: 'ellipsis', overflow: 'hidden', marginRight: '8px' }}>
                                            {selectedKelompok ? selectedKelompok.nama : 'Pilih jenis barang terlebih dahulu'}
                                        </span>
                                        {selectedKelompok && (
                                            <span style={{ fontSize: '11px', color: selectedKelompok.disusutkan === false ? '#94a3b8' : '#0284c7', fontFamily: 'monospace', flexShrink: 0 }}>
                                                {selectedKelompok.disusutkan === false
                                                    ? 'Tidak Disusutkan (0%)'
                                                    : `${selectedKelompok.masa_manfaat_tahun} Thn (${selectedKelompok.tarif_garis_lurus}%)`}
                                            </span>
                                        )}
                                    </div>
                                </div>
                            </div>
                        </div>

                        {/* Baris 5b: Masa Garansi (Sesuai Pedoman Manajemen Aset) */}
                        <div className="aset-form-section">
                            <div className="aset-form-section-title">
                                <span>INFORMASI MASA GARANSI (OPSIONAL)</span>
                                <span style={{ fontSize: '10.5px', fontWeight: 500, opacity: 0.75 }}>
                                    Pencatatan masa garansi resmi vendor / distributor
                                </span>
                            </div>
                            <div className="aset-form-grid-3">
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label">Mulai Garansi</label>
                                    <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                                        <DateField
                                            value={formData.garansi_mulai}
                                            onChange={val => setFormData({ ...formData, garansi_mulai: val })}
                                            placeholder="Pilih tanggal..."
                                        />
                                        {formData.garansi_mulai && (
                                            <button
                                                type="button"
                                                onClick={() => setFormData({ ...formData, garansi_mulai: '' })}
                                                className="aset-modal-close"
                                                style={{ position: 'absolute', right: '6px', padding: '2px', opacity: 0.75 }}
                                                title="Kosongkan mulai garansi"
                                            >
                                                <X size={13} />
                                            </button>
                                        )}
                                    </div>
                                </div>
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label">Berakhir Garansi</label>
                                    <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
                                        <DateField
                                            value={formData.garansi_berakhir}
                                            onChange={val => setFormData({ ...formData, garansi_berakhir: val })}
                                            placeholder="Pilih tanggal..."
                                        />
                                        {formData.garansi_berakhir && (
                                            <button
                                                type="button"
                                                onClick={() => setFormData({ ...formData, garansi_berakhir: '' })}
                                                className="aset-modal-close"
                                                style={{ position: 'absolute', right: '6px', padding: '2px', opacity: 0.75 }}
                                                title="Kosongkan berakhir garansi"
                                            >
                                                <X size={13} />
                                            </button>
                                        )}
                                    </div>
                                </div>
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label">Penyedia / Distributor Garansi</label>
                                    <input
                                        type="text"
                                        className="aset-form-input"
                                        placeholder="Contoh: PT Medika Jaya / Daikin Center"
                                        value={formData.garansi_penyedia}
                                        onChange={e => setFormData({ ...formData, garansi_penyedia: e.target.value })}
                                    />
                                </div>
                            </div>
                        </div>

                        {/* Baris 6: Dua Slot Foto (Kondisi Awal vs Kondisi Terkini) */}
                        <div className="aset-form-section">
                            <div className="aset-form-section-title purple">
                                DOKUMENTASI FOTO (KONDISI AWAL VS TERKINI UNIT)
                            </div>
                            <div className="aset-form-grid-2">
                                {/* Slot 1: Foto Awal Registrasi */}
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label" style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                                        <Camera size={13} color="#818cf8" />
                                        <span>Foto Kondisi Awal (Saat Registrasi) *</span>
                                    </label>
                                    <input
                                        ref={fotoAwalInputRef}
                                        type="file"
                                        accept="image/*"
                                        onChange={handleFotoAwalChange}
                                        style={{ display: 'none' }}
                                    />
                                    <div
                                        className="aset-file-dropzone"
                                        onClick={() => fotoAwalInputRef.current?.click()}
                                    >
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', overflow: 'hidden' }}>
                                            <Camera size={15} color="#818cf8" style={{ flexShrink: 0 }} />
                                            <span style={{ fontSize: '11.5px', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                                {fotoAwalFile ? fotoAwalFile.name : (fotoAwalPreview ? 'Foto Terpasang (Klik untuk Ganti)' : 'Pilih / Ambil Foto Awal...')}
                                            </span>
                                        </div>
                                        <span className="aset-file-dropzone-badge">
                                            Browse
                                        </span>
                                    </div>
                                    {fotoAwalPreview && (
                                        <div className="aset-file-preview-card">
                                            <img
                                                src={resolveMediaUrl(fotoAwalPreview)}
                                                alt="Preview Foto Awal"
                                                style={{ width: '50px', height: '50px', objectFit: 'cover', borderRadius: '4px', border: '1px solid #334155' }}
                                            />
                                            <div style={{ flex: 1, minWidth: 0 }}>
                                                <div style={{ fontSize: '11px', fontWeight: 600 }}>Foto Registrasi Awal</div>
                                                <div style={{ fontSize: '10px', opacity: 0.75 }}>
                                                    {fotoAwalFile ? `${(fotoAwalFile.size / 1024).toFixed(0)} KB` : 'Tersimpan di server'}
                                                </div>
                                            </div>
                                            <button
                                                type="button"
                                                onClick={handleRemoveFotoAwal}
                                                className="aset-modal-close"
                                                style={{ color: '#ef4444', padding: '4px' }}
                                                title="Hapus Foto"
                                            >
                                                <Trash2 size={14} />
                                            </button>
                                        </div>
                                    )}
                                </div>

                                {/* Slot 2: Foto Terkini dari Unit */}
                                <div className="aset-form-group" style={{ margin: 0 }}>
                                    <label className="aset-form-label" style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                                        <ImageIcon size={13} color="#34d399" />
                                        <span>Foto Kondisi Terkini (Unit / Ruangan)</span>
                                        <span style={{ fontSize: '10px', opacity: 0.75 }}>(Opsional)</span>
                                    </label>
                                    <input
                                        ref={fotoTerkiniInputRef}
                                        type="file"
                                        accept="image/*"
                                        onChange={handleFotoTerkiniChange}
                                        style={{ display: 'none' }}
                                    />
                                    <div
                                        className="aset-file-dropzone"
                                        onClick={() => fotoTerkiniInputRef.current?.click()}
                                    >
                                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', overflow: 'hidden' }}>
                                            <ImageIcon size={15} color="#34d399" style={{ flexShrink: 0 }} />
                                            <span style={{ fontSize: '11.5px', whiteSpace: 'nowrap', textOverflow: 'ellipsis', overflow: 'hidden' }}>
                                                {fotoTerkiniFile ? fotoTerkiniFile.name : (fotoTerkiniPreview ? 'Foto Terpasang (Klik untuk Ganti)' : 'Pilih / Ambil Foto Terkini...')}
                                            </span>
                                        </div>
                                        <span className="aset-file-dropzone-badge">
                                            Browse
                                        </span>
                                    </div>
                                    {fotoTerkiniPreview && (
                                        <div className="aset-file-preview-card">
                                            <img
                                                src={resolveMediaUrl(fotoTerkiniPreview)}
                                                alt="Preview Foto Terkini"
                                                style={{ width: '50px', height: '50px', objectFit: 'cover', borderRadius: '4px', border: '1px solid #334155' }}
                                            />
                                            <div style={{ flex: 1, minWidth: 0 }}>
                                                <div style={{ fontSize: '11px', fontWeight: 600, color: '#10b981' }}>Foto Kondisi Terkini</div>
                                                <div style={{ fontSize: '10px', opacity: 0.75 }}>
                                                    {fotoTerkiniFile ? `${(fotoTerkiniFile.size / 1024).toFixed(0)} KB` : 'Tersimpan di server'}
                                                </div>
                                            </div>
                                            <button
                                                type="button"
                                                onClick={handleRemoveFotoTerkini}
                                                className="aset-modal-close"
                                                style={{ color: '#ef4444', padding: '4px' }}
                                                title="Hapus Foto"
                                            >
                                                <Trash2 size={14} />
                                            </button>
                                        </div>
                                    )}
                                </div>
                            </div>
                        </div>

                        {/* Baris 7: Catatan & Rekomendasi */}
                        <div className="aset-form-grid-2" style={{ marginTop: '12px' }}>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Rekomendasi Tindakan (Opsional)</label>
                                <textarea
                                    className="aset-form-input"
                                    rows="2"
                                    placeholder="Contoh: Perlu pembersihan filter rutin tiap 3 bulan"
                                    value={formData.rekomendasi_tindakan}
                                    onChange={e => setFormData({ ...formData, rekomendasi_tindakan: e.target.value })}
                                />
                            </div>
                            <div className="aset-form-group" style={{ margin: 0 }}>
                                <label className="aset-form-label">Catatan Tingkat Kelayakan (Opsional)</label>
                                <textarea
                                    className="aset-form-input"
                                    rows="2"
                                    placeholder="Catatan inventaris ruangan / keterangan garansi"
                                    value={formData.catatan}
                                    onChange={e => setFormData({ ...formData, catatan: e.target.value })}
                                />
                            </div>
                        </div>
                    </div>

                    {submitError && (
                        <div style={{
                            margin: '0 20px 12px',
                            padding: '10px 12px',
                            borderRadius: '8px',
                            border: '1px solid rgba(239, 68, 68, 0.45)',
                            background: 'rgba(239, 68, 68, 0.12)',
                            color: '#fca5a5',
                            fontSize: '12.5px',
                            display: 'flex',
                            alignItems: 'center',
                            gap: '8px',
                        }} role="alert">
                            <AlertCircle size={15} style={{ flexShrink: 0, color: '#ef4444' }} />
                            <span>{submitError}</span>
                        </div>
                    )}

                    <div className="aset-modal-footer">
                        <button type="button" className="btn-aset btn-aset-secondary" onClick={onClose} disabled={loading}>
                            Batal
                        </button>
                        <button type="submit" className="btn-aset btn-aset-primary" disabled={loading || compressingCount > 0}>
                            <Save size={14} />
                            {compressingCount > 0 ? 'Mengompres foto...' : (loading ? 'Menyimpan...' : (isEdit ? 'Simpan Perubahan' : 'Daftarkan Aset'))}
                        </button>
                    </div>
                </form>
            </div>
        </div>,
        document.body
    );
}
