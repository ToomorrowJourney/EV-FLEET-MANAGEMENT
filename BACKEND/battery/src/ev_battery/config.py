from dataclasses import dataclass
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv

SERVICE = Path(__file__).resolve().parents[2]
ROOT = SERVICE.parents[1]
INPUT = ROOT / "DATA/battery/incoming"
SQL_BASE = ROOT / "DATABASE/battery/baseline"
WAREHOUSE_SQL = ROOT / "DATABASE/warehouse/battery"
SIMULATOR = ROOT / "SIMULATOR/battery"
load_dotenv(ROOT / ".env")


def setting(name: str, default: str = "") -> str:
    return os.environ.get("EV_" + name, default)


@dataclass(frozen=True)
class Settings:
    mode: str = setting("MODE", "local")
    dsn: str = setting("DATABASE_DSN")
    migration_dsn: str = setting("MIGRATION_DSN")
    storage: Path = (ROOT / setting("STORAGE", ".battery-workspace/storage")).resolve()
    origin: str = setting("PUBLIC_ORIGIN", "http://localhost:58400").rstrip("/")
    dev_origin: str = setting("DEV_ORIGIN").rstrip("/")
    secure_cookie: bool = setting("COOKIE_SECURE", "true").lower() == "true"
    kafka: str = setting("KAFKA_BOOTSTRAP", "127.0.0.1:59492")
    topic: str = setting("KAFKA_TOPIC", "battery.telemetry.v1")
    group: str = setting("KAFKA_GROUP", "battery-telemetry-v1")
    partitions: int = int(setting("KAFKA_PARTITIONS", "6"))
    fleet_url: str = setting("FLEET_URL")
    fleet_token: str = setting("FLEET_TOKEN")
    max_bytes: int = int(setting("MAX_UPLOAD_BYTES", str(160 * 1024 * 1024)))
    max_rows: int = int(setting("MAX_IMPORT_ROWS", "1000000"))
    session_seconds: int = int(setting("SESSION_SECONDS", "28800"))
    login_attempts: int = int(setting("LOGIN_ATTEMPTS", "5"))
    login_window: int = int(setting("LOGIN_WINDOW_SECONDS", "900"))
    delivery_tries: int = int(setting("DELIVERY_TRIES", "5"))

    @property
    def is_demo(self) -> bool:
        return self.mode in {"demo", "test"}


cfg = Settings()


def utcnow() -> datetime:
    return datetime.now(UTC)


def utc(value: str | datetime) -> datetime:
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        raise ValueError("Timestamp must include a UTC offset")
    return dt.astimezone(UTC)


def json_default(obj):
    if isinstance(obj, datetime):
        return utc(obj).isoformat()
    if isinstance(obj, (Path, UUID)):
        return str(obj)
    raise TypeError(f"Unsupported JSON type {type(obj).__name__}")


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False, default=json_default)


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def file_sha(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, content) -> None:
    path.write_text(canonical(content) + "\n", encoding="utf-8")


def asset(ref: str, root: Path | None = None) -> Path:
    root = root or cfg.storage
    path = (root / ref).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Asset is outside storage")
    return path

