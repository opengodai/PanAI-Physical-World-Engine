"""Axisymmetric finite-volume heat transfer for a cylindrical food product and its bath."""

import csv
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import re
import runpy


helpers = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
record, scalar, unique_object, identifier = (helpers[key] for key in ("record", "scalar", "unique_object", "identifier"))


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected integer in [{low}, {high}]")
    return value


class Cylinder:
    def __init__(self, vessel, product, mesh, dt, np, sparse):
        record(vessel, ("radiusM", "heightM"), ("sideWallResistanceM2KPerW", "endWallResistanceM2KPerW"))
        record(product, ("densityKgM3", "capacityJKgK", "conductivityWMK", "initialTemperatureC"))
        record(mesh, ("radialCells", "axialCells"))
        radius = scalar(vessel["radiusM"], .001, 2)
        height = scalar(vessel["heightM"], .001, 4)
        self.nr = integer(mesh["radialCells"], 2, 40)
        self.nz = integer(mesh["axialCells"], 2, 60)
        self.dr, self.dz = radius / self.nr, height / self.nz
        self.initial = scalar(product["initialTemperatureC"], -40, 150)
        self.k = scalar(product["conductivityWMK"], .001, 1000)
        density = scalar(product["densityKgM3"], 10, 5000)
        cp = scalar(product["capacityJKgK"], 50, 10000)
        self.specific_heat = cp
        self.side_resistance = scalar(vessel.get("sideWallResistanceM2KPerW", 0), 0, 10)
        self.end_resistance = scalar(vessel.get("endWallResistanceM2KPerW", 0), 0, 10)
        self.np, self.sparse, self.dt = np, sparse, dt
        size = self.nr * self.nz
        self.volumes = np.empty(size)
        self.side_area, self.end_area = np.zeros(size), np.zeros(size)
        side = 2 * math.pi * radius * self.dz
        diagonal = np.zeros(size)
        ri, ci, values = [], [], []

        def face(a, b, conductance):
            ri.extend((a, b))
            ci.extend((b, a))
            values.extend((-conductance, -conductance))
            diagonal[a] += conductance
            diagonal[b] += conductance

        for z in range(self.nz):
            for r in range(self.nr):
                i = z * self.nr + r
                outer = (r + 1) * self.dr
                radial_area = math.pi * (outer**2 - (r * self.dr)**2)
                self.volumes[i] = radial_area * self.dz
                if r + 1 < self.nr:
                    face(i, i + 1, self.k * 2 * math.pi * outer * self.dz / self.dr)
                else:
                    self.side_area[i] = side
                if z + 1 < self.nz:
                    face(i, i + self.nr, self.k * radial_area / self.dz)
                if z in (0, self.nz - 1):
                    self.end_area[i] = radial_area
        self.volume = float(self.volumes.sum())
        self.thermal_capacity = self.volumes * density * cp
        self.mass = self.volume * density
        self.transient = self.thermal_capacity / dt
        self.conduction = sparse.coo_matrix((values, (ri, ci)), shape=(size, size)).tocsc() + sparse.diags(diagonal)
        self.core = (self.nz // 2) * self.nr

    def phase(self, side_h, end_h):
        def conductance(h, half_cell, resistance, area):
            return area / (1 / h + half_cell / self.k + resistance) if h else self.np.zeros_like(area)

        side = conductance(side_h, self.dr / 2, self.side_resistance, self.side_area)
        end = conductance(end_h, self.dz / 2, self.end_resistance, self.end_area)
        boundary = side + end
        inverse = self.sparse.linalg.factorized((self.conduction + self.sparse.diags(self.transient + boundary)).tocsc())
        return inverse, side, end


def validate_origin(start, duration):
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Food batch clock needs a whole-second UTC start")
    datetime.fromisoformat(start) + timedelta(seconds=duration)


def power_clock(params, duration, dt):
    record(params, ("startAt", "stepSeconds", "heaterEfficiency", "coolingCOP", "auxiliaryW"))
    start = params["startAt"]
    validate_origin(start, duration)
    step = integer(params["stepSeconds"], dt, 3600)
    if step % dt or duration % step or duration // step > 256:
        raise ValueError("Food power intervals must align with the thermal steps and cover the event")
    return start, step, scalar(params["heaterEfficiency"], .01, 1), scalar(params["coolingCOP"], .1, 20), (
        scalar(params["auxiliaryW"], 0, 1e7))


class ThermalBath:
    def __init__(self, config, clock, count, dt):
        record(config, ("initialTemperatureC", "heatCapacityJK", "ambientTemperatureC", "ambientConductanceWK",
                        "maximumHeaterW", "maximumChillerW"), ("reservationFloorW",))
        self.initial = scalar(config["initialTemperatureC"], -40, 150)
        self.temperature = self.initial
        self.capacity = scalar(config["heatCapacityJK"], 1, 1e10)
        self.ambient = scalar(config["ambientTemperatureC"], -100, 200)
        self.ambient_step = dt * scalar(config["ambientConductanceWK"], 0, 1e7)
        _, _, self.efficiency, self.cop, self.auxiliary = clock
        self.heater = scalar(config["maximumHeaterW"], 0, 1e9 - self.auxiliary)
        self.chiller = scalar(config["maximumChillerW"], 0, 1e9 - self.auxiliary)
        self.floor = scalar(config.get("reservationFloorW", 0), 0, self.auxiliary + max(self.heater, self.chiller))
        self.count, self.dt = count, dt
        self.heating = self.cooling = self.ambient_heat = 0.

    def advance(self, target, limit, passive, response, boundary, coupling, np):
        previous = self.temperature
        denominator = self.capacity + self.ambient_step + coupling
        # Eliminate the implicit product equations about the previous bath temperature.
        rhs = self.ambient_step * (self.ambient - previous) + self.count * self.dt * float(np.dot(boundary, passive))
        needed = (target - previous) * denominator - rhs
        maximum, conversion = (self.heater, self.efficiency) if needed >= 0 else (self.chiller, self.cop)
        requested_w = min(maximum, abs(needed) / (self.dt * conversion))
        aux_w = min(self.auxiliary, limit)
        process_w = min(requested_w, limit - aux_w)
        actuator = math.copysign(process_w * conversion * self.dt, needed)
        change = (rhs + actuator) / denominator
        relative_product = passive + response * change
        q = self.dt * float(np.dot(boundary, change - relative_product))
        self.temperature = previous + change
        ambient_heat = self.ambient_step * (self.ambient - self.temperature)
        if not math.isclose(self.capacity * change, actuator + ambient_heat - self.count * q,
                            rel_tol=1e-8, abs_tol=1e-4):
            raise ValueError("Bath thermal energy did not close")
        self.heating += max(0., actuator)
        self.cooling += max(0., -actuator)
        self.ambient_heat += ambient_heat
        return relative_product + previous, q, aux_w + process_w, self.auxiliary + requested_w

    def summary(self, product_j):
        stored = self.capacity * (self.temperature - self.initial)
        return {"initialTemperatureC": self.initial, "finalTemperatureC": self.temperature,
                "heaterHeatJ": self.heating, "chillerHeatRemovedJ": self.cooling,
                "ambientHeatIntoBathJ": self.ambient_heat, "netHeatIntoBatchJ": product_j,
                "storedHeatChangeJ": stored,
                "energyResidualJ": math.fsum((self.heating, -self.cooling, self.ambient_heat, -product_j, -stored))}


def run_job(_backend, _device, request):
    import numpy as np
    from scipy import sparse

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "batchId", "containers", "container", "product", "mesh", "stepSeconds", "phases"),
                 ("powerClock", "bath", "availableGridW", "scenarioOriginAt"))
    integer(job["schemaVersion"], 1, 1)
    batch = identifier(job["batchId"])
    batch_count = integer(job["containers"], 1, 100000)
    dt = integer(job["stepSeconds"], 1, 60)
    phases = job["phases"]
    if not isinstance(phases, list) or not 1 <= len(phases) <= 16:
        raise ValueError("Provide 1 to 16 heating or cooling phases")
    recipe = []
    for phase in phases:
        record(phase, ("id", "durationSeconds", "bathTemperatureC", "sideHWM2K", "endHWM2K"))
        length = integer(phase["durationSeconds"], dt, 86400)
        if length % dt:
            raise ValueError("Each thermal phase must align with the solver step")
        recipe.append((identifier(phase["id"]), length // dt, scalar(phase["bathTemperatureC"], -40, 150),
                       scalar(phase["sideHWM2K"], 0, 100000), scalar(phase["endHWM2K"], 0, 100000)))
    steps = sum(row[1] for row in recipe)
    if steps > 2880 or len({row[0] for row in recipe}) != len(recipe):
        raise ValueError("Food processing needs distinct phase IDs and at most 2880 time steps")
    cylinder = Cylinder(job["container"], job["product"], job["mesh"], dt, np, sparse)
    clock = power_clock(job["powerClock"], steps * dt, dt) if "powerClock" in job else None
    origin = clock[0] if clock else None
    if "scenarioOriginAt" in job:
        requested_origin = job["scenarioOriginAt"]
        validate_origin(requested_origin, steps * dt)
        if origin is not None and requested_origin != origin:
            raise ValueError("Food power and scenario clocks must share the same UTC origin")
        origin = requested_origin
    power_joules = [0.] * (steps * dt // clock[1]) if clock else []
    if not clock and "bath" in job:
        raise ValueError("A thermal bath requires a power clock")
    bath_model = ThermalBath(job["bath"], clock, batch_count, dt) if "bath" in job else None
    available = None
    if "availableGridW" in job:
        limits = job["availableGridW"]
        if not bath_model or not isinstance(limits, list) or len(limits) != len(power_joules):
            raise ValueError("Food grid limits require a thermal bath and one limit for each interval")
        available = [scalar(value, 0, 1e9) for value in limits]
    reservations = [bath_model.floor] * len(power_joules) if bath_model and available is None else []
    temp = np.full(cylinder.nr * cylinder.nz, cylinder.initial)
    peak, elapsed, heat_in, heat_out = cylinder.initial, 0, 0., 0.
    phase_results = []
    solvers = {}
    with Path("food-thermal-timeline.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        bath_columns = ("bathSetpointC", "electricalUsedW", "electricalRequestedW", "availableGridW") if bath_model else ()
        writer.writerow(("elapsedSeconds", "phaseId", "bathTemperatureC", "coreTemperatureC", "minTemperatureC",
                         "maxTemperatureC", "meanTemperatureC", "netHeatIntoCanJ", *bath_columns))
        for name, count, setpoint, side_h, end_h in recipe:
            coefficients = (side_h, end_h)
            if coefficients not in solvers:
                advance, side, end = cylinder.phase(side_h, end_h)
                boundary = side + end
                response = advance(boundary) if bath_model else None
                coupling = batch_count * dt * float(np.dot(boundary, 1 - response)) if bath_model else None
                solvers[coefficients] = advance, boundary, response, coupling
            advance, boundary, response, coupling = solvers[coefficients]
            bath_source = boundary * setpoint
            phase_heat = phase_cool = 0.
            for _ in range(count):
                previous = temp
                extra = ()
                bath = setpoint
                if bath_model:
                    interval = elapsed // clock[1]
                    limit = available[interval] if available is not None else math.inf
                    passive = advance(cylinder.transient * (previous - bath_model.temperature))
                    temp, q, used, requested = bath_model.advance(
                        setpoint, limit, passive, response, boundary, coupling, np)
                    bath = bath_model.temperature
                    power_joules[interval] += used * dt
                    if reservations:
                        reservations[interval] = max(reservations[interval], requested)
                    extra = (setpoint, used, requested, limit if available is not None else "")
                else:
                    temp = advance(cylinder.transient * previous + bath_source)
                    q = float(np.dot(boundary, bath - temp) * dt)
                if not np.isfinite(temp).all():
                    raise ValueError("Nonfinite product temperature from the finite-volume solve")
                stored = float(np.dot(cylinder.thermal_capacity, temp - previous))
                if not math.isclose(stored, q, abs_tol=1e-5, rel_tol=1e-8):
                    raise ValueError("Product thermal energy did not close")
                phase_heat += max(q, 0.)
                phase_cool += max(-q, 0.)
                if clock and not bath_model:
                    _, step, efficiency, cop, auxiliary = clock
                    power_joules[elapsed // step] += batch_count * (max(q, 0.) / efficiency + max(-q, 0.) / cop) + auxiliary * dt
                elapsed += dt
                core = float(temp[cylinder.core])
                peak = max(peak, core)
                mean_temperature = float(np.dot(cylinder.volumes, temp) / cylinder.volume)
                writer.writerow((elapsed, name, bath, core, float(temp.min()), float(temp.max()),
                                 mean_temperature, q, *extra))
            heat_in += phase_heat
            heat_out += phase_cool
            phase_results.append({"id": name, "endSeconds": elapsed, "coreTemperatureC": core,
                                  "heatingJPerCan": phase_heat, "coolingJPerCan": phase_cool})
            if bath_model:
                phase_results[-1]["bathTemperatureC"] = bath
    with Path("food-thermal-field.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("radialCell", "axialCell", "radiusM", "heightM", "finalTemperatureC"))
        for i, value in enumerate(temp):
            z, r = divmod(i, cylinder.nr)
            writer.writerow((r, z, (r + .5) * cylinder.dr, (z + .5) * cylinder.dz, float(value)))
    enthalpy = float(np.dot(cylinder.thermal_capacity, temp - cylinder.initial))
    summary = {"schema": "panai.food-thermal-result.v1", "batchId": batch, "containers": batch_count,
               "productKgPerCan": cylinder.mass, "durationSeconds": elapsed, "phases": phase_results,
               "productCapacityJKgK": cylinder.specific_heat, "finalMeanTemperatureC": mean_temperature,
               "peakCoreTemperatureC": peak, "finalCoreTemperatureC": core,
               "heatingJPerCan": heat_in, "coolingJPerCan": heat_out,
               "energyResidualJPerCan": heat_in - heat_out - enthalpy}
    files = [request.name, "food-thermal-timeline.csv", "food-thermal-field.csv", "food-thermal-summary.json"]
    if origin is not None:
        summary["scenarioOriginAt"] = origin
    if bath_model:
        summary["bath"] = bath_model.summary(batch_count * (heat_in - heat_out))
    if clock:
        start, step, *_ = clock
        if max(power_joules) / step > 1e9:
            raise ValueError("Batch utility demand exceeds the grid load contract")
        energy = math.fsum(power_joules) / 3600
        load = {"schema": "panai.electrical-load.v1", "sourceKind": "food-thermal", "sourceId": batch,
                "startAt": start, "horizonSeconds": elapsed, "energyWh": energy,
                "intervals": [[i * step, step, joules / step] for i, joules in enumerate(power_joules)]}
        Path("food-thermal-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
        summary["utilityEnergyWh"] = energy
        files.append("food-thermal-load.json")
        if reservations:
            reservation = {**load, "sourceKind": "food-thermal-reservation",
                           "energyWh": math.fsum(reservations) * step / 3600,
                           "intervals": [[i * step, step, watts] for i, watts in enumerate(reservations)]}
            filename = "food-thermal-reservation.json"
            Path(filename).write_text(json.dumps(reservation, allow_nan=False), encoding="utf-8")
            files.append(filename)
    Path("food-thermal-summary.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}
