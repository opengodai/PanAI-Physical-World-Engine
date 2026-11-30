"""Replay a one-hertz road drive cycle with an offline FASTSim BEV model."""

import csv
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
MODELS = {
    "nissan-leaf-2016": "2016 Nissan Leaf 30 kWh thrml.yaml",
    "chevrolet-bolt-2020": "2020 Chevrolet Bolt EV thrml.yaml",
    "renault-zoe-2022": "2022_Renault_Zoe_ZE50_R135.yaml",
}
STEP_MS = 1000


def drive_cycle(spec):
    record(spec, ("sourceStartMs", "stepMs", "status", "samples"), ("destination",))
    start = spec["sourceStartMs"]
    if type(start) is not int or not 0 <= start <= 4800000 or type(spec["stepMs"]) is not int or spec["stepMs"] != STEP_MS:
        raise ValueError("FASTSim requires a one-second sample interval and a valid source start")
    if spec["status"] not in ("arrived", "in-progress", "provided"):
        raise ValueError("Expected an observed or explicitly provided drive cycle")
    samples = spec["samples"]
    if not isinstance(samples, list) or not 2 <= len(samples) <= 2400:
        raise ValueError("Provide 2 to 2400 drive-cycle samples")
    result = []
    for sample in samples:
        if not isinstance(sample, list) or len(sample) != 2:
            raise ValueError("Drive cycle samples require speed in m/s and slope in degrees")
        speed, slope = scalar(sample[0], 0, 90), scalar(sample[1], -35, 35)
        result.append((speed, slope, math.tan(math.radians(slope))))
    if result[0][0] != 0:
        raise ValueError("FASTSim replay requires the recorded cycle to start at rest")
    if "destination" in spec:
        destination = record(spec["destination"], ("facilityId", "arrivalMs"))
        arrival, facility = destination["arrivalMs"], destination["facilityId"]
        if facility is not None and (not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility)):
            raise ValueError("Expected a stable destination facility ID")
        if (spec["status"] == "arrived" and
                (type(arrival) is not int or not start + (len(result) - 1) * STEP_MS <= arrival <= 4800000)):
            raise ValueError("Confirmed arrival must follow the last observed vehicle sample")
        if spec["status"] != "arrived" and arrival is not None:
            raise ValueError("Only a confirmed arrival can carry an arrival time")
    return result


def run_job(backend, device, request):
    import fastsim

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "vehicleId", "modelId", "cycle"))
    vehicle_id, model_id = job["vehicleId"], job["modelId"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected vehicle-energy schema version 1")
    if not isinstance(vehicle_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", vehicle_id):
        raise ValueError("Expected a stable vehicle ID")
    if not isinstance(model_id, str) or model_id not in MODELS:
        raise ValueError("Choose a bundled FASTSim BEV model")
    samples = drive_cycle(job["cycle"])
    path = Path("vehicle-drive-cycle.csv")
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("time_seconds", "speed_meters_per_second", "grade"))
        writer.writerows((i, speed, grade) for i, (speed, _, grade) in enumerate(samples))
    vehicle = fastsim.Vehicle.from_resource(MODELS[model_id])
    vehicle.set_save_interval(1)
    cycle = fastsim.Cycle.from_file(str(path))
    sim = fastsim.SimDrive(vehicle, cycle)
    sim.run()
    info = sim.to_dict(flatten=True)
    data = sim.to_dataframe(backend="pandas")
    paths = ("cyc.time_seconds", "veh.history.speed_ach_meters_per_second",
             "veh.pt_type.BEV.res.history.soc", "veh.pt_type.BEV.res.history.pwr_out_electrical_watts",
             "veh.pt_type.BEV.res.history.energy_out_electrical_joules")
    results = [data[key].tolist() for key in paths]
    if any(len(column) != len(samples) for column in results):
        raise ValueError("FASTSim did not return every requested drive-cycle sample")
    source_start = job["cycle"]["sourceStartMs"]
    drawn, recovered, errors = [], [], []
    with Path("vehicle-energy.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("elapsedSeconds", "sourceTimeMs", "targetSpeedMps", "achievedSpeedMps",
                         "slopeDeg", "grade", "soc", "batteryTerminalW", "cumulativeNetWh"))
        net_ws = 0.
        for index, ((time, achieved, soc, watts, native_joules), (speed, slope, grade)) in enumerate(zip(zip(*results), samples)):
            if (not all(math.isfinite(value) for value in (time, achieved, soc, watts, native_joules)) or time != index or
                    not -.000001 <= soc <= 1.000001 or achieved < 0):
                raise ValueError("FASTSim returned invalid times, SOC or power states")
            if index:
                drawn.append(max(watts, 0.))
                recovered.append(max(-watts, 0.))
                net_ws += watts
            errors.append(abs(speed - achieved))
            if not math.isclose(net_ws, native_joules, rel_tol=1e-8, abs_tol=1e-4):
                raise ValueError("FASTSim battery power does not close with native cumulative electrical energy")
            writer.writerow((time, source_start + index * STEP_MS, speed, achieved, slope, grade, soc, watts, native_joules / 3600))
    summary = {"schema": "panai.vehicle-energy.v1", "vehicleId": vehicle_id, "modelId": model_id,
               "vehicleResource": MODELS[model_id], "sourceStatus": job["cycle"]["status"], "sourceStartMs": source_start,
               "sampleCount": len(samples), "durationSeconds": len(samples) - 1,
               "distanceM": info["veh.state.dist_meters"], "initialSoc": results[2][0], "finalSoc": results[2][-1],
               "batteryDrawWh": math.fsum(drawn) / 3600, "batteryRecoveryWh": math.fsum(recovered) / 3600,
               "batteryNetWh": results[4][-1] / 3600,
               "maximumSpeedErrorMps": max(errors), "cycleMetOverall": info["veh.state.cyc_met_overall"]}
    if "destination" in job["cycle"]:
        summary["destination"] = job["cycle"]["destination"]
    Path("vehicle-energy.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": [request.name, path.name, "vehicle-energy.csv", "vehicle-energy.json"]}
