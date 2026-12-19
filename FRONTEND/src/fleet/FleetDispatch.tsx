import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Badge, Empty, Icon, PageHeader, Panel } from '../ui';
import { LoginCard } from '../battery/BatteryConsole';
import { BatteryApiError, batteryPost, useBatteryQuery, type Identity } from '../battery/api';
import { GoogleMapsAttribution, PlacePicker, type Place } from './PlacePicker';
import type { Candidate, Catalog, PlanInput, Preview, Schedule, TaskView } from './contracts';
import './fleet.css';

const clock = new Intl.DateTimeFormat('vi-VN', {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
});
const quantity = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
const reasons: Record<string, string> = {
    NO_ROUTE: 'Không tìm thấy tuyến qua các điểm đã chọn.',
    GOOGLE_KEY_REQUIRED: 'Máy chủ chưa cấu hình quyền định tuyến Google.',
    GOOGLE_ACCESS_DENIED: 'Google chưa cấp quyền cho cấu hình máy chủ.',
    GOOGLE_QUOTA: 'Đã hết hạn mức gọi định tuyến Google.',
    ROUTING_RATE_LIMIT: 'Đã đạt giới hạn tìm tuyến. Hãy thử lại sau.',
    ROUTING_TIMEOUT: 'Dịch vụ định tuyến phản hồi quá chậm.',
    ROUTING_NETWORK: 'Chưa kết nối được với dịch vụ định tuyến.',
    ROUTING_BAD_RESPONSE: 'Dịch vụ định tuyến trả dữ liệu thiếu hoặc không hợp lệ.',
    ROUTING_UPSTREAM_UNAVAILABLE: 'Dịch vụ định tuyến đang gián đoạn.',
    ROUTING_REQUEST_REJECTED: 'Dịch vụ định tuyến không chấp nhận các điểm đã chọn.',
    GOOGLE_PREVIEW_ONLY: 'Tuyến Google dùng để xem trước và lưu nháp. Kiểm tra phân công dùng nguồn tuyến mô phỏng độc lập.',
    CANDIDATE_REQUIRED: 'Chọn xe và tài xế để kiểm tra điều kiện phân công.',
    START_BELOW_RESERVE: 'Năng lượng ban đầu thấp hơn mức dự trữ.',
    RESERVE_AT_CHARGER: 'Xe không đủ dự trữ khi tới điểm sạc.',
    RESERVE_AT_DELIVERY: 'Xe không đủ dự trữ khi tới điểm giao.',
    OUTSIDE_TASK_WINDOW: 'Lái xe, sạc và phục vụ vượt khung giờ của nhiệm vụ.',
    NO_INSTALLATION: 'Chưa ghi nhận pin đang lắp trên xe.',
    INSTALLATION_CHANGED: 'Pin đang lắp đã đổi. Hãy xem lại tuyến.',
    INSTALLATION_ENDS_BEFORE_TRIP: 'Pin hết hiệu lực lắp trước khi hoàn tất nhiệm vụ.',
    PACK_ENERGY_MISSING: 'Thiếu SoC, năng lượng hữu dụng hoặc suất tiêu hao có căn cứ.',
    VEHICLE_NOT_READY: 'Xe chưa ở trạng thái sẵn sàng khai thác.',
    BATTERY_INCOMPATIBLE: 'Pin đang lắp chưa phù hợp với hồ sơ của xe.',
    BATTERY_MISSING: 'Chưa có mẫu pin trong nguồn đã chọn.',
    BATTERY_STALE: 'Mẫu pin đã quá hạn cập nhật.',
    BATTERY_INVALID: 'Dữ liệu pin chưa hợp lệ.',
    BATTERY_UNAVAILABLE: 'Dịch vụ đánh giá pin hiện chưa khả dụng cho cặp xe và pin này.',
    BATTERY_INFERENCE_INVALID: 'Mẫu mới nhất chưa có suy luận IFD thành công.',
    BATTERY_HEALTH_BLOCKED: 'Đánh giá pin hiện tại chưa đủ điều kiện để phân công.',
    BATTERY_CHECK_EXPIRED: 'Lần kiểm tra pin đã hết hạn. Hãy xem lại tuyến.',
    START_TIME_PASSED: 'Giờ bắt đầu đã qua.',
    NO_MATCHING_SHIFT: 'Xe và tài xế chưa có ca bao trọn hành trình.',
    SCHEDULE_CONFLICT: 'Lịch xe hoặc tài xế trùng với phân công đã có.',
};

function inputTime(timestamp: number) {
    return new Date(timestamp + 7 * 3_600_000).toISOString().slice(0, 16);
}
function displayTime(value: string | null) {
    return value ? clock.format(new Date(value)) : '—';
}
function inputValue(form: FormData, field: string) {
    return String(form.get(field) ?? '');
}
function km(distance: number) {
    return quantity.format(distance / 1000) + ' km';
}
function time(seconds: number) {
    return quantity.format(seconds / 60) + ' phút';
}
function kwh(energy: number | null) {
    return energy === null ? '—' : quantity.format(energy) + ' kWh';
}
function storedPlace(id: string): Place {
    return { place_id: id, display_text: id };
}

function ScheduleDetails({ schedule }: { schedule: Schedule }) {
    if (schedule.start_kwh === null) return null;
    return <div className="fleet-schedule">
        <p>Năng lượng đầu chuyến <strong>{kwh(schedule.start_kwh)}</strong> · Dự trữ <strong>{kwh(schedule.reserve_kwh)}</strong>
            {schedule.energy_source === 'DEMO_PACK' && <span> · PACK mô phỏng</span>}
        </p>
        {!!schedule.legs.length && <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Điểm dừng</th><th>Giờ đến</th><th>Tiêu thụ</th><th>Còn lúc đến</th><th>Nạp tại điểm</th><th>Rời điểm</th></tr></thead>
            <tbody>{schedule.legs.map((leg) => <tr key={leg.stop_kind}>
                <td>{leg.stop_kind === 'CHARGE' ? 'Điểm sạc' : 'Điểm giao'}</td><td>{displayTime(leg.arrives_at)}</td>
                <td>{kwh(leg.consumed_kwh)}</td><td>{kwh(leg.arrival_kwh)}</td>
                <td>{leg.stop_kind === 'CHARGE' ? kwh(leg.charged_kwh) + ' · ' + time(leg.charge_seconds) : '—'}</td>
                <td>{displayTime(leg.departs_at)}</td>
            </tr>)}</tbody>
        </table></div>}
    </div>;
}

function RoutePreview({ value }: { value: Preview }) {
    const { route, feasibility, battery } = value;
    return <Panel title="Kết quả xem tuyến" className="fleet-preview">
        {route && <section className={route.provider === 'google' ? 'fleet-google-content' : 'fleet-route-summary'}
            aria-label="Quãng đường và thời gian lái">
            {route.provider === 'mock' ? <Badge tone="neutral">Mô phỏng</Badge> : <GoogleMapsAttribution />}
            <p className="fleet-route-total"><strong>{km(route.distance_m)}</strong><span>{time(route.duration_s)} lái dự kiến</span></p>
            <small>Tính lúc {displayTime(route.calculated_at)}</small>
            <ol className="fleet-route-legs">{route.legs.map((leg, index) => <li key={index}>
                <span>{route.legs.length === 1 ? 'Điểm nhận → Điểm giao' : index === 0 ? 'Điểm nhận → Điểm sạc' : 'Điểm sạc → Điểm giao'}</span>
                <strong>{km(leg.distance_m)} · {time(leg.duration_s)}</strong>
            </li>)}</ol>
        </section>}
        <div className="fleet-eligibility" aria-live="polite">
            {route?.provider !== 'google' && <Badge tone={feasibility.status === 'FEASIBLE' ? 'green' : 'amber'}>
                {feasibility.status === 'FEASIBLE' ? 'Đủ điều kiện phân công' : 'Chưa đủ điều kiện'}
            </Badge>}
            {!!feasibility.reasons.length && <ul className="fleet-reasons">{feasibility.reasons.map((code) =>
                <li key={code}>{reasons[code] ?? 'Chưa có kết quả cho điều kiện ' + code + '.'}</li>)}</ul>}
            {battery && <dl className="dispatch-facts">
                <div><dt>Pin đang lắp</dt><dd>{battery.battery_id ?? 'Chưa ghi nhận'}</dd></div>
                <div><dt>Chất lượng dữ liệu</dt><dd>{battery.data_status}</dd></div>
                <div><dt>Nhãn IFD</dt><dd>{battery.predicted_label ?? 'Chưa có kết quả'}</dd></div>
                {battery.event_time && <div><dt>Thời điểm mẫu {battery.is_replay ? 'phát lại' : 'thiết bị'}</dt><dd>{displayTime(battery.event_time)}</dd></div>}
            </dl>}
            <ScheduleDetails schedule={feasibility} />
        </div>
    </Panel>;
}

function TaskList({ onOpen, revision }: { onOpen: (task: TaskView) => void; revision: number }) {
    const { data, error, loading } = useBatteryQuery<TaskView[]>('/fleet/tasks', revision);
    return <Panel title="Nhiệm vụ đã lưu">
        {error && <p className="battery-message is-error" role="alert">{error}</p>}
        {loading && <p role="status">Đang tải nhiệm vụ…</p>}
        {data?.length === 0 && <Empty title="Chưa có nhiệm vụ đã lưu" />}
        {!!data?.length && <div className="table-scroll"><table className="data-table">
            <thead><tr><th>Nhiệm vụ</th><th>Khung giờ</th><th>Nguồn tuyến</th><th>Trạng thái</th></tr></thead>
            <tbody>{data.map((item) => <tr key={item.task_id}>
                <td><button className="dispatch-row-link" type="button" onClick={() => onOpen(item)}>{item.title}</button></td>
                <td>{displayTime(item.starts_at)}<span className="dispatch-subline">đến {displayTime(item.ends_at)}</span></td>
                <td>{item.plan.provider === 'mock' ? 'Mô phỏng' : 'Google Maps'}</td>
                <td><Badge tone={item.assignment ? 'green' : 'neutral'}>{item.assignment ? 'Đã phân công' : 'Nháp'}</Badge></td>
            </tr>)}</tbody>
        </table></div>}
    </Panel>;
}

function Planner({ catalog, account, expire }: { catalog: Catalog; account: Identity; expire: () => void }) {
    const [opened, setOpened] = useState<TaskView | null>(null);
    const [key, setKey] = useState(0);
    const [revision, setRevision] = useState(0);
    const editor = useRef<HTMLDivElement>(null);
    function open(task: TaskView | null) {
        setOpened(task);
        setKey((value) => value + 1);
        editor.current?.scrollIntoView({ block: 'start' });
    }
    return <>
        <div className="fleet-task-anchor" ref={editor}>
            {(opened || revision > 0) && <div className="fleet-toolbar"><button type="button" className="button secondary"
                onClick={() => open(null)}>Tạo nhiệm vụ mới</button></div>}
            <TaskPlanner key={key} catalog={catalog} account={account} initial={opened} expire={expire}
                refresh={() => setRevision((value) => value + 1)} />
        </div>
        <TaskList revision={revision} onOpen={open} />
    </>;
}

function TaskPlanner({ catalog, account, initial, refresh, expire }: {
    catalog: Catalog; account: Identity; initial: TaskView | null; refresh: () => void; expire: () => void;
}) {
    const [saved, setSaved] = useState(initial);
    const [pickup, setPickup] = useState<Place | null>(() => initial ? storedPlace(initial.plan.pickup_place_id) : null);
    const [delivery, setDelivery] = useState<Place | null>(() => initial ? storedPlace(initial.plan.delivery_place_id) : null);
    const [vehicle, setVehicle] = useState('');
    const [driver, setDriver] = useState('');
    const [replay, setReplay] = useState(false);
    const [preview, setPreview] = useState<Preview>();
    const [busy, setBusy] = useState<'preview' | 'save' | 'confirm'>();
    const [feedback, setFeedback] = useState<{ error: boolean; text: string }>();
    const previewRequest = useRef<AbortController | null>(null);
    const locked = Boolean(saved || busy === 'save' || busy === 'confirm');
    const pendingWrite = busy === 'save' || busy === 'confirm';
    const provider = saved?.plan.provider ?? catalog.provider;
    const incompatible = provider !== catalog.provider;
    const candidate: Candidate | undefined = vehicle && driver && provider === 'mock'
        ? { vehicle_id: vehicle, driver_id: driver, include_replay: replay } : undefined;
    const [startDefault, endDefault] = useState(() => {
        const now = Date.now();
        return [inputTime(now + 10 * 60_000), inputTime(now + 3 * 3_600_000)];
    })[0];
    useEffect(() => () => previewRequest.current?.abort(), []);

    function invalidate() {
        previewRequest.current?.abort();
        previewRequest.current = null;
        setPreview(undefined);
        setFeedback(undefined);
        setBusy((state) => state === 'preview' ? undefined : state);
    }

    function payload(form: HTMLFormElement): PlanInput | null {
        if (!form.reportValidity()) return null;
        if (!pickup || !delivery || pickup.place_id === delivery.place_id) {
            setFeedback({ error: true, text: 'Chọn hai địa điểm nhận và giao khác nhau trong danh sách gợi ý.' });
            return null;
        }
        if (saved) {
            const { title, starts_at, ends_at, pickup_service_min, delivery_service_min, plan } = saved;
            return { provider, charging_point_id: plan.charging_point_id, task: {
                title, starts_at, ends_at, pickup_service_min, delivery_service_min,
                pickup_place_id: pickup.place_id, delivery_place_id: delivery.place_id,
            } };
        }
        const data = new FormData(form);
        const starts = new Date(inputValue(data, 'starts_at') + ':00+07:00');
        const ends = new Date(inputValue(data, 'ends_at') + ':00+07:00');
        if (!Number.isFinite(starts.valueOf()) || !Number.isFinite(ends.valueOf()) || ends <= starts) {
            setFeedback({ error: true, text: 'Giờ kết thúc cần sau giờ bắt đầu.' });
            return null;
        }
        return { provider, charging_point_id: inputValue(data, 'charger') || null, task: {
            title: inputValue(data, 'title'), starts_at: starts.toISOString(), ends_at: ends.toISOString(),
            pickup_place_id: pickup.place_id, delivery_place_id: delivery.place_id,
            pickup_service_min: Number(inputValue(data, 'pickup_service_min')),
            delivery_service_min: Number(inputValue(data, 'delivery_service_min')),
        } };
    }

    function failed(error: unknown) {
        if (error instanceof BatteryApiError && error.status === 401) expire();
        setFeedback({ error: true, text: error instanceof Error ? error.message : 'Yêu cầu điều phối chưa hoàn tất.' });
    }

    async function submit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pendingWrite || incompatible) return;
        const data = payload(event.currentTarget);
        if (!data) return;
        const submitter = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
        setFeedback(undefined);
        if (submitter?.value === 'save' && !saved) {
            previewRequest.current?.abort();
            setBusy('save');
            try {
                const draft = await batteryPost<TaskView>('/fleet/tasks', data, account.csrf_token);
                setSaved(draft);
                refresh();
                setFeedback({ error: false, text: 'Đã lưu nhiệm vụ nháp.' });
            } catch (error) { failed(error); }
            finally { setBusy(undefined); }
            return;
        }
        previewRequest.current?.abort();
        const request = new AbortController();
        previewRequest.current = request;
        setPreview(undefined);
        setBusy('preview');
        try {
            const result = await batteryPost<Preview>('/fleet/routes/preview', { ...data, candidate }, account.csrf_token,
                undefined, request.signal);
            if (!request.signal.aborted) setPreview(result);
        } catch (error) { if (!request.signal.aborted) failed(error); }
        finally { if (!request.signal.aborted) setBusy(undefined); }
    }

    async function confirm() {
        if (!saved || !candidate || busy) return;
        setBusy('confirm');
        setFeedback(undefined);
        try {
            const assigned = await batteryPost<TaskView>('/fleet/tasks/' + saved.task_id + '/confirm',
                { ...candidate, plan_id: saved.plan.plan_id }, account.csrf_token);
            setSaved(assigned);
            setPreview(undefined);
            refresh();
            setFeedback({ error: false, text: 'Đã xác nhận phân công.' });
        } catch (error) {
            setPreview(undefined);
            failed(error);
        } finally { setBusy(undefined); }
    }

    const assignment = saved?.assignment;
    return <>
        <Panel title={saved ? 'Nhiệm vụ đã lưu' : 'Tạo nhiệm vụ vận tải'}
            actions={<Badge tone="neutral">{provider === 'mock' ? 'Mô phỏng' : 'Google Maps'}</Badge>}>
            <form onSubmit={(event) => void submit(event)} onChange={invalidate}>
                <fieldset className="form-grid dispatch-form-grid fleet-fields" disabled={locked}>
                    <label className="field dispatch-wide">Tên nhiệm vụ<input name="title" required maxLength={160} defaultValue={initial?.title} /></label>
                    <PlacePicker title="Điểm nhận hàng" selection={pickup} select={(place) => { setPickup(place); invalidate(); }}
                        provider={provider} csrf={account.csrf_token} />
                    <PlacePicker title="Điểm giao hàng" selection={delivery} select={(place) => { setDelivery(place); invalidate(); }}
                        provider={provider} csrf={account.csrf_token} />
                    <label className="field">Bắt đầu (giờ Việt Nam)<input name="starts_at" type="datetime-local" required
                        defaultValue={initial ? inputTime(Date.parse(initial.starts_at)) : startDefault} /></label>
                    <label className="field">Kết thúc muộn nhất (giờ Việt Nam)<input name="ends_at" type="datetime-local" required
                        defaultValue={initial ? inputTime(Date.parse(initial.ends_at)) : endDefault} /></label>
                    <label className="field">Phục vụ điểm nhận (phút)<input name="pickup_service_min" type="number" min={0} max={240}
                        required defaultValue={initial?.pickup_service_min ?? 5} /></label>
                    <label className="field">Phục vụ điểm giao (phút)<input name="delivery_service_min" type="number" min={0} max={240}
                        required defaultValue={initial?.delivery_service_min ?? 5} /></label>
                    <label className="field dispatch-wide">Điểm dừng sạc<select aria-label="Điểm dừng sạc" name="charger"
                        defaultValue={initial?.plan.charging_point_id ?? ''}>
                        <option value="">Đi thẳng</option>
                        {catalog.charging_points.map((charger) => <option key={charger.charging_point_id} value={charger.charging_point_id}>
                            {charger.display_name} · {charger.effective_power_kw} kW
                        </option>)}
                    </select></label>
                </fieldset>
                {!assignment && provider === 'mock' && <fieldset className="form-grid dispatch-form-grid fleet-fields fleet-candidate" disabled={pendingWrite}>
                    <legend>Xe và tài xế</legend>
                    <label className="field">Xe<select aria-label="Xe" value={vehicle} onChange={(event) => setVehicle(event.target.value)}>
                        <option value="">Chọn xe</option>{catalog.vehicles.map((item) => <option key={item.vehicle_id} value={item.vehicle_id}>
                            {item.display_name} · {item.vehicle_id}
                        </option>)}
                    </select></label>
                    <label className="field">Tài xế<select aria-label="Tài xế" value={driver} onChange={(event) => setDriver(event.target.value)}>
                        <option value="">Chọn tài xế</option>{catalog.drivers.map((item) => <option key={item.user_id} value={item.user_id}>
                            {item.display_name}
                        </option>)}
                    </select></label>
                    {catalog.replay_available && <label className="dispatch-checkbox dispatch-wide">
                        <input type="checkbox" checked={replay} onChange={(event) => setReplay(event.target.checked)} />
                        Cho phép dùng đánh giá pin từ replay mô phỏng
                    </label>}
                </fieldset>}
                {incompatible && <p>Phương án đã lưu dùng nguồn tuyến khác với cấu hình hiện tại.</p>}
                {!assignment && <div className="dispatch-form-actions">
                    <button type="submit" className="button primary" value="preview" disabled={Boolean(busy) || incompatible}>
                        {busy === 'preview' ? 'Đang tính tuyến…' : 'Xem tuyến'}
                    </button>
                    {!saved && <button type="submit" className="button secondary" value="save" disabled={Boolean(busy)}>
                        {busy === 'save' ? 'Đang lưu…' : 'Lưu nháp'}
                    </button>}
                    {saved && preview?.feasibility.status === 'FEASIBLE' && candidate &&
                        <button type="button" className="button primary" disabled={Boolean(busy)} onClick={() => void confirm()}>
                            {busy === 'confirm' ? 'Đang xác nhận…' : 'Xác nhận phân công'}
                        </button>}
                </div>}
            </form>
            {feedback && <p className={'battery-message ' + (feedback.error ? 'is-error' : 'is-success')}
                role={feedback.error ? 'alert' : 'status'}>{feedback.text}</p>}
        </Panel>
        {preview && <RoutePreview value={preview} />}
        {assignment && <Panel title="Phân công đã xác nhận" actions={<Badge tone="green">Đã phân công</Badge>}>
            <dl className="dispatch-facts">
                <div><dt>Xe</dt><dd>{assignment.vehicle_id}</dd></div>
                <div><dt>Pin</dt><dd>{assignment.battery_id}</dd></div>
                <div><dt>Tài xế</dt><dd>{catalog.drivers.find((item) => item.user_id === assignment.driver_id)?.display_name ?? assignment.driver_id}</dd></div>
                <div><dt>Giờ hoàn tất</dt><dd>{displayTime(assignment.ends_at)}</dd></div>
            </dl>
            <ScheduleDetails schedule={assignment.schedule} />
        </Panel>}
    </>;
}

function FleetWorkspace({ account, expire }: { account: Identity; expire: () => void }) {
    const catalog = useBatteryQuery<Catalog>('/fleet/catalog');
    if (catalog.error) return <p className="battery-message is-error" role="alert">{catalog.error}</p>;
    if (!catalog.data) return <Panel><p role="status">Đang tải danh mục xe, tài xế và điểm sạc…</p></Panel>;
    return <Planner catalog={catalog.data} account={account} expire={expire} />;
}

export function FleetDispatch() {
    const session = useBatteryQuery<Identity>('/auth/me');
    const [override, setOverride] = useState<Identity | null | undefined>();
    const [error, setError] = useState('');
    const account = override === undefined ? session.data : override;
    async function logout() {
        if (!account) return;
        try {
            await batteryPost('/auth/logout', undefined, account.csrf_token);
            setOverride(null);
            setError('');
        } catch (failure) {
            if (failure instanceof BatteryApiError && failure.status === 401) setOverride(null);
            else setError(failure instanceof Error ? failure.message : 'Phiên chưa kết thúc.');
        }
    }
    return <div className="dispatch-stack">
        <PageHeader title="Điều phối chuyến" description="Lập tuyến, kiểm tra điều kiện và lưu nhiệm vụ vận tải."
            actions={account?.role_code === 'MANAGER' && <button className="button secondary" type="button" onClick={() => void logout()}>
                <Icon name="logout" size={16} /> Đăng xuất điều phối
            </button>} />
        {error && <p className="battery-message is-error" role="alert">{error}</p>}
        {override === undefined && session.loading ? <Panel><p role="status">Đang kiểm tra phiên điều phối…</p></Panel>
            : account?.role_code === 'MANAGER' ? <FleetWorkspace account={account} expire={() => setOverride(null)} />
                : <LoginCard title="Đăng nhập điều phối" subtitle="Dùng tài khoản có quyền quản lý đội xe."
                    onLogin={(identity) => {
                        setOverride(identity);
                        setError(identity.role_code === 'MANAGER' ? '' : 'Tài khoản này chưa có quyền quản lý đội xe.');
                    }} />}
    </div>;
}
