from pathlib import Path
from datetime import datetime
import json

from openpyxl import Workbook
import pandas as pd
import pytest

from ev_battery.config import SERVICE,file_sha
from ev_battery.data.normalize import batch_rows,load_mapping,normalize
from ev_battery_ml.runtime import FEATURE_SCHEMA,IFDAdapter
from ev_battery_ml.train import TrainingBlocked,group_split
from ev_battery.queries import decode_cursor,encode_cursor,range_of
from ev_battery.workers.consumer import feature_error


def test_data02_utc_duplicate_and_scope(tmp_path):
    source=tmp_path/"input.csv"
    source.write_text("ts,series,id,v,t,soc\n"
                      "2026-12-03T12:00:00+07:00,a,x,3280,298.15,88\n"
                      "2026-12-03T05:00:00Z,a,x,3280,298.15,88\n"
                      "2026-12-03T05:00:00Z,a,x,3270,298.15,88\n"
                      "2026-12-03T05:00:00Z,b,x,3280,298.15,88\n"
                      "2026-12-03T05:01:00,b,y,NaN,298.15,88\n"
                      "2026-12-03T05:01:30Z,b,bad,NaN,298.15,88\n"
                      "2026-12-03T05:02:00Z,b,z,2700,328.15,50\n",encoding="utf8")
    mapping=load_mapping(SERVICE/"configs/sources/demo_fixture.yaml")
    mapping.time.column="ts"
    mapping.time.kind="iso8601"
    mapping.time.series_keys=["series"]
    mapping.columns={"voltage_v":"v","temperature_c":"t","soc_fraction":"soc","sample_id":"id"}
    mapping.units={"voltage_v":"mV","temperature_c":"K","soc_fraction":"percent"}
    out=tmp_path/"silver"
    report=normalize(source,out,mapping,rules={"operating_ranges":{"temperature_c":[5,45]}})
    assert (report["total_rows"],report["valid_rows"],report["invalid_rows"],report["duplicate_rows"])==(7,4,3,1)
    assert report["codes"]["DUPLICATE_CONFLICT"]==report["codes"]["INVALID_TIMESTAMP"]==1
    valid=list(batch_rows(out/"samples.parquet"))
    assert len(valid)==3 and valid[0]["soc_fraction"]==.88 and valid[0]["event_time"].hour==5
    assert valid[0]["source_sample_id"]!=valid[1]["source_sample_id"]
    assert valid[2]["temperature_c"]==pytest.approx(55)
    assert "OUTSIDE_OPERATING_RANGE_TEMPERATURE_C" in json.loads(valid[2]["quality_flags"])["warnings"]


def test_data01_csv_xlsx_semantic_equivalence_on_fixture(tmp_path):
    raw=SERVICE/"tests/fixtures/demo_cell.csv"
    frame=pd.read_csv(raw)
    book=Workbook()
    ws=book.active
    ws.title="CELL"
    ws.append(list(frame.columns))
    for row in frame.itertuples(index=False,name=None):
        ws.append(row)
    target=tmp_path/"formatted.xlsx"
    book.save(target)
    csv=load_mapping(SERVICE/"configs/sources/demo_fixture.yaml")
    xlsx=csv.model_copy(deep=True)
    xlsx.reader.format="xlsx"
    xlsx.reader.sheet="CELL"
    first=normalize(raw,tmp_path/"csv",csv)
    second=normalize(target,tmp_path/"xlsx",xlsx)
    assert first["logical_sha256"]==second["logical_sha256"]
    assert file_sha(raw)!=file_sha(target)


def test_ml01_normal_only_and_group_leakage():
    frame=pd.DataFrame({"vehicle_id":["a","b","c","a","b","c"],
                        "trace_family_id":["x","x","z","x","x","z"],"y":[0,0,0,1,1,1]})
    with pytest.raises(TrainingBlocked,match="both labels"):
        group_split(frame[:3],42,.20,.20)
    with pytest.raises(TrainingBlocked,match="baseline family"):
        group_split(frame,42,.20,.20)
    frame.trace_family_id=["a","b","c","a","b","c"]
    result=group_split(frame,42,.20,.20)
    assert set(result)=={"train","validation","test"} and result.groupby(frame.vehicle_id).nunique().max()==1


def test_fixture_inference_and_dq_boundary():
    model=IFDAdapter({"kind":"fixture","min_voltage":2.9,"max_temperature":38})
    assert model.predict(3.3,25)[0]=="NORMAL"
    assert model.predict(3.3,39)[0]=="ANOMALOUS"
    assert model.predict(2.8,25)[0]=="ANOMALOUS"
    with pytest.raises(ValueError):
        model.predict(float("nan"),25)
    assert feature_error({"voltage_v":3.3,"temperature_c":None})==("MISSING_FEATURE","temperature_c")
    assert feature_error({"voltage_v":True})==("INVALID_VALUE","voltage_v")
    assert feature_error({"voltage_v":3.08,"temperature_c":55,"soc_fraction":None,"current_a":None}) is None
    assert [x["name"] for x in FEATURE_SCHEMA]==["voltage_v","temperature_c"]


def test_ml02_registry_rejects_incompatible_profile_and_checksum(tmp_path,monkeypatch):
    from types import SimpleNamespace
    from ev_battery.config import write_json
    from ev_battery_ml import runtime
    target=tmp_path/"fixture.json"
    monkeypatch.setattr(runtime,"asset",lambda _:target)
    monkeypatch.setattr(runtime,"cfg",SimpleNamespace(is_demo=True))
    manifest={"kind":"fixture","profile_code":"CELL","features":runtime.FEATURE_SCHEMA,"label_mapping":runtime.LABEL_MAPPING,
              "min_voltage":2.9,"max_temperature":38}
    write_json(target,manifest)
    record={"feature_schema":runtime.FEATURE_SCHEMA,"label_mapping":runtime.LABEL_MAPPING,
            "artifact_uri":"models/test-"+tmp_path.name+"/fixture.json","artifact_sha256":file_sha(target),
            "training_manifest":manifest}
    assert runtime.load_model(record).predict(3.3,25)[0]=="NORMAL"
    with pytest.raises(ValueError,match="modified"):
        runtime.load_model({**record,"artifact_sha256":"0"*64})
    with pytest.raises(ValueError,match="profile"):
        runtime.load_model({**record,"training_manifest":{**manifest,"profile_code":"PACK"}})


def test_window_and_cursor():
    from fastapi import HTTPException
    from uuid import uuid4
    dt=datetime.fromisoformat("2026-12-03T16:00:00+07:00")
    key=uuid4()
    stamp,ident=decode_cursor(encode_cursor(dt,key),uuid=True)
    assert stamp.hour==9 and ident==key
    with pytest.raises(HTTPException):
        decode_cursor("not-a-valid-cursor")
    with pytest.raises(HTTPException):
        range_of(dt,dt)

