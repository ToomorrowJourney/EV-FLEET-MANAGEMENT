import { useEffect, useRef, useState } from 'react';
import { getBatteryStatus, progressLabels, vehicleLabels } from './domain';
import type { BatteryStatus, ScopedView, Telemetry, Vehicle } from './domain';
import { Badge, dateTime, Empty, Icon, PageHeader, Panel, shortTime } from './ui';
import type { PageProps, Tone } from './ui';
import './overview.css';

const day = (timestamp: number) => new Date(timestamp + 7 * 3_600_000).toISOString().slice(0, 10);
const fullDay = (timestamp: number) => new Intl.DateTimeFormat('vi-VN', {
    timeZone: 'Asia/Ho_Chi_Minh', weekday: 'long', day: 'numeric', month: 'numeric', year: 'numeric',
}).format(new Date(timestamp));
const fmt = (value: number) => new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 1 }).format(value);

const quality = {
    fresh: { text: 'Còn mới', tone: 'green' },
    stale: { text: 'Dữ liệu cũ', tone: 'amber' },
    unknown: { text: 'Chưa đủ dữ liệu', tone: 'neutral' },
} satisfies Record<BatteryStatus['freshness'], {text: string; tone: Tone}>;

function Freshness({ status }: { status: BatteryStatus }) {
    const state = quality[status.freshness];
    return <Badge tone={state.tone}>{state.text}</Badge>;
}

function statusTone(vehicle: Vehicle, status?: BatteryStatus): Tone {
    if (vehicle.status === 'maintenance' || vehicle.status === 'waiting') return 'violet';
    if (vehicle.status === 'restricted' || status?.shortStatus === 'warning') return 'red';
    if (status && status.freshness !== 'fresh') return 'amber';
    return 'green';
}

function metricShort(status: BatteryStatus) {
    if (status.freshness !== 'fresh') return { label: 'Chưa xác định hiện tại', tone: 'neutral' } as const;
    if (status.shortStatus === 'warning') return { label: 'Có dấu hiệu bất thường', tone: 'red' } as const;
    if (status.shortStatus === 'normal') return { label: 'Chưa ghi nhận bất thường', tone: 'blue' } as const;
    return { label: 'Chưa xác định', tone: 'neutral' } as const;
}

function MapBase() {
    const canvas = useRef<HTMLCanvasElement>(null);
    useEffect(() => {
        const context = canvas.current?.getContext('2d');
        if (!context) return;
        const w = 1080;
        const h = 500;
        context.fillStyle = '#e9eef3';
        context.fillRect(0, 0, w, h);
        const blocks = [
            [20,58,180,97], [150,246,210,124], [48,424,176,66], [337,44,195,91],
            [380,221,154,138], [508,372,137,113], [702,3,328,162], [832,295,193,168],
        ];
        context.fillStyle = '#deeadf';
        context.strokeStyle = '#d7e4dc';
        for (const [x,y,width,height] of blocks) {
            context.beginPath();
            context.roundRect(x,y,width,height,25);
            context.fill();
            context.stroke();
        }
        function road(path: number[][], width: number, color: string) {
            if (!context) return;
            context.beginPath();
            for (const [i, point] of path.entries()) {
                if (i === 0) context.moveTo(point[0], point[1]);
                else context.lineTo(point[0], point[1]);
            }
            context.lineWidth = width;
            context.lineJoin = 'round';
            context.strokeStyle = color;
            context.stroke();
        }
        for (let i = -7; i < 34; i += 1) {
            const x = i * 43;
            road([[x, 0], [x + 28, 110], [x + 101, 236], [x + 151, 335], [x + 192, h]], i % 4 ? 3 : 6, '#fbfdff');
        }
        for (let i = -3; i < 14; i += 1) {
            const y = i * 53;
            road([[0,y + 110],[245,y + 86],[402,y + 24],[600,y],[820,y - 40],[1080,y - 58]], i % 4 ? 4 : 7, '#fbfdff');
        }
        context.beginPath();
        context.moveTo(510,-26);
        context.bezierCurveTo(648,90,740,86,708,162);
        context.bezierCurveTo(677,245,555,207,597,286);
        context.bezierCurveTo(625,339,810,273,785,371);
        context.bezierCurveTo(773,416,683,429,711,523);
        context.lineWidth = 38;
        context.strokeStyle = '#d0e5f5';
        context.stroke();
        context.lineWidth = 32;
        context.strokeStyle = '#c2def2';
        context.stroke();
        const routes: number[][][] = [
            [[-20,203],[197,190],[355,136],[501,150],[721,178],[936,126],[1100,121]],
            [[169,-12],[250,100],[281,227],[356,319],[541,480],[569,525]],
            [[-10,418],[254,364],[458,283],[587,251],[799,239],[1090,284]],
            [[1047,-16],[994,97],[907,206],[819,321],[832,513]],
        ];
        for (const points of routes) {
            road(points, 9, '#d1dce7');
            road(points, 6, '#fbfdff');
        }
        context.font = '600 16px "Segoe UI"';
        context.fillStyle = '#8195ab';
        for (const [title, x, y] of [['VÙNG TÂY BẮC',75,83], ['KHU VỰC TRUNG TÂM',328,235], ['VÙNG ĐÔNG',905,100], ['VÙNG PHÍA NAM',462,437]] as const) {
            context.fillText(title, x, y);
        }
    }, []);
    return <canvas ref={canvas} width={1080} height={500} aria-hidden="true" />;
}

function FleetMap({ view, navigate }: Pick<PageProps, 'view' | 'navigate'>) {
    const [zoom, setZoom] = useState(1);
    const [selected, setSelected] = useState<string>();
    const [showCharging, setShowCharging] = useState(false);
    const markers = view.vehicles.flatMap((vehicle) => {
        const status = getBatteryStatus(view, vehicle.id);
        return status.sample ? [{ vehicle, status, point: status.sample }] : [];
    });
    const active = markers.find(({vehicle}) => vehicle.id === selected);
    const points = [...markers.map(({point}) => point), ...view.chargeStops];
    const latMin = Math.min(10.68, ...points.map(({lat}) => lat));
    const latMax = Math.max(10.9, ...points.map(({lat}) => lat));
    const lngMin = Math.min(106.55, ...points.map(({lng}) => lng));
    const lngMax = Math.max(106.83, ...points.map(({lng}) => lng));
    const position = (lat: number, lng: number) => ({
        left: `${12 + (lng - lngMin) / (lngMax - lngMin) * 76}%`,
        top: `${88 - (lat - latMin) / (latMax - latMin) * 76}%`,
    });
    return (
        <Panel title="Vị trí phương tiện" subtitle={`${markers.length} xe có dữ liệu vị trí trong kịch bản`} className="map-panel"
            actions={<button type="button" className={`button small ${showCharging ? 'primary' : 'secondary'}`} aria-pressed={showCharging} onClick={() => setShowCharging(!showCharging)}><Icon name="zap" size={15} /> Điểm sạc</button>}>
            <div className="map-surface" aria-label="Sơ đồ minh họa vị trí mô phỏng">
                <div className="map-plane" style={{ transform: `scale(${zoom})` }}>
                    <MapBase />
                    {showCharging && view.chargeStops.map((stop) => (
                        <span className="map-marker map-charge" style={position(stop.lat, stop.lng)} title={`${stop.name} · ${stop.powerKW} kW`} key={stop.id}><Icon name="zap" size={17} /></span>
                    ))}
                    {markers.map(({ vehicle, status, point }) => (
                        <button type="button" key={vehicle.id} className={`map-marker marker-${statusTone(vehicle,status)} ${selected === vehicle.id ? 'is-selected' : ''}`}
                            style={position(point.lat, point.lng)} aria-label={`${vehicle.code}, ${point.location}, ${quality[status.freshness].text}`}
                            aria-pressed={selected === vehicle.id} title={`${vehicle.code} · ${point.location}`}
                            onClick={() => setSelected(selected === vehicle.id ? undefined : vehicle.id)}>
                            <Icon name="truck" size={16} />
                        </button>
                    ))}
                </div>
                <div className="map-controls" aria-label="Thu phóng sơ đồ">
                    <button type="button" className="icon-button" aria-label="Phóng to" disabled={zoom >= 1.55} onClick={() => setZoom((current) => current + .2)}>+</button>
                    <button type="button" className="icon-button" aria-label="Thu nhỏ" disabled={zoom <= 1} onClick={() => setZoom((current) => Math.max(1,current - .2))}>−</button>
                </div>
                <span className="map-caption">Sơ đồ kịch bản · Nền minh họa</span>
                {active && (
                    <div className="map-popup">
                        <strong>{active.vehicle.code} · {active.vehicle.plate}</strong>
                        <small>{active.point.location} · {shortTime(active.point.eventAt)}</small>
                        <button type="button" className="table-link" onClick={() => navigate('monitoring', active.vehicle.id)}>Xem viễn trắc</button>
                    </div>
                )}
            </div>
            <div className="map-legend">
                <span><i className="legend-green" /> Vận hành bình thường</span>
                <span><i className="legend-red" /> Cần kiểm tra</span>
                <span><i className="legend-violet" /> Bảo trì</span>
                <span><i className="legend-amber" /> Dữ liệu cũ hoặc thiếu</span>
            </div>
        </Panel>
    );
}

function Ingestion({ view }: { view: ScopedView }) {
    if (!view.ingestion.length) return <Empty title="Chưa có bản tin phát lại" />;
    const names = { accepted: 'Tiếp nhận', late: 'Đến muộn', duplicate: 'Bản tin trùng', invalid: 'Bị từ chối' };
    const colors: Record<keyof typeof names,Tone> = { accepted: 'green', late: 'amber', duplicate: 'neutral', invalid: 'red' };
    return (
        <div className="table-scroll">
            <table className="data-table">
                <thead><tr><th>Giờ tiếp nhận</th><th>Mã sự kiện</th><th>Kết quả</th><th>Ghi chú</th></tr></thead>
                <tbody>{view.ingestion.slice(0, 8).map((row) => (
                    <tr key={row.id}><td>{shortTime(row.at)}</td><td>{row.eventId}</td><td><Badge tone={colors[row.outcome]}>{names[row.outcome]}</Badge></td><td>{row.note}</td></tr>
                ))}</tbody>
            </table>
        </div>
    );
}

function Replay({ view, submit }: Pick<PageProps, 'view' | 'submit'>) {
    const [vehicleId, setVehicleId] = useState(view.vehicles[0]?.id ?? '');
    return (
        <details className="panel replay-panel">
            <summary><span><Icon name="radio" size={19} /> Phát lại dữ liệu demo</span><Icon name="chevron-down" size={17} /></summary>
            <p className="replay-caption">Thử dữ liệu đến muộn, phát lại sau gián đoạn hoặc tạo một cảnh báo pin từ kịch bản.</p>
            <div className="replay-actions">
                <label className="field"><span>Xe chọn để mô phỏng</span>
                    <select value={vehicleId} onChange={(event) => setVehicleId(event.target.value)}>
                        {view.vehicles.map((vehicle) => <option value={vehicle.id} key={vehicle.id}>{vehicle.code} · {vehicle.plate}</option>)}
                    </select>
                </label>
                <button type="button" className="button primary" onClick={() => submit({ type: 'replay', mode: 'step', minutes: 5, vehicleId })}><Icon name="play" size={16} /> Tăng 5 phút, xe chọn ngừng gửi</button>
                <button type="button" className="button secondary" onClick={() => submit({ type: 'replay', mode: view.replayPaused ? 'resume' : 'pause', vehicleId })}>
                    <Icon name={view.replayPaused ? 'play' : 'pause'} size={16} />{view.replayPaused ? 'Khôi phục tiếp nhận' : 'Mô phỏng gián đoạn'}
                </button>
                <button type="button" className="button secondary" onClick={() => submit({ type: 'replay', mode: 'late', vehicleId })}>Gửi bản tin đến muộn</button>
                <button type="button" className="button secondary" onClick={() => submit({ type: 'replay', mode: 'duplicate', vehicleId })}>Gửi bản tin trùng</button>
                <button type="button" className="button secondary" onClick={() => submit({ type: 'replay', mode: 'invalid', vehicleId })}>Gửi bản tin sai</button>
                <button type="button" className="button secondary" onClick={() => submit({ type: 'replay', mode: 'warning', vehicleId })}><Icon name="alert" size={16} /> Phát cảnh báo mẫu</button>
            </div>
            <Ingestion view={view} />
        </details>
    );
}

function FleetOverview(props: PageProps) {
    const { view, navigate } = props;
    const [query, setQuery] = useState('');
    const [filter, setFilter] = useState('');
    const running = view.trips.filter((trip) => trip.progress === 'enRoute' || trip.progress === 'arrived');
    const openAlerts = view.alerts.filter((alert) => alert.status === 'open').sort((left,right) => right.at - left.at);
    const openTickets = view.tickets.filter((ticket) => ticket.status !== 'closed').length;
    const kpis = [
        { title: 'Phương tiện', count: view.vehicles.length, meta: `${view.vehicles.filter((item) => item.status === 'ready').length} xe sẵn sàng`, icon: 'truck', tone: 'blue', page: 'vehicles' },
        { title: 'Chuyến đang thực hiện', count: running.length, meta: `${view.trips.length} chuyến đã ghi nhận`, icon: 'navigation', tone: 'green', page: 'trips' },
        { title: 'Cảnh báo đang mở', count: openAlerts.length, meta: `${openAlerts.filter((item) => item.severity === 'critical').length} cảnh báo mức cao`, icon: 'bell', tone: 'amber', page: 'alerts' },
        { title: 'Phiếu bảo trì mở', count: openTickets, meta: `${view.vehicles.filter((item) => item.status === 'maintenance').length} xe đang bảo trì`, icon: 'wrench', tone: 'violet', page: 'maintenance' },
    ];
    const visibleVehicles = view.vehicles.filter((vehicle) => (!filter || vehicle.status === filter)
        && `${vehicle.code} ${vehicle.name} ${vehicle.plate} ${vehicle.model}`.toLocaleLowerCase('vi-VN').includes(query.trim().toLocaleLowerCase('vi-VN')));
    return (
        <>
            <header className="fleet-hero">
                <img src={`${import.meta.env.BASE_URL}media/fleet-depot.webp`} alt="" fetchPriority="high" />
                <div className="fleet-hero-content">
                    <span className="fleet-hero-date"><Icon name="calendar" size={15} />{fullDay(view.now)}</span>
                    <h1>Trung tâm<br />điều hành đội xe</h1>
                    <div className="heading-actions">
                        <button type="button" className="button primary" onClick={() => navigate('dispatch')}>Điều phối chuyến <Icon name="arrow-up-right" size={17} /></button>
                        <button type="button" className="button secondary" onClick={() => navigate('battery')}><Icon name="battery-charging" size={17} /> Phân tích pin</button>
                    </div>
                </div>
            </header>
            <div className="kpi-grid">
                {kpis.map((item) => (
                    <button className="kpi-card" type="button" key={item.title} onClick={() => navigate(item.page)}>
                        <span className={`kpi-icon tone-${item.tone}`}><Icon name={item.icon} size={21} /></span>
                        <span className="kpi-title">{item.title}</span>
                        <strong>{item.count}</strong>
                        <small>{item.meta}</small>
                    </button>
                ))}
            </div>
            <div className="overview-grid">
                <FleetMap view={view} navigate={navigate} />
                <Panel title="Cảnh báo cần xem" subtitle="Cảnh báo pin đang chờ xử lý" className="overview-events"
                    actions={<button type="button" className="button small secondary" onClick={() => navigate('alerts')}>Tất cả</button>}>
                    {openAlerts.length ? <div className="event-list">{openAlerts.slice(0,4).map((alert) => {
                        const vehicle = view.vehicles.find((item) => item.id === alert.vehicleId);
                        return (
                            <button className="event-item" key={alert.id} type="button" onClick={() => navigate('alerts', alert.id)}>
                                <span className={`event-icon tone-${alert.severity === 'critical' ? 'red' : 'amber'}`}><Icon name="alert" size={17} /></span>
                                <span><strong>{alert.title}</strong><small>{vehicle?.code ?? alert.vehicleId} · {shortTime(alert.at)}</small></span>
                                <Icon name="chevron-right" size={15} />
                            </button>
                        );
                    })}</div> : <Empty title="Chưa có cảnh báo cần xem" />}
                    <button type="button" className="button link events-shortcut" onClick={() => navigate('battery')}>
                        Mở trung tâm phân tích pin <Icon name="arrow-up-right" size={16} />
                    </button>
                </Panel>
            </div>
            <Panel title="Tình trạng phương tiện" className="fleet-table"
                actions={<><label className="search-box"><Icon name="search" size={16} /><input aria-label="Tìm xe" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm mã xe, biển số…" /></label>
                    <select className="vehicle-filter" aria-label="Lọc trạng thái xe" value={filter} onChange={(event) => setFilter(event.target.value)}>
                        <option value="">Tất cả trạng thái</option>
                        {Object.entries(vehicleLabels).map(([value,label]) => <option value={value} key={value}>{label}</option>)}
                    </select></>}>
                {visibleVehicles.length ? (
                    <div className="table-scroll">
                        <table className="data-table vehicle-monitor">
                            <thead><tr><th>Phương tiện</th><th>Tiến độ / trạng thái</th><th>SoC gần nhất</th><th>Sức khỏe / bất thường</th><th>Chất lượng</th><th>Vị trí cuối</th></tr></thead>
                            <tbody>{visibleVehicles.map((vehicle) => {
                                const status = getBatteryStatus(view, vehicle.id);
                                const trip = running.find((current) => current.vehicleId === vehicle.id);
                                const short = metricShort(status);
                                return (
                                    <tr key={vehicle.id}>
                                        <td><button className="table-link" type="button" onClick={() => navigate('monitoring',vehicle.id)}>{vehicle.code} · {vehicle.plate}</button><small>{vehicle.model}</small></td>
                                        <td><Badge tone={trip ? 'blue' : statusTone(vehicle)}>{trip ? progressLabels[trip.progress] : vehicleLabels[vehicle.status]}</Badge></td>
                                        <td>{status.sample ? <><strong>{fmt(status.sample.soc)}%</strong><small>{shortTime(status.sample.eventAt)}</small></> : '—'}</td>
                                        <td><span>{status.pack?.soh != null ? `SoH ${fmt(status.pack.soh)}%` : 'SoH chưa xác định'}</span><small>{short.label}</small></td>
                                        <td><Freshness status={status} /></td>
                                        <td>{status.sample?.location ?? 'Chưa có vị trí'}</td>
                                    </tr>
                                );
                            })}</tbody>
                        </table>
                    </div>
                ) : <Empty title="Không tìm thấy xe phù hợp" description="Thử thay đổi từ khóa hoặc trạng thái lọc." />}
            </Panel>
            <Replay view={view} submit={props.submit} />
        </>
    );
}

const metrics = [
    { key: 'soc', label: 'SoC', unit: '%', color: '#245fdb' },
    { key: 'temp', label: 'Nhiệt độ', unit: '°C', color: '#ba570e' },
    { key: 'voltage', label: 'Điện áp', unit: 'V', color: '#067d67' },
    { key: 'current', label: 'Dòng điện', unit: 'A', color: '#684bc2' },
] as const;

function Trend({ rows }: { rows: Telemetry[] }) {
    const chart = useRef<HTMLCanvasElement>(null);
    const [metric, setMetric] = useState<(typeof metrics)[number]['key']>('soc');
    const config = metrics.find((item) => item.key === metric) ?? metrics[0];
    useEffect(() => {
        const context = chart.current?.getContext('2d');
        if (!context || !rows.length) return;
        context.clearRect(0,0,900,270);
        const values = rows.map((sample) => sample[metric]);
        const min = metric === 'soc' ? 0 : Math.min(...values) - 2;
        const max = metric === 'soc' ? 100 : Math.max(...values) + 2;
        const start = rows[0].eventAt;
        const duration = Math.max(1,rows[rows.length-1].eventAt - start);
        context.font = '15px "Segoe UI"';
        for (let i = 0; i <= 4; i += 1) {
            const y = 22 + i * 50;
            context.beginPath();
            context.strokeStyle = '#e1e8f1';
            context.moveTo(55,y); context.lineTo(875,y); context.stroke();
            context.fillStyle = '#617189';
            context.fillText(fmt(max - (max-min)*i/4),4,y+5);
        }
        const points = rows.map((row) => ({
            x: 55 + (row.eventAt - start) / duration * 820,
            y: 22 + (max - row[metric]) / (max - min) * 200,
        }));
        context.beginPath();
        points.forEach(({ x,y }, index) => index === 0 ? context.moveTo(x,y) : context.lineTo(x,y));
        context.strokeStyle = config.color;
        context.lineWidth = 3;
        context.stroke();
        for (const {x,y} of points) {
            context.beginPath(); context.arc(x,y,3,0,Math.PI*2); context.fillStyle = config.color; context.fill();
        }
        context.fillStyle = '#617189';
        context.fillText(shortTime(start),55,252);
        const last = shortTime(rows[rows.length-1].eventAt);
        context.fillText(last,875-context.measureText(last).width,252);
    }, [rows, metric, config.color]);
    return (
        <div className="telemetry-chart">
            <div className="chart-filters" aria-label="Chỉ số hiển thị">{metrics.map((item) => (
                <button type="button" key={item.key} className={`button small ${item.key === metric ? 'primary' : 'secondary'}`} aria-pressed={item.key === metric} onClick={() => setMetric(item.key)}>{item.label} ({item.unit})</button>
            ))}</div>
            <canvas ref={chart} width={900} height={270} role="img" aria-label={`Diễn biến ${config.label} theo thời gian. Giá trị từng mốc nằm trong bảng bên dưới.`} />
        </div>
    );
}

function Monitoring({ view, id, navigate }: PageProps) {
    const selected = id ?? view.vehicles[0]?.id ?? view.vehicleIdentities[0]?.id;
    const identity = view.vehicleIdentities.find((item) => item.id === selected);
    const current = view.vehicles.find((item) => item.id === selected);
    const [since,setSince] = useState('');
    const [until,setUntil] = useState('');
    const [pack,setPack] = useState('');
    const invalidPeriod = Boolean(since && until && since > until);
    if (!identity) return (
        <><PageHeader title="Lịch sử viễn trắc" /><Panel><Empty title={id ? 'Không tìm thấy xe trong phạm vi truy cập' : 'Chưa có phương tiện được phép xem'} description="Đổi sang xe thuộc phạm vi công việc để tra cứu." />
            {id && <button type="button" className="button secondary" onClick={() => navigate('monitoring')}>Chọn phương tiện</button>}</Panel></>
    );
    const status = current ? getBatteryStatus(view, current.id) : undefined;
    const samples = view.telemetry.filter((sample) => sample.vehicleId === identity.id).sort((left,right) => left.eventAt - right.eventAt);
    const packs = [...new Set(samples.map((item) => item.packId))];
    const rows = invalidPeriod ? [] : samples.filter((row) => (!pack || pack === row.packId) && (!since || day(row.eventAt) >= since) && (!until || day(row.eventAt) <= until));
    const short = status ? metricShort(status) : undefined;
    const long = status ? { healthy: 'Trong giới hạn demo', degraded: 'Suy giảm', unknown: 'Chưa xác định' }[status.longStatus] : undefined;
    return (
        <>
            <PageHeader title="Lịch sử viễn trắc" description={`${identity.code} · ${identity.plate} · ${current?.model ?? identity.name}`} />
            {status && short ? <div className="telemetry-status">
                <Panel title="Sức khỏe dài hạn">
                    <strong>{status.pack?.soh != null ? `${fmt(status.pack.soh)}% SoH` : '—'}</strong>
                    <p>{long} · {status.pack?.code ?? 'Chưa có pin gắn'}</p>
                </Panel>
                <Panel title="Bất thường ngắn hạn"><Badge tone={short.tone}>{short.label}</Badge>
                    <p>{status.sample?.rule ?? 'Cần thêm mẫu hợp lệ'}</p>
                </Panel>
                <Panel title="Độ mới dữ liệu"><Freshness status={status} />
                    <p>{status.ageMinutes != null && status.sample ? `${fmt(status.ageMinutes)} phút · mẫu lúc ${shortTime(status.sample.eventAt)}` : 'Chưa có mẫu hợp lệ'}</p>
                </Panel>
            </div> : <p className="history-only">Xe thuộc hồ sơ đã thực hiện. Bạn có thể xem các bản tin liên quan trong lịch sử.</p>}
            <Panel title="Dữ liệu theo thời gian" subtitle="Lọc theo thời điểm sự kiện và bộ pin được ghi trong từng bản tin.">
                <div className="telemetry-filters">
                    <label className="field"><span>Phương tiện</span><select value={identity.id} onChange={(e) => { setPack(''); navigate('monitoring',e.target.value); }}>
                        {view.vehicleIdentities.map((vehicle) => <option value={vehicle.id} key={vehicle.id}>{vehicle.code} · {vehicle.plate}</option>)}
                    </select></label>
                    <label className="field"><span>Bộ pin</span><select value={pack} onChange={(e) => setPack(e.target.value)}>
                        <option value="">Tất cả pin trong lịch sử</option>
                        {packs.map((id) => <option value={id} key={id}>{view.packs.find((item) => item.id === id)?.code ?? id}</option>)}
                    </select></label>
                    <label className="field">Từ ngày<input type="date" value={since} onChange={(e) => setSince(e.target.value)} /></label>
                    <label className="field">Đến ngày<input type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></label>
                </div>
                {invalidPeriod ? <p className="inline-warning" role="alert">Ngày kết thúc phải từ ngày bắt đầu trở đi.</p>
                    : rows.length > 0 ? (
                        <>
                            <Trend rows={rows} />
                            <div className="table-scroll">
                                <table className="data-table">
                                    <thead><tr><th>Mã sự kiện</th><th>Thời điểm đo</th><th>Tiếp nhận</th><th>Sẵn sàng</th><th>Pin</th><th>SoC (%)</th><th>Điện áp (V)</th><th>Dòng điện (A)</th><th>Nhiệt độ (°C)</th></tr></thead>
                                    <tbody>{[...rows].reverse().map((row) => (
                                        <tr key={row.id}><td>{row.id}</td><td>{dateTime(row.eventAt)}</td><td>{dateTime(row.receivedAt)}</td><td>{dateTime(row.readyAt)}</td>
                                            <td>{view.packs.find((item) => item.id === row.packId)?.code ?? row.packId}</td><td>{fmt(row.soc)}</td><td>{fmt(row.voltage)}</td><td>{fmt(row.current)}</td><td>{fmt(row.temp)}</td></tr>
                                    ))}</tbody>
                                </table>
                            </div>
                        </>
                    ) : <Empty title="Không có bản tin trong bộ lọc" description="Chọn khoảng thời gian hoặc bộ pin khác." />}
            </Panel>
        </>
    );
}

export function Overview(props: PageProps) {
    return props.page === 'monitoring' ? <Monitoring {...props} /> : <FleetOverview {...props} />;
}
