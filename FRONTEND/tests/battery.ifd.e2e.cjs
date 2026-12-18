const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { chromium } = require(process.env.EV_PLAYWRIGHT_MODULE || 'playwright');

const origin = process.env.EV_BROWSER_ORIGIN;
const workspace = process.env.EV_IFD_ACCEPTANCE_DIR;
const username = process.env.EV_ADMIN_USERNAME;
const password = process.env.EV_ADMIN_PASSWORD;
const readerToken = process.env.EV_IFD_READER_TOKEN;
const deviceOnlyToken = process.env.EV_IFD_DEVICE_ONLY_TOKEN;
const vehicle = 'DEMO-EV-001';
const battery = 'DEMO-BAT-001';

async function json(response, expected = 200) {
    const status = typeof response.status === 'number' ? response.status : response.status();
    assert.equal(status, expected, typeof response.url === 'function' ? response.url() : response.url);
    return response.json();
}

async function poll(read, matches, description) {
    const deadline = Date.now() + 40000;
    while (Date.now() < deadline) {
        const value = await read();
        if (matches(value)) return value;
        await delay(350);
    }
    throw new Error('Timed out waiting for ' + description);
}

async function importAndPublish(page, expectedSource, csvPath, expectedRows) {
    const version = 'ifd-' + Date.now();
    await page.locator('select[name="source_id"]').selectOption({ label: expectedSource });
    await page.getByLabel('Tên bộ dữ liệu').fill('Nghiệm thu IFD v1');
    await page.getByLabel('Phiên bản', { exact: true }).fill(version);
    await page.getByLabel('Tệp nguồn').setInputFiles(csvPath);
    const accepted = page.waitForResponse((response) => response.url().endsWith('/datasets/import'));
    await page.getByRole('button', { name: 'Nhập tệp', exact: true }).click();
    const queued = await json(await accepted, 202);
    const row = page.getByRole('row').filter({ hasText: version });
    const publish = row.getByRole('button', { name: 'Công bố', exact: true });
    await publish.waitFor({ timeout: 40000 });
    await row.getByRole('button', { name: 'Báo cáo chất lượng', exact: true }).click();
    const report = page.getByRole('dialog', { name: 'Báo cáo chất lượng' });
    await report.getByText('Tổng số dòng').waitFor();
    assert.match(await report.innerText(), new RegExp('Dòng hợp lệ\\s+' + expectedRows));
    await report.getByRole('button', { name: 'Đóng chi tiết' }).click();
    await publish.click();
    await row.getByText('Đã công bố', { exact: true }).waitFor();
    return queued.dataset_version_id;
}

async function replay(page, datasetId, selectedVehicle, selectedBattery, speed) {
    await page.locator('.battery-grid-form select').first().selectOption(datasetId);
    await page.locator('select[name="vehicle"]').selectOption(selectedVehicle);
    await page.locator('select[name="battery"]').selectOption(selectedBattery);
    await page.getByLabel('Tốc độ phát').fill(speed);
    await page.getByLabel('Chọn mô hình và chính sách').check();
    await page.locator('select[name="model"]').selectOption({ label: 'ifd-cell · proxy-v1' });
    await page.locator('select[name="policy"]').selectOption({ label: 'cell-episode · 1' });
    const accepted = page.waitForResponse((response) =>
        response.url().endsWith('/replay-runs') && response.request().method() === 'POST');
    await page.getByRole('button', { name: 'Bắt đầu phát' }).click();
    return (await json(await accepted, 202)).run_id;
}

async function verifyReader(anomaly) {
    const endpoint = '/api/v1/internal/battery-assessments';
    const scoped = { vehicle_id: vehicle, battery_id: battery, limit: '1' };
    const replayQuery = { ...scoped, include_replay: 'true' };
    // The endpoint sorts newest first. Bound the window just after the selected anomaly.
    const anomalyQuery = { ...replayQuery, to: new Date(Date.parse(anomaly.event_time) + 1).toISOString() };
    const read = async (query, token, status = 200) => {
        const headers = token ? { Authorization: 'Bearer ' + token } : {};
        return json(await fetch(origin + endpoint + '?' + new URLSearchParams(query), { headers }), status);
    };
    const body = await read(anomalyQuery, readerToken);
    assert.ok(['FRESH', 'STALE'].includes(body.data_status));
    assert.equal(body.items.length, 1);
    const item = body.items[0];
    for (const key of ['prediction_id', 'event_id', 'run_id', 'vehicle_id', 'battery_id', 'profile_id',
        'model_version_id', 'policy_version_id', 'predicted_label', 'is_replay', 'source_type']) {
        assert.equal(item[key], anomaly[key], key);
    }
    assert.equal(item.event_time.replace(/\+00:00$/, 'Z'), anomaly.event_time.replace(/\+00:00$/, 'Z'));
    assert.equal(item.inference_status, 'SUCCESS');
    const defaults = await read(scoped, readerToken);
    assert.equal(defaults.data_status, 'MISSING');
    assert.deepEqual(defaults.items, []);
    const unauthenticated = await read(replayQuery, null, 401);
    const wrongVehicle = await read({ ...replayQuery, vehicle_id: 'DEMO-EV-002' }, readerToken, 403);
    const wrongBattery = await read({ ...replayQuery, battery_id: 'DEMO-BAT-002' }, readerToken, 403);
    const noReplayScope = await read(replayQuery, deviceOnlyToken, 403);
    assert.equal(unauthenticated.code, 'SERVICE_AUTH_REQUIRED');
    for (const denied of [wrongVehicle, wrongBattery, noReplayScope]) {
        assert.equal(denied.code, 'OUT_OF_SCOPE');
        assert.equal(denied.items, undefined);
    }
    return {
        success: { request: endpoint + '?' + new URLSearchParams(anomalyQuery), status: 200, body },
        default_query: { request: endpoint + '?' + new URLSearchParams(scoped), status: 200, body: defaults },
        unauthenticated: { status: 401, code: unauthenticated.code },
        out_of_scope: { status: 403, vehicle: wrongVehicle.code, battery: wrongBattery.code, replay: noReplayScope.code },
    };
}

async function run() {
    assert.match(origin || '', /^http:\/\/(?:localhost|127\.0\.0\.1):\d+$/);
    assert.ok(workspace && username && password && readerToken && deviceOnlyToken, 'Set the acceptance directory and demo credentials');
    const csvPath = path.join(workspace, 'ifd-acceptance.csv');
    const witness = JSON.parse(readFileSync(path.join(workspace, 'ifd-acceptance-source.json'), 'utf8'));
    assert.equal(createHash('sha256').update(readFileSync(csvPath)).digest('hex'), witness.dataset.csv_sha256);
    const { rows } = witness.dataset;
    const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--disable-gpu'] });
    try {
        const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
        page.setDefaultTimeout(25000);
        const errors = [];
        page.on('pageerror', (error) => errors.push(error.message));
        const api = '/api/v1';
        const get = async (url) => json(await page.request.get(origin + api + url));
        await page.goto(origin + '/#/battery');
        await page.getByLabel('Tên tài khoản', { exact: true }).fill(username);
        await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
        await page.getByRole('button', { name: 'Đăng nhập dịch vụ pin', exact: true }).click();
        const nav = page.getByRole('navigation', { name: 'Chức năng phân hệ pin' });
        await nav.getByRole('button', { name: 'Dữ liệu', exact: true }).waitFor();
        const model = (await get('/model-versions')).find((item) => item.model_name === 'ifd-cell' && item.version_tag === 'proxy-v1');
        assert.equal(model.status, 'VALIDATED');
        assert.equal(model.training_manifest.kind, 'ifd');
        assert.equal(model.artifact_sha256, witness.model.bundle_sha256);
        assert.deepEqual(model.feature_schema, witness.model.features);
        const policy = (await get('/policy-versions')).find((item) => item.policy_name === 'cell-episode' && item.version_tag === '1');
        assert.equal(policy.status, 'PUBLISHED');
        const mapping = witness.source_mapping;
        const sources = await get('/sources');
        if (!sources.some((source) => source.source_code === mapping.source_code)) {
            const identity = await get('/auth/me');
            const response = await page.request.post(origin + api + '/sources', {
                data: mapping, headers: { Origin: origin, 'X-CSRF-Token': identity.csrf_token },
            });
            await json(response, 201);
        }
        await nav.getByRole('button', { name: 'Dữ liệu', exact: true }).click();
        const datasetId = await importAndPublish(page, mapping.source_name, csvPath, rows.length);
        const dataset = await get('/datasets/' + datasetId);
        const report = await get('/datasets/' + datasetId + '/quality-report');
        assert.equal(dataset.checksum_sha256, witness.dataset.csv_sha256);
        assert.equal(report.valid_rows, rows.length);
        assert.equal(report.invalid_rows, 0);

        await nav.getByRole('button', { name: 'Phiên phát lại', exact: true }).click();
        const runId = await replay(page, datasetId, vehicle, battery, '1000');
        const readRun = (id) => get('/replay-runs/' + id);
        const finished = await poll(() => readRun(runId),
            (run) => run.status === 'COMPLETED' && run.counters?.backlog === 0, 'completed replay');
        for (const key of ['broker_ack', 'processed', 'reconciled']) assert.equal(finished.counters[key], rows.length);
        for (const key of ['failed', 'quarantined', 'duplicates', 'conflicts']) assert.equal(finished.counters[key], 0);
        assert.equal(finished.model_version_id, model.model_version_id);
        assert.equal(finished.policy_version_id, policy.policy_version_id);
        const predictions = (await get('/predictions?include_replay=true&run_id=' + runId)).items.reverse();
        assert.deepEqual(predictions.map((item) => item.predicted_label), rows.map((row) => row.expected_label));
        for (const item of predictions) {
            assert.equal(item.processing_status, 'SUCCESS');
            assert.equal(item.vehicle_id, vehicle);
            assert.equal(item.battery_id, battery);
            assert.equal(item.model_version_id, model.model_version_id);
            assert.equal(item.policy_version_id, policy.policy_version_id);
            assert.equal(item.source_type, 'SIMULATED');
            assert.equal(item.is_replay, true);
        }
        for (let i = 1; i < predictions.length; i++) {
            assert.equal(Date.parse(predictions[i].event_time) - Date.parse(predictions[i - 1].event_time), 1000);
        }

        const detail = page.getByRole('dialog', { name: 'Chi tiết phiên phát lại' });
        await detail.getByRole('button', { name: 'Xem kết quả của phiên' }).click();
        const anomalyRows = page.getByRole('row').filter({ hasText: 'Bất thường' });
        await anomalyRows.first().waitFor();
        assert.equal(await anomalyRows.count(), 2);
        assert.equal(await page.getByRole('row').filter({ hasText: 'Bình thường' }).count(), 4);
        await page.screenshot({ path: path.join(workspace, 'ifd-results.png') });
        const anomaly = predictions.filter((item) => item.predicted_label === 'ANOMALOUS').at(-1);
        const proofIndex = predictions.indexOf(anomaly);
        const proof = await get('/predictions/' + anomaly.prediction_id + '/evidence');
        assert.equal(proof.raw_locator, rows[proofIndex].raw_locator);
        assert.equal(proof.dataset_version_id, datasetId);
    assert.equal(proof.event.event_time.replace(/\+00:00$/, 'Z'), anomaly.event_time.replace(/\+00:00$/, 'Z'));
        assert.equal(proof.telemetry.voltage_v, rows[proofIndex].voltage_v);
        assert.equal(proof.telemetry.temperature_c, rows[proofIndex].temperature_c);
        assert.ok(proof.source_sample_id);
        await anomalyRows.first().getByRole('button', { name: 'Xem mẫu' }).click();
        const sample = page.getByRole('dialog', { name: 'Bằng chứng đánh giá' });
        await sample.getByText(proof.raw_locator, { exact: true }).waitFor();
        await sample.getByText(proof.source_sample_id, { exact: true }).waitFor();
        await page.screenshot({ path: path.join(workspace, 'ifd-source-trace.png') });
        await sample.getByRole('button', { name: 'Đóng chi tiết' }).click();
        const filter = page.getByRole('button', { name: 'Áp dụng bộ lọc' });
        await page.locator('select[name="vehicle_id"]').selectOption('DEMO-EV-002');
        await filter.click();
        await page.getByText('Chưa có kết quả trong phạm vi này', { exact: true }).waitFor();
        await page.locator('select[name="vehicle_id"]').selectOption(vehicle);
        await filter.click();
        await anomalyRows.first().waitFor();

        const alerts = await get('/alerts?include_replay=true&run_id=' + runId);
        assert.equal(alerts.length, 1);
        const [alert] = alerts;
        assert.equal(alert.technical_status, 'RESOLVED');
        const alertProof = await get('/alerts/' + alert.alert_id);
        assert.deepEqual(new Set(alertProof.evidence.map((item) => item.prediction_id)),
            new Set(predictions.filter((row) => row.predicted_label === 'ANOMALOUS').map((row) => row.prediction_id)));
        const deliveries = await poll(() => get('/alerts/' + alert.alert_id + '/deliveries'),
            (items) => items.length === 1 && items[0].status === 'RETRY' && items[0].attempts.length > 0, 'outbox retry');
        const [delivery] = deliveries;
        assert.equal(delivery.receipt_reference, null);
        assert.equal(delivery.attempts[0].outcome, 'RETRYABLE_ERROR');
        assert.equal(delivery.attempts[0].error_message, 'FLEET_NETWORK');
        await nav.getByRole('button', { name: 'Cảnh báo', exact: true }).click();
        await page.getByLabel('Gồm dữ liệu phát lại').check();
        const alertRow = page.getByRole('row').filter({ hasText: vehicle }).first();
        await alertRow.getByRole('button', { name: 'Chi tiết chuyển giao' }).click();
        const alertDetail = page.getByRole('dialog');
        await alertDetail.getByText(alert.alert_id, { exact: true }).waitFor();
        await alertDetail.getByText(delivery.delivery_id, { exact: true }).waitFor();
        await alertDetail.getByText('Đã kết thúc', { exact: true }).waitFor();
        await page.screenshot({ path: path.join(workspace, 'ifd-outbox.png') });
        await alertDetail.getByRole('button', { name: 'Đóng chi tiết' }).click();
        const internal = await verifyReader(anomaly);

        await nav.getByRole('button', { name: 'Phiên phát lại', exact: true }).click();
        const stoppedId = await replay(page, datasetId, 'DEMO-EV-002', 'DEMO-BAT-002', '0.001');
        await detail.getByRole('button', { name: 'Đóng chi tiết' }).click();
        await poll(() => readRun(stoppedId), (run) => run.status === 'RUNNING' && run.counters.broker_ack > 0, 'active replay');
        const stopRow = page.getByRole('row').filter({ hasText: stoppedId.slice(0, 8) });
        await stopRow.getByRole('button', { name: 'Dừng', exact: true }).click();
        const stopped = await poll(() => readRun(stoppedId),
            (run) => run.status === 'STOPPED' && run.counters.backlog === 0, 'stopped replay');
        await stopRow.getByText('Đã dừng', { exact: true }).waitFor();
        assert.ok(stopped.counters.processed > 0 && stopped.counters.processed < rows.length);
        assert.deepEqual(errors, []);

        const result = {
            status: 'PASS', browser: 'Edge headless', dataset_version_id: datasetId, run_id: runId,
            model_version_id: model.model_version_id, policy_version_id: policy.policy_version_id,
            quality: { valid_rows: report.valid_rows, invalid_rows: report.invalid_rows },
            counters: finished.counters,
            predictions: predictions.map(({ prediction_id, event_id, event_time, predicted_label }) =>
                ({ prediction_id, event_id, event_time, predicted_label })),
            source_trace: { prediction_id: anomaly.prediction_id, raw_locator: proof.raw_locator,
                source_sample_id: proof.source_sample_id, model_votes: proof.prediction.model_votes },
            alert: { alert_id: alert.alert_id, technical_status: alert.technical_status,
                delivery_id: delivery.delivery_id, status: delivery.status, receipt_reference: null,
                attempts: delivery.attempts.length, error_code: delivery.attempts[0].error_message },
            internal, ui_filter_verified: true, stopped: { run_id: stoppedId, counters: stopped.counters },
        };
        writeFileSync(path.join(workspace, 'ifd-browser.json'), JSON.stringify(result, null, 2) + '\n');
        console.log(JSON.stringify({ status: result.status, run_id: runId, labels: rows.map((row) => row.expected_label),
            outbox: delivery.status, service: internal.success.body.data_status, stopped_run_id: stoppedId }));
    } finally {
        await browser.close();
    }
}

run().catch((error) => { console.error(error); process.exitCode = 1; });
