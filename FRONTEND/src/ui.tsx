import type { ReactNode } from 'react';
import {
    Activity, ArrowDown, ArrowDownRight, ArrowLeft, ArrowRight, ArrowUp, ArrowUpRight,
    BatteryCharging, BatteryFull, Bell, CalendarDays, Check, ChevronDown, ChevronLeft,
    ChevronRight, CircleAlert, ClipboardList, Clock, Eye, Filter, Gauge, History, LayoutDashboard,
    ListChecks, LogOut, Map, MapPin, Menu, Navigation, Pause, Play, Plus, Radio, RefreshCw,
    Search, Settings, ShieldCheck, Truck, UserRound, Users, Wrench, X, Zap, ChartNoAxesCombined,
} from 'lucide-react';
import type { Action, Candidate, Report, ScopedView } from './domain';

export type PageProps = {
    page: string;
    id?: string;
    view: ScopedView;
    navigate: (page: string, id?: string) => void;
    submit: (action: Action) => { message: string; id?: string } | undefined;
    recommend: (taskId: string) => Candidate[];
    report: (start: string, end: string) => Report | undefined;
};

const icons = {
    activity: Activity, alert: CircleAlert, 'alert-circle': CircleAlert, 'arrow-left': ArrowLeft,
    'arrow-right': ArrowRight, 'arrow-up': ArrowUp, 'arrow-down': ArrowDown, 'arrow-up-right': ArrowUpRight,
    'arrow-down-right': ArrowDownRight, battery: BatteryFull, 'battery-charging': BatteryCharging,
    bell: Bell, calendar: CalendarDays, check: Check, 'check-circle': ShieldCheck,
    'chevron-down': ChevronDown, 'chevron-right': ChevronRight, 'chevron-left': ChevronLeft,
    clipboard: ClipboardList, clock: Clock, dashboard: LayoutDashboard, eye: Eye, filter: Filter,
    gauge: Gauge, history: History, list: ListChecks, logout: LogOut, map: Map, pin: MapPin,
    'map-pin': MapPin, menu: Menu, navigation: Navigation, pause: Pause, play: Play, plus: Plus,
    radio: Radio, refresh: RefreshCw, report: ChartNoAxesCombined, route: Navigation, search: Search,
    settings: Settings, shield: ShieldCheck, truck: Truck, user: UserRound, users: Users,
    wrench: Wrench, x: X, zap: Zap,
};

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
    const Symbol = icons[name as keyof typeof icons] ?? CircleAlert;
    return <Symbol size={size} strokeWidth={1.8} aria-hidden="true" />;
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
    return (
        <header className="page-heading">
            <div>
                <h1>{title}</h1>
                {description && <p>{description}</p>}
            </div>
            {actions && <div className="heading-actions">{actions}</div>}
        </header>
    );
}

export function Panel({ title, subtitle, actions, children, className = '' }: {
    title?: ReactNode;
    subtitle?: ReactNode;
    actions?: ReactNode;
    children: ReactNode;
    className?: string;
}) {
    return (
        <section className={`panel ${className}`}>
            {(title || subtitle || actions) && (
                <header className="panel-heading">
                    <div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>
                    {actions && <div className="panel-actions">{actions}</div>}
                </header>
            )}
            {children}
        </section>
    );
}

export type Tone = 'neutral' | 'green' | 'blue' | 'amber' | 'red' | 'violet';

export function Badge({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
    return <span className={`badge tone-${tone}`}>{children}</span>;
}

export function Empty({ title, description }: { title: string; description?: string }) {
    return (
        <div className="empty">
            <span className="empty-icon"><Icon name="list" size={22} /></span>
            <strong>{title}</strong>
            {description && <p>{description}</p>}
        </div>
    );
}

export const shortTime = (iso: string | number) => new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', hour12: false,
}).format(new Date(iso));

export const dateTime = (iso: string | number) => new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short',
}).format(new Date(iso));
