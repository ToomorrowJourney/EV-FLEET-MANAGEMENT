import { useEffect, useState } from 'react';
import type { FormEvent, ReactNode } from 'react';
import { Icon, PageHeader, Panel } from '../ui';
import { BatteryApiError, batteryGet, batteryPost, useBatteryQuery } from './api';
import type { Identity, Metrics, Pipeline } from './api';
import { DatasetCenter, ReplayCenter } from './BatteryData';
import { AlertCenter, AssessmentCenter } from './BatteryResults';
import { Facts, number, QueryState, StateBadge } from './BatteryUi';
import './battery.css';

const tabs = [
    { id: 'pipeline', title: 'Đường ống', icon: 'activity' },
    { id: 'datasets', title: 'Dữ liệu', icon: 'clipboard' },
    { id: 'replay', title: 'Phiên phát lại', icon: 'radio' },
    { id: 'results', title: 'Kết quả IFD', icon: 'gauge' },
    { id: 'alerts', title: 'Cảnh báo', icon: 'bell' },
] as const;
type Tab = (typeof tabs)[number]['id'];

function PipelineOverview({ revision }: { revision: number }) {
    const status = useBatteryQuery<Pipeline>('/pipeline/status', revision);
    const metrics = useBatteryQuery<Metrics>('/pipeline/metrics', revision);
    const counters = metrics.data?.run;
    const active = status.data?.workers.filter((worker) => worker.active) ?? [];
    const stats = [
        ['Kafka đã xác nhận', counters?.broker_ack, 'radio', 'blue'],
        ['Mẫu đã xử lý', counters?.processed, 'check-circle', 'green'],
        ['Mẫu cách ly', counters?.quarantined, 'shield', 'amber'],
        ['Lỗi xử lý', counters?.failed, 'alert', 'red'],
    ] as const;
    return <div className="battery-stack">
        {metrics.error && <QueryState {...metrics}/>}
        <div className="kpi-grid battery-kpis">{stats.map(([label,count,icon,tone]) =>
            <article className="kpi-card" key={label}><span className="kpi-title">{label}</span>
                <span className={'kpi-icon tone-' + tone}><Icon name={icon} size={20}/></span><strong>{number(count)}</strong></article>
        )}</div>
        <div className="battery-panel-grid">
            <Panel title="Dịch vụ và worker">
                {status.data ? <Facts rows={[
                    ['PostgreSQL', <StateBadge value={status.data.database}/>],
                    ['Kafka', <StateBadge value={status.data.kafka}/>],
                    ['Worker đang hoạt động', number(active.length)],
                    ...active.map((worker): [string,ReactNode] => [worker.worker, <StateBadge value="READY"/>]),
                ]}/> : <QueryState {...status}/>}
            </Panel>
            <Panel title="Chuyển giao cảnh báo">
                {metrics.data?.outbox.length
                    ? <Facts rows={metrics.data.outbox.map(({ status, total }) => [status, <span className="actions"><StateBadge value={status}/><strong>{number(total)}</strong></span>])}/>
                    : <QueryState {...metrics} empty="Chưa có thông điệp"/>}
            </Panel>
        </div>
    </div>;
}

export function LoginCard({ onLogin, title = 'Đăng nhập dịch vụ pin', subtitle = 'Dùng tài khoản quản trị do backend phân hệ pin cấp.' }: {
    onLogin: (account: Identity) => void; title?: string; subtitle?: string;
}) {
    const [error, setError] = useState('');
    const [pending, setPending] = useState(false);
    async function login(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pending) return;
        const fields = new FormData(event.currentTarget);
        setPending(true);
        setError('');
        try {
            const account = await batteryPost<Identity>('/auth/login', { username: fields.get('username'), password: fields.get('password') });
            onLogin(account);
        } catch (failure) {
            setError(failure instanceof Error ? failure.message : 'Yêu cầu đăng nhập chưa hoàn tất.');
        } finally { setPending(false); }
    }
    return <Panel title={title} subtitle={subtitle} className="battery-login">
        <form className="battery-login-form" onSubmit={login}>
            <label className="field">Tên tài khoản<input name="username" autoComplete="username" required maxLength={100}/></label>
            <label className="field">Mật khẩu<input name="password" autoComplete="current-password" type="password" required maxLength={512}/></label>
            {error && <p className="battery-message is-error" role="alert">{error}</p>}
            <button className="button primary" type="submit" disabled={pending}>{pending ? 'Đang đăng nhập…' : title}<Icon name="arrow-right" size={16}/></button>
        </form>
    </Panel>;
}

export function BatteryConsole() {
    const [identity, setIdentity] = useState<Identity | null | undefined>(undefined);
    const [connectError, setConnectError] = useState('');
    const [connectRevision, setConnectRevision] = useState(0);
    const [revision, setRevision] = useState(0);
    const [tab, setTab] = useState<Tab>('pipeline');
    const [resultsRun, setResultsRun] = useState<string>();
    const [flash, setFlash] = useState<{ error?: boolean; text: string }>();

    useEffect(() => {
        const controller = new AbortController();
        batteryGet<Identity>('/auth/me', controller.signal)
            .then(setIdentity)
            .catch((error: unknown) => {
                if (controller.signal.aborted) return;
                setIdentity(null);
                if (!(error instanceof BatteryApiError && error.status === 401)) {
                    setConnectError(error instanceof Error ? error.message : 'Chưa kết nối được dịch vụ pin.');
                }
            });
        return () => controller.abort();
    }, [connectRevision]);

    async function action(run: () => Promise<string>) {
        try {
            setFlash({ text: await run() });
            setRevision((previous) => previous + 1);
        } catch (failure) {
            if (failure instanceof BatteryApiError && failure.status === 401) setIdentity(null);
            setFlash({ error: true, text: failure instanceof Error ? failure.message : 'Yêu cầu chưa hoàn tất.' });
        }
    }
    function refresh() {
        if (identity) {
            setRevision((previous) => previous + 1);
        } else {
            setIdentity(undefined);
            setConnectError('');
            setConnectRevision((previous) => previous + 1);
        }
    }
    function results(id: string) {
        setResultsRun(id);
        setTab('results');
    }
    async function logout() {
        if (!identity) return;
        await action(async () => {
            await batteryPost('/auth/logout', undefined, identity.csrf_token);
            setIdentity(null);
            return 'Đã kết thúc phiên quản trị pin.';
        });
    }
    const permitted = identity?.role_code === 'ADMIN';

    return <div className="battery-console">
        <PageHeader title="Phân tích pin" description="Dữ liệu CELL, suy luận IFD và cảnh báo từ dịch vụ pin."
            actions={<>
                <button type="button" className="button secondary" onClick={refresh}><Icon name="refresh" size={16}/> Làm mới</button>
                {identity && <button type="button" className="button secondary" onClick={() => void logout()}><Icon name="logout" size={16}/> Đăng xuất dịch vụ pin</button>}
            </>}/>
        {flash && <div className={'battery-message' + (flash.error ? ' is-error' : ' is-success')} role={flash.error ? 'alert' : 'status'}>
            <span>{flash.text}</span><button type="button" className="icon-button" aria-label="Đóng thông báo" onClick={() => setFlash(undefined)}><Icon name="x" size={16}/></button>
        </div>}
        {identity === undefined && <Panel><QueryState loading/></Panel>}
        {identity === null && <>{connectError && <p className="battery-message is-error" role="alert">{connectError}</p>}
            <LoginCard onLogin={(account) => { setIdentity(account); setConnectError(''); setFlash(undefined); }}/>
        </>}
        {identity && !permitted && <Panel><QueryState loading={false} error="Tài khoản này chưa có quyền quản trị phân hệ pin."/></Panel>}
        {identity && permitted && <>
            <div className="battery-session"><Icon name="shield" size={16}/><span>{identity.display_name} · Phiên quản trị dịch vụ pin</span></div>
            <nav className="battery-nav" aria-label="Chức năng phân hệ pin">{tabs.map((entry) =>
                <button type="button" className={tab === entry.id ? 'is-selected' : ''} aria-pressed={tab === entry.id} key={entry.id}
                    onClick={() => { setTab(entry.id); if (entry.id === 'results') setResultsRun(undefined); }}>
                    <Icon name={entry.icon} size={17}/>{entry.title}
                </button>
            )}</nav>
            {tab === 'pipeline' && <PipelineOverview revision={revision}/>}
            {tab === 'datasets' && <DatasetCenter csrf={identity.csrf_token} revision={revision} action={action}/>}
            {tab === 'replay' && <ReplayCenter csrf={identity.csrf_token} revision={revision} action={action} results={results}/>}
            {tab === 'results' && <AssessmentCenter key={resultsRun ?? 'all'} runId={resultsRun} revision={revision}/>}
            {tab === 'alerts' && <AlertCenter revision={revision}/>}
        </>}
    </div>;
}

