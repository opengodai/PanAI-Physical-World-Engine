"""Seven-day civil building heating acceptance with synthetic weather and room loads."""
import argparse
import copy
import csv
import json
import math
import os
from pathlib import Path
import runpy
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("module_dir", type=Path)
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    directory = args.module_dir.resolve()
    evidence = args.evidence.resolve() if args.evidence else None
    run = runpy.run_path(str(directory / "physical_ai_thermal_network.py"))["run_job"]
    reference = runpy.run_path(str(Path(__file__).with_name("check_thermal_network.py")))["reference"]
    compare = runpy.run_path(str(Path(__file__).with_name("compare_building_temperature.py")))["compare"]
    ids = [f"room-{i:02d}" for i in range(12)]
    capacities = [400000. + i * 20000. for i in range(12)]
    loss = [12. + i for i in range(12)]
    temperatures = [293. + i * .25 for i in range(12)]
    edges = [(i, i+1, 15. + i) for i in range(11)]
    job = {
        "schemaVersion":1, "networkId":"civil-building-weather",
        "physicalState":{"schemaVersion":1, "clock":{"originUtc":"2026-01-01T00:00:00Z","elapsedSeconds":0},
            "materials":[], "geometry":[],
            "objects":[{"id":name,"state":[{"quantity":"temperature","unit":"K","value":t}]}
                       for name,t in zip(ids,temperatures,strict=True)]},
        "stepSeconds":900,
        "nodes":[{"id":name,"capacityJPerK":c,"ambientK":285.,"ambientWPerK":g}
                 for name,c,g in zip(ids,capacities,loss,strict=True)],
        "edges":[{"sourceId":ids[a],"targetId":ids[b],"conductanceWPerK":g} for a,b,g in edges],
    }
    forcing,weather=[],[]
    for i in range(672):
        phase=2*math.pi*(i%96)/96
        forcing.append({name:140.+8*j+50.*math.sin(phase+j*.3) for j,name in enumerate(ids)})
        weather.append({name:285.+4.*math.sin(phase-.9)+.15*j for j,name in enumerate(ids)})
    maximum_error=0.
    maximum_energy_residual=0.
    cwd=Path.cwd()
    try:
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            os.chdir(tmp)
            request=Path("job.json")
            def execute(value):
                request.write_text(json.dumps(value,allow_nan=False))
                return run("thermal-network","cpu",request)
            for day in range(7):
                first=day*96
                job["forcingW"]=forcing[first:first+96]
                job["ambientKByWindow"]=weather[first:first+96]
                result=execute(job)
                rows=list(csv.DictReader(Path("thermal-network-state.csv").open()))
                assert len(rows)==97*len(ids)
                for i in range(96):
                    k=first+i
                    inputs=[(c,t,weather[k][name],g,forcing[k][name])
                            for name,c,t,g in zip(ids,capacities,temperatures,loss,strict=True)]
                    temperatures=reference(inputs,edges,900)
                    measured=rows[(i+1)*len(ids):(i+2)*len(ids)]
                    assert [r["assetId"] for r in measured]==ids
                    assert all(float(r["timeSeconds"])==(k+1)*900 for r in measured)
                    maximum_error=max(maximum_error,max(abs(float(r["temperatureK"])-t)
                                     for r,t in zip(measured,temperatures,strict=True)))
                maximum_energy_residual=max(maximum_energy_residual,
                    max(abs(row["energyResidualJ"]) for row in result["windows"]))
                job["physicalState"]=result["physicalState"]
                job["resumeCheckpoint"]=result["checkpoint"]
            assert job["physicalState"]["clock"]["elapsedSeconds"]==7*86400
            assert maximum_error<1e-7
            assert maximum_energy_residual<1e-3
            rejected=0
            for invalid in (None, [], [{"room-00":285.}]*96,
                            [{name:None for name in ids}]*96):
                bad=copy.deepcopy(job)
                bad["ambientKByWindow"]=invalid
                try:
                    execute(bad)
                except ValueError:
                    rejected+=1
                else:
                    raise AssertionError("Malformed building weather accepted")
            observations=Path("synthetic-observations.csv")
            with observations.open("w",newline="") as stream:
                writer=csv.writer(stream)
                writer.writerow(["originUtc","timeSeconds","assetId","temperatureK"])
                for row,offset in zip(rows[-2:],(.5,-.5),strict=True):
                    writer.writerow([job["physicalState"]["clock"]["originUtc"],
                        row["timeSeconds"],row["assetId"],float(row["temperatureK"])+offset])
            comparison=compare(Path("thermal-network-state.csv"),observations,Path("thermal-network-result.json"))
            assert comparison["matchedSamples"]==2 and math.isclose(comparison["rmseK"],.5)
            observations.write_text(observations.read_text().replace("2026-01-01", "2026-01-02"))
            try:
                compare(Path("thermal-network-state.csv"),observations,Path("thermal-network-result.json"))
            except ValueError:
                pass
            else:
                raise AssertionError("Mismatched observation origin was accepted")
    finally:
        os.chdir(cwd)
    data={"scope":"synthetic civil building weather and heat loads; independent dense reference",
          "rooms":12,"simulatedDays":7,"windows":672,"continuations":6,
          "comparedTemperatureSamples":672*12,"maximumTemperatureErrorK":maximum_error,
          "maximumEnergyResidualJ":maximum_energy_residual,"invalidWeatherRejected":rejected,
          "syntheticObservationComparisonRMSEK":comparison["rmseK"],
          "observationClockMismatchRejected":True}
    if evidence:
        evidence.write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data))


if __name__=="__main__":
    main()
