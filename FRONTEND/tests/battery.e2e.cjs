const { chromium } = require(process.env.EV_PLAYWRIGHT_MODULE || 'playwright');
const { mkdirSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');

const origin = process.env.EV_BROWSER_ORIGIN || 'http://localhost:58400';
const output = path.resolve(process.env.EV_BROWSER_EVIDENCE || '.battery-workspace/verification');
const username = process.env.EV_ADMIN_USERNAME || 'fleet-admin';
const password = process.env.EV_ADMIN_PASSWORD;
const template = path.resolve('BACKEND/battery/tests/fixtures/demo_cell.csv');

async function run() {
    const browser = await chromium.launch({ channel: 'msedge', headless: true, args: ['--disable-gpu'] });
    mkdirSync(output, { recursive: true });
    try {
        const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
        page.setDefaultTimeout(25000);
        const errors = [];
        page.on('pageerror', (error) => errors.push(error.message));
        await page.goto(origin);
        await page.getByRole('heading', { name: 'Trung tâm điều hành đội xe' }).waitFor();
        await page.locator('.fleet-hero img').evaluate((image) => image.decode());
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({ path: path.join(output, 'fleet-overview.png') });
        await page.getByLabel('Tìm xe').fill('EV-01');
        assert.equal(await page.locator('.vehicle-monitor tbody tr').count(), 1);
        await page.getByLabel('Tìm xe').fill('');
        await page.getByRole('button', { name: 'Điều phối chuyến', exact: true }).click();
        assert.match(page.url(), /#\/dispatch$/);
        await page.getByRole('link', { name: 'Tổng quan', exact: true }).click();
        await page.getByRole('button', { name: 'Phân tích pin', exact: true }).click();
        await page.getByLabel('Tên tài khoản', { exact: true }).fill(username);
        await page.getByLabel('Mật khẩu', { exact: true }).fill(password);
        const initial = await page.request.get(origin + '/api/v1/sources');
        assert.equal(initial.status(), 401);
        await page.getByRole('button', { name: 'Đăng nhập dịch vụ pin', exact: true }).click();
        const nav = page.getByRole('navigation', { name: 'Chức năng phân hệ pin' });
        await nav.getByRole('button', { name: 'Dữ liệu', exact: true }).click();

        const version = 'ui-' + Date.now();
        const datasetName = 'Fixture tích hợp FE';
        await page.locator('select[name="source_id"]').selectOption({ label: 'Fixture kiểm thử CELL' });
        await page.getByLabel('Tên bộ dữ liệu').fill(datasetName);
        await page.getByLabel('Phiên bản', { exact: true }).fill(version);
        await page.getByLabel('Tệp nguồn').setInputFiles(template);
        const queuedRequest = page.waitForResponse((response) => response.url().endsWith('/datasets/import'));
        await page.getByRole('button', { name: 'Nhập tệp', exact: true }).click();
        const queuedResponse = await queuedRequest;
        assert.equal(queuedResponse.status(), 202, await queuedResponse.text());
        const queued = await queuedResponse.json();
        const datasetRow = page.getByRole('row').filter({ hasText: version });
        await datasetRow.getByRole('button', { name: 'Công bố', exact: true }).waitFor({ timeout: 35000 });
        await datasetRow.getByRole('button', { name: 'Báo cáo chất lượng', exact: true }).click();
        const report = page.getByRole('dialog', { name: 'Báo cáo chất lượng' });
        await report.getByText('Tổng số dòng').waitFor();
        assert.match(await report.innerText(), /Tổng số dòng\s+6/);
        await report.getByRole('button', { name: 'Đóng chi tiết' }).click();
        await datasetRow.getByRole('button', { name: 'Công bố', exact: true }).click();
        await datasetRow.getByText('Đã công bố', { exact: true }).waitFor();

        await nav.getByRole('button', { name: 'Phiên phát lại', exact: true }).click();
        await page.locator('.battery-grid-form select').first().selectOption(queued.dataset_version_id);
        await page.getByLabel('Tốc độ phát').fill('1000');
        const acceptedRequest = page.waitForResponse((response) => response.url().endsWith('/replay-runs') && response.request().method() === 'POST');
        await page.getByRole('button', { name: 'Bắt đầu phát' }).click();
        const accepted = await acceptedRequest;
        assert.equal(accepted.status(), 202, await accepted.text());
        const run = await accepted.json();
        const detail = page.getByRole('dialog', { name: 'Chi tiết phiên phát lại' });
        await detail.getByText('Đã phát xong', { exact: true }).waitFor({ timeout: 40000 });
        await detail.getByRole('button', { name: 'Xem kết quả của phiên' }).click();
        await page.getByRole('heading', { name: 'Kết quả suy luận' }).waitFor();
        await page.getByRole('button', { name: 'Xem mẫu', exact: true }).first().waitFor();
        await page.screenshot({ path: path.join(output, 'battery-results.png') });
        await page.getByRole('button', { name: 'Xem mẫu', exact: true }).first().click();
        const proof = page.getByRole('dialog', { name: 'Bằng chứng đánh giá' });
        await proof.getByText('ID mẫu nguồn', { exact: true }).waitFor();
        await page.keyboard.press('Escape');

        await nav.getByRole('button', { name: 'Cảnh báo', exact: true }).click();
        await page.getByLabel('Gồm dữ liệu phát lại').check();
        let receipts;
        const end = Date.now() + 22000;
        while (Date.now() < end && !receipts) {
            const alerts = await page.request.get(origin + '/api/v1/alerts?include_replay=true&run_id=' + run.run_id);
            const episode = (await alerts.json())[0];
            if (episode) {
                const deliveries = await page.request.get(origin + '/api/v1/alerts/' + episode.alert_id + '/deliveries');
                receipts = (await deliveries.json()).find((item) => item.status === 'ACKNOWLEDGED');
            }
            if (!receipts) await new Promise((resolve) => setTimeout(resolve, 450));
        }
        assert.ok(receipts?.receipt_reference?.startsWith('mock-'));
        await page.getByRole('button', { name: 'Đăng xuất dịch vụ pin', exact: true }).click();
        await page.getByRole('heading', { name: 'Đăng nhập dịch vụ pin' }).waitFor();
        assert.equal((await page.request.get(origin + '/api/v1/auth/me')).status(), 401);

        await page.getByRole('link', { name: 'Tổng quan', exact: true }).click();
        await page.setViewportSize({ width: 390, height: 844 });
        await page.screenshot({ path: path.join(output, 'fleet-mobile.png'), fullPage: true });
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
        await page.getByRole('button', { name: 'Mở điều hướng' }).click();
        await page.getByRole('navigation').getByRole('link', { name: 'Phân tích pin', exact: true }).click();
        await page.getByRole('heading', { name: 'Phân tích pin', exact: true }).waitFor();
        assert.deepEqual(errors, []);

        const reportFile = { status: 'PASS', vehicle_filter: true, original_dispatch_route: true,
            dataset_version_id: queued.dataset_version_id, run_id: run.run_id, delivery_id: receipts.delivery_id,
            receipt_reference: receipts.receipt_reference, logout_verified: true, mobile_overflow: false };
        writeFileSync(path.join(output, 'browser-smoke.json'), JSON.stringify(reportFile, null, 2) + '\n');
        console.log(JSON.stringify(reportFile));
    } catch (error) {
        const [page] = browser.contexts().flatMap((context) => context.pages());
        if (page) await page.screenshot({ path: path.join(output, 'browser-failure.png') }).catch(() => {});
        throw error;
    } finally {
        await browser.close();
    }
}
run().catch((error) => { console.error(error); process.exitCode = 1; });

