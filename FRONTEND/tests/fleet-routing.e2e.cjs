const assert = require('node:assert/strict');
const { readFileSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium, request } = require(process.env.EV_PLAYWRIGHT_MODULE || 'playwright');

const origin = process.env.EV_BROWSER_ORIGIN;
const workspace = process.env.EV_FLEET_TEST_DIR;
const vehicle = 'DEMO-EV-001';
const battery = 'DEMO-BAT-001';

async function json(response, expected = 200) {
    const body = await response.json();
    assert.equal(response.status(), expected, response.url() + ' ' + (body.code || ''));
    return body;
}

async function poll(read, accepts) {
    const deadline = Date.now() + 40_000;
    while (Date.now() < deadline) {
        const result = await read();
        if (accepts(result)) return result;
        await delay(300);
    }
    throw new Error('Timed out waiting for the Fleet fixture replay');
}

async function startReplay() {
    const baseline = JSON.parse(readFileSync(path.join(process.env.EV_IFD_ACCEPTANCE_DIR, 'ifd-browser.json'), 'utf8'));
    const admin = await request.newContext({ baseURL: origin, extraHTTPHeaders: { Origin: origin } });
    try {
        const user = await json(await admin.post('/api/v1/auth/login', { data: {
            username: process.env.EV_ADMIN_USERNAME, password: process.env.EV_ADMIN_PASSWORD,
        } }));
        assert.equal((await json(await admin.get('/api/v1/fleet/catalog'), 403)).code, 'FLEET_MANAGER_REQUIRED');
        const quality = await json(await admin.get('/api/v1/datasets/' + baseline.dataset_version_id + '/quality-report'));
        const series = Object.keys(quality.details.series);
        assert.equal(series.length, 1);
        const queued = await json(await admin.post('/api/v1/replay-runs', {
            headers: { 'X-CSRF-Token': user.csrf_token },
            data: {
                dataset_version_id: baseline.dataset_version_id, model_version_id: baseline.model_version_id,
                policy_version_id: baseline.policy_version_id, speed: 1000,
                mappings: [{ series_id: series[0], vehicle_id: vehicle, battery_id: battery }],
            },
        }), 202);
        const readRun = async () => json(await admin.get('/api/v1/replay-runs/' + queued.run_id));
        const run = await poll(readRun, (item) => item.status === 'COMPLETED' && item.counters?.reconciled === 6);
        const items = (await json(await admin.get('/api/v1/predictions?include_replay=true&run_id=' + run.run_id))).items;
        assert.equal(items[0].predicted_label, 'NORMAL');
        return items[0];
    } finally {
        await admin.dispose();
    }
}

async function run() {
    assert.match(origin || '', /^http:\/\/(?:localhost|127\.0\.0\.1):\d+$/);
    assert.ok(workspace && process.env.EV_FLEET_MANAGER_PASSWORD && process.env.EV_IFD_ACCEPTANCE_DIR);
    const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--disable-gpu'] });
    try {
        const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
        page.setDefaultTimeout(16000);
        const errors = [];
        const requests = [];
        page.on('pageerror', (error) => errors.push(error.message));
        page.on('request', (request) => requests.push(request.url()));
        await page.goto(origin + '/#/tasks');
        await page.getByRole('button', { name: 'Tạo nhiệm vụ', exact: true }).click();
        await page.getByRole('heading', { name: 'Điều phối chuyến' }).waitFor();
        assert.equal((await json(await page.request.get(origin + '/api/v1/fleet/catalog'), 401)).code, 'AUTH_REQUIRED');
        await page.getByLabel('Tên tài khoản', { exact: true }).fill('fleet-demo-manager');
        await page.getByLabel('Mật khẩu', { exact: true }).fill(process.env.EV_FLEET_MANAGER_PASSWORD);
        await page.getByRole('button', { name: 'Đăng nhập điều phối', exact: true }).click();
        await page.getByRole('heading', { name: 'Tạo nhiệm vụ vận tải' }).waitFor();

        const get = async (endpoint, status) => json(await page.request.get(origin + '/api/v1' + endpoint), status);
        const account = await get('/auth/me');
        const catalog = await get('/fleet/catalog');
        const driver = catalog.drivers.find((item) => item.display_name === 'Tài xế mô phỏng 001').user_id;
        const csrf = { Origin: origin, 'X-CSRF-Token': account.csrf_token };
        const post = async (endpoint, data, status, headers = csrf) => json(await page.request.post(origin + '/api/v1/fleet' + endpoint,
            { headers, data }), status);
        assert.equal((await post('/places/autocomplete', { query: 'kho' }, 403, { Origin: origin })).code, 'CSRF_DENIED');
        assert.equal((await post('/places/autocomplete', { query: 'k' }, 422)).code, 'VALIDATION_ERROR');
        assert.equal((await get('/admin/battery-assessments?vehicle_id=' + vehicle, 403)).code, 'ADMIN_REQUIRED');
        assert.equal(catalog.provider, 'mock');
        const defaultRead = await get('/fleet/vehicles/' + vehicle + '/battery-assessment');
        assert.equal(defaultRead.data_status, 'MISSING');
        assert.equal(defaultRead.battery_id, battery);

        const title = 'Kiểm thử điều phối ' + Date.now();
        const pickPlace = async (label, search, display) => {
            await page.getByLabel(label, { exact: true }).fill(search);
            await page.getByRole('button', { name: display, exact: true }).click();
        };
        const doPreview = async () => {
            const response = page.waitForResponse((candidate) => candidate.url().endsWith('/fleet/routes/preview'));
            await page.getByRole('button', { name: 'Xem tuyến', exact: true }).click();
            return json(await response);
        };
        const chooseCandidate = async () => {
            await page.getByLabel('Xe', { exact: true }).selectOption(vehicle);
            await page.getByLabel('Tài xế', { exact: true }).selectOption(driver);
        };

        await page.getByLabel('Tên nhiệm vụ', { exact: true }).fill(title);
        await pickPlace('Điểm nhận hàng', 'Kho', 'Kho nhận hàng mô phỏng');
        await pickPlace('Điểm giao hàng', 'giao', 'Điểm giao hàng mô phỏng');
        await chooseCandidate();
        const direct = await doPreview();
        assert.deepEqual(direct.route.legs, [{ distance_m: 45000, duration_s: 3600 }]);
        assert.ok(direct.feasibility.reasons.includes('BATTERY_MISSING'));
        await page.getByText('45 km', { exact: true }).first().waitFor();

        await pickPlace('Điểm nhận hàng', 'giao', 'Điểm giao hàng mô phỏng');
        assert.equal(await page.getByRole('heading', { name: 'Kết quả xem tuyến' }).count(), 0);
        await pickPlace('Điểm giao hàng', 'kho', 'Kho nhận hàng mô phỏng');
        const absent = await doPreview();
        assert.equal(absent.route, null);
        assert.equal(absent.routing_error, 'NO_ROUTE');
        await page.getByText('Không tìm thấy tuyến qua các điểm đã chọn.', { exact: true }).waitFor();
        await pickPlace('Điểm nhận hàng', 'kho', 'Kho nhận hàng mô phỏng');
        await pickPlace('Điểm giao hàng', 'giao', 'Điểm giao hàng mô phỏng');

        await page.getByLabel('Điểm dừng sạc', { exact: true }).selectOption('demo-charge-far');
        const far = await doPreview();
        assert.ok(far.feasibility.reasons.includes('RESERVE_AT_CHARGER'));
        assert.equal(far.feasibility.legs[0].arrival_kwh, 6.4);
        assert.equal(far.feasibility.reserve_kwh, 6.8);
        assert.equal(far.feasibility.legs[0].charged_kwh, 0);
        await page.getByText('Xe không đủ dự trữ khi tới điểm sạc.', { exact: true }).waitFor();

        await page.getByLabel('Điểm dừng sạc', { exact: true }).selectOption('demo-charge-near');
        const save = page.waitForResponse((candidate) =>
            candidate.url().endsWith('/fleet/tasks') && candidate.request().method() === 'POST');
        await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click();
        const draft = await json(await save, 201);
        assert.equal(draft.status, 'DRAFT');
        await page.getByText('Đã lưu nhiệm vụ nháp.', { exact: true }).waitFor();
        await page.reload();
        await page.getByRole('button', { name: title, exact: true }).click();
        const reloaded = await get('/fleet/tasks/' + draft.task_id);
        assert.deepEqual(reloaded.plan, draft.plan);
        assert.equal(await page.getByLabel('Điểm dừng sạc', { exact: true }).inputValue(), 'demo-charge-near');

        const candidate = { vehicle_id: vehicle, driver_id: driver, include_replay: true };
        const alternate = {
            provider: 'mock', charging_point_id: null, task: {
                title: title + ' dự phòng', starts_at: draft.starts_at, ends_at: draft.ends_at,
                pickup_place_id: draft.plan.pickup_place_id, delivery_place_id: draft.plan.delivery_place_id,
                pickup_service_min: draft.pickup_service_min, delivery_service_min: draft.delivery_service_min,
            },
        };
        const alternateDraft = await post('/tasks', alternate, 201);
        const blocked = await post('/tasks/' + alternateDraft.task_id + '/confirm', {
            ...candidate, plan_id: alternateDraft.plan.plan_id, include_replay: false,
        }, 409);
        assert.equal(blocked.code, 'BATTERY_MISSING');

        const latest = await startReplay();
        const scoped = await poll(() => get('/fleet/vehicles/' + vehicle + '/battery-assessment?include_replay=true'),
            (read) => read.prediction_id === latest.prediction_id && read.data_status === 'FRESH');
        assert.equal(scoped.is_replay, true);
        assert.equal(scoped.battery_id, battery);
        assert.equal(scoped.predicted_label, 'NORMAL');
        await chooseCandidate();
        await page.getByLabel('Cho phép dùng đánh giá pin từ replay mô phỏng', { exact: true }).check();
        const near = await doPreview();
        assert.equal(near.feasibility.status, 'FEASIBLE', JSON.stringify(near.feasibility));
        assert.equal(near.battery.prediction_id, scoped.prediction_id);
        assert.deepEqual(near.route.legs, [{ distance_m: 20000, duration_s: 1800 }, { distance_m: 90000, duration_s: 4200 }]);
        assert.equal(near.feasibility.legs[0].charged_kwh, 8.4);
        assert.equal(near.feasibility.legs[0].charge_seconds, 1008);
        assert.equal((await post('/routes/preview', { ...alternate, candidate })).feasibility.status, 'FEASIBLE');
        await page.getByText('Đủ điều kiện phân công', { exact: true }).waitFor();
        await page.screenshot({ path: path.join(workspace, 'fleet-preview.png'), fullPage: true });
        const confirmed = page.waitForResponse((response) => response.url().endsWith('/' + draft.task_id + '/confirm'));
        await page.getByRole('button', { name: 'Xác nhận phân công', exact: true }).click();
        const assigned = await json(await confirmed);
        assert.equal(assigned.status, 'ASSIGNED');
        assert.equal(assigned.assignment.assessment_prediction_id, latest.prediction_id);
        assert.equal(assigned.assignment.vehicle_id, latest.vehicle_id);
        assert.equal(assigned.assignment.battery_id, latest.battery_id);
        const alternateConfirm = await post('/tasks/' + alternateDraft.task_id + '/confirm', {
            ...candidate, plan_id: alternateDraft.plan.plan_id,
        }, 409);
        assert.equal(alternateConfirm.code, 'SCHEDULE_CONFLICT');
        assert.equal((await get('/fleet/tasks/' + alternateDraft.task_id)).status, 'DRAFT');
        const confirmedAgain = await post('/tasks/' + draft.task_id + '/confirm', { ...candidate, plan_id: draft.plan.plan_id });
        assert.equal(confirmedAgain.assignment.assignment_id, assigned.assignment.assignment_id);

        await page.reload();
        await page.getByRole('button', { name: title, exact: true }).click();
        await page.getByRole('heading', { name: 'Phân công đã xác nhận' }).waitFor();
        assert.equal(requests.some((url) => /^https:\/\/(places|routes)\.googleapis\.com/.test(url)), false);
        assert.deepEqual(errors, []);

        const evidence = {
            status: 'PASS', task_id: draft.task_id, assignment_id: assigned.assignment.assignment_id,
            vehicle_id: vehicle, battery_id: battery, prediction_id: latest.prediction_id, run_id: latest.run_id,
            direct: direct.route.legs, via: near.route.legs, charge_kwh: near.feasibility.legs[0].charged_kwh,
            charge_seconds: near.feasibility.legs[0].charge_seconds, far_arrival_kwh: far.feasibility.legs[0].arrival_kwh,
            reserve_kwh: far.feasibility.reserve_kwh, no_route: absent.routing_error, device_default: defaultRead.data_status,
            replay_quality: scoped.data_status, label: scoped.predicted_label, conflict: alternateConfirm.code,
        };
        writeFileSync(path.join(workspace, 'fleet-browser.json'), JSON.stringify(evidence, null, 2) + '\n');
        console.log(JSON.stringify(evidence));
    } finally {
        await browser.close();
    }
}

run().catch((error) => { console.error(error); process.exitCode = 1; });
