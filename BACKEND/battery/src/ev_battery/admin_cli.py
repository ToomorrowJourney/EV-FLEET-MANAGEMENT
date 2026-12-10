import json
from pathlib import Path
import shutil

import yaml

from .auth import PASSWORD, hash_token
from .config import SERVICE, asset, cfg, file_sha, write_json
from .data.normalize import load_mapping
from .db import audit, db, j, one
from ev_battery_ml.runtime import FEATURE_SCHEMA, LABEL_MAPPING, libraries, load_model
from .resources import create_source


def create_operator(username, password, *, can_manage=True):
    if len(password) < 12:
        raise ValueError("An operator password must have at least 12 characters")
    username = username.strip().lower()
    with db() as conn:
        user = one(conn, """INSERT INTO app_user(username,display_name,role_code,password_hash,can_manage_accounts)
                           VALUES (%s,%s,'ADMIN',%s,%s) ON CONFLICT(username) DO NOTHING RETURNING user_id""",
                   (username, username, PASSWORD.hash(password), can_manage))
        if user:
            audit(conn, "BOOTSTRAP_OPERATOR", "app_user", user["user_id"], after={"username": username})
            return user["user_id"]
        return one(conn, "SELECT user_id FROM app_user WHERE username=%s AND role_code='ADMIN' AND is_active", (username,))["user_id"]


def actor_id(conn, username):
    user = one(conn, "SELECT user_id FROM app_user WHERE username=%s AND role_code='ADMIN' AND is_active", (username,))
    if not user:
        raise ValueError("An active administrator is required")
    return user["user_id"]


def policy_register(conn, path, actor):
    payload = yaml.safe_load(path.read_text(encoding="utf8"))
    settings = payload["config"]
    if (not 1 <= settings["consecutive_anomalous"] <= 100 or not 1 <= settings["consecutive_normal_to_resolve"] <= 100
            or settings["severity"] not in ("INFO", "WARNING", "CRITICAL")):
        raise ValueError("Policy needs valid thresholds and severity")
    profile = one(conn, "SELECT * FROM battery_profile WHERE profile_code=%s AND is_active", (payload["profile_code"],))
    if not profile:
        raise ValueError("Policy profile does not exist")
    identity = (payload["policy_name"], payload["version_tag"])
    previous = one(conn, "SELECT * FROM policy_version WHERE policy_name=%s AND version_tag=%s", identity)
    if previous:
        if previous["config"] != settings or previous["profile_id"] != profile["profile_id"]:
            raise ValueError("Existing policy version has different content")
        return previous
    record = one(conn, """INSERT INTO policy_version(profile_id,policy_name,version_tag,config,status,created_by)
                VALUES (%s,%s,%s,%s,'PUBLISHED',%s) RETURNING *""",
                 (profile["profile_id"], *identity, j(settings), actor))
    audit(conn, "PUBLISH_POLICY", "policy_version", record["policy_version_id"], actor=actor, after=settings)
    return record


def model_row(conn, manifest, sha, file_ref, name, tag, actor):
    profile = one(conn, "SELECT * FROM battery_profile WHERE profile_code=%s AND is_active", (manifest["profile_code"],))
    if not profile or profile["measurement_level"] != manifest["measurement_level"]:
        raise ValueError("Model profile missing or incompatible")
    previous = one(conn, "SELECT * FROM model_version WHERE model_name=%s AND version_tag=%s", (name, tag))
    if previous:
        if previous["artifact_sha256"] != sha or previous["profile_id"] != profile["profile_id"] or previous["status"] != "VALIDATED":
            raise ValueError("Existing model version has different content, profile or status")
        load_model(previous)
        return previous
    record = one(conn, """INSERT INTO model_version(profile_id,model_name,version_tag,artifact_uri,artifact_sha256,
                         feature_schema,label_mapping,training_manifest,library_versions,created_by)
                         VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                 (profile["profile_id"],name,tag,file_ref,sha,j(FEATURE_SCHEMA),j(LABEL_MAPPING),j(manifest),
                  j(manifest.get("library_versions", {})),actor))
    adapter = load_model(record)
    test = manifest.get("offline_online", {"features": [3.3, 25.0]})
    label, votes, _ = adapter.predict(*test["features"])
    if test.get("label", label) != label or test.get("votes", votes) != votes:
        raise ValueError("Model runtime failed the evaluation parity witness")
    conn.execute("UPDATE model_version SET status='VALIDATED' WHERE model_version_id=%s", (record["model_version_id"],))
    audit(conn, "VALIDATE_MODEL", "model_version", record["model_version_id"], actor=actor, after={"sha256": sha})
    return {**record, "status": "VALIDATED"}


def register_bundle(directory, tag, username):
    manifest = json.loads((directory / "training_manifest.json").read_text(encoding="utf8"))
    if manifest["kind"] != "ifd" or manifest["library_versions"] != libraries():
        raise ValueError("Use a trusted IFD training output with matching libraries")
    names = {"bundle.joblib", "metrics.json", "metrics.csv", "split_manifest.parquet"}
    if set(manifest["files"]) != names or any(file_sha(directory/name) != manifest["files"][name] for name in names):
        raise ValueError("Training artifact checksum mismatch")
    bundle = directory / "bundle.joblib"
    sha = manifest["files"][bundle.name]
    ref = f"models/{sha}/bundle.joblib"
    target = asset(ref)
    target.parent.mkdir(parents=True, exist_ok=True)
    for name in sorted(names | {"training_manifest.json"}):
        same = (directory / name).resolve() == (target.parent/name).resolve()
        if not same:
            shutil.copyfile(directory/name, target.parent/name)
    with db() as conn:
        return model_row(conn, manifest, sha, ref, "ifd-cell", tag, actor_id(conn, username))


def seed_demo(username, vehicles):
    if not cfg.is_demo:
        raise ValueError("Demo catalogue requires EV_MODE=demo or test")
    if not 1 <= vehicles <= 1000:
        raise ValueError("Use 1 to 1000 demo vehicles")
    with db() as conn:
        actor = actor_id(conn, username)
        profile = one(conn, """INSERT INTO battery_profile(profile_code,measurement_level,chemistry,schema_version,validation_rules)
                      VALUES ('DEMO-CELL-V1','CELL','LFP','1',%s) ON CONFLICT(profile_code) DO NOTHING RETURNING profile_id""",
                      (j({"freshness_seconds": 120, "operating_ranges": {"voltage_v": [2.5, 3.65], "temperature_c": [5, 45]}}),))
        profile = profile or one(conn, "SELECT profile_id FROM battery_profile WHERE profile_code='DEMO-CELL-V1'")
        pid = profile["profile_id"]
        with conn.cursor() as cur:
            seq = range(1, vehicles+1)
            cur.executemany("INSERT INTO vehicle(vehicle_id,display_name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                            [(f"DEMO-EV-{i:03}", f"Xe mô phỏng {i:03}") for i in seq])
            cur.executemany("""INSERT INTO battery(battery_id,display_name,profile_id) VALUES (%s,%s,%s)
                               ON CONFLICT DO NOTHING""",
                            [(f"DEMO-BAT-{i:03}", f"Cell mô phỏng {i:03}", pid) for i in seq])
        for source in ("pybamm_cell.yaml","demo_fixture.yaml"):
            mapping = load_mapping(SERVICE / "configs/sources" / source)
            if not one(conn, "SELECT 1 FROM data_source WHERE source_code=%s", (mapping.source_code,)):
                create_source(conn, mapping, actor)
        policy = policy_register(conn, SERVICE / "configs/policies/demo.yaml", actor)
        fixture = {"profile_code": "DEMO-CELL-V1", "features": FEATURE_SCHEMA, "label_mapping": LABEL_MAPPING,
                   "kind": "fixture", "min_voltage": 2.9, "max_temperature": 38}
        path = asset("models/fixtures/cell-demo-v1.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        write_json(path, fixture)
        registered = model_row(conn, {**fixture, "measurement_level": "CELL",
                                      "purpose": "Integration-only deterministic assessment"},
                               file_sha(path), path.relative_to(cfg.storage).as_posix(), "integration-fixture", "1", actor)
        if not one(conn, "SELECT 1 FROM runtime_binding WHERE profile_id=%s", (pid,)):
            conn.execute("SELECT set_runtime_binding(%s,%s,%s,0,%s)",
                         (pid, registered["model_version_id"], policy["policy_version_id"], actor))
        return {"profile_id": pid, "model_version_id": registered["model_version_id"], "policy_version_id": policy["policy_version_id"],
                "vehicles": vehicles}


def provision_service(name, token, vehicles, batteries, allow_replay):
    if len(token) < 24 or not vehicles:
        raise ValueError("Service identity needs a 24+ character token and explicit vehicle scope")
    with db() as conn:
        conn.execute("""INSERT INTO service_identity(name,token_hash,vehicle_ids,battery_ids,allow_replay)
                        VALUES (%s,%s,%s,%s,%s)
                        ON CONFLICT(name) DO UPDATE SET token_hash=excluded.token_hash,vehicle_ids=excluded.vehicle_ids,
                        battery_ids=excluded.battery_ids,allow_replay=excluded.allow_replay,enabled=true""",
                     (name, hash_token(token), vehicles, batteries, allow_replay))
        audit(conn, "SET_SERVICE_IDENTITY", "service_identity", name,
              after={"vehicle_ids": vehicles, "battery_ids": batteries, "allow_replay": allow_replay})

