param(
    [int]$DbPort = 58446,
    [int]$KafkaPort = 59492,
    [string]$Container = "ev-fleet-management-battery-db-1",
    [switch]$Timescale,
    [string]$Evidence = ".battery-workspace/test-results",
    [string]$Python = ".\.venv\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$env:PYTHONPATH = "BACKEND/battery/src;AI/battery/src"
$env:PYTHONUTF8 = "1"
$id = [guid]::NewGuid().ToString("N").Substring(0, 10)
$flavor = if ($Timescale) { "timescale" } else { "postgres" }
$name = "dacn_tests_${flavor}_${id}"
docker exec $Container createdb -U battery_owner $name
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:EV_MODE = "test"
$env:EV_PUBLIC_ORIGIN = "http://testserver"
$env:EV_RUN_INTEGRATION = "1"
$env:EV_COOKIE_SECURE = "false"
$env:EV_TIMESCALE = if ($Timescale) { "true" } else { "false" }
$env:EV_DATABASE_DSN = "postgresql://battery_app:battery-app-local@127.0.0.1:${DbPort}/${name}"
$env:EV_MIGRATION_DSN = "postgresql://battery_owner:battery-owner-local@127.0.0.1:${DbPort}/${name}"
$env:EV_DB_USER = "battery_app"
$env:EV_DB_PASSWORD = "battery-app-local"
$env:EV_STORAGE = ".battery-workspace/runtime-test-$name"
$env:EV_FLEET_TOKEN = "local-integration-receipt-witness"
$env:EV_KAFKA_BOOTSTRAP = "127.0.0.1:$KafkaPort"
$env:EV_KAFKA_TOPIC = "battery.telemetry.test.${flavor}.${id}"
$env:EV_KAFKA_GROUP = "dacn-test-${flavor}-${id}"
$env:EV_TEST_EVIDENCE_DIR = "$Evidence/evidence-$flavor"
New-Item -ItemType Directory -Force $Evidence | Out-Null
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
& $Python -m pytest -m "not performance" -ra --junitxml "$Evidence/pytest-$flavor.xml"
exit $LASTEXITCODE

