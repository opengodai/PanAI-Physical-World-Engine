"""Single-pass textile drying with CoolProp humid-air and water properties."""

import csv
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
REFERENCE_K = 273.15
LIQUID_CP = 4180.


class Dryer:
    def __init__(self, job, humid, props):
        self.humid = humid
        self.props = props
        fabric = record(job["fabric"], ("dryMassKg", "initialK", "dryCpJKgK", "initialMoisture",
                                       "criticalMoisture", "equilibriumMoisture", "targetMoisture"))
        air = record(job["air"], ("ambientK", "ambientRH", "pressurePa", "inletK", "dryAirKgS"))
        equipment = record(job["equipment"], ("airToFabricWK", "wallLossWK", "massTransferEffectiveness",
                                             "heaterEfficiency", "fanElectricW"))
        mass = scalar(fabric["dryMassKg"], .01, 50000)
        self.mass = mass
        self.fabric_cp = mass * scalar(fabric["dryCpJKgK"], 100, 5000)
        self.initial_k = scalar(fabric["initialK"], 274, 368)
        self.initial_water = mass * scalar(fabric["initialMoisture"], 0, 5)
        self.critical = scalar(fabric["criticalMoisture"], .000001, 5)
        self.equilibrium = scalar(fabric["equilibriumMoisture"], 0, self.critical)
        self.target = mass * scalar(fabric["targetMoisture"], self.equilibrium, self.initial_water / mass)
        if self.equilibrium >= self.critical or self.target <= self.equilibrium * mass:
            raise ValueError("Critical and target moisture must exceed the equilibrium moisture")
        self.ambient = scalar(air["ambientK"], 274, 338)
        self.pressure = scalar(air["pressurePa"], 70000, 120000)
        self.inlet = scalar(air["inletK"], self.ambient, 400)
        self.airflow = scalar(air["dryAirKgS"], .001, 100)
        rh = scalar(air["ambientRH"], 0, 1)
        self.inlet_w = self.air_property("W", "T", self.ambient, "R", rh)
        self.ambient_h = self.air_property("H", "T", self.ambient, "W", self.inlet_w)
        self.inlet_h = self.air_property("H", "T", self.inlet, "W", self.inlet_w)
        self.surface_ua = scalar(equipment["airToFabricWK"], .01, 1e6)
        self.wall_ua = scalar(equipment["wallLossWK"], 0, 1e6)
        self.exchange = scalar(equipment["massTransferEffectiveness"], 0, 1)
        self.heater = self.airflow * (self.inlet_h - self.ambient_h)
        self.electric = self.heater / scalar(equipment["heaterEfficiency"], .01, 1) + scalar(
            equipment["fanElectricW"], 0, 1e6)
        sensible_cp = (self.air_property("H", "T", self.inlet + .01, "W", self.inlet_w) - self.inlet_h) / .01
        self.air_bypass = math.exp(-self.surface_ua / (self.airflow * sensible_cp))

    def air_property(self, output, key1, a, key2, b):
        value = float(self.humid(output, "P", self.pressure, key1, a, key2, b))
        if not math.isfinite(value):
            raise ValueError("CoolProp returned a nonfinite humid-air state")
        return value

    def advance(self, fabric_k, water, duration):
        if not 274 <= fabric_k <= 368:
            raise ValueError("Fabric temperature left the liquid-water drying model range")
        sensible_k = fabric_k + self.air_bypass * (self.inlet - fabric_k)
        sensible_h = self.air_property("H", "T", sensible_k, "W", self.inlet_w)
        if self.air_property("R", "T", sensible_k, "W", self.inlet_w) > 1 + 1e-7:
            raise ValueError("Inlet air condenses as it contacts the fabric")
        coldest = min(fabric_k, sensible_k)
        saturation_w = self.air_property("W", "T", coldest, "R", .98)
        falling = min(1., max(0., (water / self.mass - self.equilibrium) / (self.critical - self.equilibrium)))
        rate = self.airflow * self.exchange * falling * max(0., saturation_w - self.inlet_w)
        evaporated = min(max(0., water - self.target), rate * duration)
        vapor_h = self.props("Hmass", "T", fabric_k, "Q", 1., "Water")
        exhaust_w = self.inlet_w + evaporated / (duration * self.airflow)
        exhaust_h = sensible_h + evaporated * vapor_h / (duration * self.airflow)
        exhaust_k = self.air_property("T", "H", exhaust_h, "W", exhaust_w)
        exhaust_rh = self.air_property("R", "T", exhaust_k, "W", exhaust_w)
        if exhaust_rh > 1 + 1e-7:
            raise ValueError("Dryer exhaust entered an unsupported condensing regime")
        wall = self.wall_ua * (fabric_k - self.ambient)
        stored = (self.fabric_cp + water * LIQUID_CP) * (fabric_k - REFERENCE_K)
        water_after = max(self.target, water - evaporated)
        air_to_fabric = self.airflow * (self.inlet_h - exhaust_h)
        stored_after = stored + (air_to_fabric - wall) * duration
        after_k = REFERENCE_K + stored_after / (self.fabric_cp + water_after * LIQUID_CP)
        if not 274 <= after_k <= 368:
            raise ValueError("Fabric temperature left the liquid-water drying model range")
        exhaust_export = self.airflow * (exhaust_h - self.ambient_h)
        recovered_water = (exhaust_w - self.inlet_w) * self.airflow * duration
        return after_k, water_after, (exhaust_k, exhaust_rh, exhaust_w, recovered_water, exhaust_export, wall)


def simulate(dryer, step, horizon):
    fabric_k, water = dryer.initial_k, dryer.initial_water
    elapsed, recovered, exhaust_j, wall_j, count = 0., 0., 0., 0., 0
    capacity = dryer.fabric_cp + dryer.target * LIQUID_CP
    max_step = min(step, .15 * capacity / (dryer.surface_ua + dryer.wall_ua))
    if horizon / max_step > 20000:
        raise ValueError("Drying horizon or transfer coefficients imply more than 20000 steps")
    with Path("drying-state.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("elapsedSeconds", "dtSeconds", "startFabricK", "fabricK", "waterKg", "dryBasisMoisture",
                         "exhaustK", "exhaustRH", "exhaustHumidityRatio", "evaporatedKg", "heaterW",
                         "electricW", "exhaustAboveAmbientW", "wallLossW"))
        while elapsed < horizon and water > dryer.target + 1e-10:
            dt = min(max_step, horizon - elapsed)
            start = fabric_k
            fabric_k, water, updates = dryer.advance(fabric_k, water, dt)
            exhaust_k, rh, humidity, vapor, exhaust, wall = updates
            elapsed += dt
            recovered += vapor
            exhaust_j += exhaust * dt
            wall_j += wall * dt
            writer.writerow((elapsed, dt, start, fabric_k, water, water / dryer.mass,
                             exhaust_k, rh, humidity, vapor, dryer.heater, dryer.electric, exhaust, wall))
            count += 1
    initial_j = (dryer.fabric_cp + dryer.initial_water * LIQUID_CP) * (dryer.initial_k - REFERENCE_K)
    final_j = (dryer.fabric_cp + water * LIQUID_CP) * (fabric_k - REFERENCE_K)
    residual_j = dryer.heater * elapsed - exhaust_j - wall_j - (final_j - initial_j)
    mass_residual = dryer.initial_water - water - recovered
    if abs(residual_j) > max(1e-5, dryer.heater * elapsed * 1e-9) or abs(mass_residual) > 1e-7:
        raise ValueError("Textile dryer energy or water balance failed")
    return {"status": "target-reached" if water <= dryer.target + 1e-10 else "horizon-ended", "durationSeconds": elapsed,
            "initialMoisture": dryer.initial_water / dryer.mass, "finalMoisture": water / dryer.mass,
            "finalFabricK": fabric_k, "evaporatedWaterKg": recovered, "waterResidualKg": mass_residual,
            "heaterThermalKWh": dryer.heater * elapsed / 3600000, "electricKWh": dryer.electric * elapsed / 3600000,
            "exhaustAboveAmbientKWh": exhaust_j / 3600000, "wallLossKWh": wall_j / 3600000,
            "fabricStoredEnergyChangeKWh": (final_j - initial_j) / 3600000, "energyResidualJ": residual_j,
            "sampleCount": count}


def run_job(backend, device, request):
    from CoolProp.CoolProp import HAPropsSI, PropsSI

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "dryerId", "fabric", "air", "equipment", "maxStepSeconds", "horizonSeconds"), ("batch",))
    dryer_id = job["dryerId"]
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected textile drying schema version 1")
    if not isinstance(dryer_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", dryer_id):
        raise ValueError("Expected a stable textile dryer ID")
    batch = None
    if "batch" in job:
        batch = record(job["batch"], ("id", "destinationFacilityId", "startSeconds"))
        if not isinstance(batch["id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}", batch["id"]):
            raise ValueError("Expected a stable textile batch ID")
        facility = batch["destinationFacilityId"]
        if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
            raise ValueError("Expected a stable textile finishing facility ID")
        start_ms = Decimal(str(scalar(batch["startSeconds"], 0, 31449600))) * 1000
        if start_ms != start_ms.to_integral_value():
            raise ValueError("Textile batch start must fall on a whole millisecond")
    dryer = Dryer(job, HAPropsSI, PropsSI)
    step = scalar(job["maxStepSeconds"], .01, 300)
    horizon = scalar(job["horizonSeconds"], step, 86400)
    summary = {"schema": "panai.textile-drying-result.v1", "dryerId": dryer_id,
               **simulate(dryer, step, horizon)}
    files = [request.name, "drying-state.csv", "drying-summary.json"]
    if batch is not None:
        end_ms = int(start_ms + (Decimal(str(summary["durationSeconds"])) * 1000).to_integral_value(rounding=ROUND_CEILING))
        production = {"schema": "panai.textile-batch.v1", "dryerId": dryer_id, "batchId": batch["id"],
                      "facilityId": batch["destinationFacilityId"], "startMs": int(start_ms), "endedMs": end_ms,
                      "readyMs": end_ms if summary["status"] == "target-reached" else None,
                      "status": summary["status"], "finalMoisture": summary["finalMoisture"],
                      "dryMassGrams": int((Decimal(str(dryer.mass)) * 1000).to_integral_value(rounding=ROUND_HALF_UP))}
        Path("drying-batch.json").write_text(json.dumps(production, allow_nan=False), encoding="utf-8")
        summary["batchRelease"] = production
        files.append("drying-batch.json")
    Path("drying-summary.json").write_text(json.dumps(summary, allow_nan=False, indent=2), encoding="utf-8")
    return {**summary, "files": files}
