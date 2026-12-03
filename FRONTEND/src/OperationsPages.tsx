import { useState, type FormEvent, type ReactNode } from 'react';
import { Badge, Empty, Icon, PageHeader, Panel, type PageProps, type Tone } from './ui';
import { getBatteryStatus, progressLabels, roleLabels, ticketLabels, vehicleLabels, type AuditEvent, type Role } from './domain';
import './operations.css';

type Fact = { label: string; value: ReactNode };

type View = PageProps['view'];
type Alert = View['alerts'][number];
type Issue = View['issues'][number];
type Ticket = View['tickets'][number];
type Account = View['accounts'][number];

const timeFormat = new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh',
    dateStyle: 'short',
    timeStyle: 'short',
    hour12: false,
});

const energyFormat = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });

function formatAt(value: string | number | undefined) {
    if (value === undefined) return '—';
    const date = new Date(value);
    return Number.isNaN(date.valueOf()) ? '—' : timeFormat.format(date);
}

function readField(data: FormData, key: string) {
    return String(data.get(key) ?? '').trim();
}

function matches(query: string, ...fields: (string | undefined)[]) {
    const normalize = (value: string) => value.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '').replace(/đ/g, 'd');
    const term = normalize(query.trim());
    return !term || fields.some((field) => field && normalize(field).includes(term));
}

function ActionButton({ children, action, primary, disabled }: {
    children: ReactNode;
    action: () => void;
    primary?: boolean;
    disabled?: boolean;
}) {
    return (
        <button type="button" className={`button ${primary ? 'primary' : 'secondary'}`} onClick={action} disabled={disabled}>
            {children}
        </button>
    );
}

function BackButton({ action }: { action: () => void }) {
    return <ActionButton action={action}><Icon name="arrow-left" size={15} /> Quay lại danh sách</ActionButton>;
}

function RecordLink({ children, onClick }: { children: ReactNode; onClick: () => void }) {
    return <button type="button" className="op-link" onClick={onClick}>{children}</button>;
}

function Facts({ items }: { items: Fact[] }) {
    return (
        <dl className="op-facts">
            {items.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd>{value ?? '—'}</dd></div>)}
        </dl>
    );
}

function RecordTable({ headers, rows, empty }: {
    headers: string[];
    rows: { id: string; cells: ReactNode[] }[];
    empty: string;
}) {
    return rows.length ? (
        <div className="table-scroll">
            <table className="data-table">
                <thead><tr>{headers.map((header) => <th scope="col" key={header}>{header}</th>)}</tr></thead>
                <tbody>{rows.map(({ id, cells }) => (
                    <tr key={id}>{cells.map((cell, index) => <td key={headers[index]}>{cell ?? '—'}</td>)}</tr>
                ))}</tbody>
            </table>
        </div>
    ) : <Empty title={empty} description="Hãy kiểm tra bộ lọc hoặc khoảng thời gian đã chọn." />;
}

function Unavailable({ back }: { back: () => void }) {
    return (
        <Panel>
            <Empty title="Không thể mở bản ghi" description="Bản ghi này không có trong phạm vi truy cập hiện tại." />
            <div className="op-actions"><BackButton action={back} /></div>
        </Panel>
    );
}

function SearchField({ value, onChange, placeholder }: {
    value: string;
    onChange: (value: string) => void;
    placeholder: string;
}) {
    return (
        <label className="field op-search">
            <span>Tìm kiếm</span>
            <input type="search" value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} />
        </label>
    );
}

function SaveNote({ initialValue, label, onSave }: {
    initialValue?: string;
    label: string;
    onSave: (value: string) => void;
}) {
    function handleSave(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        onSave(readField(new FormData(event.currentTarget), 'note'));
    }

    return (
        <form onSubmit={handleSave}>
            <label className="field">
                <span>{label}</span>
                <textarea name="note" defaultValue={initialValue} rows={3} required maxLength={800} placeholder="Ví dụ: Tiếp tục theo dõi, điều chỉnh kế hoạch hoặc yêu cầu kiểm tra." />
            </label>
            <div className="op-form-actions"><button type="submit" className="button primary">Lưu hướng xử lý</button></div>
        </form>
    );
}

function vehicleName(view: View, id: string) {
    const vehicle = view.vehicles.find((item) => item.id === id) ?? view.vehicleIdentities.find((item) => item.id === id);
    return vehicle ? `${vehicle.code} · ${vehicle.plate}` : id;
}

function accountName(view: View, id: string) {
    return view.accounts.find((item) => item.id === id)?.name ?? id;
}

function tripName(view: View, id: string) {
    return view.trips.find((item) => item.id === id)?.code ?? id;
}

function historyItem(event: AuditEvent, view: View, index: number) {
    return (
        <li key={`${event.at}-${event.actorId}-${index}`} className="op-complete">
            <strong>{event.label}</strong>
            <span className="op-meta">{formatAt(event.at)} · {accountName(view, event.actorId)}</span>
            {event.note && <span className="op-prose">{event.note}</span>}
        </li>
    );
}

function AuditPanel({ audit, view, title = 'Lịch sử xử lý' }: { audit: AuditEvent[]; view: View; title?: string }) {
    return (
        <Panel title={title}>
            {audit.length > 0 ? <ol className="op-timeline">{audit.map((event, index) => historyItem(event, view, index))}</ol> : <Empty title="Chưa có thao tác được ghi nhận" />}
        </Panel>
    );
}

function ProcessingBadge({ status }: { status: Alert['status'] | Issue['status'] }) {
    return <Badge tone={status === 'open' ? 'amber' : 'green'}>{status === 'open' ? 'Chờ xử lý' : 'Đã ghi hướng xử lý'}</Badge>;
}

function Severity({ level }: { level: Alert['severity'] }) {
    return <Badge tone={level === 'critical' ? 'red' : 'amber'}>{level === 'critical' ? 'Nghiêm trọng' : 'Cảnh báo'}</Badge>;
}

function AlertsPage(props: PageProps) {
    const { id, view, navigate } = props;
    const [query, setQuery] = useState('');
    const [status, setStatus] = useState('all');
    const back = () => navigate('alerts');

    if (id) {
        const alert = view.alerts.find((record) => record.id === id);
        return alert ? <AlertDetail {...props} key={alert.id} alert={alert} /> : <Unavailable back={back} />;
    }

    const records = view.alerts.filter((alert) => (
        matches(query, alert.title, vehicleName(view, alert.vehicleId), alert.id, alert.rule) &&
        (status === 'all' || (status === 'unread' ? !alert.readBy.includes(view.actor.id) : alert.status === status))
    )).sort((left, right) => right.at - left.at);

    return (
        <div className="op-stack">
            <PageHeader title="Cảnh báo pin" description="Theo dõi mức độ, căn cứ phát sinh và hướng xử lý cảnh báo." />
            <Panel title="Danh sách cảnh báo" subtitle={`${records.length} bản ghi`}>
                <div className="op-toolbar">
                    <SearchField value={query} onChange={setQuery} placeholder="Tìm cảnh báo hoặc mã xe" />
                    <label className="field"><span>Trạng thái</span><select value={status} onChange={(event) => setStatus(event.target.value)}>
                        <option value="all">Tất cả</option>
                        <option value="open">Chờ xử lý</option>
                        <option value="handled">Đã ghi hướng xử lý</option>
                        <option value="unread">Chưa đọc</option>
                    </select></label>
                </div>
                <RecordTable headers={['Cảnh báo', 'Xe', 'Mức độ', 'Trạng thái', 'Phát sinh']} empty="Không có cảnh báo phù hợp" rows={records.map((alert) => ({
                    id: alert.id,
                    cells: [
                        <div><RecordLink onClick={() => navigate('alerts', alert.id)}>{alert.title}</RecordLink><span className="op-meta">{alert.readBy.includes(view.actor.id) ? 'Đã đọc' : 'Chưa đọc'}</span></div>,
                        vehicleName(view, alert.vehicleId), <Severity level={alert.severity} />, <ProcessingBadge status={alert.status} />, formatAt(alert.at),
                    ],
                }))} />
            </Panel>
        </div>
    );
}

function AlertDetail({ alert, view, submit, navigate }: PageProps & { alert: Alert }) {
    const read = alert.readBy.includes(view.actor.id);
    const manager = view.actor.role === 'manager';
    const pack = view.packs.find((item) => item.id === alert.packId);
    const sample = view.telemetry.find((item) => item.id === alert.eventId);
    const relatedTickets = view.tickets.filter((item) => item.sourceType === 'alert' && item.sourceId === alert.id);
    const tripId = alert.tripId;

    return (
        <div className="op-stack">
            <PageHeader title={alert.title} description={`${alert.id} · Phát sinh ${formatAt(alert.at)}`} actions={<BackButton action={() => navigate('alerts')} />} />
            <div className="op-split">
                <div className="op-stack">
                    <Panel title="Căn cứ cảnh báo" actions={<Severity level={alert.severity} />}>
                        <p className="op-prose">{alert.description}</p>
                        <Facts items={[
                            { label: 'Xe', value: vehicleName(view, alert.vehicleId) },
                            { label: 'Bộ pin tại thời điểm đó', value: pack?.code ?? alert.packId },
                            { label: 'Mã bản tin', value: alert.eventId },
                            { label: 'Quy tắc hoặc mô hình', value: alert.rule },
                            { label: 'Chuyến liên quan', value: tripId && view.trips.some((trip) => trip.id === tripId) ? <RecordLink onClick={() => navigate('trips', tripId)}>{tripName(view, tripId)}</RecordLink> : tripId },
                            { label: 'Trạng thái chuyến khi phát sinh', value: alert.tripProgress && progressLabels[alert.tripProgress] },
                        ]} />
                    </Panel>
                    {sample && <Panel title="Viễn trắc tại thời điểm phát sinh" subtitle={`${sample.id} · ${formatAt(sample.eventAt)}`}>
                        <Facts items={[
                            { label: 'SoC', value: `${sample.soc}%` }, { label: 'Nhiệt độ', value: `${sample.temp} °C` },
                            { label: 'Điện áp', value: `${sample.voltage} V` }, { label: 'Dòng điện', value: `${sample.current} A` },
                        ]} />
                    </Panel>}
                    <AuditPanel audit={alert.audit} view={view} />
                </div>
                <div className="op-stack">
                    <Panel title="Xử lý cảnh báo" actions={<ProcessingBadge status={alert.status} />}>
                        <div className="op-stack">
                            {alert.recipientIds.includes(view.actor.id) && <div className="op-actions">
                                <Badge tone={read ? 'neutral' : 'blue'}>{read ? 'Đã đọc' : 'Chưa đọc'}</Badge>
                                {!read && <ActionButton action={() => submit({ type: 'readAlert', alertId: alert.id })}>Đánh dấu đã đọc</ActionButton>}
                            </div>}
                            {alert.note && <p className="op-prose">{alert.note}</p>}
                            {manager && <SaveNote initialValue={alert.note} label="Hướng xử lý" onSave={(note) => submit({ type: 'resolveAlert', alertId: alert.id, note })} />}
                        </div>
                    </Panel>
                    <RelatedTickets records={relatedTickets} create={manager ? () => navigate('maintenance', `new-alert~${alert.id}`) : undefined} navigate={navigate} />
                </div>
            </div>
        </div>
    );
}

function RelatedTickets({ records, create, navigate }: { records: Ticket[]; create?: () => void; navigate: PageProps['navigate'] }) {
    return (
        <Panel title="Phiếu bảo trì liên quan">
            <div className="op-stack">
                {records.length > 0 ? (
                    <div className="op-record-group">
                        {records.map((item) => <div key={item.id}>
                            <RecordLink onClick={() => navigate('maintenance', item.id)}>{item.code}</RecordLink>
                            <span className="op-meta">{ticketLabels[item.status]} · {formatAt(item.openedAt)}</span>
                        </div>)}
                    </div>
                ) : <span className="op-meta">Chưa có phiếu liên quan.</span>}
                {create && <div className="op-actions"><ActionButton action={create} primary><Icon name="plus" size={15} /> Mở phiếu bảo trì</ActionButton></div>}
            </div>
        </Panel>
    );
}

function IncidentsPage(props: PageProps) {
    const { id, view, navigate } = props;
    const [query, setQuery] = useState('');
    const back = () => navigate('incidents');
    const isDriver = view.actor.role === 'driver';

    if (id === 'new' && isDriver) return <IssueForm {...props} />;
    if (id) {
        const issue = view.issues.find((record) => record.id === id);
        return issue ? <IssueDetail {...props} key={issue.id} issue={issue} /> : <Unavailable back={back} />;
    }

    const records = view.issues.filter((issue) => matches(query, issue.id, issue.description, vehicleName(view, issue.vehicleId), accountName(view, issue.driverId)))
        .sort((left, right) => right.at - left.at);

    return (
        <div className="op-stack">
            <PageHeader title="Phản ánh sự cố" description="Theo dõi phản ánh từ tài xế và hướng xử lý của quản lý." actions={isDriver && (
                <ActionButton primary action={() => navigate('incidents', 'new')}><Icon name="plus" size={16} /> Gửi phản ánh</ActionButton>
            )} />
            <Panel title="Danh sách phản ánh" subtitle={`${records.length} bản ghi`}>
                <div className="op-toolbar"><SearchField value={query} onChange={setQuery} placeholder="Tìm theo mã xe, tài xế hoặc nội dung" /></div>
                <RecordTable headers={['Phản ánh', 'Xe', 'Người gửi', 'Trạng thái', 'Ghi nhận']} empty="Không có phản ánh phù hợp" rows={records.map((issue) => ({
                    id: issue.id,
                    cells: [
                        <div><RecordLink onClick={() => navigate('incidents', issue.id)}>{issue.id}</RecordLink><span className="op-meta op-excerpt">{issue.description}</span></div>,
                        vehicleName(view, issue.vehicleId), accountName(view, issue.driverId), <ProcessingBadge status={issue.status} />, formatAt(issue.at),
                    ],
                }))} />
            </Panel>
        </div>
    );
}

function IssueForm({ view, navigate, submit }: PageProps) {
    const activeShifts = view.shifts.filter((shift) => shift.driverId === view.actor.id && shift.start <= view.now && view.now < shift.end);
    const assignedTrips = view.trips.filter((trip) => trip.driverId === view.actor.id && trip.progress !== 'completed');
    const assignedIds = new Set([...activeShifts, ...assignedTrips].map((item) => item.vehicleId));
    const eligibleVehicles = view.vehicles.filter((vehicle) => assignedIds.has(vehicle.id));
    const [selectedVehicle, setSelectedVehicle] = useState(eligibleVehicles[0]?.id ?? '');
    const back = () => navigate('incidents');
    const trips = assignedTrips.filter((trip) => trip.vehicleId === selectedVehicle);
    const requiresTrip = !activeShifts.some((shift) => shift.vehicleId === selectedVehicle);

    function handleSave(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const result = submit({
            type: 'createIssue', vehicleId: readField(data, 'vehicle'),
            tripId: readField(data, 'trip') || undefined, description: readField(data, 'description'),
        });
        if (result) navigate('incidents', result.id);
    }

    return (
        <div className="op-stack">
            <PageHeader title="Gửi phản ánh sự cố" description="Ghi lại hiện tượng trên xe bạn đang phụ trách." actions={<BackButton action={back} />} />
            <Panel title="Thông tin phản ánh">
                {eligibleVehicles.length > 0 ? (
                    <form onSubmit={handleSave}>
                        <div className="form-grid">
                            <label className="field"><span>Xe đang phụ trách</span><select name="vehicle" required value={selectedVehicle} onChange={(event) => setSelectedVehicle(event.target.value)}>
                                <option value="" disabled>Chọn xe</option>
                                {eligibleVehicles.map((vehicle) => <option key={vehicle.id} value={vehicle.id}>{vehicleName(view, vehicle.id)}</option>)}
                            </select></label>
                            <label className="field"><span>Chuyến liên quan{requiresTrip ? '' : ' (nếu có)'}</span><select key={selectedVehicle} name="trip" defaultValue="" required={requiresTrip}>
                                <option value="">{requiresTrip ? 'Chọn chuyến đã được giao' : 'Không chọn chuyến'}</option>
                                {trips.map((trip) => <option key={trip.id} value={trip.id}>{trip.code} · {progressLabels[trip.progress]}</option>)}
                            </select></label>
                            <label className="field op-form-wide"><span>Mô tả hiện tượng</span><textarea name="description" rows={5} maxLength={1200} required placeholder="Hiện tượng xảy ra khi nào và trong tình huống nào?" /></label>
                        </div>
                        <div className="op-form-actions"><ActionButton action={back}>Hủy</ActionButton><button type="submit" className="button primary">Gửi phản ánh</button></div>
                    </form>
                ) : <Empty title="Bạn chưa có xe đang phụ trách" description="Khi có phân công đang hiệu lực, bạn có thể gửi phản ánh cho xe được giao." />}
            </Panel>
        </div>
    );
}

function IssueDetail({ issue, view, submit, navigate }: PageProps & { issue: Issue }) {
    const manager = view.actor.role === 'manager';
    const relatedTickets = view.tickets.filter((item) => item.sourceType === 'issue' && item.sourceId === issue.id);
    const tripId = issue.tripId;

    return (
        <div className="op-stack">
            <PageHeader title={`Phản ánh ${issue.id}`} description={`Ghi nhận ${formatAt(issue.at)}`} actions={<BackButton action={() => navigate('incidents')} />} />
            <div className="op-split">
                <div className="op-stack">
                    <Panel title="Thông tin phản ánh" actions={<ProcessingBadge status={issue.status} />}>
                        <p className="op-prose">{issue.description}</p>
                        <Facts items={[
                            { label: 'Người gửi', value: accountName(view, issue.driverId) },
                            { label: 'Xe', value: vehicleName(view, issue.vehicleId) },
                            { label: 'Chuyến liên quan', value: tripId && view.trips.some((trip) => trip.id === tripId) ? <RecordLink onClick={() => navigate('trips', tripId)}>{tripName(view, tripId)}</RecordLink> : tripId },
                            { label: 'Ca liên quan', value: issue.shiftId },
                        ]} />
                    </Panel>
                    <AuditPanel audit={issue.audit} view={view} />
                </div>
                <div className="op-stack">
                    <Panel title="Hướng xử lý">
                        {issue.note ? <p className="op-prose">{issue.note}</p> : <span className="op-meta">Chưa ghi nhận hướng xử lý.</span>}
                        {manager && <SaveNote initialValue={issue.note} label="Ghi hướng xử lý" onSave={(note) => submit({ type: 'resolveIssue', issueId: issue.id, note })} />}
                    </Panel>
                    <RelatedTickets records={relatedTickets} create={manager ? () => navigate('maintenance', `new-issue~${issue.id}`) : undefined} navigate={navigate} />
                </div>
            </div>
        </div>
    );
}

const ticketTones: Record<Ticket['status'], Tone> = {
    waitingHandover: 'amber', handedOver: 'blue', inspecting: 'violet', readyForReturn: 'blue', returned: 'amber', closed: 'green',
};

const sourceNames = { alert: 'Cảnh báo pin', issue: 'Phản ánh sự cố', manual: 'Yêu cầu chủ động' } as const;

function TicketBadge({ status }: { status: Ticket['status'] }) {
    return <Badge tone={ticketTones[status]}>{ticketLabels[status]}</Badge>;
}

function MaintenancePage(props: PageProps) {
    const { id, view, navigate } = props;
    const [query, setQuery] = useState('');
    const [status, setStatus] = useState('all');
    const manager = view.actor.role === 'manager';
    const back = () => navigate('maintenance');

    if (id && manager) {
        const source = /^new-(alert|issue)~(.+)$/.exec(id);
        if (id === 'new' || source) {
            return <TicketForm {...props} key={id} preset={source ? { type: source[1] as 'alert' | 'issue', id: source[2] } : undefined} />;
        }
    }
    if (id) {
        const ticket = view.tickets.find((record) => record.id === id);
        return ticket ? <TicketDetail {...props} key={ticket.id} ticket={ticket} /> : <Unavailable back={back} />;
    }

    const records = view.tickets.filter((ticket) => (
        matches(query, ticket.code, ticket.reason, vehicleName(view, ticket.vehicleId), accountName(view, ticket.technicianId)) &&
        (status === 'all' || (status === 'open' ? ticket.status !== 'closed' : ticket.status === status))
    )).sort((left, right) => right.openedAt - left.openedAt);

    return (
        <div className="op-stack">
            <PageHeader title="Phiếu bảo trì" description="Theo dõi bàn giao xe, kiểm tra kỹ thuật và điều kiện đưa xe trở lại khai thác." actions={manager && (
                <ActionButton primary action={() => navigate('maintenance', 'new')}><Icon name="plus" size={16} /> Mở phiếu bảo trì</ActionButton>
            )} />
            <Panel title="Danh sách phiếu" subtitle={`${records.length} phiếu`}>
                <div className="op-toolbar">
                    <SearchField value={query} onChange={setQuery} placeholder="Tìm mã phiếu, xe hoặc kỹ thuật viên" />
                    <label className="field"><span>Tiến độ</span><select value={status} onChange={(event) => setStatus(event.target.value)}>
                        <option value="all">Tất cả</option><option value="open">Đang mở</option><option value="closed">Đã đóng</option>
                    </select></label>
                </div>
                <RecordTable headers={['Phiếu', 'Xe', 'Kỹ thuật viên', 'Trạng thái', 'Mở phiếu']} empty="Không có phiếu bảo trì phù hợp" rows={records.map((ticket) => ({
                    id: ticket.id,
                    cells: [
                        <div><RecordLink onClick={() => navigate('maintenance', ticket.id)}>{ticket.code}</RecordLink><span className="op-meta">{sourceNames[ticket.sourceType]}</span></div>,
                        vehicleName(view, ticket.vehicleId), accountName(view, ticket.technicianId), <TicketBadge status={ticket.status} />, formatAt(ticket.openedAt),
                    ],
                }))} />
            </Panel>
        </div>
    );
}

function TicketForm({ view, navigate, submit, preset }: PageProps & { preset?: { type: 'alert' | 'issue'; id: string } }) {
    const [sourceType, setSourceType] = useState<Ticket['sourceType']>(preset?.type ?? 'manual');
    const [sourceId, setSourceId] = useState(preset?.id ?? '');
    const [manualVehicleId, setManualVehicleId] = useState('');
    const alert = sourceType === 'alert' ? view.alerts.find((record) => record.id === sourceId) : undefined;
    const issue = sourceType === 'issue' ? view.issues.find((record) => record.id === sourceId) : undefined;
    const vehicleId = sourceType === 'manual' ? manualVehicleId : alert?.vehicleId ?? issue?.vehicleId ?? '';
    const drivers = view.accounts.filter((account) => account.role === 'driver' && account.active);
    const techs = view.accounts.filter((account) => account.role === 'technician' && account.active);
    const tripDriverId = alert?.tripId ? view.trips.find((trip) => trip.id === alert.tripId)?.driverId : undefined;
    const suggestedDriverId = issue?.driverId ?? tripDriverId ?? view.shifts.find((shift) => shift.vehicleId === vehicleId && shift.start <= view.now && view.now <= shift.end)?.driverId;
    const defaultDriverId = drivers.some((account) => account.id === suggestedDriverId) ? suggestedDriverId : '';
    const existing = sourceId ? view.tickets.find((ticket) => ticket.sourceType === sourceType && ticket.sourceId === sourceId && ticket.status !== 'closed') : undefined;
    const back = () => navigate('maintenance');

    if (preset && !(preset.type === 'alert' ? view.alerts : view.issues).some((record) => record.id === preset.id)) return <Unavailable back={back} />;

    function handleSave(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const result = submit({
            type: 'openTicket', vehicleId, driverId: readField(data, 'driver'), technicianId: readField(data, 'technician'),
            sourceType, sourceId: sourceType === 'manual' ? undefined : sourceId, reason: readField(data, 'reason'),
        });
        if (result) navigate('maintenance', result.id);
    }

    return (
        <div className="op-stack">
            <PageHeader title="Mở phiếu bảo trì" description="Chọn nguồn sự cố và người phụ trách bàn giao, tiếp nhận xe." actions={<BackButton action={back} />} />
            <Panel title="Thông tin phiếu">
                <form onSubmit={handleSave}>
                    <div className="form-grid">
                        <label className="field"><span>Nguồn</span><select value={sourceType} onChange={(event) => { setSourceType(event.target.value as Ticket['sourceType']); setSourceId(''); }}>
                            {Object.entries(sourceNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                        </select></label>
                        {sourceType === 'manual' ? (
                            <label className="field"><span>Xe</span><select value={manualVehicleId} onChange={(event) => setManualVehicleId(event.target.value)} required>
                                <option value="">Chọn xe cần kiểm tra</option>
                                {view.vehicles.map((vehicle) => <option value={vehicle.id} key={vehicle.id}>{vehicleName(view, vehicle.id)}</option>)}
                            </select></label>
                        ) : (
                            <label className="field"><span>Bản ghi sự cố</span><select value={sourceId} onChange={(event) => setSourceId(event.target.value)} required>
                                <option value="">Chọn bản ghi nguồn</option>
                                {sourceType === 'alert' ? view.alerts.map((record) => <option value={record.id} key={record.id}>{record.title} · {vehicleName(view, record.vehicleId)}</option>) : (
                                    view.issues.map((record) => <option value={record.id} key={record.id}>{record.id} · {vehicleName(view, record.vehicleId)}</option>)
                                )}
                            </select></label>
                        )}
                        <label className="field"><span>Kỹ thuật viên tiếp nhận</span><select name="technician" defaultValue="" required>
                            <option value="">Chọn kỹ thuật viên</option>
                            {techs.map((account) => <option value={account.id} key={account.id}>{account.name}</option>)}
                        </select></label>
                        <label className="field"><span>Tài xế bàn giao và nhận xe</span><select name="driver" key={`${vehicleId}-${defaultDriverId}`} defaultValue={defaultDriverId} required>
                            <option value="">Chọn tài xế</option>
                            {drivers.map((account) => <option value={account.id} key={account.id}>{account.name}</option>)}
                        </select></label>
                        <label className="field op-form-wide"><span>{sourceType === 'manual' ? 'Lý do kiểm tra' : 'Nội dung yêu cầu kiểm tra'}</span><textarea
                            name="reason" key={`${sourceType}-${sourceId}`} required rows={4} maxLength={1000} defaultValue={alert?.description ?? issue?.description ?? ''} />
                        </label>
                    </div>
                    {existing && <p className="op-note">Nguồn này đang được xử lý theo phiếu <RecordLink onClick={() => navigate('maintenance', existing.id)}>{existing.code}</RecordLink>.</p>}
                    <div className="op-form-actions">
                        <ActionButton action={back}>Hủy</ActionButton>
                        {existing ? <ActionButton action={() => navigate('maintenance', existing.id)} primary>Mở phiếu hiện có</ActionButton> : (
                            <button type="submit" className="button primary" disabled={!vehicleId || !techs.length || !drivers.length}>Mở và giao phiếu</button>
                        )}
                    </div>
                </form>
            </Panel>
        </div>
    );
}

const milestones: { status: Ticket['status']; label: string }[] = [
    { status: 'waitingHandover', label: 'Quản lý mở và giao phiếu' },
    { status: 'handedOver', label: 'Tài xế bàn giao xe' },
    { status: 'inspecting', label: 'Kỹ thuật viên tiếp nhận xe' },
    { status: 'readyForReturn', label: 'Kỹ thuật viên đề nghị trả xe' },
    { status: 'returned', label: 'Tài xế xác nhận nhận lại xe' },
    { status: 'closed', label: 'Quản lý duyệt đóng phiếu' },
];

function TicketSteps({ status }: { status: Ticket['status'] }) {
    const current = milestones.findIndex((step) => step.status === status);
    return (
        <Panel title="Trình tự bàn giao">
            <ol className="op-timeline">
                {milestones.map((step, index) => (
                    <li key={step.status} className={index <= current ? 'op-complete' : ''} aria-current={index === current ? 'step' : undefined}>
                        <strong>{step.label}</strong>
                        <span className="op-meta">{index <= current ? 'Đã ghi nhận' : index === current + 1 ? 'Bước tiếp theo' : 'Chưa đến bước'}</span>
                    </li>
                ))}
            </ol>
        </Panel>
    );
}

function TicketEvidence({ ticket, view, navigate }: { ticket: Ticket; view: View; navigate: PageProps['navigate'] }) {
    const alert = ticket.sourceType === 'alert' ? view.alerts.find((record) => record.id === ticket.sourceId) : undefined;
    const issue = ticket.sourceType === 'issue' ? view.issues.find((record) => record.id === ticket.sourceId) : undefined;
    const sample = alert ? view.telemetry.find((record) => record.id === alert.eventId) : undefined;
    const linked = view.actor.role === 'manager' || view.actor.role === 'driver';

    return (
        <Panel title="Nguồn và căn cứ" subtitle={sourceNames[ticket.sourceType]}>
            <p className="op-prose">{ticket.reason}</p>
            {alert && <>
                {linked ? <RecordLink onClick={() => navigate('alerts', alert.id)}>{alert.title}</RecordLink> : <strong>{alert.title}</strong>}
                <span className="op-meta">{alert.id} · {formatAt(alert.at)}</span>
                <p className="op-prose">{alert.description}</p>
                <Facts items={[
                    { label: 'Bản tin', value: alert.eventId }, { label: 'Quy tắc hoặc mô hình', value: alert.rule },
                    { label: 'Bộ pin khi phát sinh', value: view.packs.find((item) => item.id === alert.packId)?.code ?? alert.packId },
                    { label: 'Giá trị mẫu', value: sample ? `${sample.soc}% · ${sample.temp} °C · ${sample.voltage} V · ${sample.current} A` : undefined },
                ]} />
            </>}
            {issue && <>
                {linked ? <RecordLink onClick={() => navigate('incidents', issue.id)}>{issue.id}</RecordLink> : <strong>Phản ánh {issue.id}</strong>}
                <span className="op-meta">{accountName(view, issue.driverId)} · {formatAt(issue.at)}</span>
                <p className="op-prose">{issue.description}</p>
            </>}
        </Panel>
    );
}

function InspectionPanel({ ticket, edit, submit }: { ticket: Ticket; edit: boolean; submit: PageProps['submit'] }) {
    function saveInspection(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        submit({
            type: 'saveInspection', ticketId: ticket.id, result: readField(data, 'result'),
            measures: readField(data, 'measures'), actions: readField(data, 'actions'),
        });
    }

    return (
        <Panel title="Kết quả kiểm tra">
            {edit ? (
                <form onSubmit={saveInspection}>
                    <div className="form-grid">
                        <label className="field op-form-wide"><span>Kết quả kỹ thuật</span><textarea name="result" rows={3} required maxLength={1200} defaultValue={ticket.result} /></label>
                        <label className="field"><span>Biện pháp xử lý</span><textarea name="actions" rows={3} required maxLength={1000} defaultValue={ticket.actions} /></label>
                        <label className="field"><span>Số đo xác minh (nếu có)</span><textarea name="measures" rows={3} maxLength={1000} defaultValue={ticket.measures} placeholder="Ghi giá trị và đơn vị" /></label>
                    </div>
                    <div className="op-form-actions"><button type="submit" className="button primary">Lưu kết quả kiểm tra</button></div>
                </form>
            ) : ticket.result ? <Facts items={[
                { label: 'Kết quả kỹ thuật', value: <span className="op-prose">{ticket.result}</span> },
                { label: 'Biện pháp xử lý', value: <span className="op-prose">{ticket.actions || '—'}</span> },
                { label: 'Số đo xác minh', value: <span className="op-prose">{ticket.measures || '—'}</span> },
            ]} /> : <Empty title="Chưa có kết quả kiểm tra" description="Kết quả sẽ hiển thị sau khi kỹ thuật viên lưu biện pháp xử lý." />}
        </Panel>
    );
}

function PackPanel({ ticket, view, edit, submit }: { ticket: Ticket; view: View; edit: boolean; submit: PageProps['submit'] }) {
    const activeLink = view.links.find((link) => link.vehicleId === ticket.vehicleId && link.end === undefined && !link.historyOnly);
    const activePack = view.packs.find((pack) => pack.id === activeLink?.packId);
    const vehicle = view.vehicles.find((record) => record.id === ticket.vehicleId);
    const choices = view.packs.filter((pack) => pack.eligible && pack.family === vehicle?.family && !view.links.some((link) => link.packId === pack.id && link.end === undefined && !link.historyOnly));
    const changes = view.links.filter((link) => link.ticketId === ticket.id || link.endTicketId === ticket.id);

    function attach(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        submit({ type: 'attachPack', ticketId: ticket.id, packId: readField(new FormData(event.currentTarget), 'pack') });
    }

    return (
        <Panel title="Bộ pin và lịch sử thao tác" actions={vehicle ? (
            <Badge tone={activePack?.eligible ? 'green' : 'amber'}>{activePack ? activePack.code : 'Chưa gắn pin'}</Badge>
        ) : <Badge>Dữ liệu lịch sử</Badge>}>
            <div className="op-stack">
                {activePack && <Facts items={[
                    { label: 'Bộ pin đang gắn', value: `${activePack.code} · ${activePack.model}` },
                    { label: 'Trạng thái', value: activePack.eligible && activePack.family === vehicle?.family ? 'Tương thích, đủ điều kiện kỹ thuật' : 'Cần kiểm tra điều kiện kỹ thuật' },
                ]} />}
                {edit && (activeLink ? (
                    <div className="op-actions"><ActionButton action={() => submit({ type: 'detachPack', ticketId: ticket.id })}>Ghi nhận tháo pin</ActionButton></div>
                ) : choices.length > 0 ? (
                    <form onSubmit={attach}>
                        <label className="field"><span>Pin tương thích đang sẵn sàng</span><select name="pack" defaultValue="" required>
                            <option value="">Chọn pin</option>
                            {choices.map((pack) => <option value={pack.id} key={pack.id}>{pack.code} · {pack.model}</option>)}
                        </select></label>
                        <div className="op-form-actions"><button type="submit" className="button primary">Ghi nhận lắp pin</button></div>
                    </form>
                ) : <p className="op-note">Chưa có pin tương thích, đủ điều kiện và sẵn sàng để lắp.</p>)}
                {changes.length > 0 && <RecordTable headers={['Thao tác', 'Bộ pin', 'Người thực hiện', 'Thời điểm']} empty="Chưa có thao tác" rows={changes.flatMap((link) => {
                    const code = view.packs.find((pack) => pack.id === link.packId)?.code ?? link.packId;
                    const rows = [];
                    if (link.ticketId === ticket.id) rows.push({ id: `${link.id}-attach`, cells: ['Lắp pin', code, accountName(view, link.actorId), formatAt(link.start)] });
                    if (link.endTicketId === ticket.id) rows.push({ id: `${link.id}-detach`, cells: ['Tháo pin', code, link.endActorId ? accountName(view, link.endActorId) : '—', formatAt(link.end)] });
                    return rows;
                })} />}
                {!activePack && changes.length === 0 && !edit && <span className="op-meta">Phiếu chưa ghi nhận thao tác tháo hoặc lắp pin.</span>}
            </div>
        </Panel>
    );
}

function TicketAction({ ticket, view, submit }: { ticket: Ticket; view: View; submit: PageProps['submit'] }) {
    const { role, id } = view.actor;
    const vehicle = view.vehicles.find((item) => item.id === ticket.vehicleId);
    const currentLink = view.links.find((item) => item.vehicleId === ticket.vehicleId && item.end === undefined && !item.historyOnly);
    const pack = view.packs.find((item) => item.id === currentLink?.packId);
    const validPack = Boolean(pack?.eligible && pack.family === vehicle?.family);
    const missingTechnical = [!ticket.result && 'kết quả kiểm tra', !validPack && 'bộ pin hợp lệ'].filter(Boolean);
    const missingClose = [...missingTechnical, ticket.status !== 'returned' && 'xác nhận nhận lại xe của tài xế'].filter(Boolean);
    const otherOpenTickets = view.tickets.some((item) => item.id !== ticket.id && item.vehicleId === ticket.vehicleId && item.status !== 'closed');
    const nextStep = milestones[milestones.findIndex((step) => step.status === ticket.status) + 1]?.label;
    let content: ReactNode;

    if (role === 'driver' && id === ticket.driverId && ticket.status === 'waitingHandover') {
        content = <ActionButton primary action={() => submit({ type: 'handOver', ticketId: ticket.id })}>Xác nhận bàn giao xe</ActionButton>;
    } else if (role === 'driver' && id === ticket.driverId && ticket.status === 'readyForReturn') {
        content = <ActionButton primary action={() => submit({ type: 'receiveReturn', ticketId: ticket.id })}>Xác nhận nhận lại xe</ActionButton>;
    } else if (role === 'technician' && id === ticket.technicianId && ticket.status === 'handedOver') {
        content = <ActionButton primary action={() => submit({ type: 'acceptVehicle', ticketId: ticket.id })}>Xác nhận tiếp nhận xe</ActionButton>;
    } else if (role === 'technician' && id === ticket.technicianId && ticket.status === 'inspecting') {
        content = <>
            {missingTechnical.length > 0 && <p className="op-note">Còn thiếu {missingTechnical.join(' và ')} để đề nghị trả xe.</p>}
            <ActionButton primary disabled={missingTechnical.length > 0} action={() => submit({ type: 'proposeReturn', ticketId: ticket.id })}>Đề nghị trả xe</ActionButton>
        </>;
    } else if (role === 'manager' && ticket.status !== 'closed') {
        content = <>
            {missingClose.length > 0 && <p className="op-note">Còn thiếu {missingClose.join(', ')} để đóng phiếu.</p>}
            <ActionButton primary disabled={missingClose.length > 0} action={() => submit({ type: 'closeTicket', ticketId: ticket.id })}>Duyệt đóng phiếu</ActionButton>
        </>;
    } else if (role === 'manager' && ticket.status === 'closed' && vehicle?.status !== 'ready') {
        const battery = getBatteryStatus(view, ticket.vehicleId);
        const hasAlert = view.alerts.some((alert) => alert.vehicleId === ticket.vehicleId && alert.packId === pack?.id && alert.status === 'open');
        const blockers = [
            ...(vehicle?.restrictions ?? []),
            otherOpenTickets && 'Còn phiếu bảo trì đang mở',
            !validPack && 'Bộ pin hiện tại chưa hợp lệ',
            (hasAlert || battery.shortStatus === 'warning') && 'Cảnh báo của bộ pin hiện tại cần được xem xét trước',
        ].filter(Boolean);
        content = <>
            {blockers.length > 0 && <p className="op-note">{blockers.join(' · ')}</p>}
            <ActionButton primary disabled={blockers.length > 0} action={() => submit({ type: 'releaseVehicle', vehicleId: ticket.vehicleId })}>Đưa xe về sẵn sàng</ActionButton>
        </>;
    } else {
        content = <span className="op-meta">{ticket.status === 'closed' ? 'Phiếu đã hoàn tất.' : 'Bước tiếp theo do người phụ trách thực hiện.'}</span>;
    }

    return <Panel title="Thao tác" subtitle={nextStep}>{content}</Panel>;
}

function TicketDetail({ ticket, view, navigate, submit }: PageProps & { ticket: Ticket }) {
    const vehicle = view.vehicles.find((item) => item.id === ticket.vehicleId);
    const canInspect = ticket.technicianId === view.actor.id && view.actor.role === 'technician' && ticket.status === 'inspecting';
    const manager = view.actor.role === 'manager';

    return (
        <div className="op-stack">
            <PageHeader title={`Phiếu bảo trì ${ticket.code}`} description={`${vehicleName(view, ticket.vehicleId)} · Mở ${formatAt(ticket.openedAt)}`} actions={<BackButton action={() => navigate('maintenance')} />} />
            <div className="op-split">
                <div className="op-stack">
                    <Panel title="Thông tin phiếu" actions={<TicketBadge status={ticket.status} />}>
                        <Facts items={[
                            { label: 'Xe', value: manager ? <RecordLink onClick={() => navigate('vehicles', ticket.vehicleId)}>{vehicleName(view, ticket.vehicleId)}</RecordLink> : vehicleName(view, ticket.vehicleId) },
                            { label: 'Trạng thái xe hiện tại', value: vehicle && vehicleLabels[vehicle.status] },
                            { label: 'Kỹ thuật viên', value: accountName(view, ticket.technicianId) },
                            { label: 'Tài xế bàn giao', value: accountName(view, ticket.driverId) },
                            { label: 'Thời điểm đóng', value: ticket.closedAt && formatAt(ticket.closedAt) },
                        ]} />
                    </Panel>
                    <TicketEvidence ticket={ticket} view={view} navigate={navigate} />
                    <InspectionPanel ticket={ticket} edit={canInspect} submit={submit} />
                    <PackPanel ticket={ticket} view={view} edit={canInspect} submit={submit} />
                </div>
                <div className="op-stack">
                    <TicketAction ticket={ticket} view={view} submit={submit} />
                    <TicketSteps status={ticket.status} />
                    <AuditPanel audit={ticket.audit} view={view} />
                </div>
            </div>
        </div>
    );
}

function AccessBadge({ active }: { active: boolean }) {
    return <Badge tone={active ? 'green' : 'neutral'}>{active ? 'Đang hoạt động' : 'Đã thu hồi quyền'}</Badge>;
}

function AccountsPage(props: PageProps) {
    const { id, view, navigate } = props;
    const [query, setQuery] = useState('');
    const [role, setRole] = useState('all');
    const back = () => navigate('accounts');

    if (view.actor.role !== 'admin') return <Unavailable back={() => navigate('overview')} />;
    if (id === 'new') return <AccountEditor {...props} key="new" />;
    if (id) {
        const account = view.accounts.find((record) => record.id === id);
        return account ? <AccountEditor {...props} key={account.id} account={account} /> : <Unavailable back={back} />;
    }

    const records = view.accounts.filter((account) => matches(query, account.name, account.username, account.email) && (role === 'all' || account.role === role));

    return (
        <div className="op-stack">
            <PageHeader title="Tài khoản và quyền" description="Quản lý hồ sơ đăng nhập, vai trò và hiệu lực truy cập." actions={(
                <ActionButton primary action={() => navigate('accounts', 'new')}><Icon name="plus" size={16} /> Tạo tài khoản</ActionButton>
            )} />
            <Panel title="Danh sách tài khoản" subtitle={`${records.length} tài khoản`}>
                <div className="op-toolbar">
                    <SearchField value={query} onChange={setQuery} placeholder="Tìm tên, tên đăng nhập hoặc email" />
                    <label className="field"><span>Vai trò</span><select value={role} onChange={(event) => setRole(event.target.value)}>
                        <option value="all">Tất cả</option>
                        {Object.entries(roleLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                    </select></label>
                </div>
                <RecordTable headers={['Người dùng', 'Tên đăng nhập', 'Vai trò', 'Quyền truy cập']} empty="Không có tài khoản phù hợp" rows={records.map((account) => ({
                    id: account.id,
                    cells: [
                        <div><RecordLink onClick={() => navigate('accounts', account.id)}>{account.name}</RecordLink><span className="op-meta">{account.email}</span></div>,
                        account.username, roleLabels[account.role], <AccessBadge active={account.active} />,
                    ],
                }))} />
            </Panel>
        </div>
    );
}

function AccountEditor({ account, view, submit, navigate }: PageProps & { account?: Account }) {
    const back = () => navigate('accounts');

    function saveAccount(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        const result = submit({ type: 'saveAccount', account: {
            id: account?.id,
            name: readField(data, 'name'), username: readField(data, 'username'), email: readField(data, 'email'),
            role: account?.role ?? (readField(data, 'role') as Role), active: account?.active ?? true,
        } });
        if (!account && result) navigate('accounts', result.id);
    }

    function saveAccess(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!account) return;
        const data = new FormData(event.currentTarget);
        submit({ type: 'setAccess', accountId: account.id, role: readField(data, 'accessRole') as Role, active: readField(data, 'active') === 'true' });
    }

    return (
        <div className="op-stack">
            <PageHeader title={account?.name ?? 'Tạo tài khoản'} description={account ? `${account.username} · ${roleLabels[account.role]}` : 'Tạo hồ sơ mới và chọn vai trò ban đầu.'} actions={<BackButton action={back} />} />
            <div className="op-split">
                <Panel title="Hồ sơ tài khoản">
                    <form onSubmit={saveAccount}>
                        <div className="form-grid">
                            <label className="field"><span>Họ và tên</span><input name="name" required maxLength={100} defaultValue={account?.name} /></label>
                            <label className="field"><span>Tên đăng nhập</span><input name="username" required maxLength={80} autoComplete="off" defaultValue={account?.username} /></label>
                            <label className="field"><span>Email</span><input name="email" type="email" required maxLength={160} defaultValue={account?.email} /></label>
                            {!account && <label className="field"><span>Vai trò ban đầu</span><select name="role" defaultValue="driver" required>
                                {Object.entries(roleLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                            </select></label>}
                        </div>
                        <div className="op-form-actions"><ActionButton action={back}>Quay lại</ActionButton><button type="submit" className="button primary">{account ? 'Lưu hồ sơ' : 'Tạo tài khoản'}</button></div>
                    </form>
                </Panel>
                {account && <div className="op-stack">
                    <Panel title="Vai trò và quyền truy cập" actions={<AccessBadge active={account.active} />}>
                        <form onSubmit={saveAccess} className="op-stack">
                            <label className="field"><span>Vai trò</span><select name="accessRole" defaultValue={account.role} required>
                                {Object.entries(roleLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}
                            </select></label>
                            <label className="field"><span>Hiệu lực truy cập</span><select name="active" defaultValue={String(account.active)} required>
                                <option value="true">Cho phép truy cập</option><option value="false">Thu hồi quyền truy cập</option>
                            </select></label>
                            <button type="submit" className="button primary">Lưu quyền truy cập</button>
                        </form>
                    </Panel>
                    <AuditPanel title="Lịch sử tài khoản" audit={account.audit} view={view} />
                </div>}
            </div>
        </div>
    );
}

type ReportSection = 'trips' | 'alerts' | 'tickets';
const sections = {
    trips: { label: 'Chuyến đi', icon: 'route' },
    alerts: { label: 'Cảnh báo pin', icon: 'bell' },
    tickets: { label: 'Phiếu bảo trì', icon: 'wrench' },
} as const;

function dateInput(value: string | number, offsetDays = 0) {
    const base = new Date(value);
    base.setUTCDate(base.getUTCDate() + offsetDays);
    return new Intl.DateTimeFormat('sv-SE', {
        timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit',
    }).format(base);
}

const displayDate = (value: string) => value.split('-').reverse().join('/');

function ReportsPage({ view, report, navigate }: PageProps) {
    const [from, setFrom] = useState(() => dateInput(view.now, -6));
    const [to, setTo] = useState(() => dateInput(view.now));
    const [range, setRange] = useState({ from, to });
    const [section, setSection] = useState<ReportSection>('trips');
    const result = report(`${range.from}T00:00:00+07:00`, `${range.to}T23:59:59.999+07:00`);
    const invalid = Boolean(from && to && from > to);

    return (
        <div className="op-stack">
            <PageHeader title="Báo cáo vận hành" description="Tổng hợp hoạt động và đối chiếu từng bản ghi trong kỳ báo cáo." />
            <Panel>
                <form onSubmit={(event) => { event.preventDefault(); if (!invalid) setRange({ from, to }); }}>
                    <div className="op-toolbar op-report-filter">
                        <label className="field"><span>Từ ngày</span><input type="date" value={from} onChange={(event) => setFrom(event.target.value)} required /></label>
                        <label className="field"><span>Đến ngày</span><input type="date" value={to} onChange={(event) => setTo(event.target.value)} required /></label>
                        <button type="submit" className="button primary" disabled={invalid}><Icon name="filter" size={16} /> Áp dụng</button>
                    </div>
                    {invalid && <p className="op-note" role="alert">Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.</p>}
                </form>
            </Panel>
            {result ? (
                <>
                    <div className="op-metrics">
                        {(Object.keys(sections) as ReportSection[]).map((key) => (
                            <Panel key={key} title={sections[key].label} actions={<Icon name={sections[key].icon} size={18} />}>
                                <output className="op-metric-number">{energyFormat.format(result[key].length)}</output>
                                <RecordLink onClick={() => setSection(key)}>Xem bản ghi nguồn</RecordLink>
                            </Panel>
                        ))}
                    </div>
                    <Panel title="Năng lượng chuyến đi" subtitle="Tách số liệu đo được và giá trị ước lượng trong kỳ.">
                        <Facts items={[
                            { label: 'Năng lượng đo được', value: result.measuredCount ? `${energyFormat.format(result.measuredKWh)} kWh · ${result.measuredCount} chuyến` : 'Chưa có số đo' },
                            { label: 'Năng lượng ước lượng', value: result.estimatedCount ? `${energyFormat.format(result.estimatedKWh)} kWh · ${result.estimatedCount} chuyến` : 'Chưa có dự báo' },
                        ]} />
                    </Panel>
                    <Panel title="Bản ghi nguồn" subtitle={`${displayDate(range.from)} đến ${displayDate(range.to)} · Giờ Việt Nam`}>
                        <div className="op-tabbar" role="group" aria-label="Loại bản ghi nguồn">
                            {(Object.keys(sections) as ReportSection[]).map((key) => (
                                <button className="op-tab" type="button" aria-pressed={section === key} key={key} onClick={() => setSection(key)}>{sections[key].label}</button>
                            ))}
                        </div>
                        <ReportSource section={section} result={result} navigate={navigate} view={view} />
                    </Panel>
                </>
            ) : <Panel><Empty title="Không thể lập báo cáo" description="Kiểm tra khoảng thời gian hoặc quyền truy cập báo cáo đội xe." /></Panel>}
        </div>
    );
}

function ReportSource({ section, result, navigate, view }: {
    section: ReportSection;
    result: NonNullable<ReturnType<PageProps['report']>>;
    navigate: PageProps['navigate'];
    view: View;
}) {
    if (section === 'trips') {
        return <RecordTable headers={['Chuyến', 'Xe', 'Khởi hành dự kiến', 'Trạng thái', 'Ước lượng', 'Đo được']} empty="Không có chuyến trong kỳ" rows={result.trips.map((trip) => ({
            id: trip.id,
            cells: [<RecordLink onClick={() => navigate('trips', trip.id)}>{trip.code}</RecordLink>, vehicleName(view, trip.vehicleId), formatAt(trip.start),
                progressLabels[trip.progress], `${energyFormat.format(trip.candidate.neededKWh)} kWh`, trip.measuredKWh === undefined ? 'Chưa có số đo' : `${energyFormat.format(trip.measuredKWh)} kWh`],
        }))} />;
    }
    if (section === 'alerts') {
        return <RecordTable headers={['Cảnh báo', 'Xe', 'Mức độ', 'Phát sinh']} empty="Không có cảnh báo trong kỳ" rows={result.alerts.map((alert) => ({
            id: alert.id,
            cells: [<RecordLink onClick={() => navigate('alerts', alert.id)}>{alert.title}</RecordLink>, vehicleName(view, alert.vehicleId), <Severity level={alert.severity} />, formatAt(alert.at)],
        }))} />;
    }
    return <RecordTable headers={['Phiếu', 'Xe', 'Trạng thái', 'Ngày mở']} empty="Không có phiếu trong kỳ" rows={result.tickets.map((ticket) => ({
        id: ticket.id,
        cells: [<RecordLink onClick={() => navigate('maintenance', ticket.id)}>{ticket.code}</RecordLink>, vehicleName(view, ticket.vehicleId), <TicketBadge status={ticket.status} />, formatAt(ticket.openedAt)],
    }))} />;
}

export function OperationsPages(props: PageProps) {
    switch (props.page) {
        case 'alerts': return <AlertsPage {...props} />;
        case 'incidents': return <IncidentsPage {...props} />;
        case 'maintenance': return <MaintenancePage {...props} />;
        case 'accounts': return <AccountsPage {...props} />;
        case 'reports': return <ReportsPage {...props} />;
        default: return <Unavailable back={() => props.navigate('overview')} />;
    }
}
