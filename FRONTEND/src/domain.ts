export type Role = 'manager' | 'driver' | 'technician' | 'admin';
export type VehicleState = 'ready' | 'waiting' | 'maintenance' | 'restricted';
export type TripProgress = 'assigned' | 'received' | 'enRoute' | 'arrived' | 'completed';
export type TicketStatus = 'waitingHandover' | 'handedOver' | 'inspecting' | 'readyForReturn' | 'returned' | 'closed';
export type ReportSource = 'alert' | 'issue' | 'manual';
export type ReplayMode = 'step' | 'pause' | 'resume' | 'late' | 'duplicate' | 'invalid' | 'warning';

export interface AuditEvent { actorId: string; at: number; label: string; note?: string }
export interface Account { id: string; username: string; name: string; email: string; role: Role; active: boolean; audit: AuditEvent[] }
export interface Vehicle { id: string; code: string; plate: string; name: string; model: string; location: string; family: string; status: VehicleState; restrictions: string[]; consumption: number }
export interface Pack { id: string; code: string; model: string; family: string; nominalKWh: number; fullKWh?: number; soh?: number; eligible: boolean }
export interface Link { id: string; vehicleId: string; packId: string; start: number; end?: number; ticketId?: string; actorId: string; endActorId?: string; endTicketId?: string; historyOnly?: boolean }
export interface Task { id: string; code: string; name: string; pickup: string; dropoff: string; start: number; end: number; distanceKm: number; serviceMinutes: number; notes: string }
export interface Shift { id: string; vehicleId: string; driverId: string; start: number; end: number }
export interface ChargeStop { id: string; name: string; location: string; powerKW: number; detourKm: number; lat: number; lng: number }
export interface Leg { name: string; at: number; kWh?: number; duration: number; delta: number }
export interface Candidate { id: string; vehicleId: string; driverId: string; shiftId: string; start: number; end: number; legs: Leg[]; reasons: string[]; feasible: boolean; neededKWh: number; availableKWh?: number; reserveKWh: number; chargeStop?: ChargeStop; chargeKWh: number; chargeMinutes: number }
export interface Trip { id: string; code: string; taskId: string; shiftId: string; vehicleId: string; driverId: string; start: number; end: number; progress: TripProgress; candidate: Candidate; events: AuditEvent[]; measuredKWh?: number }
export interface Telemetry { id: string; vehicleId: string; packId: string; eventAt: number; receivedAt: number; readyAt: number; location: string; lat: number; lng: number; soc: number; voltage: number; current: number; temp: number; shortStatus: 'normal' | 'warning'; rule: string }
export interface BatteryStatus { sample?: Telemetry; pack?: Pack; ageMinutes?: number; freshness: 'fresh' | 'stale' | 'unknown'; longStatus: 'healthy' | 'degraded' | 'unknown'; shortStatus: 'normal' | 'warning' | 'unknown' }
export interface Alert { id: string; vehicleId: string; packId: string; at: number; title: string; description: string; severity: 'warning' | 'critical'; eventId: string; rule: string; tripId?: string; tripProgress?: TripProgress; recipientIds: string[]; readBy: string[]; status: 'open' | 'handled'; note?: string; audit: AuditEvent[] }
export interface Issue { id: string; vehicleId: string; driverId: string; tripId?: string; shiftId?: string; at: number; description: string; status: 'open' | 'handled'; note?: string; audit: AuditEvent[] }
export interface Ticket { id: string; code: string; vehicleId: string; technicianId: string; driverId: string; sourceType: ReportSource; sourceId?: string; reason: string; openedAt: number; status: TicketStatus; result?: string; measures?: string; actions?: string; closedAt?: number; audit: AuditEvent[] }
export interface Ingestion { id: string; eventId: string; at: number; outcome: 'accepted' | 'late' | 'duplicate' | 'invalid'; note: string }
export interface Config { staleMinutes: number; reserveKWh: number; transitionMinutes: number; maxChargeFraction: number }
export interface Database {
    version: 1;
    now: number;
    serial: number;
    config: Config;
    replayPaused: boolean;
    pendingTelemetry: Telemetry[];
    vehicles: Vehicle[];
    packs: Pack[];
    links: Link[];
    accounts: Account[];
    shifts: Shift[];
    tasks: Task[];
    trips: Trip[];
    telemetry: Telemetry[];
    chargeStops: ChargeStop[];
    alerts: Alert[];
    issues: Issue[];
    tickets: Ticket[];
    ingestion: Ingestion[];
}
export type ScopedView = Omit<Database, 'pendingTelemetry' | 'serial' | 'version'> & { actor: Account; vehicleIdentities: Pick<Vehicle, 'id' | 'code' | 'name' | 'plate'>[] };
export interface Report { trips: Trip[]; alerts: Alert[]; tickets: Ticket[]; measuredKWh: number; estimatedKWh: number; measuredCount: number; estimatedCount: number }
type FormRecord<T extends { id: string }> = Omit<T, 'id'> & { id?: string };
export type Action =
    | { type: 'saveVehicle'; vehicle: FormRecord<Vehicle> }
    | { type: 'savePack'; pack: FormRecord<Pack> }
    | { type: 'saveTask'; task: FormRecord<Task> }
    | { type: 'saveShift'; shift: FormRecord<Shift> }
    | { type: 'assign'; taskId: string; candidateId: string; expected?: Candidate }
    | { type: 'advanceTrip'; tripId: string; progress: TripProgress }
    | { type: 'readAlert'; alertId: string }
    | { type: 'resolveAlert'; alertId: string; note: string }
    | { type: 'createIssue'; vehicleId: string; description: string; tripId?: string }
    | { type: 'resolveIssue'; issueId: string; note: string }
    | { type: 'openTicket'; vehicleId: string; technicianId: string; driverId: string; sourceType: ReportSource; sourceId?: string; reason: string }
    | { type: 'handOver' | 'acceptVehicle' | 'detachPack' | 'proposeReturn' | 'receiveReturn' | 'closeTicket'; ticketId: string }
    | { type: 'saveInspection'; ticketId: string; result: string; measures: string; actions: string }
    | { type: 'attachPack'; ticketId: string; packId: string }
    | { type: 'releaseVehicle'; vehicleId: string }
    | { type: 'saveAccount'; account: FormRecord<Omit<Account, 'audit'>> }
    | { type: 'setAccess'; accountId: string; role: Role; active: boolean }
    | { type: 'replay'; mode: ReplayMode; vehicleId?: string; minutes?: number };

export const roleLabels: Record<Role, string> = { manager: 'Quản lý đội xe', driver: 'Tài xế', technician: 'Kỹ thuật viên', admin: 'Quản trị viên' };
export const vehicleLabels: Record<VehicleState, string> = { ready: 'Sẵn sàng', waiting: 'Chờ bảo trì', maintenance: 'Đang bảo trì', restricted: 'Hạn chế khai thác' };
export const progressLabels: Record<TripProgress, string> = { assigned: 'Đã phân công', received: 'Đã nhận xe', enRoute: 'Đang thực hiện', arrived: 'Đã đến điểm giao', completed: 'Hoàn thành' };
export const ticketLabels: Record<TicketStatus, string> = { waitingHandover: 'Chờ bàn giao', handedOver: 'Đã bàn giao', inspecting: 'Đang kiểm tra', readyForReturn: 'Chờ nhận lại', returned: 'Đã nhận lại', closed: 'Đã đóng' };
export const DEMO_IDS = { manager: 'manager', driver: 'driver-01', technician: 'tech-01', admin: 'admin' } as const;
export const DEMO_START = Date.parse('2026-11-19T08:30:00+07:00');

export class DomainError extends Error {
    readonly status: number;

    constructor(message: string, status = 422) {
        super(message);
        this.name = 'DomainError';
        this.status = status;
    }
}

const MINUTE = 60_000;
const denied = () => new DomainError('Bạn không có quyền truy cập hoặc thực hiện thao tác này.', 403);

function requireRole(db: Database, actorId: string, role?: Role): Account {
    const actor = db.accounts.find((account) => account.id === actorId && account.active);
    if (!actor) throw new DomainError('Phiên làm việc đã hết hiệu lực. Vui lòng đăng nhập lại.', 401);
    if (role && actor.role !== role) throw denied();
    return actor;
}

function byId<T extends { id: string }>(records: T[], id: string | undefined, label: string): T {
    const record = records.find((entry) => entry.id === id);
    if (!record) throw new DomainError(`Không tìm thấy ${label}.`, 404);
    return record;
}

function currentLink(db: Pick<Database, 'links'>, vehicleId: string) {
    return db.links.find((link) => link.vehicleId === vehicleId && link.end === undefined && !link.historyOnly);
}

export function view(db: Database, actorId: string): ScopedView {
    const actor = requireRole(db, actorId);
    const manager = actor.role === 'manager';
    const driver = actor.role === 'driver';
    const tech = actor.role === 'technician';
    const admin = actor.role === 'admin';
    const tickets = db.tickets.filter((ticket) => manager || (driver && ticket.driverId === actor.id) || (tech && ticket.technicianId === actor.id));
    const shifts = db.shifts.filter((shift) => manager || (driver && shift.driverId === actor.id));
    const trips = db.trips.filter((trip) => manager || (driver && trip.driverId === actor.id));
    const currentVehicleIds = new Set([
        ...shifts.filter((shift) => shift.end >= db.now),
        ...trips.filter((trip) => trip.progress !== 'completed'),
        ...tickets.filter((ticket) => ticket.status !== 'closed'),
    ].map((record) => record.vehicleId));
    const periods = [
        ...shifts.map((shift) => ({ vehicleId: shift.vehicleId, start: shift.start, end: Math.min(shift.end, db.now) })),
        ...trips.map((trip) => ({ vehicleId: trip.vehicleId, start: trip.start, end: trip.progress === 'completed' ? trip.events.at(-1)?.at ?? trip.end : db.now })),
        ...tickets.map((ticket) => ({ vehicleId: ticket.vehicleId, start: ticket.openedAt, end: ticket.closedAt ?? db.now })),
    ].filter((period) => period.start <= period.end);
    const inScopeAt = (vehicleId: string, at: number) => periods.some((period) => period.vehicleId === vehicleId && period.start <= at && at <= period.end);
    const vehicles = db.vehicles.filter((vehicle) => manager || currentVehicleIds.has(vehicle.id));
    const links = manager ? db.links : db.links.flatMap((link) => {
        if (currentVehicleIds.has(link.vehicleId) && link.end === undefined) return [link];
        const startedOnOwnedTicket = tickets.some((ticket) => ticket.id === link.ticketId);
        const endedOnOwnedTicket = tickets.some((ticket) => ticket.id === link.endTicketId);
        const overlapsPeriod = periods.some((period) => period.vehicleId === link.vehicleId && period.end >= link.start && period.start < (link.end ?? Infinity));
        if (!startedOnOwnedTicket && !endedOnOwnedTicket && !overlapsPeriod) return [];
        const endVisible = link.end !== undefined && (endedOnOwnedTicket || inScopeAt(link.vehicleId, link.end));
        return [{ ...link, historyOnly: true, end: endVisible ? link.end : undefined, ticketId: startedOnOwnedTicket ? link.ticketId : undefined, endActorId: endVisible ? link.endActorId : undefined, endTicketId: endedOnOwnedTicket ? link.endTicketId : undefined }];
    });
    const alerts = db.alerts.filter((alert) => manager || (driver && alert.recipientIds.includes(actor.id)) || (tech && tickets.some((ticket) => ticket.sourceType === 'alert' && ticket.sourceId === alert.id)));
    const issues = db.issues.filter((issue) => manager || (driver && issue.driverId === actor.id) || (tech && tickets.some((ticket) => ticket.sourceType === 'issue' && ticket.sourceId === issue.id)));
    const relatedAccounts = new Set<string>([actor.id]);
    const previewIds = new Set(vehicles.filter((vehicle) => driver && (trips.some((trip) => trip.vehicleId === vehicle.id && trip.progress !== 'completed') || shifts.some((shift) => shift.vehicleId === vehicle.id && shift.end >= db.now)))
        .map((vehicle) => getBatteryStatus(db, vehicle.id).sample?.id));
    const telemetry = db.telemetry.filter((sample) => manager || inScopeAt(sample.vehicleId, sample.eventAt) || previewIds.has(sample.id) || alerts.some((alert) => alert.eventId === sample.id));
    const activePacks = new Set(links.filter((link) => link.end === undefined && !link.historyOnly).map((link) => link.packId));
    const evidencePacks = new Set([...links, ...telemetry, ...alerts].map((record) => record.packId));
    const allLinked = new Set(db.links.filter((link) => link.end === undefined).map((link) => link.packId));
    const inspectionFamilies = new Set(tech ? tickets.filter((ticket) => ticket.status === 'inspecting').map((ticket) => vehicles.find((vehicle) => vehicle.id === ticket.vehicleId)?.family) : []);
    const packs = manager ? db.packs : db.packs.flatMap((pack) => {
        if (activePacks.has(pack.id) || (inspectionFamilies.has(pack.family) && pack.eligible && !allLinked.has(pack.id))) return [pack];
        // A historical reference permits identification, but does not expose current health or eligibility.
        return evidencePacks.has(pack.id) ? [{ ...pack, fullKWh: undefined, soh: undefined, eligible: false }] : [];
    });
    const knownVehicleIds = new Set([...shifts, ...trips, ...tickets, ...alerts, ...issues].map((record) => record.vehicleId));
    const vehicleIdentities = db.vehicles.filter((vehicle) => manager || knownVehicleIds.has(vehicle.id)).map(({ id, code, name, plate }) => ({ id, code, name, plate }));
    for (const ticket of tickets) {
        relatedAccounts.add(ticket.driverId);
        relatedAccounts.add(ticket.technicianId);
        for (const event of ticket.audit) relatedAccounts.add(event.actorId);
    }
    for (const item of [...trips.map((trip) => ({ audit: trip.events })), ...alerts, ...issues]) {
        for (const event of item.audit) relatedAccounts.add(event.actorId);
    }
    for (const link of links) {
        relatedAccounts.add(link.actorId);
        if (link.endActorId) relatedAccounts.add(link.endActorId);
    }
    return {
        actor,
        now: db.now,
        config: db.config,
        replayPaused: db.replayPaused,
        vehicles,
        vehicleIdentities,
        packs,
        links,
        accounts: db.accounts.filter((account) => admin || manager || relatedAccounts.has(account.id)).map((account) => admin ? account : { ...account, audit: [] }),
        shifts,
        tasks: db.tasks.filter((task) => manager || trips.some((trip) => trip.taskId === task.id)),
        trips,
        telemetry,
        chargeStops: manager || driver ? db.chargeStops : [],
        alerts,
        issues,
        tickets,
        ingestion: manager ? db.ingestion : [],
    };
}

export function getBatteryStatus(db: Pick<Database, 'now' | 'config' | 'links' | 'packs' | 'telemetry'>, vehicleId: string): BatteryStatus {
    const link = currentLink(db, vehicleId);
    const pack = db.packs.find((entry) => entry.id === link?.packId);
    const sample = db.telemetry
        .filter((entry) => entry.vehicleId === vehicleId && entry.packId === link?.packId && entry.eventAt >= (link?.start ?? 0))
        .reduce<Telemetry | undefined>((latest, entry) => !latest || entry.eventAt > latest.eventAt ? entry : latest, undefined);
    const ageMinutes = sample ? Math.max(0, (db.now - sample.eventAt) / MINUTE) : undefined;
    const freshness = ageMinutes === undefined ? 'unknown' : ageMinutes > db.config.staleMinutes ? 'stale' : 'fresh';
    return {
        sample, pack, ageMinutes, freshness,
        longStatus: pack?.soh === undefined ? 'unknown' : pack.soh < 80 ? 'degraded' : 'healthy',
        shortStatus: freshness === 'fresh' ? sample?.shortStatus ?? 'unknown' : 'unknown',
    };
}

export function nextProgress(progress: TripProgress): TripProgress | undefined {
    const sequence: TripProgress[] = ['assigned', 'received', 'enRoute', 'arrived', 'completed'];
    return sequence[sequence.indexOf(progress) + 1];
}

const overlap = (start: number, end: number, otherStart: number, otherEnd: number) => start < otherEnd && otherStart < end;
const round = (value: number) => Math.round(value * 100) / 100;

export function recommend(db: Database, actorId: string, taskId: string): Candidate[] {
    requireRole(db, actorId, 'manager');
    const task = byId(db.tasks, taskId, 'nhiệm vụ');
    if (db.trips.some((trip) => trip.taskId === task.id)) return [];
    const candidates = db.shifts.filter((shift) => overlap(task.start, task.end, shift.start, shift.end)).flatMap((shift) => {
        const vehicle = byId(db.vehicles, shift.vehicleId, 'xe');
        const driver = byId(db.accounts, shift.driverId, 'tài xế');
        const battery = getBatteryStatus(db, vehicle.id);
        const fullKWh = battery.pack?.fullKWh ?? (battery.pack?.soh === undefined ? undefined : battery.pack.nominalKWh * (battery.pack.soh / 100));
        const availableKWh = fullKWh !== undefined && battery.freshness === 'fresh' && battery.sample ? battery.sample.soc / 100 * fullKWh : undefined;
        const reserveKWh = db.config.reserveKWh;
        const conflicts = db.trips.filter((trip) => trip.vehicleId === vehicle.id || trip.driverId === driver.id).map((trip) => ({
            start: trip.start,
            end: trip.progress === 'completed' ? trip.events.at(-1)?.at ?? trip.end : Math.max(trip.start <= db.now ? db.now : trip.start, trip.end),
        })).sort((first, second) => first.start - second.start);

        return [undefined, ...db.chargeStops].map((chargeStop) => {
            const reasons: string[] = [];
            if (!driver.active || driver.role !== 'driver') reasons.push('Tài xế hiện không có quyền nhận chuyến.');
            if (vehicle.status !== 'ready' || vehicle.restrictions.length) reasons.push('Xe đang chờ bảo trì, đang bảo trì hoặc có hạn chế khai thác.');
            if (!battery.pack?.eligible || battery.pack.family !== vehicle.family) reasons.push('Xe chưa gắn bộ pin hợp lệ.');
            if (battery.shortStatus === 'warning') reasons.push('Pin có dấu hiệu bất thường ngắn hạn cần xử lý.');
            if (db.alerts.some((alert) => alert.vehicleId === vehicle.id && alert.packId === battery.pack?.id && alert.status === 'open')) reasons.push('Bộ pin đang có cảnh báo chờ xử lý.');
            if (battery.freshness === 'stale') reasons.push('Mẫu pin gần nhất đã cũ.');
            if (availableKWh === undefined) reasons.push('Chưa đủ dữ liệu hợp lệ để xác định năng lượng khả dụng.');

            const firstKm = chargeStop ? task.distanceKm * 0.42 + chargeStop.detourKm / 2 : task.distanceKm;
            const secondKm = chargeStop ? task.distanceKm * 0.58 + chargeStop.detourKm / 2 : 0;
            const firstKWh = firstKm * vehicle.consumption;
            const secondKWh = secondKm * vehicle.consumption;
            const atStop = availableKWh === undefined ? undefined : availableKWh - firstKWh;
            const canReachStop = atStop !== undefined && atStop >= reserveKWh - 1e-8;
            const chargeLimit = chargeStop && fullKWh !== undefined && canReachStop ? Math.max(0, db.config.maxChargeFraction * fullKWh - atStop) : 0;
            const chargeKWh = chargeStop && canReachStop ? Math.min(chargeLimit, Math.max(0, reserveKWh + secondKWh - atStop)) : 0;
            const chargeMinutes = chargeStop ? Math.ceil(chargeKWh / chargeStop.powerKW * 60) : 0;
            const firstMinutes = Math.ceil(firstKm / 42 * 60);
            const secondMinutes = Math.ceil(secondKm / 42 * 60);
            const totalMinutes = firstMinutes + chargeMinutes + secondMinutes + task.serviceMinutes;
            let start = Math.max(task.start, shift.start, db.now);
            const transition = db.config.transitionMinutes * MINUTE;
            for (const conflict of conflicts) {
                if (overlap(start, start + totalMinutes * MINUTE, conflict.start - transition, conflict.end + transition)) start = conflict.end + transition;
            }
            const end = start + totalMinutes * MINUTE;
            if (end > task.end || end > shift.end) reasons.push('Lịch trình vượt khung giờ nhiệm vụ hoặc ca sau khi tính chuyển tiếp.');
            if (atStop !== undefined && atStop < reserveKWh - 1e-8) reasons.push(chargeStop ? 'Không giữ đủ mức dự trữ khi đến điểm sạc, trước khi nạp.' : 'Không giữ đủ mức dự trữ khi đến điểm giao.');
            if (chargeStop && canReachStop && atStop + chargeKWh - secondKWh < reserveKWh - 1e-8) reasons.push('Năng lượng sau khi nạp theo giới hạn chưa đủ cho chặng còn lại.');
            const legs: Leg[] = [{ name: `Khởi hành · ${task.pickup}`, at: start, kWh: availableKWh === undefined ? undefined : round(availableKWh), duration: 0, delta: 0 }];
            let cursor = start + firstMinutes * MINUTE;
            legs.push({ name: chargeStop ? `Đến ${chargeStop.name}` : `Đến ${task.dropoff}`, at: cursor, kWh: atStop === undefined ? undefined : round(atStop), duration: firstMinutes, delta: -round(firstKWh) });
            if (chargeStop) {
                cursor += chargeMinutes * MINUTE;
                legs.push({ name: canReachStop ? 'Kết thúc dừng sạc' : 'Chưa thể tính nạp tại điểm sạc', at: cursor, kWh: atStop === undefined ? undefined : round(atStop + chargeKWh), duration: chargeMinutes, delta: round(chargeKWh) });
                cursor += secondMinutes * MINUTE;
                legs.push({ name: `Đến ${task.dropoff}`, at: cursor, kWh: atStop === undefined ? undefined : round(atStop + chargeKWh - secondKWh), duration: secondMinutes, delta: -round(secondKWh) });
            }
            legs.push({ name: 'Hoàn tất phục vụ', at: end, kWh: legs[legs.length - 1].kWh, duration: task.serviceMinutes, delta: 0 });
            return {
                id: `${shift.id}:${chargeStop?.id ?? 'direct'}`, vehicleId: vehicle.id, driverId: driver.id, shiftId: shift.id,
                start, end, legs, reasons, feasible: reasons.length === 0, neededKWh: round(firstKWh + secondKWh),
                availableKWh: availableKWh === undefined ? undefined : round(availableKWh), reserveKWh,
                chargeStop, chargeKWh: round(chargeKWh), chargeMinutes,
            };
        });
    });
    return candidates.sort((first, second) => Number(second.feasible) - Number(first.feasible) || Number(Boolean(first.chargeStop)) - Number(Boolean(second.chargeStop)) || first.end - second.end || first.id.localeCompare(second.id));
}

export function summarize(db: Database, actorId: string, start: number, end: number): Report {
    requireRole(db, actorId, 'manager');
    if (!Number.isFinite(start) || !Number.isFinite(end) || start > end) throw new DomainError('Khoảng thời gian báo cáo không hợp lệ.');
    const includes = (at: number) => at >= start && at <= end;
    const trips = db.trips.filter((trip) => includes(trip.start));
    const measured = trips.filter((trip) => trip.measuredKWh !== undefined);
    return {
        trips, alerts: db.alerts.filter((alert) => includes(alert.at)), tickets: db.tickets.filter((ticket) => includes(ticket.openedAt)),
        measuredKWh: round(measured.reduce((sum, trip) => sum + (trip.measuredKWh ?? 0), 0)),
        estimatedKWh: round(trips.reduce((sum, trip) => sum + trip.candidate.neededKWh, 0)),
        measuredCount: measured.length, estimatedCount: trips.length,
    };
}

const validText = (value: string) => value.trim().length > 0;
const validPositive = (value: number) => Number.isFinite(value) && value > 0;
const sameText = (first: string, second: string) => first.trim().toLowerCase() === second.trim().toLowerCase();

function allocate(db: Database, prefix: string) {
    db.serial += 1;
    return `${prefix}-${db.serial}`;
}

function checkWindow(start: number, end: number) {
    if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) throw new DomainError('Thời gian kết thúc phải sau thời gian bắt đầu.');
}

function audit(db: Database, actorId: string, label: string, note?: string): AuditEvent {
    return { actorId, at: db.now, label, note };
}

function recordAlert(db: Database, sample: Telemetry) {
    const existing = db.alerts.some((alert) => alert.vehicleId === sample.vehicleId && alert.packId === sample.packId && alert.status === 'open');
    if (sample.shortStatus !== 'warning' || existing) return;
    const trip = db.trips.find((entry) => entry.vehicleId === sample.vehicleId && entry.start <= sample.eventAt && entry.progress !== 'completed');
    const shift = db.shifts.find((entry) => entry.vehicleId === sample.vehicleId && entry.start <= sample.eventAt && sample.eventAt < entry.end);
    const driverId = trip?.driverId ?? shift?.driverId;
    const recipients = db.accounts.filter((account) => account.active && (account.role === 'manager' || (account.role === 'driver' && account.id === driverId)));
    db.alerts.unshift({
        id: allocate(db, 'CB'), vehicleId: sample.vehicleId, packId: sample.packId, at: sample.eventAt,
        title: sample.temp >= 55 ? 'Nhiệt độ pin vượt ngưỡng demo' : 'Dấu hiệu bất thường ngắn hạn',
        description: `Ghi nhận ${sample.temp} °C, SoC ${sample.soc}%. Cần quản lý xem xét theo quy trình.`, severity: sample.temp >= 55 ? 'critical' : 'warning',
        eventId: sample.id, rule: sample.rule, tripId: trip?.id, tripProgress: trip?.progress,
        recipientIds: recipients.map((account) => account.id), readBy: [], status: 'open', audit: [],
    });
}

function ingest(db: Database, sample: Telemetry): Ingestion['outcome'] {
    const matchingLink = db.links.some((link) => link.vehicleId === sample.vehicleId && link.packId === sample.packId && link.start <= sample.eventAt && (link.end === undefined || sample.eventAt < link.end));
    const valid = sample.id && matchingLink && Number.isFinite(sample.eventAt) && sample.eventAt <= sample.receivedAt && sample.receivedAt <= sample.readyAt && sample.readyAt <= db.now
        && sample.soc >= 0 && sample.soc <= 100 && Number.isFinite(sample.temp) && sample.temp >= -40 && sample.temp <= 110 && validPositive(sample.voltage)
        && Number.isFinite(sample.current) && Math.abs(sample.lat) <= 90 && Math.abs(sample.lng) <= 180;
    let outcome: Ingestion['outcome'];
    let note: string;
    if (!valid) {
        outcome = 'invalid';
        note = 'Không hợp lệ về định danh, liên kết tại lúc đo, thứ tự mốc thời gian hoặc phạm vi giá trị/đơn vị.';
    } else if (db.telemetry.some((entry) => entry.id === sample.id)) {
        outcome = 'duplicate';
        note = 'Đã có mã sự kiện. Giữ lại một bản ghi logic.';
    } else {
        const latest = db.telemetry.some((entry) => entry.vehicleId === sample.vehicleId && entry.packId === sample.packId && entry.eventAt >= sample.eventAt);
        outcome = latest ? 'late' : 'accepted';
        note = latest ? 'Bổ sung lịch sử, giữ nguyên mẫu hiện tại.' : 'Đã ghi nhận mẫu hợp lệ.';
        db.telemetry.push(sample);
        if (!latest) recordAlert(db, sample);
    }
    db.ingestion.unshift({ id: allocate(db, 'NHATKY'), eventId: sample.id, at: db.now, outcome, note });
    return outcome;
}

function replaySample(db: Database, vehicle: Vehicle, eventAt: number, warning = false): Telemetry | undefined {
    const link = currentLink(db, vehicle.id);
    if (!link || eventAt < link.start) return undefined;
    const recent = getBatteryStatus(db, vehicle.id).sample;
    const offset = (db.serial % 9 - 4) * 0.00025;
    return {
        id: allocate(db, 'SK'), vehicleId: vehicle.id, packId: link.packId, eventAt, receivedAt: Math.max(eventAt, db.now - 400), readyAt: db.now,
        location: vehicle.location, lat: (recent?.lat ?? 10.8057) + offset, lng: (recent?.lng ?? 106.7184) + offset,
        soc: Math.max(0, recent?.soc ?? 56), voltage: recent?.voltage ?? 358, current: recent?.current ?? 12,
        temp: warning ? 57 : 30 + db.serial % 4, shortStatus: warning ? 'warning' : 'normal', rule: 'Quy tắc nhiệt độ demo · v1',
    };
}

function replay(db: Database, action: Extract<Action, { type: 'replay' }>): string {
    if (action.mode === 'pause') {
        db.replayPaused = true;
        return 'Đã mô phỏng gián đoạn. Đồng hồ kịch bản vẫn có thể tiến.';
    }
    if (action.mode === 'resume') {
        db.replayPaused = false;
        const pending = db.pendingTelemetry;
        db.pendingTelemetry = [];
        for (const sample of pending) ingest(db, { ...sample, readyAt: db.now });
        return `Đã phục hồi phát lại và xử lý ${pending.length} bản tin đang chờ.`;
    }
    if (action.mode === 'step') {
        const minutes = action.minutes ?? 5;
        if (!validPositive(minutes) || minutes > 1440) throw new DomainError('Số phút phát lại không hợp lệ.');
        db.now += MINUTE * minutes;
        for (const vehicle of db.vehicles.filter((entry) => entry.id !== 'veh-05' && entry.id !== action.vehicleId)) {
            const sample = replaySample(db, vehicle, db.now - 5_000);
            if (!sample) continue;
            if (db.replayPaused) db.pendingTelemetry.push(sample);
            else ingest(db, sample);
        }
        return db.replayPaused ? `Đã tiến ${minutes} phút. Bản tin đang chờ phục hồi.` : `Đã phát lại ${minutes} phút dữ liệu.`;
    }
    const vehicle = byId(db.vehicles, action.vehicleId ?? 'veh-01', 'xe trong kịch bản');
    const current = getBatteryStatus(db, vehicle.id).sample;
    if (action.mode === 'duplicate' && !current) throw new DomainError('Xe chưa có bản tin mẫu để thử gửi trùng.');
    const time = action.mode === 'late' && current ? current.eventAt - 30_000 : db.now;
    const sample = action.mode === 'duplicate' ? current : replaySample(db, vehicle, time, action.mode === 'warning');
    if (!sample) throw new DomainError('Xe không có pin hợp lệ tại thời điểm thử phát bản tin.');
    if (action.mode === 'invalid') sample.soc = 132;
    // Break a time tie only when simulating a new live sample at exactly the same instant.
    if (action.mode === 'warning' && current?.eventAt === sample.eventAt) {
        db.now += 1;
        sample.eventAt = db.now;
        sample.receivedAt = db.now;
        sample.readyAt = db.now;
    }
    if (db.replayPaused) {
        db.pendingTelemetry.push(sample);
        return 'Bản tin mẫu được giữ đến khi kết nối phục hồi.';
    }
    const result = ingest(db, sample);
    return { accepted: 'Đã tiếp nhận bản tin demo.', late: 'Đã bổ sung bản tin đến muộn vào lịch sử.', duplicate: 'Đã phát hiện bản tin trùng.', invalid: 'Đã từ chối bản tin không hợp lệ.' }[result];
}

export function execute(db: Database, actorId: string, action: Action): { db: Database; message: string; id?: string } {
    const actor = requireRole(db, actorId);
    const next = structuredClone(db);
    const done = (message: string, id?: string) => ({ db: next, message, id });
    const manager = () => requireRole(next, actorId, 'manager');
    const admin = () => requireRole(next, actorId, 'admin');

    switch (action.type) {
        case 'saveVehicle': {
            manager();
            const input = action.vehicle;
            if (![input.code, input.plate, input.name, input.model, input.location, input.family].every(validText) || !validPositive(input.consumption)) throw new DomainError('Nhập đủ thông tin xe và suất tiêu thụ lớn hơn 0.');
            const existing = input.id ? byId(next.vehicles, input.id, 'xe') : undefined;
            if (next.vehicles.some((entry) => entry.id !== input.id && (sameText(entry.code, input.code) || sameText(entry.plate, input.plate)))) throw new DomainError('Mã xe hoặc biển số đã tồn tại.', 409);
            const activePack = next.packs.find((pack) => pack.id === currentLink(next, input.id ?? '')?.packId);
            if (activePack && activePack.family !== input.family) throw new DomainError('Nhóm tương thích của xe phải khớp với bộ pin đang gắn.');
            const id = existing?.id ?? allocate(next, 'XE');
            // Asset edits do not implicitly release a vehicle from a maintenance workflow.
            const record = { ...input, code: input.code.trim(), plate: input.plate.trim(), id, status: existing?.status ?? 'ready' as VehicleState, restrictions: existing?.restrictions ?? [] };
            next.vehicles = [...next.vehicles.filter((entry) => entry.id !== id), record];
            return done('Đã lưu hồ sơ xe.', id);
        }
        case 'savePack': {
            manager();
            const input = action.pack;
            if (![input.code, input.model, input.family].every(validText) || !validPositive(input.nominalKWh)) throw new DomainError('Nhập đủ thông tin pin và năng lượng danh định lớn hơn 0.');
            if (input.soh !== undefined && (!Number.isFinite(input.soh) || input.soh <= 0 || input.soh > 100)) throw new DomainError('SoH phải nằm trong khoảng trên 0 đến 100%.');
            if (input.fullKWh !== undefined && (!validPositive(input.fullKWh) || input.fullKWh > input.nominalKWh)) throw new DomainError('Năng lượng toàn dải hiện tại phải lớn hơn 0 và không vượt năng lượng danh định.');
            if (next.packs.some((entry) => entry.id !== input.id && sameText(entry.code, input.code))) throw new DomainError('Mã pin đã tồn tại.', 409);
            if (input.id) byId(next.packs, input.id, 'pin');
            const existingLink = next.links.find((link) => link.packId === input.id && link.end === undefined);
            if (existingLink && byId(next.vehicles, existingLink.vehicleId, 'xe').family !== input.family) throw new DomainError('Nhóm tương thích của pin phải khớp với xe đang gắn pin này.');
            const id = input.id ?? allocate(next, 'PIN');
            next.packs = [...next.packs.filter((entry) => entry.id !== id), { ...input, code: input.code.trim(), id }];
            return done('Đã lưu hồ sơ bộ pin.', id);
        }
        case 'saveTask': {
            manager();
            const input = action.task;
            if (![input.code, input.name, input.pickup, input.dropoff].every(validText) || !validPositive(input.distanceKm) || !Number.isFinite(input.serviceMinutes) || input.serviceMinutes < 0) throw new DomainError('Nhập đủ tên, mã, điểm nhận/giao, quãng đường và thời gian phục vụ hợp lệ.');
            checkWindow(input.start, input.end);
            if (next.tasks.some((entry) => entry.id !== input.id && sameText(entry.code, input.code))) throw new DomainError('Mã nhiệm vụ đã tồn tại.', 409);
            if (input.id) byId(next.tasks, input.id, 'nhiệm vụ');
            if (input.id && next.trips.some((trip) => trip.taskId === input.id)) throw new DomainError('Nhiệm vụ đã có chuyến. Hãy giữ nguyên dữ liệu đã dùng để phân công.', 409);
            const id = input.id ?? allocate(next, 'NV');
            next.tasks = [...next.tasks.filter((entry) => entry.id !== id), { ...input, code: input.code.trim(), id }];
            return done('Đã lưu nhiệm vụ vận tải.', id);
        }
        case 'saveShift': {
            manager();
            const input = action.shift;
            checkWindow(input.start, input.end);
            byId(next.vehicles, input.vehicleId, 'xe');
            const driver = byId(next.accounts, input.driverId, 'tài xế');
            if (driver.role !== 'driver' || !driver.active) throw new DomainError('Chọn tài xế đang được cấp quyền.');
            if (input.id) byId(next.shifts, input.id, 'ca');
            const conflict = next.shifts.find((shift) => shift.id !== input.id && (shift.vehicleId === input.vehicleId || shift.driverId === input.driverId) && overlap(input.start, input.end, shift.start, shift.end));
            if (conflict) throw new DomainError(`Ca trùng với ${conflict.id} của ${conflict.vehicleId === input.vehicleId ? 'xe đã chọn' : 'tài xế đã chọn'}.`, 409);
            const assigned = next.trips.find((trip) => trip.shiftId === input.id && (trip.vehicleId !== input.vehicleId || trip.driverId !== input.driverId || trip.start < input.start || trip.end > input.end));
            if (assigned) throw new DomainError(`Chuyến ${assigned.code} đã phân công sẽ nằm ngoài ca mới.`, 409);
            const id = input.id ?? allocate(next, 'CA');
            next.shifts = [...next.shifts.filter((entry) => entry.id !== id), { ...input, id }];
            return done('Đã lưu ca làm việc.', id);
        }
        case 'assign': {
            manager();
            if (next.trips.some((trip) => trip.taskId === action.taskId)) throw new DomainError('Nhiệm vụ đã có chuyến được lưu. Vui lòng làm mới danh sách.', 409);
            const candidate = recommend(next, actorId, action.taskId).find((item) => item.id === action.candidateId);
            if (!candidate?.feasible) throw new DomainError(candidate?.reasons.join(' ') || 'Phương án không còn trong danh sách. Vui lòng cập nhật gợi ý.', 409);
            if (action.expected) {
                const plan = ({ vehicleId, driverId, start, end, chargeKWh, neededKWh, availableKWh, legs }: Candidate) => ({ vehicleId, driverId, start, end, chargeKWh, neededKWh, availableKWh, legs });
                if (JSON.stringify(plan(action.expected)) !== JSON.stringify(plan(candidate))) throw new DomainError('Nguồn lực, lịch trình hoặc giá trị năng lượng của phương án đã thay đổi. Vui lòng xem gợi ý mới.', 409);
            }
            const id = allocate(next, 'CH');
            next.trips.unshift({ id, code: id, taskId: action.taskId, shiftId: candidate.shiftId, vehicleId: candidate.vehicleId, driverId: candidate.driverId, start: candidate.start, end: candidate.end, progress: 'assigned', candidate, events: [audit(next, actorId, 'Xác nhận phân công')] });
            return done('Đã phân công chuyến và cập nhật ca của tài xế.', id);
        }
        case 'advanceTrip': {
            const trip = byId(next.trips, action.tripId, 'chuyến đi');
            if (actor.role !== 'driver' || trip.driverId !== actorId) throw denied();
            if (nextProgress(trip.progress) !== action.progress) throw new DomainError('Thao tác sai thứ tự tiến độ chuyến.', 409);
            trip.progress = action.progress;
            trip.events.push(audit(next, actorId, progressLabels[trip.progress]));
            return done('Đã cập nhật tiến độ chuyến.', trip.id);
        }
        case 'readAlert': {
            const alert = byId(next.alerts, action.alertId, 'cảnh báo');
            if ((actor.role !== 'manager' && actor.role !== 'driver') || !alert.recipientIds.includes(actorId)) throw denied();
            if (!alert.readBy.includes(actorId)) {
                alert.readBy.push(actorId);
                alert.audit.push(audit(next, actorId, 'Xác nhận đã đọc cảnh báo'));
            }
            return done('Đã đánh dấu đã đọc.', alert.id);
        }
        case 'resolveAlert': {
            manager();
            const alert = byId(next.alerts, action.alertId, 'cảnh báo');
            if (!validText(action.note)) throw new DomainError('Nhập hướng xử lý cảnh báo.');
            alert.status = 'handled';
            alert.note = action.note.trim();
            alert.audit.push(audit(next, actorId, 'Ghi nhận hướng xử lý', alert.note));
            return done('Đã ghi nhận hướng xử lý cảnh báo.', alert.id);
        }
        case 'createIssue': {
            requireRole(next, actorId, 'driver');
            const trip = action.tripId ? byId(next.trips, action.tripId, 'chuyến đi') : undefined;
            const shift = next.shifts.find((entry) => entry.vehicleId === action.vehicleId && entry.driverId === actorId && entry.start <= next.now && next.now < entry.end);
            if (trip ? (trip.driverId !== actorId || trip.vehicleId !== action.vehicleId || (trip.progress === 'completed' && !shift)) : !shift) throw denied();
            if (!validText(action.description)) throw new DomainError('Nhập mô tả hiện tượng quan sát được.');
            const id = allocate(next, 'PA');
            next.issues.unshift({ id, vehicleId: action.vehicleId, driverId: actorId, tripId: trip?.id, shiftId: trip?.shiftId ?? shift?.id, at: next.now, description: action.description.trim(), status: 'open', audit: [audit(next, actorId, 'Gửi phản ánh')] });
            return done('Đã gửi phản ánh cho quản lý đội xe.', id);
        }
        case 'resolveIssue': {
            manager();
            const issue = byId(next.issues, action.issueId, 'phản ánh');
            if (!validText(action.note)) throw new DomainError('Nhập hướng xử lý phản ánh.');
            issue.status = 'handled';
            issue.note = action.note.trim();
            issue.audit.push(audit(next, actorId, 'Ghi nhận hướng xử lý', issue.note));
            return done('Đã ghi nhận hướng xử lý phản ánh.', issue.id);
        }
        case 'openTicket': {
            manager();
            const vehicle = byId(next.vehicles, action.vehicleId, 'xe');
            if (action.sourceType !== 'manual') {
                const source = action.sourceType === 'alert' ? byId(next.alerts, action.sourceId, 'cảnh báo') : byId(next.issues, action.sourceId, 'phản ánh');
                if (source.vehicleId !== vehicle.id) throw new DomainError('Nguồn sự cố thuộc xe khác.');
                const existing = next.tickets.find((ticket) => ticket.sourceId === source.id && ticket.sourceType === action.sourceType && ticket.status !== 'closed');
                if (existing) return done(`Nguồn này đã có phiếu đang mở (${existing.code}).`, existing.id);
            }
            const tech = byId(next.accounts, action.technicianId, 'kỹ thuật viên');
            const driver = byId(next.accounts, action.driverId, 'tài xế');
            if (!tech.active || tech.role !== 'technician' || !driver.active || driver.role !== 'driver') throw new DomainError('Chọn kỹ thuật viên và tài xế còn quyền thực hiện.');
            const reason = action.reason.trim() || (action.sourceType === 'alert' ? 'Kiểm tra theo cảnh báo pin' : action.sourceType === 'issue' ? 'Kiểm tra theo phản ánh của tài xế' : '');
            if (!reason) throw new DomainError('Nhập lý do mở phiếu chủ động.');
            const id = allocate(next, 'BT');
            next.tickets.unshift({ id, code: id, vehicleId: vehicle.id, technicianId: tech.id, driverId: driver.id, sourceType: action.sourceType, sourceId: action.sourceType === 'manual' ? undefined : action.sourceId, reason, openedAt: next.now, status: 'waitingHandover', audit: [audit(next, actorId, 'Mở và giao phiếu bảo trì')] });
            if (vehicle.status !== 'maintenance') vehicle.status = 'waiting';
            return done('Đã giao phiếu bảo trì và chặn phân công chuyến mới cho xe.', id);
        }
        case 'handOver':
        case 'acceptVehicle':
        case 'saveInspection':
        case 'detachPack':
        case 'attachPack':
        case 'proposeReturn':
        case 'receiveReturn':
        case 'closeTicket': {
            const ticket = byId(next.tickets, action.ticketId, 'phiếu bảo trì');
            const vehicle = byId(next.vehicles, ticket.vehicleId, 'xe');
            const driverAction = action.type === 'handOver' || action.type === 'receiveReturn';
            if (action.type === 'closeTicket') manager();
            else if (driverAction ? actor.role !== 'driver' || ticket.driverId !== actorId : actor.role !== 'technician' || ticket.technicianId !== actorId) throw denied();
            const expected: TicketStatus = action.type === 'handOver' ? 'waitingHandover'
                : action.type === 'acceptVehicle' ? 'handedOver' : action.type === 'receiveReturn' ? 'readyForReturn' : action.type === 'closeTicket' ? 'returned' : 'inspecting';
            if (ticket.status !== expected) throw new DomainError(`Chưa thể thực hiện ở bước “${ticketLabels[ticket.status]}”. Cần trạng thái “${ticketLabels[expected]}”.`, 409);
            const activeLink = currentLink(next, vehicle.id);
            const activePack = next.packs.find((pack) => pack.id === activeLink?.packId);
            const validPack = activePack?.eligible && activePack.family === vehicle.family;
            let label: string;
            let note: string | undefined;
            if (action.type === 'handOver') {
                ticket.status = 'handedOver';
                label = 'Tài xế xác nhận giao xe';
            } else if (action.type === 'acceptVehicle') {
                ticket.status = 'inspecting';
                vehicle.status = 'maintenance';
                label = 'Kỹ thuật viên tiếp nhận xe';
            } else if (action.type === 'saveInspection') {
                if (!validText(action.result) || !validText(action.actions)) throw new DomainError('Nhập kết quả kiểm tra và biện pháp xử lý.');
                ticket.result = action.result.trim();
                ticket.measures = action.measures.trim();
                ticket.actions = action.actions.trim();
                label = 'Ghi kết quả kiểm tra';
                note = [ticket.result, ticket.actions, ticket.measures].filter(Boolean).join(' · ');
            } else if (action.type === 'detachPack') {
                if (!activeLink || !activePack) throw new DomainError('Xe hiện không gắn bộ pin để tháo.', 409);
                activeLink.end = next.now;
                activeLink.endActorId = actorId;
                activeLink.endTicketId = ticket.id;
                label = 'Ghi nhận tháo pin';
                note = activePack.code;
            } else if (action.type === 'attachPack') {
                const pack = byId(next.packs, action.packId, 'pin');
                if (activeLink) throw new DomainError('Cần tháo bộ pin đang gắn trước khi lắp.', 409);
                if (next.links.some((link) => link.packId === pack.id && link.end === undefined)) throw new DomainError('Bộ pin đang gắn trên xe khác.', 409);
                if (!pack.eligible || pack.family !== vehicle.family) throw new DomainError('Bộ pin không tương thích hoặc không đủ điều kiện kỹ thuật.');
                next.links.unshift({ id: allocate(next, 'LK'), vehicleId: vehicle.id, packId: pack.id, start: next.now, ticketId: ticket.id, actorId });
                label = 'Ghi nhận lắp pin';
                note = pack.code;
            } else if (action.type === 'proposeReturn') {
                if (!ticket.result || !validPack) throw new DomainError('Cần kết quả kiểm tra và một bộ pin hợp lệ trước khi đề nghị trả xe.', 409);
                ticket.status = 'readyForReturn';
                label = 'Kỹ thuật viên đề nghị trả xe';
            } else if (action.type === 'receiveReturn') {
                ticket.status = 'returned';
                label = 'Tài xế xác nhận nhận lại xe';
            } else {
                if (!ticket.result || !validPack) throw new DomainError('Chưa đủ kết quả kiểm tra hoặc bộ pin hợp lệ để đóng phiếu.', 409);
                ticket.status = 'closed';
                ticket.closedAt = next.now;
                const otherOpen = next.tickets.filter((entry) => entry.vehicleId === vehicle.id && entry.status !== 'closed');
                vehicle.status = otherOpen.some((entry) => ['inspecting', 'readyForReturn', 'returned'].includes(entry.status)) ? 'maintenance'
                    : otherOpen.length ? 'waiting' : 'restricted';
                label = 'Quản lý duyệt đóng phiếu';
            }
            ticket.audit.push(audit(next, actorId, label, note));
            return done(`${label}.`, ticket.id);
        }
        case 'releaseVehicle': {
            manager();
            const vehicle = byId(next.vehicles, action.vehicleId, 'xe');
            const battery = getBatteryStatus(next, vehicle.id);
            if (next.tickets.some((ticket) => ticket.vehicleId === vehicle.id && ticket.status !== 'closed')) throw new DomainError('Xe còn phiếu bảo trì đang mở.', 409);
            if (vehicle.restrictions.length) throw new DomainError(`Xe còn hạn chế đang áp dụng. ${vehicle.restrictions.join(', ')}.`, 409);
            if (!battery.pack?.eligible || battery.pack.family !== vehicle.family) throw new DomainError('Xe chưa gắn pin hợp lệ.', 409);
            if (battery.shortStatus === 'warning' || next.alerts.some((alert) => alert.vehicleId === vehicle.id && alert.packId === battery.pack?.id && alert.status === 'open')) throw new DomainError('Cảnh báo của bộ pin hiện tại cần được xem xét trước.', 409);
            vehicle.status = 'ready';
            const closedTicket = next.tickets.find((ticket) => ticket.vehicleId === vehicle.id && ticket.status === 'closed');
            if (closedTicket) closedTicket.audit.push(audit(next, actorId, 'Đưa xe về trạng thái sẵn sàng'));
            return done('Đã chuyển xe sang sẵn sàng khai thác.', vehicle.id);
        }
        case 'saveAccount': {
            admin();
            const input = action.account;
            if (![input.username, input.name].every(validText) || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(input.email.trim())) throw new DomainError('Nhập tên đăng nhập, họ tên và email hợp lệ.');
            if (next.accounts.some((account) => account.id !== input.id && sameText(account.username, input.username))) throw new DomainError('Tên đăng nhập đã tồn tại.', 409);
            const existing = input.id ? byId(next.accounts, input.id, 'tài khoản') : undefined;
            const id = existing?.id ?? allocate(next, 'TK');
            const record: Account = {
                ...input, id, username: input.username.trim(), name: input.name.trim(), email: input.email.trim(),
                role: existing?.role ?? input.role, active: existing?.active ?? input.active,
                audit: [...(existing?.audit ?? []), audit(next, actorId, existing ? 'Cập nhật hồ sơ tài khoản' : 'Tạo tài khoản')],
            };
            next.accounts = [...next.accounts.filter((entry) => entry.id !== id), record];
            return done('Đã lưu hồ sơ tài khoản.', id);
        }
        case 'setAccess': {
            admin();
            const account = byId(next.accounts, action.accountId, 'tài khoản');
            if (account.active && account.role === 'admin' && (!action.active || action.role !== 'admin') && !next.accounts.some((entry) => entry.id !== account.id && entry.active && entry.role === 'admin')) throw new DomainError('Cần duy trì ít nhất một quản trị viên còn quyền.', 409);
            const previous = `${roleLabels[account.role]} · ${account.active ? 'Có quyền' : 'Đã thu hồi'}`;
            account.role = action.role;
            account.active = action.active;
            account.audit.push(audit(next, actorId, 'Cập nhật vai trò và quyền truy cập', `${previous} → ${roleLabels[account.role]} · ${account.active ? 'Có quyền' : 'Đã thu hồi'}`));
            return done('Đã cập nhật quyền truy cập.', account.id);
        }
        case 'replay':
            manager();
            return done(replay(next, action));
    }
}

export function createDemo(): Database {
    const now = DEMO_START;
    const dateAt = (time: string, date = '19') => Date.parse(`2026-11-${date}T${time}:00+07:00`);
    const account = (id: string, name: string, role: Role): Account => ({ id, username: id, name, role, email: `${id}@evfleet.example`, active: true, audit: [] });
    const accounts: Account[] = [
        account('manager', 'Nguyễn Minh Anh', 'manager'),
        account('driver-01', 'Trần Đức Huy', 'driver'),
        account('driver-02', 'Lê Thị Ngọc', 'driver'),
        account('driver-03', 'Phạm Hoàng Nam', 'driver'),
        account('driver-04', 'Hồ Gia Bảo', 'driver'),
        account('driver-05', 'Đỗ Ngọc Lan', 'driver'),
        account('driver-06', 'Võ Thanh Bình', 'driver'),
        account('tech-01', 'Phan Quốc Bảo', 'technician'),
        account('tech-02', 'Đặng Anh Thư', 'technician'),
        account('admin', 'Nguyễn Gia Linh', 'admin'),
    ];
    const vehicles: Vehicle[] = [
        { id: 'veh-01', code: 'EV-01', name: 'Xe điện 01', plate: '51K-282.01', model: 'VF 8', family: 'VF8', location: 'Khu Công nghệ cao', status: 'ready', restrictions: [], consumption: 0.205 },
        { id: 'veh-02', code: 'EV-02', name: 'Xe điện 02', plate: '51K-282.02', model: 'VF 8', family: 'VF8', location: 'Khu đô thị Thủ Thiêm', status: 'ready', restrictions: [], consumption: 0.26 },
        { id: 'veh-03', code: 'EV-03', name: 'Xe điện 03', plate: '51K-282.03', model: 'VF 6', family: 'VF6', location: 'Xưởng Bình Thạnh', status: 'waiting', restrictions: [], consumption: 0.19 },
        { id: 'veh-04', code: 'EV-04', name: 'Xe điện 04', plate: '51K-282.04', model: 'VF 8', family: 'VF8', location: 'Cảng Cát Lái', status: 'ready', restrictions: [], consumption: 0.245 },
        { id: 'veh-05', code: 'EV-05', name: 'Xe điện 05', plate: '51K-282.05', model: 'VF 6', family: 'VF6', location: 'Bến xe Miền Đông mới', status: 'ready', restrictions: [], consumption: 0.21 },
        { id: 'veh-06', code: 'EV-06', name: 'Xe điện 06', plate: '51K-282.06', model: 'VF 8', family: 'VF8', location: 'Xưởng Tân Bình', status: 'maintenance', restrictions: ['Chờ xác nhận hồ sơ kiểm tra hệ thống điện'], consumption: 0.23 },
    ];
    const packs: Pack[] = [
        { id: 'pack-01', code: 'PIN-001', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, fullKWh: 79.2, soh: 91, eligible: true },
        { id: 'pack-02', code: 'PIN-002', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, fullKWh: 68, soh: 78, eligible: true },
        { id: 'pack-03', code: 'PIN-003', model: 'Lithium-ion 59 kWh', family: 'VF6', nominalKWh: 59, soh: 84, eligible: true },
        { id: 'pack-04', code: 'PIN-004', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, fullKWh: 76.6, soh: 88, eligible: true },
        { id: 'pack-05', code: 'PIN-005', model: 'Lithium-ion 59 kWh', family: 'VF6', nominalKWh: 59, fullKWh: 56.6, eligible: true },
        { id: 'pack-06', code: 'PIN-006', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, fullKWh: 75, soh: 86, eligible: true },
        { id: 'pack-07', code: 'PIN-007', model: 'Lithium-ion 59 kWh', family: 'VF6', nominalKWh: 59, fullKWh: 55.9, soh: 95, eligible: true },
        { id: 'pack-08', code: 'PIN-008', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, fullKWh: 80.1, soh: 92, eligible: true },
        { id: 'pack-09', code: 'PIN-009', model: 'Lithium-ion 87 kWh', family: 'VF8', nominalKWh: 87, soh: 63, eligible: false },
    ];
    const links: Link[] = vehicles.map((vehicle, index) => ({ id: `link-0${index + 1}`, vehicleId: vehicle.id, packId: packs[index].id, start: dateAt('06:30', '17'), actorId: 'tech-01' }));
    links.push({ id: 'link-old', vehicleId: 'veh-01', packId: 'pack-09', start: dateAt('07:30', '15'), end: dateAt('06:30', '17'), actorId: 'tech-01', endActorId: 'tech-01', endTicketId: 'ticket-03' });
    links[0] = { ...links[0], ticketId: 'ticket-03' };
    const shifts: Shift[] = vehicles.map((vehicle, index) => ({
        id: `CA-0${index + 1}`, vehicleId: vehicle.id, driverId: `driver-0${index + 1}`, start: dateAt('07:00'), end: dateAt(index === 1 ? '16:00' : '15:00'),
    }));
    shifts.push({ id: 'CA-07', vehicleId: 'veh-01', driverId: 'driver-01', start: dateAt('07:00', '18'), end: dateAt('15:00', '18') });
    const tasks: Task[] = [
        { id: 'task-01', code: 'NV-021', name: 'Giao hàng tuyến Cát Lái – Linh Trung', pickup: 'Cảng Cát Lái', dropoff: 'Khu chế xuất Linh Trung', start: dateAt('10:30'), end: dateAt('13:50'), distanceKm: 65, serviceMinutes: 18, notes: 'Tuyến demo có chặng gom hàng trước điểm giao.' },
        { id: 'task-02', code: 'NV-022', name: 'Lấy linh kiện tại Thủ Thiêm', pickup: 'Kho Thủ Thiêm', dropoff: 'Kho Bình Thạnh', start: dateAt('09:40'), end: dateAt('11:10'), distanceKm: 20, serviceMinutes: 15, notes: 'Xác nhận đã giao hàng tại điểm đến.' },
        { id: 'task-03', code: 'NV-018', name: 'Giao thiết bị tại Khu Công nghệ cao', pickup: 'Kho Linh Xuân', dropoff: 'Khu Công nghệ cao', start: dateAt('08:10'), end: dateAt('09:35'), distanceKm: 28, serviceMinutes: 14, notes: 'Chuyến đang được thực hiện.' },
        { id: 'task-04', code: 'NV-019', name: 'Nhận vật tư tại cảng Cát Lái', pickup: 'Cảng Cát Lái', dropoff: 'Kho Thủ Đức', start: dateAt('08:15'), end: dateAt('09:50'), distanceKm: 23, serviceMinutes: 14, notes: 'Đã xác nhận phân công.' },
        { id: 'task-05', code: 'NV-017', name: 'Chuyển vật tư về kho Bình Thạnh', pickup: 'Kho Linh Trung', dropoff: 'Kho Bình Thạnh', start: dateAt('08:00', '18'), end: dateAt('10:00', '18'), distanceKm: 39, serviceMinutes: 20, notes: 'Chuyến mẫu có số đo năng lượng đã lưu.' },
    ];
    const chargeStops: ChargeStop[] = [
        { id: 'charge-01', name: 'Điểm sạc An Phú', location: 'An Phú, TP. Thủ Đức', powerKW: 38, detourKm: 5, lat: 10.8, lng: 106.749 },
        { id: 'charge-02', name: 'Điểm sạc Linh Trung', location: 'Linh Trung, TP. Thủ Đức', powerKW: 45, detourKm: 23, lat: 10.876, lng: 106.796 },
    ];
    const locations = [
        { lat: 10.8477, lng: 106.7967, soc: 74, temp: 31, age: 0.6 },
        { lat: 10.7705, lng: 106.734, soc: 26, temp: 34, age: 1.1 },
        { lat: 10.8176, lng: 106.701, soc: 47, temp: 49, age: 2.6 },
        { lat: 10.755, lng: 106.784, soc: 62, temp: 57, age: 1.8 },
        { lat: 10.883, lng: 106.816, soc: 53, temp: 31, age: 26 },
        { lat: 10.799, lng: 106.65, soc: 39, temp: 33, age: 4.4 },
    ];
    const telemetry: Telemetry[] = vehicles.flatMap((vehicle, index) => Array.from({ length: 10 }, (_, step) => {
        const base = locations[index];
        const eventAt = now - (base.age + (9 - step) * 3) * MINUTE;
        const temp = Math.round(base.temp - (9 - step) * (base.temp >= 47 ? 2.9 : 0.33));
        return {
            id: `EVT-${index + 1}-${step + 1}`, vehicleId: vehicle.id, packId: packs[index].id, eventAt,
            receivedAt: eventAt + 610 + index * 59, readyAt: eventAt + 960 + index * 61,
            location: vehicle.location, lat: base.lat - (9 - step) * 0.00021, lng: base.lng + (9 - step) * 0.00029,
            soc: Math.min(100, base.soc + (9 - step)), voltage: 353 + index * 5 - (9 - step) * 0.4, current: index < 2 ? 21 + (step % 3) * 4 : 4 + step % 3,
            temp, shortStatus: temp >= 47 ? 'warning' : 'normal', rule: 'Quy tắc nhiệt độ demo · v1',
        };
    }));
    const open = (id: string, vehicleId: string, technicianId: string, driverId: string, sourceType: ReportSource, sourceId: string | undefined, reason: string, status: TicketStatus, openedAt: number): Ticket => ({
        id, code: id === 'ticket-01' ? 'BT-024' : id === 'ticket-02' ? 'BT-023' : 'BT-015', vehicleId, technicianId, driverId, sourceType, sourceId, reason,
        openedAt, status, audit: [{ actorId: 'manager', at: openedAt, label: 'Mở và giao phiếu bảo trì' }],
    });
    const tickets = [
        open('ticket-01', 'veh-03', 'tech-01', 'driver-01', 'issue', 'issue-01', 'Kiểm tra sau phản ánh gián đoạn hiển thị SoC.', 'waitingHandover', dateAt('08:18')),
        open('ticket-02', 'veh-06', 'tech-01', 'driver-06', 'manual', undefined, 'Kiểm tra đầu nối nguồn định kỳ.', 'inspecting', dateAt('07:20')),
        open('ticket-03', 'veh-01', 'tech-01', 'driver-01', 'manual', undefined, 'Thay bộ pin theo kế hoạch bảo trì.', 'closed', dateAt('08:00', '16')),
    ];
    tickets[1].audit.push({ actorId: 'driver-06', at: dateAt('07:25'), label: 'Tài xế xác nhận giao xe' }, { actorId: 'tech-01', at: dateAt('07:30'), label: 'Kỹ thuật viên tiếp nhận xe' });
    tickets[2] = { ...tickets[2], result: 'Đạt các kiểm tra trong kịch bản bảo trì.', measures: 'Điện áp đầu nối 374 V.', actions: 'Đã thay bộ pin theo kế hoạch.', closedAt: dateAt('07:40', '17') };
    tickets[2].audit.push(
        { actorId: 'driver-01', at: dateAt('08:10', '16'), label: 'Tài xế xác nhận giao xe' },
        { actorId: 'tech-01', at: dateAt('08:15', '16'), label: 'Kỹ thuật viên tiếp nhận xe' },
        { actorId: 'tech-01', at: dateAt('06:30', '17'), label: 'Ghi nhận tháo pin', note: 'PIN-009' },
        { actorId: 'tech-01', at: dateAt('06:30', '17'), label: 'Ghi nhận lắp pin', note: 'PIN-001' },
        { actorId: 'tech-01', at: dateAt('07:00', '17'), label: 'Ghi kết quả kiểm tra' },
        { actorId: 'tech-01', at: dateAt('07:12', '17'), label: 'Kỹ thuật viên đề nghị trả xe' },
        { actorId: 'driver-01', at: dateAt('07:25', '17'), label: 'Tài xế xác nhận nhận lại xe' },
        { actorId: 'manager', at: dateAt('07:40', '17'), label: 'Quản lý duyệt đóng phiếu' },
    );
    const seedTrip = (task: Task, shift: Shift, code: string, progress: TripProgress, minutes: number, measuredKWh?: number): Trip => {
        const vehicle = vehicles.find((entry) => entry.id === shift.vehicleId)!;
        const neededKWh = round(task.distanceKm * vehicle.consumption);
        const end = task.start + MINUTE * minutes;
        const availableKWh = vehicle.id === 'veh-01' ? 58.61 : 47.49;
        const candidate: Candidate = {
            id: `${shift.id}:direct`, vehicleId: vehicle.id, driverId: shift.driverId, shiftId: shift.id, start: task.start, end, feasible: true, reasons: [],
            neededKWh, availableKWh, reserveKWh: 8, chargeKWh: 0, chargeMinutes: 0,
            legs: [
                { name: `Khởi hành · ${task.pickup}`, at: task.start, kWh: availableKWh, duration: 0, delta: 0 },
                { name: `Đến ${task.dropoff}`, at: end - MINUTE * task.serviceMinutes, kWh: round(availableKWh - neededKWh), duration: minutes - task.serviceMinutes, delta: -neededKWh },
                { name: 'Hoàn tất phục vụ', at: end, kWh: round(availableKWh - neededKWh), duration: task.serviceMinutes, delta: 0 },
            ],
        };
        const events: AuditEvent[] = [{ actorId: 'manager', at: task.start - 25 * MINUTE, label: 'Xác nhận phân công' }];
        if (progress !== 'assigned') events.push({ actorId: shift.driverId, at: task.start - 10 * MINUTE, label: progressLabels.received });
        if (progress !== 'assigned' && progress !== 'received') events.push({ actorId: shift.driverId, at: task.start, label: progressLabels.enRoute });
        if (progress === 'arrived' || progress === 'completed') events.push({ actorId: shift.driverId, at: end - MINUTE * task.serviceMinutes, label: progressLabels.arrived });
        if (progress === 'completed') events.push({ actorId: shift.driverId, at: end, label: progressLabels.completed });
        return { id: code, code, taskId: task.id, shiftId: shift.id, vehicleId: shift.vehicleId, driverId: shift.driverId, start: task.start, end, progress, candidate, measuredKWh, events };
    };
    const trips = [seedTrip(tasks[2], shifts[0], 'CH-041', 'enRoute', 65), seedTrip(tasks[3], shifts[3], 'CH-042', 'received', 55), seedTrip(tasks[4], shifts[6], 'CH-039', 'completed', 90, 8.35)];
    const issues: Issue[] = [
        { id: 'issue-01', vehicleId: 'veh-03', driverId: 'driver-01', at: dateAt('08:12'), description: 'Màn hình xe hiển thị SoC gián đoạn khi chuẩn bị kiểm tra đầu ca.', status: 'handled', note: 'Đã đưa vào phiếu kiểm tra nội bộ BT-024.', audit: [{ actorId: 'driver-01', at: dateAt('08:12'), label: 'Gửi phản ánh' }, { actorId: 'manager', at: dateAt('08:18'), label: 'Ghi nhận hướng xử lý' }] },
        { id: 'issue-02', vehicleId: 'veh-01', driverId: 'driver-01', tripId: 'CH-041', shiftId: 'CA-01', at: dateAt('08:22'), description: 'Tài xế ghi nhận màn hình theo dõi tạm cập nhật chậm trong chuyến.', status: 'open', audit: [{ actorId: 'driver-01', at: dateAt('08:22'), label: 'Gửi phản ánh' }] },
    ];
    const alerts: Alert[] = [
        { id: 'CB-052', vehicleId: 'veh-04', packId: 'pack-04', at: telemetry[39].eventAt, title: 'Nhiệt độ pin vượt ngưỡng demo', description: 'Mẫu gần nhất ghi nhận 57 °C. Quản lý xem xét kết quả theo quy trình.', severity: 'critical', eventId: telemetry[39].id, rule: telemetry[39].rule, tripId: 'CH-042', tripProgress: 'received', recipientIds: ['manager', 'driver-04'], readBy: [], status: 'open', audit: [] },
        { id: 'CB-051', vehicleId: 'veh-03', packId: 'pack-03', at: telemetry[29].eventAt, title: 'Nhiệt độ pin tăng trong cửa sổ đo', description: 'Mẫu gần nhất ghi nhận 49 °C. Xe đang chờ kiểm tra theo phiếu BT-024.', severity: 'warning', eventId: telemetry[29].id, rule: telemetry[29].rule, recipientIds: ['manager', 'driver-03'], readBy: ['manager'], status: 'open', audit: [{ actorId: 'manager', at: dateAt('08:29'), label: 'Xác nhận đã đọc cảnh báo' }] },
    ];
    return {
        version: 1, now, serial: 200,
        config: { staleMinutes: 12, reserveKWh: 8, transitionMinutes: 15, maxChargeFraction: 0.9 },
        replayPaused: false, pendingTelemetry: [], vehicles, packs, links, accounts, shifts, tasks, trips, telemetry, chargeStops, alerts, issues, tickets,
        ingestion: telemetry.slice().sort((first, second) => second.readyAt - first.readyAt).map((sample) => ({ id: `nhatky-${sample.id}`, eventId: sample.id, at: sample.readyAt, outcome: 'accepted', note: 'Bản tin lịch sử demo hợp lệ.' })),
    };
}
