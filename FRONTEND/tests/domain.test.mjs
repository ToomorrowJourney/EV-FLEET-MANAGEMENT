import test from 'node:test';
import assert from 'node:assert/strict';
import { createDemo, execute, getBatteryStatus, recommend, summarize, view } from '../src/domain.ts';

const manager = 'manager';
const driver = 'driver-01';
const technician = 'tech-01';
const apply = (db, actor, action) => execute(db, actor, action).db;

test('checks the reserve before charging and keeps the planned charging stop after confirmation', () => {
    const db = createDemo();
    const options = recommend(db, manager, 'task-01');
    const byRoute = (route) => options.find((item) => item.vehicleId === 'veh-02' && item.chargeStop?.id === route);
    assert.equal(byRoute(undefined).feasible, false);
    assert.match(byRoute('charge-02').reasons.join(' '), /đến điểm sạc/);
    assert.equal(byRoute('charge-02').chargeKWh, 0);
    const option = byRoute('charge-01');
    assert.equal(option.feasible, true);
    assert.ok(option.legs[1].kWh >= option.reserveKWh);
    assert.ok(option.legs[2].kWh > option.legs[1].kWh);
    const result = execute(db, manager, { type: 'assign', taskId: 'task-01', candidateId: option.id, expected: option });
    const trip = view(result.db, 'driver-02').trips.find((entry) => entry.id === result.id);
    assert.equal(trip.candidate.chargeStop.id, 'charge-01');
    assert.equal(view(result.db, driver).trips.some((entry) => entry.id === result.id), false);
    const received = apply(result.db, 'driver-02', { type: 'advanceTrip', tripId: trip.id, progress: 'received' });
    assert.equal(view(received, manager).trips.find((entry) => entry.id === result.id).progress, 'received');
});

test('rejects a confirmation when telemetry became stale after the recommendation', () => {
    const db = createDemo();
    const option = recommend(db, manager, 'task-01').find((entry) => entry.feasible && !entry.chargeStop);
    const paused = apply(db, manager, { type: 'replay', mode: 'pause' });
    const stale = apply(paused, manager, { type: 'replay', mode: 'step', minutes: 15 });
    assert.throws(() => execute(stale, manager, { type: 'assign', taskId: 'task-01', candidateId: option.id, expected: option }), (error) => error.status === 409 && /đã cũ/.test(error.message));
    assert.deepEqual(stale.trips, db.trips);
});

test('rejects overlapping shifts and saves only one confirmation for the same task', () => {
    const db = createDemo();
    const shift = db.shifts[0];
    assert.throws(() => execute(db, manager, { type: 'saveShift', shift: { ...shift, id: undefined, driverId: 'driver-02' } }), (error) => error.status === 409 && /trùng/.test(error.message));
    const option = recommend(db, manager, 'task-02').find((entry) => entry.feasible);
    const action = { type: 'assign', taskId: 'task-02', candidateId: option.id, expected: option };
    const assigned = apply(db, manager, action);
    assert.throws(() => execute(assigned, manager, action), (error) => error.status === 409);
    assert.equal(assigned.trips.filter((trip) => trip.taskId === 'task-02').length, 1);
});

test('late samples, duplicates and invalid messages preserve the latest valid state and replay recovers queued IDs', () => {
    const initial = createDemo();
    let db = initial;
    const latest = getBatteryStatus(db, 'veh-01').sample.id;
    db = apply(db, manager, { type: 'replay', mode: 'late' });
    assert.equal(db.ingestion[0].outcome, 'late');
    assert.equal(getBatteryStatus(db, 'veh-01').sample.id, latest);
    db = apply(db, manager, { type: 'replay', mode: 'duplicate' });
    assert.equal(db.ingestion[0].outcome, 'duplicate');
    db = apply(db, manager, { type: 'replay', mode: 'invalid' });
    assert.equal(db.ingestion[0].outcome, 'invalid');
    assert.equal(db.telemetry.length, initial.telemetry.length + 1);
    db = apply(db, manager, { type: 'replay', mode: 'pause' });
    db = apply(db, manager, { type: 'replay', mode: 'step', minutes: 20 });
    const pendingIds = db.pendingTelemetry.map((entry) => entry.id);
    assert.equal(getBatteryStatus(db, 'veh-01').freshness, 'stale');
    db = apply(db, manager, { type: 'replay', mode: 'resume' });
    for (const eventId of pendingIds) assert.equal(db.telemetry.filter((entry) => entry.id === eventId).length, 1);
    assert.equal(getBatteryStatus(db, 'veh-01').freshness, 'fresh');
    assert.equal(getBatteryStatus(db, 'veh-05').freshness, 'stale');
});

test('a new warning reaches the manager and assigned driver; reading it does not handle it', () => {
    let db = apply(createDemo(), manager, { type: 'replay', mode: 'warning', vehicleId: 'veh-01' });
    const alert = view(db, driver).alerts[0];
    assert.deepEqual(alert.recipientIds, [manager, driver]);
    assert.equal(alert.tripId, 'CH-041');
    db = apply(db, driver, { type: 'readAlert', alertId: alert.id });
    const read = view(db, manager).alerts.find((entry) => entry.id === alert.id);
    assert.deepEqual(read.readBy, [driver]);
    assert.equal(read.status, 'open');
    assert.throws(() => execute(db, 'driver-02', { type: 'readAlert', alertId: alert.id }), (error) => error.status === 403);
});

test('maintenance preserves the source, handover sequence, pack history and distinct release decision', () => {
    let db = createDemo();
    const ticketId = 'ticket-01';
    const existing = execute(db, manager, { type: 'openTicket', vehicleId: 'veh-03', driverId: driver, technicianId: technician, sourceType: 'issue', sourceId: 'issue-01', reason: '' });
    assert.equal(existing.id, ticketId);
    assert.equal(existing.db.tickets.length, db.tickets.length);
    assert.throws(() => execute(db, technician, { type: 'acceptVehicle', ticketId }), (error) => error.status === 409);
    db = apply(db, driver, { type: 'handOver', ticketId });
    db = apply(db, technician, { type: 'acceptVehicle', ticketId });
    assert.throws(() => execute(db, technician, { type: 'proposeReturn', ticketId }), (error) => error.status === 409);
    db = apply(db, technician, { type: 'saveInspection', ticketId, result: 'Đạt sau thay thế', actions: 'Thay bộ pin', measures: '350 V' });
    db = apply(db, technician, { type: 'detachPack', ticketId });
    assert.throws(() => execute(db, technician, { type: 'attachPack', ticketId, packId: 'pack-05' }), (error) => error.status === 409);
    db = apply(db, technician, { type: 'attachPack', ticketId, packId: 'pack-07' });
    db = apply(db, technician, { type: 'proposeReturn', ticketId });
    assert.throws(() => execute(db, manager, { type: 'closeTicket', ticketId }), (error) => error.status === 409);
    db = apply(db, driver, { type: 'receiveReturn', ticketId });
    db = apply(db, manager, { type: 'closeTicket', ticketId });
    assert.equal(db.vehicles.find((entry) => entry.id === 'veh-03').status, 'restricted');
    db = apply(db, manager, { type: 'releaseVehicle', vehicleId: 'veh-03' });
    assert.equal(db.vehicles.find((entry) => entry.id === 'veh-03').status, 'ready');
    assert.equal(db.links.find((link) => link.packId === 'pack-03').endTicketId, ticketId);
    assert.equal(db.links.find((link) => link.packId === 'pack-07').ticketId, ticketId);
    assert.equal(view(db, technician).issues.some((issue) => issue.id === 'issue-01'), true);
});

test('a closed ticket does not remove an active operating restriction', () => {
    const ticketId = 'ticket-02';
    let db = apply(createDemo(), technician, { type: 'saveInspection', ticketId, result: 'Đạt kiểm tra tại xưởng', actions: 'Vệ sinh đầu nối', measures: '372 V' });
    db = apply(db, technician, { type: 'proposeReturn', ticketId });
    db = apply(db, 'driver-06', { type: 'receiveReturn', ticketId });
    db = apply(db, manager, { type: 'closeTicket', ticketId });
    assert.equal(db.tickets.find((ticket) => ticket.id === ticketId).status, 'closed');
    assert.throws(() => execute(db, manager, { type: 'releaseVehicle', vehicleId: 'veh-06' }), (error) => error.status === 409 && /hạn chế/.test(error.message));
});

test('resource scopes and permission changes apply on each service request', () => {
    const db = createDemo();
    assert.equal(view(db, 'tech-02').tickets.length, 0);
    assert.equal(view(db, 'admin').trips.length, 0);
    assert.throws(() => execute(db, 'tech-02', { type: 'acceptVehicle', ticketId: 'ticket-01' }), (error) => error.status === 403);
    assert.throws(() => execute(db, driver, { type: 'advanceTrip', tripId: 'CH-042', progress: 'enRoute' }), (error) => error.status === 403);
    assert.throws(() => summarize(db, driver, db.now - 86_400_000, db.now), (error) => error.status === 403);
    assert.throws(() => execute(db, manager, { type: 'setAccess', accountId: driver, role: 'driver', active: false }), (error) => error.status === 403);
    const revoked = apply(db, 'admin', { type: 'setAccess', accountId: driver, role: 'driver', active: false });
    assert.throws(() => view(revoked, driver), (error) => error.status === 401);
    assert.throws(() => execute(revoked, driver, { type: 'advanceTrip', tripId: 'CH-041', progress: 'arrived' }), (error) => error.status === 401);
});

test('completed assignments and closed tickets expose history without live vehicle or pack access', () => {
    const db = createDemo();
    db.trips = db.trips.filter((trip) => trip.progress === 'completed');
    db.tickets = db.tickets.filter((ticket) => ticket.status === 'closed');
    db.shifts = db.shifts.filter((shift) => shift.end < db.now);
    const oldTrip = db.trips[0];
    const historicalSample = { ...db.telemetry[0], id: 'sample-historical', eventAt: oldTrip.start + 60_000 };
    db.telemetry.push(historicalSample);
    db.links[0].end = db.now - 60_000;
    db.links.push({ id: 'new-link', vehicleId: 'veh-01', packId: 'pack-08', start: db.now - 60_000, actorId: technician });

    const formerDriver = view(db, driver);
    const formerTechnician = view(db, technician);
    for (const scope of [formerDriver, formerTechnician]) {
        assert.equal(scope.vehicles.some((vehicle) => vehicle.id === 'veh-01'), false);
        assert.equal(scope.vehicleIdentities.find((vehicle) => vehicle.id === 'veh-01').plate, '51K-282.01');
        assert.equal(scope.links.some((link) => link.id === 'new-link'), false);
        assert.equal(scope.links.some((link) => link.packId === 'pack-01' && link.historyOnly), true);
        assert.equal(scope.packs.some((pack) => pack.id === 'pack-08'), false);
        assert.equal(getBatteryStatus(scope, 'veh-01').sample, undefined);
    }
    assert.equal(formerDriver.telemetry.some((sample) => sample.id === 'sample-historical'), true);
    assert.equal(formerDriver.telemetry.some((sample) => sample.id === 'EVT-1-10'), false);
});

test('report totals are scoped by date and distinguish source measurements from estimates', () => {
    const db = createDemo();
    const start = Date.parse('2026-11-18T00:00:00+07:00');
    const end = Date.parse('2026-11-18T23:59:59+07:00');
    const report = summarize(db, manager, start, end);
    assert.equal(report.trips.length, 1);
    assert.equal(report.measuredCount, 1);
    assert.equal(report.measuredKWh, 8.35);
    assert.equal(report.estimatedKWh, report.trips[0].candidate.neededKWh);
    assert.equal(report.tickets.length, 0);
});
