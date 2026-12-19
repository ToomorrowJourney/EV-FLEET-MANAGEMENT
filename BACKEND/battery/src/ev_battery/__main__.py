import argparse
import getpass
import json
import logging
from pathlib import Path
import sys
from uuid import UUID

from .config import INPUT,ROOT,canonical,setting,write_json


def parser():
    root=argparse.ArgumentParser(prog="python -m ev_battery")
    command=root.add_subparsers(dest="module",required=True)
    db=command.add_parser("db").add_subparsers(dest="action",required=True)
    migrate=db.add_parser("migrate")
    migrate.add_argument("--timescale",action="store_true")
    migrate.add_argument("--grant-runtime",action="store_true")
    db.add_parser("topics")
    for name in ("bootstrap-admin","seed-demo"):
        task=db.add_parser(name)
        task.add_argument("--username",default="dacn-admin")
        if name=="seed-demo":
            task.add_argument("--vehicles",type=int,default=3)
    service=db.add_parser("service")
    service.add_argument("--name",required=True)
    service.add_argument("--vehicles",nargs="+",required=True)
    service.add_argument("--batteries",nargs="+")
    service.add_argument("--allow-replay",action="store_true")
    policy=db.add_parser("register-policy")
    policy.add_argument("--config",type=Path,required=True)
    policy.add_argument("--username",default="dacn-admin")
    fleet=command.add_parser("fleet").add_subparsers(dest="action",required=True)
    fleet_seed=fleet.add_parser("seed-demo")
    fleet_seed.add_argument("--manager",default="fleet-demo-manager")
    data=command.add_parser("data").add_subparsers(dest="action",required=True)
    inv=data.add_parser("inventory")
    inv.add_argument("--input-dir",type=Path,default=INPUT)
    inv.add_argument("--output",type=Path,default=ROOT/".battery-workspace/file_inventory.csv")
    validate=data.add_parser("validate")
    validate.add_argument("--source-config",type=Path,required=True)
    validate.add_argument("--file",type=Path,default=INPUT/"task_1_2_normal.csv")
    validate.add_argument("--output",type=Path,required=True)
    gen=data.add_parser("generate")
    gen.add_argument("--config",type=Path,required=True)
    gen.add_argument("--vehicles",type=int)
    gen.add_argument("--seed",type=int)
    gen.add_argument("--output",type=Path)
    gen.add_argument("--python",type=Path)
    ml=command.add_parser("ml").add_subparsers(dest="action",required=True)
    train=ml.add_parser("train")
    train.add_argument("--config",type=Path,required=True)
    train.add_argument("--input-dir",type=Path)
    train.add_argument("--output",type=Path)
    reg=ml.add_parser("register")
    reg.add_argument("--bundle",type=Path,required=True)
    reg.add_argument("--version",required=True)
    reg.add_argument("--username",default="dacn-admin")
    worker=command.add_parser("worker")
    worker.add_argument("action",choices=("jobs","import","replay","consumer","outbox"))
    worker.add_argument("--name")
    analytic=command.add_parser("analytics").add_subparsers(dest="action",required=True)
    export=analytic.add_parser("export")
    export.add_argument("--run-id",type=UUID,required=True)
    export.add_argument("--output",type=Path)
    export.add_argument("--report",type=Path)
    load=analytic.add_parser("load")
    load.add_argument("--snapshot",type=Path,required=True)
    load.add_argument("--database",type=Path,required=True)
    check=analytic.add_parser("reconcile")
    check.add_argument("--snapshot",type=Path,required=True)
    api=command.add_parser("openapi")
    api.add_argument("--output",type=Path,required=True)
    bench=command.add_parser("benchmark")
    bench.add_argument("--vehicles",type=int,required=True)
    bench.add_argument("--hz",type=float,required=True)
    bench.add_argument("--duration-s",type=int,required=True)
    bench.add_argument("--drain-s",type=int,default=120)
    bench.add_argument("--invalid-every",type=int,default=0)
    bench.add_argument("--username",default="dacn-admin")
    bench.add_argument("--input",type=Path)
    bench.add_argument("--output",type=Path)
    return root


def db_action(args):
    from .admin_cli import actor_id,create_operator,policy_register,provision_service,seed_demo
    from .db import db,migrate
    from .workers.broker import ensure_topic

    if args.action=="migrate":
        return migrate(timescale=args.timescale or setting("TIMESCALE").lower()=="true",grant=args.grant_runtime)
    if args.action=="topics":
        return {"partitions":sorted(ensure_topic())}
    if args.action=="bootstrap-admin":
        user=create_operator(args.username,setting("ADMIN_PASSWORD") or getpass.getpass("Administrator password: "))
        return {"user_id":user}
    if args.action=="seed-demo":
        return seed_demo(args.username,args.vehicles)
    if args.action=="service":
        provision_service(args.name,setting("SERVICE_TOKEN") or getpass.getpass("Service bearer token: "),
                          args.vehicles,args.batteries,args.allow_replay)
        return {"name":args.name}
    with db() as conn:
        return policy_register(conn,args.config,actor_id(conn,args.username))


def data_action(args):
    from .data.inventory import inventory
    from .data.normalize import load_mapping,normalize
    from .simulation import generate

    if args.action=="inventory":
        return {"entries":inventory(args.input_dir,args.output),"output":args.output.resolve()}
    if args.action=="generate":
        return {"output":generate(args.config,vehicles=args.vehicles,seed=args.seed,output=args.output,python=args.python)}
    if (args.output/"manifest.json").exists():
        raise ValueError("Choose a new directory for normalization")
    report=normalize(args.file,args.output,load_mapping(args.source_config))
    return {"status":"PASS" if report["passed"] else "FAIL","quality_report":report}


def ml_action(args):
    from .admin_cli import register_bundle
    from ev_battery_ml.train import TrainingBlocked,train

    if args.action=="register":
        record=register_bundle(args.bundle,args.version,args.username)
        return {"model_version_id":record["model_version_id"],"artifact_sha256":record["artifact_sha256"],"status":record["status"]}
    try:
        record=train(args.config,output=args.output,input_dir=args.input_dir)
    except TrainingBlocked as exc:
        return {"status":"BLOCKED","reason":str(exc)}
    return {"status":"PASS","counts":record["counts"],"files":record["files"]}


def warehouse_action(args):
    from .analytics import export,open_catalog,reconcile

    if args.action=="reconcile":
        return reconcile(args.snapshot)
    if args.action=="load":
        connection,manifest=open_catalog(args.snapshot,args.database)
        connection.close()
        return {"database":args.database,"snapshot_id":manifest["snapshot_id"]}
    path=export(args.run_id,destination=args.output)
    report=reconcile(path)
    if args.report:
        args.report.parent.mkdir(parents=True,exist_ok=True)
        write_json(args.report,report)
    return {"snapshot":path,**report}


def worker_action(args):
    from .workers.consumer import work_consumer
    from .workers.jobs import work_jobs
    from .workers.outbox import work_outbox

    if args.action=="consumer":
        from socket import gethostname
        work_consumer(args.name or "consumer-"+gethostname())
    elif args.action=="outbox":
        work_outbox()
    else:
        work_jobs(None if args.action=="jobs" else args.action.upper())


def main():
    args=parser().parse_args()
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s %(message)s")
    actions={"db":db_action,"data":data_action,"ml":ml_action,"analytics":warehouse_action,"worker":worker_action}
    try:
        if args.module in actions:
            result=actions[args.module](args)
        elif args.module=="fleet":
            from .fleet.demo import seed_demo as seed_fleet
            result=seed_fleet(args.manager)
        elif args.module=="openapi":
            from .api import app
            from .mock_fleet import app as fleet
            args.output.parent.mkdir(parents=True,exist_ok=True)
            for application,path in ((app,args.output),(fleet,args.output.with_name("fleet-mock.json"))):
                path.write_text(json.dumps(application.openapi(),ensure_ascii=False,indent=2)+"\n",encoding="utf8")
            result={"openapi":args.output}
        else:
            from .benchmark import benchmark
            output=args.output or ROOT/f".battery-workspace/benchmark-{args.vehicles}.json"
            result=benchmark(args.vehicles,args.hz,args.duration_s,output,username=args.username,original=args.input,
                             drain_s=args.drain_s,invalid_every=args.invalid_every)
    except (ValueError,OSError,RuntimeError) as exc:
        print(canonical({"status":"ERROR","message":str(exc)}),file=sys.stderr)
        return 1
    if result is not None:
        print(canonical(result))
        return 2 if isinstance(result,dict) and result.get("status") in ("FAIL","BLOCKED") else 0
    return 0


if __name__=="__main__":
    raise SystemExit(main())

