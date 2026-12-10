import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { Icon, Panel, dateTime } from '../ui';
import { batteryGet, batteryPost, useBatteryQuery } from './api';
import type { Catalog, Dataset, ImportReceipt, Job, Quality, ReplayReceipt, Run, Source, Versions } from './api';
import { DataTable, DetailDialog, Facts, number, QueryState, shortId, StateBadge } from './BatteryUi';

export type SectionProps = {
    csrf: string;
    revision: number;
    action: (run: () => Promise<string>) => Promise<void>;
};

function QualityDetail({ id, close, revision }: { id: string; close: () => void; revision: number }) {
    const query = useBatteryQuery<Quality>('/datasets/' + id + '/quality-report', revision);
    const quality = query.data;
    return <DetailDialog title="Báo cáo chất lượng" onClose={close}>
        {quality ? <>
            <Facts rows={[
                ['Kết quả', <StateBadge value={quality.passed ? 'SUCCESS' : 'REJECTED'} />],
                ['Tổng số dòng', number(quality.total_rows)], ['Dòng hợp lệ', number(quality.valid_rows)],
                ['Dòng lỗi', number(quality.invalid_rows)], ['Dòng cảnh báo', number(quality.warning_rows)],
                ['Dòng lặp', number(quality.details.duplicate_rows ?? 0)], ['Số chuỗi', number(Object.keys(quality.details.series ?? {}).length)],
            ]}/>
            {quality.issues.length > 0 && <DataTable columns={['Vị trí', 'Quy tắc', 'Trường']}>
                {quality.issues.map((issue, index) => <tr key={index}><td>{issue.raw_locator}</td><td>{issue.code}</td><td>{issue.field}</td></tr>)}
            </DataTable>}
        </> : <QueryState {...query} />}
    </DetailDialog>;
}

export function DatasetCenter({ csrf, revision, action }: SectionProps) {
    const sources = useBatteryQuery<Source[]>('/sources', revision);
    const [sourceId, setSourceId] = useState('');
    const selected = sources.data?.find((source) => source.source_id === sourceId);
    const [detail, setDetail] = useState<string>();
    const [jobId, setJobId] = useState<string>();
    const [job, setJob] = useState<Job>();
    const importFinished = job && ['SUCCEEDED','FAILED','CANCELLED'].includes(job.status);
    const datasets = useBatteryQuery<Dataset[]>('/datasets', revision * 2 + Number(Boolean(importFinished)));
    const [uploading, setUploading] = useState(false);
    const form = useRef<HTMLFormElement>(null);

    useEffect(() => {
        if (!jobId) return;
        const controller = new AbortController();
        const refresh = () => batteryGet<Job>('/jobs/' + jobId, controller.signal)
            .then((next) => {
                setJob(next);
                if (['SUCCEEDED','FAILED','CANCELLED'].includes(next.status)) window.clearInterval(timer);
            }).catch(() => {});
        const timer = window.setInterval(refresh, 1700);
        void refresh();
        return () => { controller.abort(); window.clearInterval(timer); };
    }, [jobId]);

    async function upload(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (uploading) return;
        const fields = new FormData(event.currentTarget);
        if (!fields.get('sheet')) fields.delete('sheet');
        setUploading(true);
        try {
            await action(async () => {
                const ticket = await batteryPost<ImportReceipt>('/datasets/import', fields, csrf, crypto.randomUUID());
                if (form.current) {
                    const file = form.current.elements.namedItem('file');
                    if (file instanceof HTMLInputElement) file.value = '';
                }
                setJob(undefined);
                setJobId(ticket.job_id);
                return 'Đã nhận tệp và xếp hàng kiểm tra.';
            });
        } finally {
            setUploading(false);
        }
    }

    return <div className="battery-stack">
        <Panel title="Nhập dữ liệu" subtitle="Chọn ánh xạ nguồn tương ứng với định dạng và cấp đo của tệp.">
            <form ref={form} className="battery-grid-form" onSubmit={upload}>
                <label className="field">Nguồn<select required name="source_id" value={sourceId} onChange={(event) => setSourceId(event.target.value)}>
                    <option value="">Chọn nguồn đã cấu hình</option>
                    {sources.data?.filter((s) => s.status === 'ACTIVE').map((s) => <option value={s.source_id} key={s.source_id}>{s.source_name}</option>)}
                </select></label>
                <label className="field">Tên bộ dữ liệu<input name="dataset_name" required maxLength={200} placeholder="Ví dụ PyBaMM vận hành bình thường" /></label>
                <label className="field">Phiên bản<input name="version_tag" required maxLength={50} placeholder="Ví dụ v1" /></label>
                <label className="field">Tệp nguồn<input key={selected?.mapping_config.reader.format} type="file" name="file" required
                    accept={selected ? '.' + selected.mapping_config.reader.format : '.csv,.xlsx,.parquet'} /></label>
                {selected?.mapping_config.reader.format === 'xlsx' && <label className="field">Tên sheet<input name="sheet" maxLength={128} /></label>}
                <button type="submit" className="button primary" disabled={!selected || uploading}><Icon name="arrow-up" size={17} />{uploading ? 'Đang nhập…' : 'Nhập tệp'}</button>
            </form>
            {jobId && <div className="battery-job" role="status"><code>{shortId(jobId)}</code><StateBadge value={job?.status ?? 'PENDING'}/>
                <span>{number(job?.progress_percent ?? 0)}%</span>{job?.error_code && <span>{job.error_code}</span>}
            </div>}
        </Panel>
        <Panel title="Phiên bản dữ liệu">
            {datasets.data?.length ? <DataTable columns={['Bộ dữ liệu','Phiên bản','Tạo lúc','Trạng thái','Thao tác']}>
                {datasets.data.map((row) => <tr key={row.dataset_version_id}>
                    <td><strong>{row.dataset_name}</strong></td><td>{row.version_tag}</td><td>{dateTime(row.created_at)}</td>
                    <td><StateBadge value={row.status}/></td><td><div className="actions">
                        <button type="button" className="button small secondary" disabled={['DRAFT','VALIDATING'].includes(row.status)} onClick={() => setDetail(row.dataset_version_id)}>Báo cáo chất lượng</button>
                        {row.status === 'READY' && <button type="button" className="button small primary" onClick={() => void action(async () => {
                            await batteryPost('/datasets/' + row.dataset_version_id + '/publish', undefined, csrf);
                            return 'Đã công bố phiên bản.';
                        })}>Công bố</button>}
                    </div></td>
                </tr>)}
            </DataTable> : <QueryState {...datasets} empty="Chưa nhập bộ dữ liệu nào" />}
        </Panel>
        <Panel title="Ánh xạ nguồn">
            {sources.data?.length ? <DataTable columns={['Nguồn','Xuất xứ','Cấp đo','Định dạng','Phiên bản']}>
                {sources.data.map((s) => <tr key={s.source_id}><td>{s.source_name}</td><td><StateBadge value={s.source_type}/></td>
                    <td>{s.mapping_config.measurement_level}</td><td>{s.mapping_config.reader.format.toUpperCase()}</td>
                    <td>{s.mapping_config.mapping_version}</td></tr>)}
            </DataTable> : <QueryState {...sources} />}
        </Panel>
        {detail && <QualityDetail id={detail} close={() => setDetail(undefined)} revision={revision}/>}
    </div>;
}

function RunDetail({ id, close, results, revision }: { id: string; close: () => void; results: (id: string) => void; revision: number }) {
    const run = useBatteryQuery<Run>('/replay-runs/' + id, revision);
    const row = run.data;
    return <DetailDialog title="Chi tiết phiên phát lại" onClose={close}>
        {row ? <>
            <Facts rows={[
                ['Phiên', id], ['Trạng thái', <StateBadge value={row.status}/>],
                ['Mô hình', row.model_version_id], ['Chính sách', row.policy_version_id],
                ['Số mẫu dự kiến', number(row.config_snapshot.expected)], ['Kafka xác nhận', number(row.counters?.broker_ack)],
                ['Đã đối soát', number(row.counters?.reconciled)], ['Cách ly', number(row.counters?.quarantined)],
                ['Lỗi', number(row.counters?.failed)], ['Trùng / xung đột', number(row.counters?.duplicates) + ' / ' + number(row.counters?.conflicts)],
                ['Tồn đọng', number(row.counters?.backlog)],
            ]}/>
            <button type="button" className="button primary" onClick={() => { close(); results(id); }}>Xem kết quả của phiên <Icon name="arrow-right" size={16}/></button>
        </> : <QueryState {...run}/>}
    </DetailDialog>;
}

function seriesName(series: string) {
    try {
        const keys: unknown = JSON.parse(series);
        return Array.isArray(keys) ? keys.join(' / ') : series;
    } catch {
        return series;
    }
}

export function ReplayCenter({ csrf, revision, action, results }: SectionProps & { results: (id: string) => void }) {
    const datasets = useBatteryQuery<Dataset[]>('/datasets', revision);
    const catalog = useBatteryQuery<Catalog>('/catalog', revision);
    const [dataset, setDataset] = useState('');
    const selected = datasets.data?.find((row) => row.dataset_version_id === dataset);
    const profile = selected?.profile_id;
    const quality = useBatteryQuery<Quality>(dataset ? '/datasets/' + dataset + '/quality-report' : null, revision);
    const [override, setOverride] = useState(false);
    const modelQuery = useBatteryQuery<Versions[]>(override && profile ? '/model-versions?profile_id=' + profile : null, revision);
    const policyQuery = useBatteryQuery<Versions[]>(override && profile ? '/policy-versions?profile_id=' + profile : null, revision);
    const [count, setCount] = useState(0);
    const runs = useBatteryQuery<Run[]>('/replay-runs', revision + count);
    const [detail, setDetail] = useState<string>();
    const [creating, setCreating] = useState(false);
    const series = Object.entries(quality.data?.details.series ?? {});
    const hasActiveRuns = runs.data?.some((run) => ['CREATED','RUNNING','STOP_REQUESTED'].includes(run.status)) ?? false;

    useEffect(() => {
        if (!hasActiveRuns) return;
        const handle = window.setInterval(() => setCount((previous) => previous + 1), 2400);
        return () => window.clearInterval(handle);
    }, [hasActiveRuns]);

    async function create(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (creating) return;
        const fields = new FormData(event.currentTarget);
        const limit = fields.get('max_rows');
        const body = {
            dataset_version_id: dataset, use_default: !override, speed: Number(fields.get('speed')),
            max_rows: limit ? Number(limit) : null,
            mappings: [{ series_id: fields.get('series'), vehicle_id: fields.get('vehicle'), battery_id: fields.get('battery') }],
            ...(override ? { model_version_id: fields.get('model'), policy_version_id: fields.get('policy') } : {}),
        };
        setCreating(true);
        try {
            await action(async () => {
                const receipt = await batteryPost<ReplayReceipt>('/replay-runs',body,csrf,crypto.randomUUID());
                setDetail(receipt.run_id);
                return 'Đã tạo phiên phát lại.';
            });
        } finally { setCreating(false); }
    }

    return <div className="battery-stack">
        <Panel title="Tạo phiên phát lại" subtitle="Chọn một chuỗi nguồn và cặp xe/pin tương thích." actions={<StateBadge value="SIMULATED"/>}>
            <form className="battery-grid-form" onSubmit={create}>
                <label className="field">Bộ dữ liệu<select required value={dataset} onChange={(event) => setDataset(event.target.value)}>
                    <option value="">Chọn bộ đã công bố</option>
                    {datasets.data?.filter((d) => d.status === 'PUBLISHED').map((d) => <option value={d.dataset_version_id} key={d.dataset_version_id}>{d.dataset_name} · {d.version_tag}</option>)}
                </select></label>
                <label className="field">Chuỗi nguồn<select key={dataset} name="series" required>
                    {series.length === 0 && <option value="">{quality.loading ? 'Đang đọc chuỗi…' : 'Chọn bộ dữ liệu trước'}</option>}
                    {series.map(([id, item]) => <option key={id} value={id}>{seriesName(id)} · {number(item.count)} mẫu</option>)}
                </select></label>
                <label className="field">Xe<select name="vehicle" required>{catalog.data?.vehicles.map((v) => <option key={v.vehicle_id}>{v.vehicle_id}</option>)}</select></label>
                <label className="field">Pin<select key={profile} name="battery" required>{catalog.data?.batteries.filter((b) => b.profile_id === profile)
                    .map((b) => <option value={b.battery_id} key={b.battery_id}>{b.battery_id}</option>)}</select></label>
                <label className="field">Tốc độ phát<input name="speed" required type="number" min="0.001" max="1000" step="0.001" defaultValue={1}/></label>
                <label className="field">Giới hạn mỗi chuỗi<input name="max_rows" type="number" min="1" max="250000" placeholder="Toàn bộ chuỗi"/></label>
                <label className="battery-checkbox"><input checked={override} type="checkbox" onChange={(event) => setOverride(event.target.checked)}/> Chọn mô hình và chính sách</label>
                {override && <>
                    <label className="field">Mô hình<select name="model" required>{modelQuery.data?.filter((m) => m.status === 'VALIDATED').map((m) =>
                        <option key={m.model_version_id} value={m.model_version_id}>{m.model_name} · {m.version_tag}</option>)}</select></label>
                    <label className="field">Chính sách<select name="policy" required>{policyQuery.data?.filter((p) => p.status === 'PUBLISHED').map((p) =>
                        <option key={p.policy_version_id} value={p.policy_version_id}>{p.policy_name} · {p.version_tag}</option>)}</select></label>
                </>}
                <button type="submit" className="button primary" disabled={!series.length || creating}><Icon name="play" size={16}/>{creating ? 'Đang tạo…' : 'Bắt đầu phát'}</button>
            </form>
        </Panel>
        <Panel title="Lịch sử phát lại">
            {runs.data?.length ? <DataTable columns={['Phiên','Tạo lúc','Dự kiến','Trạng thái','Thao tác']}>
                {runs.data.map((run) => <tr key={run.run_id}><td>
                    <button type="button" className="table-link" onClick={() => setDetail(run.run_id)}><code>{shortId(run.run_id)}</code></button>
                </td><td>{dateTime(run.created_at)}</td><td>{number(run.config_snapshot.expected)}</td><td><StateBadge value={run.status}/></td>
                    <td><div className="actions">
                        <button className="button small secondary" type="button" onClick={() => results(run.run_id)}>Kết quả</button>
                        {['CREATED','RUNNING','STOP_REQUESTED'].includes(run.status) && <button type="button" className="button small danger" disabled={run.status==='STOP_REQUESTED'}
                            onClick={() => void action(async () => {
                                await batteryPost('/replay-runs/' + run.run_id + '/stop',undefined,csrf);
                                return 'Đã gửi yêu cầu dừng.';
                            })}>Dừng</button>}
                    </div></td></tr>)}
            </DataTable> : <QueryState {...runs} empty="Chưa có phiên phát lại" />}
        </Panel>
        {detail && <RunDetail id={detail} close={() => setDetail(undefined)} results={results} revision={revision + count}/>}
    </div>;
}

