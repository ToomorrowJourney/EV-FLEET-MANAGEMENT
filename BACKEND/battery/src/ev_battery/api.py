from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

from confluent_kafka.admin import AdminClient
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import psycopg
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from .auth import (Actor, COOKIE, PASSWORD, admin, change_admin, check_origin, error, revoke_sessions,
                   service_identity, session_actor, set_session_cookie, try_login, validate_mutation)
from .config import ROOT, asset, cfg, utcnow
from .data.normalize import Mapping, batch_rows
from .db import audit, db, j, one, rows
from .fleet.api import router as fleet_router
from .queries import assessments, query_results, range_of, where_equal
from .resources import (counters, create_source, enqueue_import, enqueue_replay, exists, publish, quality, source_profile,
                        upload)
from .workers.broker import kafka_config


@asynccontextmanager
async def lifespan(_):
    if not cfg.is_demo and not cfg.secure_cookie:
        raise RuntimeError("HTTPS session cookies are required outside demo and test")
    yield


app = FastAPI(title="DACN · Phân hệ pin", version="1.0.0", lifespan=lifespan)
api = APIRouter(prefix="/api/v1")
Admin = Annotated[Actor, Depends(admin)]
Mutator = Annotated[Actor, Depends(change_admin)]
PageLimit = Annotated[int, Query(ge=1, le=1000)]
Vehicle = Annotated[str, Query(min_length=1, max_length=64)]
Since = Annotated[AwareDatetime | None, Query(alias="from")]
Before = Annotated[AwareDatetime | None, Query(alias="to")]
Key = Annotated[str | None, Header(alias="Idempotency-Key", max_length=180)]


@app.middleware("http")
async def request_id(request, call_next):
    request.state.request_id = str(uuid4())
    size = request.headers.get("content-length", "")
    if request.url.path == "/api/v1/datasets/import" and size.isdigit() and int(size) > cfg.max_bytes + 2*1024*1024:
        return fault(request, 413, "UPLOAD_LIMIT", "The file exceeds the upload limit")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def fault(request, status, code, message, details=None):
    data = {"code": code, "message": message, "request_id": request.state.request_id}
    if details:
        data["details"] = details
    return JSONResponse(data, status_code=status)


@app.exception_handler(StarletteHTTPException)
def http_error(request, exc):
    if isinstance(exc.detail, dict):
        return fault(request, exc.status_code, exc.detail["code"], exc.detail["message"])
    return fault(request, exc.status_code, "HTTP_ERROR", str(exc.detail))


@app.exception_handler(RequestValidationError)
def validation_error(request, exc):
    return fault(request, 422, "VALIDATION_ERROR", "Request fields failed validation",
                 [{"field": list(r["loc"]), "reason": r["type"]} for r in exc.errors()])


@app.exception_handler(psycopg.IntegrityError)
def integrity_error(request, exc):
    return fault(request, 409, "DATABASE_CONFLICT", "The resource or version conflicts with existing data")


@app.exception_handler(psycopg.OperationalError)
def db_error(request, exc):
    return fault(request, 503, "DATABASE_UNAVAILABLE", "Database connection is temporarily unavailable")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Strict):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=512)


class NewAccount(Login):
    password: str = Field(min_length=12, max_length=512)
    display_name: str = Field(min_length=1, max_length=200)
    can_manage_accounts: bool = False


class ResetPassword(Strict):
    password: str = Field(min_length=12, max_length=512)


class Identity(BaseModel):
    user_id: UUID
    username: str
    display_name: str
    role_code: str
    can_manage_accounts: bool
    csrf_token: str


class SourcePatch(Strict):
    mapping: Mapping
    expected_revision: int = Field(ge=1)
    status: Literal["ACTIVE", "INACTIVE"] = "ACTIVE"


class QueuedImport(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples":[{
        "job_id":"8f17f6c9-49b9-4456-abb8-c102294e4f18",
        "dataset_version_id":"a1a0ed67-70c0-4df2-8aea-e200736d900b","status":"PENDING",
        "status_url":"/api/v1/jobs/8f17f6c9-49b9-4456-abb8-c102294e4f18"}]})
    job_id: UUID
    dataset_version_id: UUID
    status: Literal["PENDING"]
    status_url: str


class ReplayMapping(Strict):
    series_id: str = Field(min_length=1, max_length=512)
    vehicle_id: str = Field(min_length=1, max_length=64)
    battery_id: str = Field(min_length=1, max_length=64)


class Replay(Strict):
    model_config = ConfigDict(extra="forbid",json_schema_extra={"examples":[{
        "dataset_version_id":"a1a0ed67-70c0-4df2-8aea-e200736d900b","use_default":True,"speed":1000,
        "max_rows":50,"mappings":[{"series_id":'["EV-001","city_drive","42"]',
        "vehicle_id":"DEMO-EV-001","battery_id":"DEMO-BAT-001"}]}]})
    dataset_version_id: UUID
    mappings: list[ReplayMapping] = Field(min_length=1, max_length=100)
    use_default: bool = False
    model_version_id: UUID | None = None
    policy_version_id: UUID | None = None
    rerun_of: UUID | None = None
    speed: float = Field(default=1, ge=0.001, le=1000)
    max_rows: int | None = Field(default=None, ge=1, le=250000)
    anchor: AwareDatetime | None = None

    @model_validator(mode="after")
    def explicit_versions(self):
        if self.use_default and (self.model_version_id or self.policy_version_id):
            raise ValueError("Select either defaults or explicit version IDs")
        if not self.use_default and not (self.model_version_id and self.policy_version_id):
            raise ValueError("Both model and policy IDs are required in explicit mode")
        return self


class QueuedReplay(BaseModel):
    run_id: UUID
    job_id: UUID
    status: Literal["CREATED"]
    status_url: str


class JobView(BaseModel):
    job_id: UUID
    job_type: Literal["IMPORT","REPLAY","RECHECK","EXPORT"]
    status: Literal["PENDING","RUNNING","SUCCEEDED","FAILED","CANCELLED"]
    requested_by: UUID
    dataset_version_id: UUID | None
    quarantine_id: UUID | None
    parameters: dict
    progress_percent: float
    attempt_count: int
    result_uri: str | None
    error_code: str | None
    error_message: str | None
    created_at: AwareDatetime
    started_at: AwareDatetime | None
    finished_at: AwareDatetime | None
    lease_until: AwareDatetime | None


class QualityIssue(BaseModel):
    raw_locator: str
    related_locator: str | None
    code: str
    field: str


class QualityView(BaseModel):
    report_id: UUID
    dataset_version_id: UUID
    validator_version: str
    rules_snapshot: dict
    total_rows: int
    valid_rows: int
    invalid_rows: int
    warning_rows: int
    passed: bool
    details: dict
    issues: list[QualityIssue]
    checked_at: AwareDatetime


class Observation(BaseModel):
    run_id: UUID
    event_id: str
    event_time: AwareDatetime
    profile_id: UUID
    vehicle_id: str
    battery_id: str
    source_type: str | None
    is_replay: bool | None
    policy_version_id: UUID


class TelemetryView(Observation):
    voltage_v: float
    temperature_c: float
    current_a: float | None
    soc_fraction: float | None
    quality_flags: dict
    normalization_version: str
    stored_at: AwareDatetime


class PredictionView(Observation):
    prediction_id: UUID
    model_version_id: UUID
    attempt_no: int
    input_snapshot: dict
    processing_status: Literal["SUCCESS","FAILED","SKIPPED"]
    predicted_label: Literal["NORMAL","ANOMALOUS"] | None
    model_votes: dict
    reason_code: str | None
    inference_ms: float | None
    evaluated_at: AwareDatetime


class TelemetryPage(BaseModel):
    items: list[TelemetryView]
    next_cursor: str | None


class PredictionPage(BaseModel):
    items: list[PredictionView]
    next_cursor: str | None


class BindingChange(Strict):
    expected_revision: int = Field(ge=0)
    model_version_id: UUID | None = None
    policy_version_id: UUID | None = None


class Assessment(BaseModel):
    prediction_id: UUID
    event_id: str
    run_id: UUID
    vehicle_id: str
    battery_id: str
    profile_id: UUID
    event_time: AwareDatetime
    evaluated_at: AwareDatetime
    model_version_id: UUID
    policy_version_id: UUID
    source_type: str
    is_replay: bool
    inference_status: Literal["SUCCESS","FAILED","SKIPPED"]
    predicted_label: Literal["NORMAL","ANOMALOUS"] | None
    reason_code: str | None
    inference_ms: float | None
    attempt_no: int


class AssessmentPage(BaseModel):
    items: list[Assessment]
    next_cursor: str | None
    data_status: Literal["FRESH","STALE","MISSING","INVALID"]
    as_of: AwareDatetime


@api.post("/auth/login", response_model=Identity)
def login(body: Login, request: Request, response: Response):
    token, actor, status = try_login(request, body.username, body.password)
    if not token:
        if status == 429:
            raise error(429, "LOGIN_RATE_LIMIT", "Try signing in again after the rate limit window")
        raise error(401, "LOGIN_DENIED", "Username or password is invalid")
    set_session_cookie(response, token)
    return actor.identity()


@api.get("/auth/me", response_model=Identity)
def me(request: Request):
    return session_actor(request).identity()


@api.post("/auth/logout", status_code=204)
def logout(request: Request):
    from hmac import compare_digest
    actor = session_actor(request)
    check_origin(request)
    if not compare_digest(request.headers.get("x-csrf-token", "").encode(), actor.csrf_token.encode()):
        raise error(403, "CSRF_DENIED", "A valid session CSRF token is required")
    with db() as conn:
        conn.execute("UPDATE app_session SET revoked_at=clock_timestamp() WHERE session_hash=%s AND revoked_at IS NULL",
                     (actor.session_hash,))
        audit(conn, "LOGOUT", "authentication", actor.user_id, actor=actor.user_id, request=request.state.request_id)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", httponly=True, secure=cfg.secure_cookie, samesite="lax")
    return response


@api.post("/admin/accounts", status_code=201)
def account_create(body: NewAccount, actor: Mutator, request: Request):
    with db() as conn:
        validate_mutation(conn,actor,management=True)
        user = one(conn, """INSERT INTO app_user(username,display_name,role_code,password_hash,can_manage_accounts)
                            VALUES (%s,%s,'ADMIN',%s,%s) RETURNING user_id,username,display_name,role_code,is_active,can_manage_accounts""",
                   (body.username.strip().lower(),body.display_name,PASSWORD.hash(body.password),body.can_manage_accounts))
        audit(conn, "CREATE_ACCOUNT", "app_user", user["user_id"], actor=actor.user_id,
              request=request.state.request_id, after=user)
        return user


@api.post("/admin/accounts/{user_id}/reset-password")
def account_reset(user_id: UUID, body: ResetPassword, actor: Mutator, request: Request):
    with db() as conn:
        conn.execute("SELECT user_id FROM app_user WHERE user_id=ANY(%s) ORDER BY user_id FOR UPDATE",
                     ([actor.user_id,user_id],))
        validate_mutation(conn,actor,management=True)
        user = one(conn, """UPDATE app_user SET password_hash=%s WHERE user_id=%s AND role_code='ADMIN' RETURNING user_id""",
                   (PASSWORD.hash(body.password), user_id))
        if not user:
            raise error(404,"NOT_FOUND","Administrator account was not found")
        revoke_sessions(conn,user_id)
        audit(conn,"RESET_PASSWORD","app_user",user_id,actor=actor.user_id,request=request.state.request_id)
        return user


@api.post("/admin/accounts/{user_id}/{action}")
def account_state(user_id: UUID, action: Literal["lock","unlock"], actor: Mutator, request: Request):
    active = action == "unlock"
    with db() as conn:
        conn.execute("SELECT user_id FROM app_user WHERE user_id=ANY(%s) ORDER BY user_id FOR UPDATE",
                     ([actor.user_id,user_id],))
        validate_mutation(conn,actor,management=True)
        previous = one(conn,"SELECT is_active FROM app_user WHERE user_id=%s AND role_code='ADMIN'",(user_id,))
        if not previous:
            raise error(404,"NOT_FOUND","Administrator account was not found")
        conn.execute("UPDATE app_user SET is_active=%s WHERE user_id=%s",(active,user_id))
        if not active:
            revoke_sessions(conn,user_id)
        audit(conn,action.upper()+"_ACCOUNT","app_user",user_id,actor=actor.user_id,request=request.state.request_id,
              before=previous,after={"is_active":active})
        return {"user_id":user_id,"is_active":active}


@api.get("/profiles")
def profiles(_: Admin):
    with db() as conn:
        return rows(conn,"SELECT * FROM battery_profile WHERE is_active ORDER BY profile_code")


@api.get("/catalog")
def catalog(_: Admin):
    with db() as conn:
        return {"vehicles": rows(conn,"SELECT vehicle_id,display_name FROM vehicle WHERE status='ACTIVE' ORDER BY vehicle_id LIMIT 1000"),
                "batteries": rows(conn,"SELECT battery_id,profile_id,display_name FROM battery WHERE status='ACTIVE' ORDER BY battery_id LIMIT 1000")}


@api.get("/sources")
def sources(_: Admin, limit: PageLimit=100):
    with db() as conn:
        return rows(conn,"SELECT * FROM data_source ORDER BY source_code LIMIT %s",(limit,))


@api.get("/sources/{id}")
def source_get(id: UUID, _: Admin):
    with db() as conn:
        return exists(conn,"data_source","source_id",id)


@api.post("/sources",status_code=201)
def source_create(body: Mapping, actor: Mutator, request: Request):
    with db() as conn:
        validate_mutation(conn,actor)
        return create_source(conn,body,actor.user_id,request.state.request_id)


@api.patch("/sources/{id}")
def source_update(id: UUID, body: SourcePatch, actor: Mutator, request: Request):
    with db() as conn:
        validate_mutation(conn,actor)
        previous=exists(conn,"data_source","source_id",id)
        profile=source_profile(conn,body.mapping)
        if (profile["profile_id"],body.mapping.source_code,body.mapping.source_type) != (
                previous["profile_id"],previous["source_code"],previous["source_type"]):
            raise error(409,"SOURCE_IDENTITY_IMMUTABLE","Create a source to change its identity or profile")
        item=one(conn,"""UPDATE data_source SET source_name=%s,mapping_config=%s,status=%s,
             config_revision=config_revision+1,updated_at=clock_timestamp() WHERE source_id=%s AND config_revision=%s RETURNING *""",
                 (body.mapping.source_name,j(body.mapping.model_dump(mode="json")),body.status,id,body.expected_revision))
        if not item:
            raise error(409,"REVISION_CONFLICT","Reload the source before changing it")
        audit(conn,"PATCH_SOURCE","data_source",id,actor=actor.user_id,request=request.state.request_id,
              before={"revision":previous["config_revision"]},after={"revision":item["config_revision"]})
        return item


@api.post("/datasets/import",status_code=202,response_model=QueuedImport)
def dataset_import(actor: Mutator, request: Request, response: Response, file: Annotated[UploadFile, File()],
                   source_id: Annotated[UUID, Form()], dataset_name: Annotated[str, Form(min_length=1,max_length=200)],
                   version_tag: Annotated[str, Form(min_length=1,max_length=50)],
                   sheet: Annotated[str | None, Form(max_length=128)] = None, idempotency_key: Key=None):
    name = file.filename or ""
    suffix = Path(name).suffix.lower()
    if suffix not in {".csv",".xlsx",".parquet"}:
        raise error(415,"UNSUPPORTED_FORMAT","Use a CSV, XLSX or Parquet data file")
    with db() as conn:
        validate_mutation(conn,actor)
        source = exists(conn,"data_source","source_id",source_id)
        if source["mapping_config"]["reader"]["format"] != suffix[1:]:
            raise error(415,"FORMAT_MISMATCH","The file does not match the source reader")
    if file.size is not None and file.size>cfg.max_bytes:
        raise error(413,"UPLOAD_LIMIT","The file exceeds the upload limit")
    sha,ref=upload(file.file,suffix)
    with db() as conn:
        validate_mutation(conn,actor)
        result=enqueue_import(conn,source_id=source_id,dataset_name=dataset_name,version_tag=version_tag,filename=name,
                              sha=sha,raw_ref=ref,sheet=sheet,actor=actor.user_id,key=idempotency_key,request_id=request.state.request_id)
    response.headers["Location"]=result["status_url"]
    return result


@api.get("/datasets")
def datasets(_: Admin, limit: PageLimit=100):
    with db() as conn:
        return rows(conn,"SELECT * FROM dataset_version ORDER BY created_at DESC,dataset_version_id DESC LIMIT %s",(limit,))


@api.get("/datasets/{id}")
def dataset_get(id: UUID, _: Admin):
    with db() as conn:
        return exists(conn,"dataset_version","dataset_version_id",id)


@api.get("/datasets/{id}/quality-report",response_model=QualityView)
def dataset_report(id: UUID, _: Admin, issue_limit: Annotated[int,Query(ge=0,le=100)]=20):
    from itertools import islice
    with db() as conn:
        dataset=exists(conn,"dataset_version","dataset_version_id",id)
        report=quality(conn,id)
        if not report:
            raise error(404,"REPORT_PENDING","Validation report is not ready")
    path=asset(dataset["storage_uri"])/"issues.parquet"
    report["issues"]=[{k:r[k] for k in ("raw_locator","related_locator","code","field")}
                      for r in islice(batch_rows(path),issue_limit)] if path.is_file() else []
    return report


@api.post("/datasets/{id}/publish")
def dataset_publish(id: UUID, actor: Mutator, request: Request):
    with db() as conn:
        validate_mutation(conn,actor)
        return publish(conn,id,actor.user_id,request.state.request_id)


@api.get("/jobs/{id}",response_model=JobView)
def job_get(id: UUID, _: Admin):
    with db() as conn:
        return exists(conn,"background_job","job_id",id)


@api.get("/replay-runs")
def run_list(_: Admin, limit: PageLimit=50):
    with db() as conn:
        return rows(conn,"SELECT * FROM replay_run ORDER BY created_at DESC,run_id DESC LIMIT %s",(limit,))


@api.post("/replay-runs",status_code=202,response_model=QueuedReplay)
def run_create(body: Replay, actor: Mutator, request: Request, response: Response, idempotency_key: Key=None):
    with db() as conn:
        validate_mutation(conn,actor)
        result=enqueue_replay(conn,body.model_dump(),actor.user_id,idempotency_key,request.state.request_id)
    response.headers["Location"]=result["status_url"]
    return result


@api.get("/replay-runs/{id}")
def run_get(id: UUID, _: Admin):
    with db() as conn:
        run=exists(conn,"replay_run","run_id",id)
        return {**run,"counters":counters(conn,id)}


@api.post("/replay-runs/{id}/stop")
def run_stop(id: UUID, actor: Mutator, request: Request):
    with db() as conn:
        validate_mutation(conn,actor)
        updated=one(conn,"""UPDATE replay_run SET status='STOP_REQUESTED' WHERE run_id=%s AND status IN ('CREATED','RUNNING')
                         RETURNING *""",(id,))
        if updated:
            audit(conn,"STOP_REQUESTED","replay_run",id,actor=actor.user_id,request=request.state.request_id)
        return updated or exists(conn,"replay_run","run_id",id)


@app.get("/health/live")
def health_live():
    return {"status":"UP"}


@app.get("/health/ready")
def health_ready():
    try:
        with db() as conn:
            one(conn,"SELECT 1 FROM worker_health LIMIT 1")
        meta=AdminClient(kafka_config()).list_topics(cfg.topic,timeout=2)
        if not meta.topics[cfg.topic].partitions:
            raise RuntimeError("topic unavailable")
    except Exception as exc:
        raise error(503,"NOT_READY","Database or Kafka topic is unavailable") from exc
    return {"status":"READY"}


@api.get("/pipeline/status")
def pipeline_status(_: Admin):
    with db() as conn:
        workers=rows(conn, "SELECT *, updated_at>clock_timestamp()-interval '12 seconds' AS active FROM worker_health ORDER BY worker")
    kafka_status="READY"
    try:
        if not AdminClient(kafka_config()).list_topics(cfg.topic,timeout=2).topics[cfg.topic].partitions:
            kafka_status="UNAVAILABLE"
    except Exception:
        kafka_status="UNAVAILABLE"
    return {"database":"READY","kafka":kafka_status,"workers":workers}


@api.get("/pipeline/metrics")
def pipeline_metrics(_: Admin, run_id: UUID|None=None):
    with db() as conn:
        run = counters(conn,run_id) if run_id else one(conn, """
             SELECT (SELECT count(*) FROM broker_ack) AS broker_ack,(SELECT count(*) FROM event_registry) AS registered,
             count(*) FILTER(WHERE outcome='PROCESSED') AS processed, count(*) FILTER(WHERE outcome='FAILED') AS failed,
             count(*) FILTER(WHERE outcome='QUARANTINED') AS quarantined, count(*) FILTER(WHERE outcome='DUPLICATE') AS duplicates,
             count(*) FILTER(WHERE outcome='CONFLICT') AS conflicts FROM broker_observation""")
        return {"run":run,"outbox":rows(conn, "SELECT status,count(*) AS total FROM delivery_outbox GROUP BY status ORDER BY status")}


@api.get("/quarantine")
def quarantine_list(_: Admin,run_id: UUID|None=None,reason: str|None=None,start: Since=None,end: Before=None,limit: PageLimit=100):
    start,end=range_of(start,end)
    clauses,args=where_equal(("COALESCE(run_id,(details->>'run_id')::uuid)","error_code"),(run_id,reason))
    for op,val in ((">=",start),("<",end)):
        if val:
            clauses.append(f"created_at{op}%s")
            args.append(val)
    with db() as conn:
        return rows(conn,f"""SELECT quarantine_id,run_id,event_id,kafka_topic,kafka_partition,kafka_offset,
                             error_code,reason,stage,status,details,created_at,resolved_at FROM quarantine_record
                             WHERE {' AND '.join(clauses) if clauses else 'true'}
                             ORDER BY created_at DESC,quarantine_id DESC LIMIT %s""",[*args,limit])


@api.get("/quarantine/{id}")
def quarantine_item(id: UUID,_: Admin):
    with db() as conn:
        return exists(conn,"quarantine_record","quarantine_id",id)


def versions(table,profile_id,limit):
    with db() as conn:
        return rows(conn,f"SELECT * FROM {table} WHERE (%s::uuid IS NULL OR profile_id=%s) ORDER BY created_at DESC LIMIT %s",
                    (profile_id,profile_id,limit))


@api.get("/model-versions")
def models(_: Admin, profile_id: UUID|None=None,limit: PageLimit=100):
    return versions("model_version",profile_id,limit)


@api.get("/policy-versions")
def policies(_: Admin, profile_id: UUID|None=None,limit: PageLimit=100):
    return versions("policy_version",profile_id,limit)


@api.get("/model-bindings/{profile_id}")
def binding_get(profile_id: UUID,_: Admin):
    with db() as conn:
        return exists(conn,"runtime_binding","profile_id",profile_id)


@api.post("/model-bindings/{profile_id}/{action}")
@api.post("/policy-bindings/{profile_id}/{action}")
def binding_update(profile_id: UUID,action: Literal["activate","rollback","restore"],body: BindingChange,actor: Mutator,request: Request):
    policy_path="/policy-bindings/" in request.url.path
    if policy_path != (action=="restore") or (policy_path and not body.policy_version_id) or (not policy_path and not body.model_version_id):
        raise error(422,"INVALID_BINDING_CHANGE","Specify the target version for this binding action")
    with db() as conn:
        validate_mutation(conn,actor)
        old=one(conn,"SELECT * FROM runtime_binding WHERE profile_id=%s",(profile_id,)) or {}
        model=body.model_version_id or old.get("model_version_id")
        policy=body.policy_version_id or old.get("policy_version_id")
        if not model or not policy:
            raise error(422,"VERSIONS_REQUIRED","Initial binding requires model and policy versions")
        try:
            updated=one(conn,"SELECT * FROM set_runtime_binding(%s,%s,%s,%s,%s)",
                        (profile_id,model,policy,body.expected_revision,actor.user_id))
        except psycopg.errors.SerializationFailure as exc:
            raise error(409,"REVISION_CONFLICT","Reload the binding before changing it") from exc
        audit(conn,action.upper()+"_BINDING","runtime_binding",profile_id,actor=actor.user_id,
              request=request.state.request_id,after={"revision":updated["revision"]})
        return updated


@api.get("/telemetry",response_model=TelemetryPage)
@api.get("/predictions",response_model=PredictionPage)
def results(request: Request,_: Admin,vehicle_id: str|None=None,battery_id: str|None=None,run_id: UUID|None=None,
            model_version_id: UUID|None=None,policy_version_id: UUID|None=None,start: Since=None,end: Before=None,
            include_replay: bool=False,limit: PageLimit=100,cursor: str|None=None):
    start,end=range_of(start,end)
    kind=request.url.path.rsplit("/",1)[-1]
    with db() as conn:
        return query_results(conn,kind,vehicle=vehicle_id,battery=battery_id,run_id=run_id,
                             version=model_version_id,policy=policy_version_id,start=start,end=end,
                             include_replay=include_replay,limit=limit,cursor=cursor)


@api.get("/predictions/{id}")
def prediction_item(id: UUID,_: Admin):
    with db() as conn:
        return exists(conn,"prediction","prediction_id",id)


@api.get("/predictions/{id}/evidence")
def prediction_evidence(id: UUID,_: Admin):
    with db() as conn:
        p=exists(conn,"prediction","prediction_id",id)
        e=one(conn,"SELECT * FROM event_registry WHERE run_id=%s AND event_id=%s",(p["run_id"],p["event_id"]))
        r=exists(conn,"replay_run","run_id",p["run_id"])
        t=one(conn,"SELECT * FROM telemetry WHERE event_time=%s AND run_id=%s AND event_id=%s",
              (e["event_time"],p["run_id"],p["event_id"]))
        return {"prediction":p,"telemetry":t,"event":e,"dataset_version_id":r["dataset_version_id"],
                "model_version_id":r["model_version_id"],"policy_version_id":r["policy_version_id"],
                "source_sample_id":e["raw_payload"].get("source_sample_id"),"raw_locator":e["raw_payload"].get("raw_locator")}


@api.get("/alerts")
def alerts(_: Admin,vehicle_id: str|None=None,battery_id: str|None=None,run_id: UUID|None=None,
           policy_version_id: UUID|None=None,start: Since=None,end: Before=None,limit: PageLimit=100,include_replay: bool=False):
    start,end=range_of(start,end)
    clauses,params=where_equal(("a.vehicle_id","a.battery_id","a.run_id","a.policy_version_id"),
                              (vehicle_id,battery_id,run_id,policy_version_id))
    for op,val in ((">=",start),("<",end)):
        if val:
            clauses.append(f"a.opened_at{op}%s")
            params.append(val)
    if not include_replay:
        clauses.append("d.payload->>'is_replay'='false'")
    with db() as conn:
        return rows(conn,f"""SELECT a.*,r.model_version_id,r.config_snapshot->>'source_type' AS source_type,
                     d.status AS delivery_status,d.receipt_reference FROM alert a JOIN replay_run r USING(run_id)
                     LEFT JOIN delivery_outbox d USING(alert_id) WHERE {' AND '.join(clauses) if clauses else 'true'}
                     ORDER BY a.opened_at DESC,a.alert_id DESC LIMIT %s""",[*params,limit])


@api.get("/alerts/{id}")
def alert_get(id: UUID,_: Admin):
    with db() as conn:
        a=exists(conn,"alert","alert_id",id)
        return {**a,"evidence":rows(conn,"SELECT * FROM alert_evidence WHERE alert_id=%s ORDER BY linked_at,prediction_id",(id,))}


@api.get("/alerts/{id}/deliveries")
def deliveries(id: UUID,_: Admin):
    with db() as conn:
        exists(conn,"alert","alert_id",id)
        records=rows(conn,"SELECT * FROM delivery_outbox WHERE alert_id=%s ORDER BY created_at,delivery_id",(id,))
        for entry in records:
            entry["attempts"]=rows(conn,"SELECT * FROM delivery_attempt WHERE delivery_id=%s ORDER BY attempt_no",
                                   (entry["delivery_id"],))
        return records


@api.get("/internal/battery-assessments",response_model=AssessmentPage,
         responses={200:{"content":{"application/json":{"example":{"items":[],"next_cursor":None,"data_status":"MISSING",
                    "as_of":"2026-12-03T02:01:00Z"}}}}})
def fleet_assessments(request: Request,vehicle_id: Vehicle,battery_id: str|None=None,start: Since=None,end: Before=None,
                      limit: PageLimit=100,cursor: str|None=None,include_replay: bool=False):
    service=service_identity(request)
    if (vehicle_id not in service["vehicle_ids"] or
        (battery_id and service["battery_ids"] is not None and battery_id not in service["battery_ids"]) or
        (include_replay and not service["allow_replay"])):
        raise error(403,"OUT_OF_SCOPE","Service identity does not have access to this vehicle, battery or replay data")
    start,end=range_of(start,end,default_recent=True)
    with db() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return assessments(conn,vehicle=vehicle_id,battery=battery_id,allowed_batteries=service["battery_ids"],
                           start=start,end=end,include_replay=include_replay,limit=limit,cursor=cursor)


@api.get("/admin/battery-assessments",response_model=AssessmentPage)
def admin_assessments(_: Admin,vehicle_id: Vehicle,battery_id: str|None=None,start: Since=None,end: Before=None,
                      limit: PageLimit=100,cursor: str|None=None,include_replay: bool=False):
    start,end=range_of(start,end,default_recent=True)
    with db() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return assessments(conn,vehicle=vehicle_id,battery=battery_id,allowed_batteries=None,start=start,end=end,
                           include_replay=include_replay,limit=limit,cursor=cursor)


api.include_router(fleet_router, prefix="/fleet")
app.include_router(api)
build_openapi = app.openapi


def openapi_with_security():
    spec = build_openapi()
    schemes = spec.setdefault("components", {}).setdefault("securitySchemes", {})
    schemes["QtvSession"] = {"type":"apiKey","in":"cookie","name":COOKIE,
                             "description":"Server-side session issued by POST /api/v1/auth/login. Battery Admin and Fleet Manager endpoints require their respective roles."}
    schemes["FleetService"] = {"type":"http","scheme":"bearer",
                               "description":"Service token with explicit vehicle, battery and replay scope."}
    for path,methods in spec["paths"].items():
        if not path.startswith("/api/v1/") or path=="/api/v1/auth/login":
            continue
        security = "FleetService" if path.startswith("/api/v1/internal/") else "QtvSession"
        for method, operation in methods.items():
            operation["security"] = [{security:[]}]
            if security=="QtvSession" and method in {"post","patch","put","delete"}:
                parameters=operation.setdefault("parameters",[])
                if not any(p.get("name")=="X-CSRF-Token" for p in parameters):
                    parameters.append({"name":"X-CSRF-Token","in":"header","required":True,
                                       "schema":{"type":"string"},"description":"Token returned by /auth/me or /auth/login."})
    return spec


app.openapi = openapi_with_security
frontend = ROOT / "FRONTEND/dist"
if frontend.is_dir():
    app.mount("/",StaticFiles(directory=frontend,html=True),name="fleet-ui")
else:
    @app.get("/",include_in_schema=False)
    def home():
        return RedirectResponse("/docs")

