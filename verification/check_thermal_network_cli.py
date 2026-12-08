"""Actual engine CLI, archived digests and grid-to-heat-to-network workflow."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import runpy
import subprocess
import tempfile
from platform_paths import physical_ai

REPO=Path(__file__).resolve().parents[1]

def job(engine,cwd,backend,option,payload,device):
    result=subprocess.run([str(engine),"physical-ai",backend,"--device",device,option,json.dumps(payload)],
                          cwd=cwd,text=True,capture_output=True,check=True,timeout=60)
    receipt=cwd/json.loads(result.stdout.splitlines()[-1])["artifact"]
    data=json.loads(receipt.read_text())
    assert data["backend"]==backend and data["device"]==device
    for filename,expected in data["sha256"].items():
        with (receipt.parent/filename).open("rb") as stream:
            assert hashlib.file_digest(stream,"sha256").hexdigest()==expected
    return receipt.parent,data

def main():
    p=argparse.ArgumentParser();p.add_argument("engine",type=Path);p.add_argument("platform",type=Path)
    p.add_argument("--cuda",action="store_true");a=p.parse_args()
    engine=a.engine.resolve();adapter=runpy.run_path(str(a.platform.resolve()/"panai_result_transfer.py"))
    thermal=json.loads(physical_ai("thermal-network-example.json").read_text())
    heater={"schemaVersion":1,"heaterId":"building-heater","stepSeconds":60,
            "thermalEfficiency":.9,"ratedElectricalW":200.,"maximumDeliveryK":320.,
            "availableAuxiliaryW":[100.]*4,"heatShortfall":{
                "schema":"panai.thermal-shortfall.v1","bufferId":"buffer",
                "startAt":"2026-12-07T00:00:00Z","durationSeconds":240,
                "unservedDemandJ":24000.,"segments":[[60.,100.,0.,0.,300.]]*4}}
    with tempfile.TemporaryDirectory(dir=engine.parent) as tmp:
        cwd=Path(tmp)
        path,_=job(engine,cwd,"auxiliary-heat","--auxiliary-heat-json",heater,"cpu")
        heat=json.loads((path/"auxiliary-heat-result.json").read_text())
        if a.cuda:
            gpu,_=job(engine,cwd,"auxiliary-heat","--auxiliary-heat-json",heater,"cuda:0")
            assert json.loads((gpu/"auxiliary-heat-result.json").read_text())==heat
        thermal,transfer=adapter["auxiliary_heat_to_network"](heat,thermal,{"heaterId":"building-heater","nodeId":"buffer"})
        path,receipt=job(engine,cwd,"thermal-network","--thermal-network-json",thermal,"cpu")
        result=json.loads((path/"thermal-network-result.json").read_text())
        assert result["physicalState"]["clock"]["elapsedSeconds"]==240
        assert math.isclose(math.fsum(w["storageDeltaJ"] for w in result["windows"]),transfer["transferredHeatJ"],abs_tol=1e-4)
        print(json.dumps({"engineCliVerified":True,"explicitCudaVerified":a.cuda,
                          "transferredHeatJ":transfer["transferredHeatJ"],"receiptFiles":len(receipt["sha256"])}))
if __name__=="__main__":main()
