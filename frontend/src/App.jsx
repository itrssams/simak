import { useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ToastProvider } from './context/ToastContext';
import Layout from './components/Layout';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import ArusKas from './pages/Laporan/ArusKas';
import InputTransaksi from './pages/Transaksi/InputTransaksi';
import ListTransaksi from './pages/Transaksi/ListTransaksi';
import BaganAkun from './pages/Akuntansi/BaganAkun';
import EntriJurnal from './pages/Akuntansi/EntriJurnal';
import AkuntansiIndex from './pages/Akuntansi/AkuntansiIndex';
import DataPelanggan from './pages/Pelanggan/DataPelanggan';
import FakturPelanggan from './pages/Pelanggan/FakturPelanggan';
import DataPemasok from './pages/Pemasok/DataPemasok';
import TagihanPemasok from './pages/Pemasok/TagihanPemasok';
import PettyCash from './pages/PettyCash/PettyCash';
import Reimbursement from './pages/Reimbursement/Reimbursement';
import KasBesar from './pages/KasBesar/KasBesar';
import RekeningBank from './pages/RekeningBank/RekeningBank';
import ManajemenUser from './pages/Admin/ManajemenUser';
import LaporanPettyCash from './pages/Laporan/LaporanPettyCash';
import Driver from './pages/Driver/Driver';
import AuditLog from './pages/AuditLog';
import Pengumuman from './pages/Pengumuman';
import AlokasiPembiayaan from './pages/Keuangan/AlokasiPembiayaan';
import InvoiceDashboard from './pages/Keuangan/InvoiceDashboard';
import InvoicePembiayaan from './pages/Keuangan/InvoicePembiayaan';
import DaftarKunjunganInvoice from './pages/Keuangan/DaftarKunjunganInvoice';
import InvoiceVerifikasi from './pages/Keuangan/InvoiceVerifikasi';
import MasterPembiayaan from './pages/Keuangan/MasterPembiayaan';
import CatatanUtangObatBhp from './pages/Keuangan/CatatanUtangObatBhp';
import MasterVendorUtang from './pages/Keuangan/MasterVendorUtang';
import ImportUtangOts from './pages/Keuangan/ImportUtangOts';
import Logistik from './pages/Logistik/Logistik';
import GudangIndex from './pages/Gudang/GudangIndex';
import PermintaanUnit from './pages/Gudang/PermintaanUnit';
import SystemMaintenance from './pages/System/SystemMaintenance';
import AppLauncher from './pages/AppLauncher/AppLauncher';
import LogbookBeranda from './pages/Logbook/LogbookBeranda';
import LogbookAktivitas from './pages/Logbook/LogbookAktivitas';
import LogbookVerifikasi from './pages/Logbook/LogbookVerifikasi';
import LogbookLaporan from './pages/Logbook/LogbookLaporan';
// import TaskLogbook from './pages/Logbook/TaskLogbook';
import ITCenter from './pages/IT/ITCenter';
import ITDashboard from './pages/IT/ITDashboard';
import TransactionCorrection from './pages/IT/TransactionCorrection';
import LaporanIT from './pages/Laporan/LaporanIT';
import Profile from './pages/Profile/Profile';
import IzinMeninggalkanKerja from './pages/SDM/IzinMeninggalkanKerja';
import PresensiPegawai from './pages/SDM/PresensiPegawai';
import SdmLayout from './pages/SDM/SdmLayout';
import './pages/Aset/Aset.css';
import AsetLayout from './pages/Aset/AsetLayout';
import AsetDashboard from './pages/Aset/AsetDashboard';
import AsetList from './pages/Aset/AsetList';
import AsetRuangan from './pages/Aset/AsetRuangan';
import AsetLaporan from './pages/Aset/AsetLaporan';
import AsetPerbaikan from './pages/Aset/AsetPerbaikan';
import AsetPemeliharaan from './pages/Aset/AsetPemeliharaan';
import AsetMutasiPeminjaman from './pages/Aset/AsetMutasiPeminjaman';
import AsetPenghapusan from './pages/Aset/AsetPenghapusan';
import AsetJenis from './pages/Aset/AsetJenis';
import AsetQrLanding from './pages/Aset/AsetQrLanding';
import { isAsetManagerUser } from './pages/Aset/asetPermissions';
import { getSafeNextPath } from './utils/safeRedirect';
import LoadingScreen from './components/LoadingScreen';
import { useIdleTimeout } from './hooks/useIdleTimeout';
import IdleWarningModal from './components/IdleWarningModal';

// ── Helper cek role ────────────────────────────────────────
const isSuperuserOnly = (u) => u?.is_superuser;
const isManajerUp = (u) => u?.is_superuser || ['manajer', 'wakil_direktur', 'direktur'].includes(u?.role);
const isKepalaSeksiUp = (u) => u?.is_superuser || ['kepala_seksi', 'manajer', 'wakil_direktur', 'direktur'].includes(u?.role);
const isDirekturUp = (u) => u?.is_superuser || ['wakil_direktur', 'direktur'].includes(u?.role);
const isIT = (u) => u?.is_superuser || u?.is_it;
const isKeuangan = (u) => u?.is_superuser || u?.is_keuangan;
const isLogistik = (u) => u?.is_superuser || u?.is_logistik || u?.view_logistik;
const canAset = (u) => Boolean(u?.is_superuser || u?.is_aset_admin || u?.is_aset_verifikator || u?.akses_aset || u?.can_handle_aset_perbaikan || isManajerUp(u) || isAsetManagerUser(u) || u?.unit);
const isAsetAdminOnly = (u) => isAsetManagerUser(u);
const canCatatanUtang = (u) => u?.is_superuser || u?.akses_catatan_utang;
const canAkuntansi = (u) => Boolean(u?.is_superuser || u?.is_akuntansi || u?.is_keuangan || isManajerUp(u));
const canKasBesar = (u) => u?.is_superuser || u?.akses_kas_besar || u?.view_kas_besar || isDirekturUp(u);
const canReimbursement = (u) => u?.is_superuser || u?.akses_reimbursement || u?.is_keuangan || isDirekturUp(u);
const canPettyCash = (u) => Boolean(u?.is_superuser || isManajerUp(u) || u?.is_keuangan || u?.is_petty_cash_cashier || u?.view_petty_cash);
const canLaporanPettyCash = (u) => u?.is_superuser || isManajerUp(u) || u?.is_petty_cash_cashier || u?.is_keuangan || u?.view_petty_cash;
const isKeuanganNonManajer = (u) => u?.is_keuangan && !isManajerUp(u);
const isDriverAccess = (u) => u?.is_driver || isDirekturUp(u);
const isBasicRole = (u) => ['karyawan', 'kepala_seksi'].includes(u?.role) && !u?.is_superuser && !u?.is_it && !u?.is_keuangan;
const FEATURE_INVENTARIS_ENABLED = false;
const FEATURE_IT_ENABLED = true;

// ── Protected route dengan role guard ─────────────────────
const ProtectedRoute = ({ children, allow }) => {
    const { user, loading } = useAuth();
    if (loading) return <LoadingScreen />;
    if (!user) return <Navigate to="/login" />;
    if (allow && !allow(user)) return <Navigate to="/" />;
    return <Layout>{children}</Layout>;
};

// ── Home redirect berdasar role ────────────────────────────
const HomeRedirect = () => {
    const { user, loading } = useAuth();
    if (loading) return <LoadingScreen />;
    if (!user) return <Navigate to="/login" />;
    return <AppLauncher />;
};

// ── Idle timeout wrapper — hanya aktif saat user login ────
function IdleGuard() {
    const { user, logout } = useAuth();
    const [showWarning, setShowWarning] = useState(false);

    const { resetTimer } = useIdleTimeout({
        enabled: Boolean(user),
        idleMs: 30 * 60 * 1000,      // 30 menit
        warningMs: 2 * 60 * 1000,    // warning 2 menit sebelum logout
        onWarning: () => setShowWarning(true),
        onIdle: () => {
            setShowWarning(false);
            logout();
        },
        onActive: () => setShowWarning(false),
    });

    const handleStayLoggedIn = () => {
        resetTimer();
        setShowWarning(false);
    };

    if (!user) return null;

    return (
        <>
            {showWarning && (
                <IdleWarningModal
                    onStayLoggedIn={handleStayLoggedIn}
                    onLogout={() => {
                        setShowWarning(false);
                        logout();
                    }}
                />
            )}
        </>
    );
}

// ── Routes ────────────────────────────────────────────────
const AppRoutes = () => {
    const { user } = useAuth();
    const location = useLocation();
    const postLoginTarget = getSafeNextPath(location.search);

    return (
        <Routes>
            {/* Dynamic QR Hybrid (Publik + Staff Login) */}
            <Route path="/qr/a/:token" element={<AsetQrLanding />} />

            {/* Login */}
            <Route
                path="/login"
                element={!user ? <Login /> : <Navigate to={postLoginTarget} replace />}
            />

            {/* Home & Apps */}
            <Route path="/" element={<HomeRedirect />} />
            <Route path="/apps" element={<ProtectedRoute><AppLauncher /></ProtectedRoute>} />
            <Route path="/dashboard-analytics" element={<ProtectedRoute allow={(u) => canAkuntansi(u) || isManajerUp(u)}><Dashboard /></ProtectedRoute>} />

            {/* Petty Cash, Kas Besar & Reimbursement */}
            <Route path="/petty-cash" element={<ProtectedRoute allow={canPettyCash}><PettyCash /></ProtectedRoute>} />
            <Route path="/kas-besar" element={<ProtectedRoute allow={canKasBesar}><KasBesar /></ProtectedRoute>} />
            <Route path="/reimbursement" element={<ProtectedRoute allow={canReimbursement}><Reimbursement /></ProtectedRoute>} />
            <Route path="/logbook" element={<ProtectedRoute><LogbookBeranda /></ProtectedRoute>} />
            <Route path="/logbook/aktivitas" element={<ProtectedRoute><LogbookAktivitas /></ProtectedRoute>} />
            <Route path="/logbook/live-track" element={<Navigate to="/logbook/aktivitas" replace />} />
            <Route path="/logbook/verifikasi" element={<ProtectedRoute><LogbookVerifikasi /></ProtectedRoute>} />
            <Route path="/logbook/laporan" element={<ProtectedRoute><LogbookLaporan /></ProtectedRoute>} />

            {/* SDM (Kepegawaian & HRIS dengan Dedicated Internal Sidebar) */}
            <Route path="/sdm" element={<Navigate to="/sdm/presensi" replace />} />
            <Route path="/sdm/pengajuan-izin" element={<Navigate to="/sdm/izin-kerja" replace />} />
            <Route path="/sdm/presensi" element={<ProtectedRoute><SdmLayout><PresensiPegawai /></SdmLayout></ProtectedRoute>} />
            <Route path="/sdm/izin-kerja" element={<ProtectedRoute><SdmLayout><IzinMeninggalkanKerja /></SdmLayout></ProtectedRoute>} />
            <Route path="/sdm/approval" element={<ProtectedRoute><SdmLayout><IzinMeninggalkanKerja /></SdmLayout></ProtectedRoute>} />
            <Route path="/sdm/rekapitulasi" element={<ProtectedRoute><SdmLayout><IzinMeninggalkanKerja /></SdmLayout></ProtectedRoute>} />
            <Route path="/sdm/struktur" element={<ProtectedRoute><SdmLayout><IzinMeninggalkanKerja /></SdmLayout></ProtectedRoute>} />

            {/* Akuntansi & Laporan Keuangan */}
            <Route path="/akuntansi" element={<ProtectedRoute allow={canAkuntansi}><AkuntansiIndex /></ProtectedRoute>} />
            <Route path="/keuangan/akuntansi" element={<ProtectedRoute allow={canAkuntansi}><AkuntansiIndex /></ProtectedRoute>} />
            <Route path="/pelanggan" element={<ProtectedRoute allow={canAkuntansi}><DataPelanggan /></ProtectedRoute>} />
            <Route path="/pelanggan/faktur" element={<ProtectedRoute allow={canAkuntansi}><FakturPelanggan /></ProtectedRoute>} />
            <Route path="/pemasok" element={<ProtectedRoute allow={canAkuntansi}><DataPemasok /></ProtectedRoute>} />
            <Route path="/pemasok/tagihan" element={<ProtectedRoute allow={canAkuntansi}><TagihanPemasok /></ProtectedRoute>} />
            <Route path="/akuntansi/bagan-akun" element={<ProtectedRoute allow={canAkuntansi}><AkuntansiIndex initialTab="coa" /></ProtectedRoute>} />
            <Route path="/akuntansi/entri-jurnal" element={<ProtectedRoute allow={canAkuntansi}><AkuntansiIndex initialTab="jurnal" /></ProtectedRoute>} />
            <Route path="/transaksi/input" element={<ProtectedRoute allow={canAkuntansi}><InputTransaksi /></ProtectedRoute>} />
            <Route path="/transaksi/list" element={<ProtectedRoute allow={canAkuntansi}><ListTransaksi /></ProtectedRoute>} />
            <Route path="/laporan/arus-kas" element={<ProtectedRoute allow={canAkuntansi}><ArusKas /></ProtectedRoute>} />
            <Route path="/rekening-bank" element={<ProtectedRoute allow={canAkuntansi}><RekeningBank /></ProtectedRoute>} />

            {/* Keuangan */}
            <Route path="/keuangan/alokasi-pembiayaan" element={<ProtectedRoute allow={isKeuangan}><AlokasiPembiayaan /></ProtectedRoute>} />
            <Route path="/keuangan/invoices/dashboard" element={<ProtectedRoute allow={isKeuangan}><InvoiceDashboard /></ProtectedRoute>} />
            <Route path="/keuangan/kunjungan-invoice" element={<ProtectedRoute allow={isKeuangan}><DaftarKunjunganInvoice /></ProtectedRoute>} />
            <Route path="/keuangan/invoices" element={<ProtectedRoute allow={isKeuangan}><InvoicePembiayaan /></ProtectedRoute>} />
            <Route path="/keuangan/invoices/verifikasi" element={<ProtectedRoute allow={isKeuangan}><InvoiceVerifikasi /></ProtectedRoute>} />
            <Route path="/keuangan/master-pembiayaan" element={<ProtectedRoute allow={isKeuangan}><MasterPembiayaan /></ProtectedRoute>} />
            <Route path="/keuangan/invoices/:id" element={<ProtectedRoute allow={isKeuangan}><InvoicePembiayaan /></ProtectedRoute>} />
            <Route path="/keuangan/catatan-utang/obat-bhp" element={<ProtectedRoute allow={canCatatanUtang}><CatatanUtangObatBhp /></ProtectedRoute>} />
            <Route path="/keuangan/catatan-utang/vendor" element={<ProtectedRoute allow={canCatatanUtang}><MasterVendorUtang /></ProtectedRoute>} />
            <Route path="/keuangan/catatan-utang/import-ots" element={<ProtectedRoute allow={canCatatanUtang}><ImportUtangOts /></ProtectedRoute>} />
            <Route path="/logistik" element={<ProtectedRoute allow={isLogistik}><Navigate to="/logistik/barang" /></ProtectedRoute>} />
            <Route path="/logistik/:section" element={<ProtectedRoute allow={(u) => isLogistik(u) || isManajerUp(u)}><Logistik /></ProtectedRoute>} />

            {/* Modul Gudang Logistik v.2 */}
            <Route path="/gudang" element={<ProtectedRoute allow={isLogistik}><GudangIndex /></ProtectedRoute>} />
            <Route path="/gudang/:section" element={<ProtectedRoute allow={isLogistik}><GudangIndex /></ProtectedRoute>} />

            {/* Portal Mandiri Permintaan Barang Unit (Amprahan) - Terbuka untuk Semua Karyawan */}
            <Route path="/amprahan" element={<ProtectedRoute><PermintaanUnit /></ProtectedRoute>} />
            <Route path="/permintaan-barang" element={<Navigate to="/amprahan" replace />} />

            {/* Modul Manajemen Aset */}
            <Route path="/aset" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetDashboard /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/daftar" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetList /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/perbaikan" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetPerbaikan /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/pemeliharaan" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetPemeliharaan /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/mutasi-peminjaman" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetMutasiPeminjaman /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/penghapusan" element={<ProtectedRoute allow={canAset}><AsetLayout><AsetPenghapusan /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/jenis" element={<ProtectedRoute allow={isAsetAdminOnly}><AsetLayout><AsetJenis /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/ruangan" element={<ProtectedRoute allow={isAsetAdminOnly}><AsetLayout><AsetRuangan /></AsetLayout></ProtectedRoute>} />
            <Route path="/aset/laporan" element={<ProtectedRoute allow={(u) => isAsetAdminOnly(u) || Boolean(u?.is_akuntansi)}><AsetLayout><AsetLaporan /></AsetLayout></ProtectedRoute>} />
            <Route path="/laporan/logistik" element={<Navigate to="/logistik/laporan" replace />} />

            {/* Lainnya */}
            <Route path="/audit-log" element={<ProtectedRoute allow={isSuperuserOnly}><AuditLog /></ProtectedRoute>} />
            <Route path="/pengumuman" element={<ProtectedRoute allow={isManajerUp}><Pengumuman /></ProtectedRoute>} />
            <Route path="/inventaris" element={FEATURE_INVENTARIS_ENABLED ? <ProtectedRoute allow={isKepalaSeksiUp}><Navigate to="/petty-cash" /></ProtectedRoute> : <Navigate to="/petty-cash" />} />
            <Route path="/it" element={FEATURE_IT_ENABLED ? <ProtectedRoute allow={isIT}><ITDashboard /></ProtectedRoute> : <Navigate to="/petty-cash" />} />
            <Route path="/it/koreksi-transaksi" element={FEATURE_IT_ENABLED ? <ProtectedRoute allow={isIT}><TransactionCorrection /></ProtectedRoute> : <Navigate to="/petty-cash" />} />
            <Route path="/it/koreksi-apotik" element={<Navigate to="/it/koreksi-transaksi" replace />} />
            <Route path="/it/:category" element={FEATURE_IT_ENABLED ? <ProtectedRoute allow={isIT}><ITCenter /></ProtectedRoute> : <Navigate to="/petty-cash" />} />
            <Route path="/admin/users" element={<ProtectedRoute allow={isDirekturUp}><ManajemenUser /></ProtectedRoute>} />
            <Route path="/admin/system-maintenance" element={<ProtectedRoute allow={isSuperuserOnly}><SystemMaintenance /></ProtectedRoute>} />
            <Route path="/laporan/petty-cash" element={<ProtectedRoute allow={canLaporanPettyCash}><LaporanPettyCash /></ProtectedRoute>} />
            <Route path="/laporan/it" element={FEATURE_IT_ENABLED ? <ProtectedRoute allow={isIT}><LaporanIT /></ProtectedRoute> : <Navigate to="/petty-cash" />} />
            <Route path="/driver" element={<ProtectedRoute allow={isDriverAccess}><Driver /></ProtectedRoute>} />
            <Route path="/profile" element={<ProtectedRoute><Profile /></ProtectedRoute>} />

            {/* Fallback */}
            <Route path="*" element={<Navigate to="/" />} />
        </Routes>
    );
};

function App() {
    return (
        <AuthProvider>
            <ToastProvider>
                <BrowserRouter>
                    <IdleGuard />
                    <AppRoutes />
                </BrowserRouter>
            </ToastProvider>
        </AuthProvider>
    );
}

export default App;
