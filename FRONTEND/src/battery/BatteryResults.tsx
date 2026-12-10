import { useState } from 'react';
import type { FormEvent } from 'react';
import { Icon, Panel, dateTime } from '../ui';
import { batteryGet, useBatteryQuery } from './api';
import type { Alert, Catalog, Delivery, Evidence, Page, Prediction, Quarantine, Telemetry } from './api';
import { DataTable, DetailDialog, Facts, number, QueryState, shortId, StateBadge } from './BatteryUi';

function PredictionDetail({ id, close }: { id: string; close: () => void }) {
    const query = useBatteryQuery<Evidence>('/predictions/' + id + '/evidence');
    const evidence = query.data;
    return <DetailDialog title="Bằng chứng đánh giá" onClose={close}>
        {evidence ? <Facts rows={[
            ['Nhãn', <StateBadge value={evidence.prediction.predicted_label ?? evidence.prediction.processing_status}/>],
            ['Nguồn', <StateBadge value={evidence.event.raw_payload.source_type}/>],
            ['Thời điểm đo', dateTime(evidence.event.event_time)], ['Đánh giá lúc', dateTime(evidence.prediction.evaluated_at)],
            ['Điện áp', evidence.telemetry ? number(evidence.telemetry.voltage_v) + ' V' : '—'],
            ['Nhiệt độ', evidence.telemetry ? number(evidence.telemetry.temperature_c) + ' °C' : '—'],
            ['Thời gian suy luận', evidence.prediction.inference_ms == null ? '—' : number(evidence.prediction.inference_ms) + ' ms'],
            ['Phiếu mô hình', Object.entries(evidence.prediction.model_votes).map(([name, vote]) => name + ' · ' + vote).join(' / ') || '—'],
            ['Mã lỗi', evidence.prediction.reason_code], ['Mô hình', evidence.model_version_id],
            ['Chính sách', evidence.policy_version_id], ['Phiên bản nguồn', evidence.dataset_version_id],
            ['ID mẫu nguồn', evidence.source_sample_id], ['Vị trí trong tệp', evidence.raw_locator],
            ['ID sự kiện', evidence.prediction.event_id],
        ]}/> : <QueryState {...query}/>}
    </DetailDialog>;
}

function Trend({ items, measure, title, unit }: { items: Telemetry[]; measure: 'voltage_v' | 'temperature_c'; title: string; unit: string }) {
    const rows = items.slice(0, 50).reverse();
    if (!rows.length) return null;
    const values = rows.map((row) => row[measure]);
    const min = Math.min(...values), max = Math.max(...values);
    const points = values.map((value, i) => `${10 + i * 280 / Math.max(1, values.length - 1)},${max === min ? 47 : 79 - 63 * (value - min) / (max - min)}`);
    return <figure className="battery-trend">
        <figcaption><span>{title}</span><strong>{number(values.at(-1))} {unit}</strong></figcaption>
        <svg viewBox="0 0 300 95" role="img" aria-label={title + ' của các mẫu gần nhất, từ ' + number(min) + ' đến ' + number(max) + ' ' + unit}>
            <path d="M 10 16 H 290 M 10 47 H 290 M 10 79 H 290" fill="none" stroke="#dbe9df"/>
            {points.length > 1 ? <polyline points={points.join(' ')} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round"/>
                : <circle cx="10" cy="47" r="3" fill="currentColor"/>}
        </svg>
        <div><span>{dateTime(rows[0].event_time)}</span><span>{dateTime(rows.at(-1)!.event_time)}</span></div>
    </figure>;
}

export function AssessmentCenter({ runId, revision }: { runId?: string; revision: number }) {
    const [filters, setFilters] = useState(() => runId ? 'run_id=' + encodeURIComponent(runId) + '&include_replay=true' : '');
    const [detail, setDetail] = useState<string>();
    const [pages, setPages] = useState<{ filters: string; revision: number; items: Prediction[]; cursor: string | null }>();
    const [paging, setPaging] = useState(false);
    const [pagingError, setPagingError] = useState('');
    const catalog = useBatteryQuery<Catalog>('/catalog', revision);
    const path = filters ? '?' + filters : '';
    const prediction = useBatteryQuery<Page<Prediction>>('/predictions' + path, revision);
    const telemetry = useBatteryQuery<Page<Telemetry>>('/telemetry' + path, revision);
    const conditions = new URLSearchParams(filters);
    const scoped = conditions.has('run_id') || conditions.has('vehicle_id');
    const activePage = pages?.filters === filters && pages.revision === revision ? pages : undefined;
    const items = activePage?.items ?? prediction.data?.items ?? [];
    const cursor = activePage ? activePage.cursor : prediction.data?.next_cursor;

    function filter(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const fields = new FormData(event.currentTarget);
        const params = new URLSearchParams();
        for (const [name, value] of fields) {
            if (typeof value === 'string' && value) {
                params.set(name, name === 'from' || name === 'to' ? new Date(value + '+07:00').toISOString() : value);
            }
        }
        if (runId) params.set('run_id', runId);
        setPagingError('');
        setPages(undefined);
        setFilters(params.toString());
    }

    async function nextPage() {
        if (!cursor || paging) return;
        setPaging(true);
        setPagingError('');
        try {
            const params = new URLSearchParams(filters);
            params.set('cursor', cursor);
            const next = await batteryGet<Page<Prediction>>('/predictions?' + params);
            setPages({ filters, revision, items: [...items, ...next.items], cursor: next.next_cursor });
        } catch (error) {
            setPagingError(error instanceof Error ? error.message : 'Chưa đọc được trang kế tiếp.');
        } finally { setPaging(false); }
    }

    return <div className="battery-stack">
        <Panel title="Tra cứu kết quả" actions={runId && <span className="battery-run-label">Phiên <code>{shortId(runId)}</code></span>}>
            <form className="battery-grid-form" onSubmit={filter}>
                <label className="field">Xe<select name="vehicle_id"><option value="">Tất cả xe</option>
                    {catalog.data?.vehicles.map((v) => <option key={v.vehicle_id}>{v.vehicle_id}</option>)}</select></label>
                <label className="field">Pin<select name="battery_id"><option value="">Tất cả pin</option>
                    {catalog.data?.batteries.map((b) => <option key={b.battery_id}>{b.battery_id}</option>)}</select></label>
                <label className="field">Từ (UTC+7)<input name="from" type="datetime-local"/></label>
                <label className="field">Đến trước (UTC+7)<input name="to" type="datetime-local"/></label>
                <label className="battery-checkbox"><input type="checkbox" name="include_replay" value="true" defaultChecked={Boolean(runId)}/> Gồm dữ liệu phát lại</label>
                <button type="submit" className="button primary"><Icon name="filter" size={16}/> Áp dụng bộ lọc</button>
            </form>
        </Panel>
        {scoped && Boolean(telemetry.data?.items.length) && <div className="battery-trend-grid">
            <Trend items={telemetry.data!.items} measure="voltage_v" title="Điện áp cell" unit="V"/>
            <Trend items={telemetry.data!.items} measure="temperature_c" title="Nhiệt độ cell" unit="°C"/>
        </div>}
        <Panel title="Kết quả suy luận">
            {items.length ? <DataTable columns={['Thời điểm đo','Xe / pin','Nguồn','Kết quả','Mô hình / chính sách','Chi tiết']}>
                {items.map((row) => <tr key={row.prediction_id}>
                    <td>{dateTime(row.event_time)}</td><td><strong>{row.vehicle_id}</strong><small>{row.battery_id}</small></td>
                    <td><StateBadge value={row.source_type}/>{row.is_replay && <small>Phát lại</small>}</td>
                    <td><StateBadge value={row.predicted_label ?? row.processing_status}/></td>
                    <td><code>{shortId(row.model_version_id)} / {shortId(row.policy_version_id)}</code></td>
                    <td><button className="button small secondary" onClick={() => setDetail(row.prediction_id)}>Xem mẫu</button></td>
                </tr>)}
            </DataTable> : <QueryState {...prediction} empty="Chưa có kết quả trong phạm vi này"/>}
            {pagingError && <p className="battery-message is-error" role="alert">{pagingError}</p>}
            {cursor && <div className="form-actions"><button type="button" className="button secondary" disabled={paging} onClick={() => void nextPage()}>{paging ? 'Đang tải…' : 'Xem thêm'}</button></div>}
        </Panel>
        {detail && <PredictionDetail id={detail} close={() => setDetail(undefined)}/>}
    </div>;
}

function AlertDetails({ id, close }: { id: string; close: () => void }) {
    const event = useBatteryQuery<Alert>('/alerts/' + id);
    const deliveries = useBatteryQuery<Delivery[]>('/alerts/' + id + '/deliveries');
    return <DetailDialog title="Chi tiết đợt cảnh báo" onClose={close}>
        {event.data && <Facts rows={[
            ['ID cảnh báo', event.data.alert_id], ['Xe / pin', event.data.vehicle_id + ' / ' + event.data.battery_id],
            ['Mức độ', <StateBadge value={event.data.severity}/>], ['Trạng thái', <StateBadge value={event.data.technical_status}/>],
            ['Chính sách', event.data.policy_version_id], ['Số bằng chứng', number(event.data.evidence?.length)],
            ['ID đánh giá', event.data.evidence?.map((row) => shortId(row.prediction_id)).join(', ')],
        ]}/>}
        {deliveries.data?.length ? deliveries.data.map((row) => <section className="battery-delivery" key={row.delivery_id}>
            <h3>Chuyển giao {row.destination}</h3>
            <Facts rows={[
                ['ID gửi', row.delivery_id], ['Trạng thái', <StateBadge value={row.status}/>], ['Biên nhận', row.receipt_reference],
                ['Nhận lúc', row.acknowledged_at ? dateTime(row.acknowledged_at) : null],
                ['Số lần gửi', number(row.attempt_count)], ['Lỗi gần nhất', row.last_error],
            ]}/>
            {row.attempts.length > 0 && <DataTable columns={['Lần thử','HTTP','Kết quả']}>
                {row.attempts.map((attempt) => <tr key={attempt.attempt_no}><td>{attempt.attempt_no}</td>
                    <td>{attempt.http_status ?? '—'}</td><td><StateBadge value={attempt.outcome}/></td></tr>)}
            </DataTable>}
        </section>) : <QueryState {...deliveries} empty="Chưa có thông điệp chuyển giao"/>}
    </DetailDialog>;
}

export function AlertCenter({ revision }: { revision: number }) {
    const [includeReplay, setIncludeReplay] = useState(false);
    const [alert, setAlert] = useState<string>();
    const [errors, setErrors] = useState(false);
    const events = useBatteryQuery<Alert[]>('/alerts?include_replay=' + includeReplay, revision);
    const quarantine = useBatteryQuery<Quarantine[]>(errors ? '/quarantine?limit=50' : null, revision);
    return <div className="battery-stack">
        <Panel title="Cảnh báo và chuyển giao" actions={<label className="battery-checkbox"><input type="checkbox" checked={includeReplay}
            onChange={(event) => setIncludeReplay(event.target.checked)}/> Gồm dữ liệu phát lại</label>}>
            {events.data?.length ? <DataTable columns={['Mở lúc','Xe / pin','Nguồn','Mức độ','Chuyển giao','Chi tiết']}>
                {events.data.map((row) => <tr key={row.alert_id}><td>{dateTime(row.opened_at)}</td><td><strong>{row.vehicle_id}</strong><small>{row.battery_id}</small></td>
                    <td><StateBadge value={row.source_type}/></td><td><StateBadge value={row.severity}/></td>
                    <td><StateBadge value={row.delivery_status}/>{row.receipt_reference && <small>{shortId(row.receipt_reference)}</small>}</td>
                    <td><button type="button" className="button small secondary" onClick={() => setAlert(row.alert_id)}>Chi tiết chuyển giao</button></td></tr>)}
            </DataTable> : <QueryState {...events} empty="Chưa có cảnh báo trong phạm vi này"/>}
        </Panel>
        <Panel title="Mẫu cách ly" actions={<button type="button" className="button small secondary" aria-expanded={errors} onClick={() => setErrors(!errors)}>{errors ? 'Thu gọn' : 'Xem mẫu cách ly'}</button>}>
            {errors && (quarantine.data?.length ? <DataTable columns={['Thời điểm','ID sự kiện','Mã lỗi','Giai đoạn','Vị trí Kafka']}>
                {quarantine.data.map((row) => <tr key={row.quarantine_id}><td>{dateTime(row.created_at)}</td><td><code>{row.event_id ?? '—'}</code></td>
                    <td>{row.error_code}</td><td>{row.stage}</td><td>{row.kafka_topic ?? '—'} {row.kafka_partition ?? ''}/{row.kafka_offset ?? ''}</td></tr>)}
            </DataTable> : <QueryState {...quarantine} empty="Chưa có mẫu cách ly"/>)}
        </Panel>
        {alert && <AlertDetails id={alert} close={() => setAlert(undefined)}/>}
    </div>;
}

