import { useEffect, useRef, useState } from 'react';
import {
    createDemo, DEMO_IDS, DomainError, execute, recommend, roleLabels, summarize, view as loadView,
} from './domain';
import type { Action, Database, Role, ScopedView } from './domain';
import { DispatchPages } from './DispatchPages';
import { OperationsPages } from './OperationsPages';
import { Overview } from './Overview';
import { BatteryConsole } from './battery/BatteryConsole';
import { Empty, Icon, Panel, shortTime } from './ui';
import type { PageProps } from './ui';

const DB_KEY = 'ev-battery:demo-v1';
const ACTOR_KEY = 'ev-battery:demo-actor';
const brand = 'EV-Battery Fleet Manager';
const assets = import.meta.env.BASE_URL;

type Nav = { page: string; title: string; icon: string };
type Group = { title: string; links: Nav[] };
const entries = {
    overview: { page: 'overview', title: 'Tổng quan', icon: 'dashboard' },
    vehicles: { page: 'vehicles', title: 'Phương tiện', icon: 'truck' },
    batteries: { page: 'batteries', title: 'Bộ pin', icon: 'battery' },
    tasks: { page: 'tasks', title: 'Nhiệm vụ vận tải', icon: 'clipboard' },
    shifts: { page: 'shifts', title: 'Ca làm việc', icon: 'calendar' },
    dispatch: { page: 'dispatch', title: 'Điều phối chuyến', icon: 'navigation' },
    trips: { page: 'trips', title: 'Chuyến đi', icon: 'route' },
    alerts: { page: 'alerts', title: 'Cảnh báo pin', icon: 'bell' },
    incidents: { page: 'incidents', title: 'Phản ánh sự cố', icon: 'alert' },
    maintenance: { page: 'maintenance', title: 'Bảo trì', icon: 'wrench' },
    reports: { page: 'reports', title: 'Báo cáo vận hành', icon: 'report' },
    accounts: { page: 'accounts', title: 'Tài khoản và quyền', icon: 'users' },
    monitoring: { page: 'monitoring', title: 'Lịch sử viễn trắc', icon: 'activity' },
    battery: { page: 'battery', title: 'Phân tích pin', icon: 'battery-charging' },
} satisfies Record<string, Nav>;

const navigation: Record<Role, Group[]> = {
    manager: [
        { title: 'Điều hành', links: [entries.overview, entries.vehicles, entries.batteries, entries.tasks, entries.shifts, entries.dispatch, entries.trips] },
        { title: 'Giám sát và bảo trì', links: [entries.monitoring, entries.battery, entries.alerts, entries.incidents, entries.maintenance, entries.reports] },
    ],
    driver: [
        { title: 'Vận hành', links: [entries.trips, entries.monitoring, entries.alerts, entries.incidents, entries.maintenance] },
    ],
    technician: [
        { title: 'Xưởng nội bộ', links: [entries.maintenance, entries.monitoring] },
    ],
    admin: [
        { title: 'Quản trị', links: [entries.accounts, entries.battery] },
    ],
};
const home: Record<Role, string> = { manager: 'overview', driver: 'trips', technician: 'maintenance', admin: 'accounts' };
const dispatchPages = new Set(['vehicles', 'batteries', 'tasks', 'shifts', 'dispatch', 'trips']);

function readDb(): Database {
    try {
        const raw = localStorage.getItem(DB_KEY);
        const parsed = raw ? JSON.parse(raw) as Database : null;
        if (parsed?.version === 1 && Array.isArray(parsed.accounts)) return parsed;
    } catch {
        // A fresh scenario can still run if browser storage is unavailable.
    }
    return createDemo();
}

function getActor() {
    try {
        return sessionStorage.getItem(ACTOR_KEY) ?? DEMO_IDS.manager;
    } catch {
        return DEMO_IDS.manager;
    }
}

function getRoute() {
    const [page, identifier] = window.location.hash.slice(1).replace(/^\//, '').split('/');
    let id: string | undefined;
    try {
        id = identifier ? decodeURIComponent(identifier) : undefined;
    } catch {
        id = identifier;
    }
    return { page, id };
}

export default function App() {
    const [db, setDb] = useState(readDb);
    const dbRef = useRef(db);
    const [actorId, setActorId] = useState(getActor);
    const [route, setRoute] = useState(getRoute);
    const [sidebarOpen, setSidebarOpen] = useState(false);
    const [toast, setToast] = useState<{ text: string; error: boolean }>();
    const [resetConfirm, setResetConfirm] = useState(false);
    const session = db.accounts.find((item) => item.id === actorId && item.active);
    const currentPage = route.page || (session ? home[session.role] : '');
    const roleGroup = session ? navigation[session.role] : [];
    const nav = roleGroup.flatMap((section) => section.links).find((link) => link.page === currentPage);

    useEffect(() => {
        function handleHash() {
            setRoute(getRoute());
            setSidebarOpen(false);
            window.scrollTo(0, 0);
        }
        function handleStorage(event: StorageEvent) {
            if (event.key !== DB_KEY) return;
            const next = readDb();
            dbRef.current = next;
            setDb(next);
        }
        window.addEventListener('hashchange', handleHash);
        window.addEventListener('storage', handleStorage);
        return () => {
            window.removeEventListener('hashchange', handleHash);
            window.removeEventListener('storage', handleStorage);
        };
    }, []);

    useEffect(() => {
        if (!toast) return;
        const timer = window.setTimeout(() => setToast(undefined), toast.error ? 7000 : 3600);
        return () => window.clearTimeout(timer);
    }, [toast]);

    function persist(next: Database) {
        dbRef.current = next;
        setDb(next);
        try {
            localStorage.setItem(DB_KEY, JSON.stringify(next));
        } catch {
            // Scenario remains available in the current tab.
        }
    }

    function navigate(page: string, id?: string) {
        const next = `#/${page}${id ? `/${encodeURIComponent(id)}` : ''}`;
        if (window.location.hash === next) return;
        window.location.hash = next;
        setRoute({ page, id });
        setSidebarOpen(false);
    }

    function selectActor(id: string) {
        const selected = dbRef.current.accounts.find((account) => account.id === id && account.active);
        setActorId(selected?.id ?? '');
        setToast(undefined);
        setSidebarOpen(false);
        setResetConfirm(false);
        try {
            sessionStorage.setItem(ACTOR_KEY, selected?.id ?? '');
        } catch {
            // Role selection does not depend on storage.
        }
        if (selected) navigate(home[selected.role]);
    }

    function showError(error: unknown) {
        setToast({ text: error instanceof DomainError ? error.message : 'Thao tác chưa hoàn tất. Vui lòng thử lại.', error: true });
    }

    function submit(action: Action) {
        try {
            const { db: next, message, id } = execute(dbRef.current, actorId, action);
            persist(next);
            if (action.type !== 'replay' || action.mode !== 'step') setToast({ text: message, error: false });
            return { message, id };
        } catch (error) {
            showError(error);
            return undefined;
        }
    }

    function resetDemo() {
        persist(createDemo());
        selectActor(DEMO_IDS.manager);
        setToast({ text: 'Đã khôi phục kịch bản ban đầu.', error: false });
    }

    if (!session) {
        const options = db.accounts.filter((account) => account.active);
        return (
            <main className="signin">
                <section className="signin-card">
                    <img src={`${assets}logo-light.png`} alt={brand} />
                    <h1>Vào phiên demo</h1>
                    <p>Chọn tài khoản để thử một vai trò trong hệ thống.</p>
                    {actorId && <p role="alert" className="inline-warning">Phiên làm việc đã hết hiệu lực.</p>}
                    <div className="signin-options">
                        {options.map((account) => (
                            <button className="button secondary" type="button" onClick={() => selectActor(account.id)} key={account.id}>
                                <Icon name="user" /> <span>{account.name}<small>{roleLabels[account.role]}</small></span>
                            </button>
                        ))}
                    </div>
                    {options.length === 0 && <button className="button primary" onClick={resetDemo}>Khôi phục kịch bản</button>}
                </section>
            </main>
        );
    }

    const scoped: ScopedView = loadView(db, actorId);
    const unread = scoped.alerts.filter((alert) => alert.recipientIds.includes(actorId) && !alert.readBy.includes(actorId)).length;
    const accountOptions = db.accounts.filter((account) => account.active);
    const pageProps: PageProps = {
        page: currentPage,
        id: route.id,
        view: scoped,
        navigate,
        submit,
        recommend(taskId) {
            return recommend(dbRef.current, actorId, taskId);
        },
        report(start, end) {
            try { return summarize(dbRef.current, actorId, Date.parse(start), Date.parse(end)); } catch (error) { showError(error); return undefined; }
        },
    };

    return (
        <div className="app-shell">
            <a className="skip-link" href="#main-content" onClick={(event) => { event.preventDefault(); document.getElementById('main-content')?.focus(); }}>Đến nội dung chính</a>
            {sidebarOpen && <button type="button" className="mobile-scrim" aria-label="Đóng điều hướng" onClick={() => setSidebarOpen(false)} />}
            <aside className={`sidebar ${sidebarOpen ? 'is-open' : ''}`} aria-label="Điều hướng">
                <button className="brand" type="button" onClick={() => navigate(home[session.role])}>
                    <img src={`${assets}logo-light.png`} alt={brand} />
                </button>
                <nav className="nav-list">
                    {roleGroup.map((section) => (
                        <div className="nav-group" key={section.title}>
                            <p>{section.title}</p>
                            {section.links.map((link) => (
                                <a
                                    className={`nav-entry ${currentPage === link.page ? 'active' : ''}`}
                                    href={`#/${link.page}`}
                                    aria-current={currentPage === link.page ? 'page' : undefined}
                                    key={link.page}
                                    onClick={() => setSidebarOpen(false)}
                                >
                                    <Icon name={link.icon} size={18} /><span>{link.title}</span>
                                    {link.page === 'alerts' && unread > 0 && <span className="nav-count">{unread}</span>}
                                </a>
                            ))}
                        </div>
                    ))}
                </nav>
                <div className="sidebar-footer">
                    <span className="demo-indicator"><Icon name="radio" size={17} /></span>
                    <div><strong>Đội xe mô phỏng</strong><small>Fleet &amp; Route Replay</small></div>
                </div>
            </aside>
            <div className="workspace">
                <header className="topbar">
                    <div className="topbar-start">
                        <button type="button" className="icon-button mobile-menu" aria-label="Mở điều hướng" aria-expanded={sidebarOpen} onClick={() => setSidebarOpen(!sidebarOpen)}><Icon name="menu" size={22} /></button>
                        <span className="topbar-product">Quản lý đội xe điện</span>
                        <Icon name="chevron-right" size={14} />
                        <span className="breadcrumb-current">{nav?.title ?? 'Quyền truy cập'}</span>
                    </div>
                    <div className="topbar-end">
                        <span className="scenario-clock"><Icon name="clock" size={16} /> <span title="Giờ kịch bản">{shortTime(new Date(scoped.now).toISOString())}</span></span>
                        {roleGroup.some((group) => group.links.some((link) => link.page === 'alerts')) && (
                            <button type="button" className="icon-button topbar-bell" aria-label={`Cảnh báo pin, ${unread} chưa đọc`} onClick={() => navigate('alerts')}>
                                <Icon name="bell" size={20} />{unread > 0 && <i />}
                            </button>
                        )}
                        <details className="account-menu" key={actorId}>
                            <summary aria-label="Tài khoản và đổi vai trò demo">
                                <span className="avatar">{session.name.trim().split(/\s+/).slice(-2).map((word) => word[0]).join('')}</span>
                                <span className="account-meta"><strong>{session.name}</strong><small>{roleLabels[session.role]}</small></span>
                                <Icon name="chevron-down" size={15} />
                            </summary>
                            <div className="account-popover">
                                <label className="field">
                                    <span>Tài khoản demo</span>
                                    <select value={actorId} onChange={(event) => selectActor(event.target.value)}>
                                        {accountOptions.map((account) => <option key={account.id} value={account.id}>{roleLabels[account.role]} · {account.name}</option>)}
                                    </select>
                                </label>
                                <button type="button" className="button secondary" onClick={() => selectActor('')}><Icon name="logout" size={16} /> Kết thúc phiên</button>
                                {session.role === 'manager' && <button type="button" className="button secondary" onClick={() => setResetConfirm(true)}><Icon name="refresh" size={16} /> Khôi phục dữ liệu mẫu</button>}
                            </div>
                        </details>
                    </div>
                </header>
                <main id="main-content" className="content" tabIndex={-1}>
                    {!nav ? (
                        <Panel><Empty title="Bạn không có quyền mở trang này" description="Chọn một mục trong thanh điều hướng của vai trò hiện tại." /></Panel>
                    ) : currentPage === 'battery' ? (
                        <BatteryConsole key={actorId} />
                    ) : currentPage === 'overview' || currentPage === 'monitoring' ? (
                        <Overview key={`${actorId}:${currentPage}`} {...pageProps} />
                    ) : dispatchPages.has(currentPage) ? (
                        <DispatchPages key={`${actorId}:${currentPage}`} {...pageProps} />
                    ) : (
                        <OperationsPages key={`${actorId}:${currentPage}`} {...pageProps} />
                    )}
                </main>
            </div>
            {toast && (
                <div className={`toast ${toast.error ? 'toast-error' : ''}`} role={toast.error ? 'alert' : 'status'}>
                    <Icon name={toast.error ? 'alert' : 'check-circle'} size={20} />
                    <span>{toast.text}</span>
                    <button className="icon-button" type="button" aria-label="Đóng thông báo" onClick={() => setToast(undefined)}><Icon name="x" size={16} /></button>
                </div>
            )}
            {resetConfirm && (
                <div className="modal-backdrop" onClick={() => setResetConfirm(false)}>
                    <section className="modal" role="alertdialog" aria-modal="true" aria-labelledby="reset-title" onClick={(event) => event.stopPropagation()}>
                        <h2 id="reset-title">Khôi phục kịch bản demo?</h2>
                        <p>Các thay đổi đã thực hiện trên dữ liệu mẫu trong trình duyệt sẽ được xóa.</p>
                        <div className="dialog-actions">
                            <button autoFocus type="button" className="button secondary" onClick={() => setResetConfirm(false)}>Hủy</button>
                            <button type="button" className="button primary" onClick={resetDemo}>Khôi phục</button>
                        </div>
                    </section>
                </div>
            )}
        </div>
    );
}
