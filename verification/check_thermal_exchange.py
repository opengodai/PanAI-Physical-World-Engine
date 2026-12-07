"""Independent numerical and end-to-end reference for native building-heat exchange."""
import argparse
import ctypes
from decimal import Decimal, localcontext
import json
import math
import os
from pathlib import Path
import random
import runpy
import statistics
import tempfile
import time


def reference(row):
    """Independent high-precision analytic crossing and integral, no bisection."""
    with localcontext() as ctx:
        ctx.prec = 60
        t, initial, slope, decay, cap = map(lambda v: Decimal(str(v)), row)
        def watts(x):
            return initial+slope*((1-(-decay*x).exp())/decay if decay else x)
        def integral(x):
            kernel = (x-(1-(-decay*x).exp())/decay)/decay if decay else x*x/2
            return initial*x+slope*kernel
        end = watts(t)
        if cap == 0:
            return 0.
        if min(initial, end) >= cap:
            return float(cap*t)
        if max(initial, end) <= cap:
            return float(max(Decimal(0), integral(t)))
        crossing = -(1-decay*(cap-initial)/slope).ln()/decay if decay else (cap-initial)/slope
        value = (integral(crossing)+cap*(t-crossing) if slope>0
                 else cap*crossing+integral(t)-integral(crossing))
        return float(value)


def close(actual, expected):
    if not math.isclose(actual, expected, rel_tol=1e-8, abs_tol=2e-6):
        raise AssertionError((actual, expected))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_dir", type=Path)
    parser.add_argument("--cuda", action="store_true")
    parser.add_argument("--platform-dir", type=Path)
    parser.add_argument("--benchmark", type=Path)
    args = parser.parse_args()
    directory = args.module_dir.resolve()
    platform_directory = args.platform_dir.resolve() if args.platform_dir else None
    worker = runpy.run_path(str(directory/"physical_ai_auxiliary_heat.py"))
    bridge = runpy.run_path(str(directory/"physical_ai_thermal_exchange_native.py"))
    Deficit, run_job = worker["Deficit"], worker["run_job"]
    native = bridge["native_integrals"]
    rng = random.Random(20261207)
    cases = []
    for i in range(128):
        duration = rng.uniform(.1, 120.)
        initial, end = rng.uniform(10, 1000), rng.uniform(10, 1000)
        decay = (0., 1e-12, 1e-5, .003, .1)[i%5]
        slope = (end-initial)/worker["delta_kernel"](duration, decay)
        cap = (0., min(initial,end)*.5, (initial+end)/2, max(initial,end)*1.2)[i%4]
        cases.append((duration, initial, slope, decay, cap))
    windows = [[Deficit(*case[:4],300.)] for case in cases]
    caps = [case[4] for case in cases]
    expected = [reference(case) for case in cases]
    serial = native(windows,caps,mode="cpu",workers=1)
    parallel = native(windows,caps,mode="cpu",workers=4)
    errors = {"cpuMaxAbsJ": max(abs(a-b) for a,b in zip(serial,expected,strict=True))}
    def worst(values):
        i = max(range(len(cases)), key=lambda n: abs(values[n]-expected[n]))
        return {"index":i,"segmentSI":list(cases[i]),"referenceJ":expected[i],
                "actualJ":values[i],"absoluteErrorJ":abs(values[i]-expected[i])}
    errors["cpuWorstSample"] = worst(serial)
    for a,b,c in zip(serial,parallel,expected,strict=True):
        close(a,c)
        assert a == b
    if args.cuda:
        gpu = native(windows,caps,mode="cuda",workers=1)
        errors["cudaMaxAbsJ"] = max(abs(a-b) for a,b in zip(gpu,expected,strict=True))
        errors["cudaWorstSample"] = worst(gpu)
        for a,b in zip(gpu,expected,strict=True):
            close(a,b)

    # Invalid native inputs must fail before output mutation.
    library = ctypes.CDLL(str(directory/"libpanai-thermal-exchange.so"))
    Segment = bridge["Segment"]
    fn = library.panai_thermal_exchange_cpu
    fn.argtypes = [ctypes.POINTER(Segment),ctypes.c_size_t,
                   ctypes.POINTER(ctypes.c_double),ctypes.c_uint]
    fn.restype = ctypes.c_int
    for data in (Segment(-1,10,1,0,5),Segment(1,float("nan"),0,0,5),Segment(1,10,0,0,-5)):
        output = ctypes.c_double(-123.)
        assert fn(ctypes.byref(data),1,ctypes.byref(output),1) != 0 and output.value == -123.

    # Existing thermal-shortfall -> electrical offer -> heat delivery contract.
    rows = [[3.75,50. if i%2==0 else 125.,20. if i%2==0 else -20.,.001,300.]
            for i in range(4096)]
    energy = math.fsum(Deficit(*r).joules(r[0]) for r in rows)
    job = {"schemaVersion":1,"heaterId":"building-heater","stepSeconds":60,
           "thermalEfficiency":.9,"ratedElectricalW":200.,"maximumDeliveryK":320.,
           "availableAuxiliaryW":[100.]*256,
           "heatShortfall":{"schema":"panai.thermal-shortfall.v1","bufferId":"building-buffer",
                            "startAt":"2026-12-07T00:00:00Z","durationSeconds":15360,
                            "unservedDemandJ":energy,"segments":rows}}
    old = Path.cwd()
    original_mode = os.environ.get("PANAI_THERMAL_EXCHANGE_MODE")
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp)
            p = Path("job.json")
            coupled_adapter_checks = 0
            if platform_directory:
                adapter = runpy.run_path(str(platform_directory/"panai_result_transfer.py"))
                rated = {k:v for k,v in job.items() if k!="availableAuxiliaryW"}
                p.write_text(json.dumps(rated))
                os.environ["PANAI_THERMAL_EXCHANGE_MODE"]="cpu"
                run_job("auxiliary-heat","cpu",p)
                reservation = json.loads(Path("auxiliary-heat-reservation.json").read_text())
                supply = {"schema":"panai.auxiliary-heat-grid-supply.v1","gridId":"building-grid",
                          "heaterId":job["heaterId"],"busId":"building-bus",
                          "startAt":job["heatShortfall"]["startAt"],"stepSeconds":60,
                          "requestedW":[r[2] for r in reservation["intervals"]],
                          "availableW":[100.]*256}
                transfer = adapter["grid_supply_to_auxiliary_heat"]
                job, _ = transfer(supply,rated,{})
                for bad in ({**supply,"heaterId":"other-heater"},
                            {**supply,"startAt":"2026-12-07T01:00:00Z"},
                            {**supply,"availableW":[1e9]*256}):
                    try:
                        transfer(bad,rated,{})
                    except ValueError:
                        coupled_adapter_checks += 1
                    else:
                        raise AssertionError("Invalid electrical-to-thermal interface accepted")
            p.write_text(json.dumps(job))
            results,timings = {},{}
            for mode in (["python","cpu","cuda"] if args.cuda else ["python","cpu"]):
                os.environ["PANAI_THERMAL_EXCHANGE_MODE"] = "auto" if mode=="cuda" else mode
                device="cuda:0" if mode=="cuda" else "cpu"
                run_job("auxiliary-heat",device,p)
                elapsed = []
                for _ in range(7):
                    tick = time.perf_counter()
                    run_job("auxiliary-heat",device,p)
                    elapsed.append(time.perf_counter()-tick)
                results[mode] = json.loads(Path("auxiliary-heat-result.json").read_text())
                timings[mode] = {"runsS":elapsed,"medianS":statistics.median(elapsed)}
            max_delta = 0.
            for a,b in zip(results["python"]["windows"],results["cpu"]["windows"],strict=True):
                assert a.keys()==b.keys()
                for key in a:
                    close(a[key],b[key])
                    max_delta=max(max_delta,abs(a[key]-b[key]))
                close(b["unservedBeforeJ"],b["auxiliaryHeatJ"]+b["unservedAfterJ"])
                close(b["consumedElectricalJ"],b["auxiliaryHeatJ"]+b["conversionLossJ"])
            gpu_delta = None
            if args.cuda:
                gpu_delta=0.
                for a,b in zip(results["python"]["windows"],results["cuda"]["windows"],strict=True):
                    assert a.keys()==b.keys()
                    for key in a:
                        close(a[key],b[key])
                        gpu_delta=max(gpu_delta,abs(a[key]-b[key]))
                os.environ["PANAI_THERMAL_EXCHANGE_MODE"]="python"
                try:
                    run_job("auxiliary-heat","cuda:0",p)
                except ValueError:
                    pass
                else:
                    raise AssertionError("Explicit CUDA silently fell back")
            # Measure the same batch, including language bridge and GPU transfers.
            _,_,groups = worker["windowed_deficit"](job["heatShortfall"],60)
            caps = [90.]*len(groups)
            for name,mode,workers in [("cpuSerial","cpu",1),("cpuParallel","cpu",4)]+(
                    [("cudaBatch","cuda",1)] if args.cuda else []):
                native(groups,caps,mode=mode,workers=workers)
                elapsed=[]
                for _ in range(7):
                    tick=time.perf_counter()
                    values=native(groups,caps,mode=mode,workers=workers)
                    elapsed.append(time.perf_counter()-tick)
                for value,window in zip(values,groups,strict=True):
                    close(value,math.fsum(p.delivered(90.) for p in window))
                timings[name]={"runsS":elapsed,"medianS":statistics.median(elapsed)}
            evidence = {"independentCases":len(cases),"invalidInputsRejected":3,
                        "invalidCouplingInputsRejected":coupled_adapter_checks,
                        "windows":256,"segments":4096,"errors":errors,
                        "maxEndToEndFieldDelta":max_delta,"cudaEndToEndFieldDelta":gpu_delta,"timings":timings}
    finally:
        os.chdir(old)
        if original_mode is None:
            os.environ.pop("PANAI_THERMAL_EXCHANGE_MODE",None)
        else:
            os.environ["PANAI_THERMAL_EXCHANGE_MODE"]=original_mode
    if args.benchmark:
        args.benchmark.write_text(json.dumps(evidence,indent=2)+"\n")
    print(json.dumps(evidence))


if __name__=="__main__":
    main()
