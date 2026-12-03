import { useState, useMemo } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import {
    LayoutDashboard,
    Boxes,
    Wrench,
    CalendarClock,
    ArrowLeftRight,
    Trash2,
    Tags,
    Building2,
    BarChart3,
    ChevronLeft,
    ChevronRight,
} from 'lucide-react';
import { isAsetManagerUser } from './asetPermissions';
import './AsetLayout.css';

export default function AsetLayout({ children }) {
    const { user } = useAuth();
    const location = useLocation();
    const navigate = useNavigate();

    const isAsetAdmin = isAsetManagerUser(user);
    const canViewLaporan = Boolean(isAsetAdmin || user?.is_akuntansi);

    const [collapsed, setCollapsed] = useState(() => {
        return localStorage.getItem('simak_aset_sidebar_collapsed') === 'true';
    });

    const toggleCollapse = () => {
        setCollapsed((prev) => {
            const next = !prev;
            localStorage.setItem('simak_aset_sidebar_collapsed', String(next));
            return next;
        });
    };

    const groups = useMemo(() => {
        const result = [
            {
                label: 'Overview & Inventaris',
                items: [
                    { label: 'Dashboard Aset', path: '/aset', Icon: LayoutDashboard },
                    { label: 'Daftar Aset', path: '/aset/daftar', Icon: Boxes },
                ],
            },
            {
                label: 'Pemeliharaan Aset',
                items: [
                    { label: 'Kerusakan & Perbaikan', path: '/aset/perbaikan', Icon: Wrench },
                    { label: 'Preventif & Kalibrasi', path: '/aset/pemeliharaan', Icon: CalendarClock },
                ],
            },
            {
                label: 'Sirkulasi & Afkir',
                items: [
                    { label: 'Mutasi & Peminjaman', path: '/aset/mutasi-peminjaman', Icon: ArrowLeftRight },
                    { label: 'Penghapusan & Afkir', path: '/aset/penghapusan', Icon: Trash2 },
                ],
            },
        ];

        const masterAndReportItems = [];
        if (isAsetAdmin) {
            masterAndReportItems.push(
                { label: 'Master Jenis', path: '/aset/jenis', Icon: Tags },
                { label: 'Master Ruangan', path: '/aset/ruangan', Icon: Building2 }
            );
        }
        if (canViewLaporan) {
            masterAndReportItems.push(
                { label: 'Laporan, KIR & Evaluasi', path: '/aset/laporan', Icon: BarChart3 }
            );
        }
        if (masterAndReportItems.length > 0) {
            result.push({
                label: 'Master & Pelaporan',
                items: masterAndReportItems,
            });
        }

        return result;
    }, [isAsetAdmin, canViewLaporan]);

    const isItemActive = (path) => {
        if (path === '/aset') {
            return location.pathname === '/aset' || location.pathname === '/aset/';
        }
        return location.pathname === path;
    };

    return (
        <div className="aset-module-root">
            <aside className={`aset-sidebar ${collapsed ? 'collapsed' : ''}`} aria-label="Navigasi Modul Manajemen Aset">
                <div className="aset-sb-head">
                    <div className="aset-sb-title-wrap">
                        <span className="aset-sb-title-text">Menu Aset</span>
                    </div>
                    <button
                        type="button"
                        className="aset-sb-toggle-btn"
                        onClick={toggleCollapse}
                        title={collapsed ? 'Lebarkan Sidebar (Buka)' : 'Ciutkan Sidebar (Lega)'}
                        aria-label={collapsed ? 'Lebarkan Sidebar' : 'Ciutkan Sidebar'}
                    >
                        {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
                    </button>
                </div>

                <nav className="aset-sb-nav">
                    {groups.map((group) => (
                        <div className="aset-sb-group" key={group.label}>
                            <span className="aset-sb-label">{group.label}</span>
                            {group.items.map(({ label, path, Icon }) => (
                                <button
                                    key={path}
                                    type="button"
                                    className={`aset-sb-item ${isItemActive(path) ? 'active' : ''}`}
                                    onClick={() => navigate(path)}
                                    title={collapsed ? label : undefined}
                                >
                                    <span className="aset-sb-icon"><Icon size={16} /></span>
                                    <span className="aset-sb-text">{label}</span>
                                </button>
                            ))}
                        </div>
                    ))}
                </nav>
            </aside>

            <div className="aset-content-area">
                {children}
            </div>
        </div>
    );
}
