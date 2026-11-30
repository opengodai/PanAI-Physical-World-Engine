"""Conservative through-thickness moisture diffusion for stacks of lumber."""

import csv
from datetime import datetime
import json
import math
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


def integer(value, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"Expected an integer in [{lower}, {upper}]")
    return value


def equilibrium(temperature, humidity):
    # USDA Wood Handbook equation 4-5, Celsius. Convert percent to dry-basis fraction.
    square = temperature ** 2
    w = 349 + 1.29 * temperature + .0135 * square
    a = (.805 + .000736 * temperature - .00000273 * square) * humidity
    k1 = 6.27 - .00938 * temperature - .000303 * square
    k2 = 1.91 + .0407 * temperature - .000293 * square
    return 18 / w * (a / (1 - a) + (k1 * a + 2 * k1 * k2 * a ** 2) / (1 + k1 * a + k1 * k2 * a ** 2))


def diffusion_step(profile, diffusion_number, surface_number, emc):
    """Backward Euler finite volume on a half-board, with center symmetry."""
    values = list(profile)
    values[-1] += surface_number * emc
    count = len(values)
    diagonal = [1 + 2 * diffusion_number] * count
    diagonal[0] -= diffusion_number
    diagonal[-1] += surface_number - diffusion_number
    for index in range(1, count):
        factor = diffusion_number / diagonal[index - 1]
        diagonal[index] -= factor * diffusion_number
        values[index] += factor * values[index - 1]
    values[-1] /= diagonal[-1]
    for index in range(count - 2, -1, -1):
        values[index] = (values[index] + diffusion_number * values[index + 1]) / diagonal[index]
    return values


class LumberLot:
    def __init__(self, lot, cells):
        record(lot, ("jobId", "boardThicknessMm", "dryWoodMassGrams", "waterMassGrams"))
        self.name = lot["jobId"]
        if not isinstance(self.name, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.name):
            raise ValueError("Kiln lots require stable IDs")
        self.thickness = scalar(lot["boardThicknessMm"], 5, 300)
        grams = integer(lot["dryWoodMassGrams"], 1, 10**12)
        self.dry = grams / 1000
        self.water = integer(lot["waterMassGrams"], 0, grams * 3) / 1000
        self.dx = self.thickness / (2000 * cells)
        self.mean = self.surface = self.water / self.dry
        self.profile = [self.mean] * cells
        self.removed = self.absorbed = 0.
        self.trace = [(self.name, 0, self.mean, self.mean, self.mean, self.water, "")]

    def trial(self, dt, emc, diffusion, exchange):
        internal = 2 * diffusion / self.dx
        effective = exchange * internal / (exchange + internal)
        surface_number = effective * dt / self.dx
        profile = diffusion_step(self.profile, diffusion * dt / self.dx ** 2, surface_number, emc)
        surface = (internal * profile[-1] + exchange * emc) / (internal + exchange)
        emitted = self.dry * surface_number / len(profile) * (profile[-1] - emc)
        return profile, surface, emitted

    def advance(self, trial, elapsed, emc):
        self.profile, self.surface, emitted = trial
        self.mean = math.fsum(self.profile) / len(self.profile)
        self.removed += max(0., emitted)
        self.absorbed += max(0., -emitted)
        self.trace.append((self.name, elapsed, self.mean, self.profile[0], self.surface, self.mean * self.dry, emc))

    def result(self, target, gradient_limit, latent_kj):
        final = self.dry * self.mean
        error = self.water + self.absorbed - self.removed - final
        if abs(error) > max(1e-6, max(self.water, self.absorbed, self.removed, final) * 1e-8):
            raise RuntimeError("Kiln moisture balance did not reconcile")
        gradient = abs(self.profile[0] - self.surface)
        return {"jobId": self.name, "boardThicknessMm": self.thickness, "dryWoodKg": self.dry,
                "initialWaterKg": self.water, "finalWaterKg": final, "evaporatedWaterKg": self.removed,
                "absorbedWaterKg": self.absorbed, "waterBalanceErrorKg": error,
                "finalMeanMoistureDryBasis": self.mean, "finalCoreMoistureDryBasis": self.profile[0],
                "finalSurfaceMoistureDryBasis": self.surface, "finalGradientDryBasis": gradient,
                "evaporationThermalKWh": self.removed * latent_kj / 3600,
                "targetMet": self.mean <= target and gradient <= gradient_limit}


class ElectricKiln:
    def __init__(self, spec, available, dt, steps, latent_kj, minimum):
        record(spec, ("ratedPowerW", "heaterEfficiency", "ambientTemperatureC",
                      "envelopeHeatLossWPerK", "ventilationAirKgPerSecond"))
        if dt > 3600 or steps > 256:
            raise ValueError("Electric kiln requires a grid clock of at most 256 steps of up to 3600 seconds")
        self.rated = scalar(spec["ratedPowerW"], 1, 1e8)
        self.efficiency = scalar(spec["heaterEfficiency"], .1, 1)
        self.ambient = scalar(spec["ambientTemperatureC"], 0, 100)
        self.minimum = scalar(minimum, self.ambient, 100) if minimum is not None else None
        self.envelope = scalar(spec["envelopeHeatLossWPerK"], 0, 1e6)
        self.ventilation = 1005 * scalar(spec["ventilationAirKgPerSecond"], 0, 1000)
        self.replay = available is not None
        if self.replay and (not isinstance(available, list) or len(available) != steps):
            raise ValueError("Electric supply must cover the exact kiln clock")
        self.available = []
        if self.replay:
            for value in available:
                watts = scalar(value, 0, 1e8)
                if watts > self.rated and not math.isclose(watts, self.rated, rel_tol=1e-9, abs_tol=1e-7):
                    raise ValueError("Grid offer exceeds the rated kiln heater capacity")
                self.available.append(min(watts, self.rated))
        self.dt, self.latent_j = dt, latent_kj * 1000
        self.trace = []

    def step(self, lots, index, setpoint, humidity, diffusion, exchange):
        if setpoint < self.ambient:
            raise ValueError("Electric kiln setpoint must be at or above ambient temperature")
        if self.minimum is not None and self.minimum > setpoint:
            raise ValueError("Minimum drying temperature cannot exceed any phase setpoint")
        if not lots:
            offered = self.available[index] if self.replay else 0.
            self.trace.append((index * self.dt, setpoint, self.ambient, 0., offered, 0., 0., 0., 0., 0., False))
            return [], equilibrium(self.ambient, humidity)
        emc = equilibrium(setpoint, humidity)
        temperature = setpoint
        conductance = self.envelope + self.ventilation
        standing = conductance * (setpoint - self.ambient)

        def trial(scale, equilibrium_moisture):
            states = [lot.trial(self.dt, equilibrium_moisture, diffusion, exchange * scale) for lot in lots]
            watts = math.fsum(max(0., state[2]) for state in states) * self.latent_j / self.dt
            return states, watts

        states, latent = trial(1., emc)
        unbounded = (standing + latent) / self.efficiency
        requested = min(unbounded, self.rated)
        available = self.available[index] if self.replay else requested
        thermal_w = available * self.efficiency
        scale = 1.
        adjusted = False
        if unbounded > available + 1e-8:
            achievable = min(setpoint, self.ambient + thermal_w / conductance) if conductance else setpoint

            def constrained(trial_temperature):
                humidity_limit = equilibrium(trial_temperature, humidity)
                budget = max(0., thermal_w - conductance * (trial_temperature - self.ambient))
                full, full_w = trial(1., humidity_limit)
                if full_w <= budget + 1e-8:
                    return full_w, trial_temperature, 1., humidity_limit, full
                # The implicit Robin flux increases with the exchange coefficient at fixed air conditions.
                lower, upper = 0., 1.
                for _ in range(34):
                    candidate = (lower + upper) / 2
                    if trial(candidate, humidity_limit)[1] <= budget:
                        lower = candidate
                    else:
                        upper = candidate
                changed, watts = trial(lower, humidity_limit)
                return watts, trial_temperature, lower, humidity_limit, changed

            if self.minimum is not None and achievable >= self.minimum:
                # Keep the highest temperature when candidates evaporate the same amount.
                candidates = [self.minimum + (achievable - self.minimum) * i / 8 for i in range(9)]
                latent, temperature, scale, emc, states = max(
                    (constrained(candidate) for candidate in candidates), key=lambda result: result[:2])
                adjusted = temperature < setpoint and scale > 0.
            elif achievable < setpoint:
                temperature = achievable
                emc = equilibrium(temperature, humidity)
                scale = 0.
                states, latent = trial(scale, emc)
            else:
                latent, temperature, scale, emc, states = constrained(setpoint)
        envelope = self.envelope * (temperature - self.ambient)
        vent = self.ventilation * (temperature - self.ambient)
        used = (envelope + vent + latent) / self.efficiency
        if used > available + max(1e-7, 1e-9 * available):
            raise RuntimeError("Kiln thermal load exceeded available electrical supply")
        exchange_fraction = scale if exchange else 1.
        self.trace.append((index * self.dt, setpoint, temperature, requested, available, used, envelope, vent, latent,
                           exchange_fraction, adjusted))
        return states, emc

    def write(self, facility, start):
        seconds_to_kwh = self.dt / 3.6e6
        demand, supplied, consumption, envelope, vent, latent = (
            math.fsum(sample[column] for sample in self.trace) * seconds_to_kwh for column in range(3, 9))
        report = {"mode": "grid-replay" if self.replay else "rated-heater", "requestedElectricalKWh": demand,
                  "offeredElectricalKWh": supplied, "consumedElectricalKWh": consumption,
                  "envelopeThermalKWh": envelope, "ventilationThermalKWh": vent, "evaporationThermalKWh": latent,
                  "heatBalanceErrorKWh": consumption * self.efficiency - envelope - vent - latent,
                  "temperatureLimitedSteps": sum(row[2] < row[1] and row[3] > 0 for row in self.trace),
                  "adaptiveTemperatureSteps": sum(row[10] for row in self.trace),
                  "throttledExchangeSteps": sum(row[9] < 1 and row[3] > 0 for row in self.trace)}
        filename = "wood-kiln-heat.csv"
        with Path(filename).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["elapsedSeconds", "setpointC", "airTemperatureC", "requestedW", "availableW",
                             "consumedW", "envelopeW", "ventilationW", "evaporationW", "surfaceExchangeFraction",
                             "adaptiveTemperature"])
            writer.writerows(self.trace)
        files = [filename]
        if not self.replay:
            filename = "wood-kiln-electrical-load.json"
            load = {"schema": "panai.electrical-load.v1", "sourceKind": "wood-kiln-heater", "sourceId": facility,
                    "startAt": start, "horizonSeconds": len(self.trace) * self.dt, "energyWh": demand * 1000,
                    "intervals": [[row[0], self.dt, row[3]] for row in self.trace]}
            Path(filename).write_text(json.dumps(load, allow_nan=False, separators=(",", ":")), encoding="utf-8")
            files.append(filename)
        return report, files


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "facilityId", "startAt", "stepSeconds", "halfThicknessCells", "phases",
                  "targetMoistureDryBasis", "maxGradientDryBasis", "evaporationKJPerKg", "lumber"),
                 ("heater", "availableHeaterW", "minimumDryingTemperatureC"))
    integer(job["schemaVersion"], 1, 1)
    facility = job["facilityId"]
    if not isinstance(facility, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", facility):
        raise ValueError("Wood drying needs a stable facility ID")
    label = job["startAt"]
    if not isinstance(label, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", label):
        raise ValueError("Wood drying requires a whole-second UTC clock")
    datetime.fromisoformat(label)
    dt = integer(job["stepSeconds"], 30, 7200)
    cells = integer(job["halfThicknessCells"], 4, 64)
    target = scalar(job["targetMoistureDryBasis"], .01, 1)
    gradient_limit = scalar(job["maxGradientDryBasis"], .001, 3)
    latent_kj = scalar(job["evaporationKJPerKg"], 2000, 3500)
    phases = job["phases"]
    if not isinstance(phases, list) or not 1 <= len(phases) <= 32:
        raise ValueError("Provide 1 to 32 kiln phases")
    schedule = []
    steps = 0
    for phase in phases:
        record(phase, ("steps", "airTemperatureC", "relativeHumidity", "effectiveDiffusivityM2S",
                       "surfaceExchangeMPerSecond"))
        length = integer(phase["steps"], 1, 4000 - steps)
        steps += length
        temperature = scalar(phase["airTemperatureC"], 0, 100)
        humidity = scalar(phase["relativeHumidity"], .02, .98)
        schedule.append((length, temperature, humidity, scalar(phase["effectiveDiffusivityM2S"], 1e-13, 1e-7),
                         scalar(phase["surfaceExchangeMPerSecond"], 0, .1)))
    lumber = job["lumber"]
    if not isinstance(lumber, list) or len(lumber) > 256 or len(lumber) * steps > 100000:
        raise ValueError("Kiln jobs support up to 256 lots and 100000 lot-steps")
    lots = [LumberLot(lot, cells) for lot in lumber]
    if len({lot.name for lot in lots}) != len(lots):
        raise ValueError("Kiln lots require unique IDs")
    if "availableHeaterW" in job and ("heater" not in job or job["availableHeaterW"] is None):
        raise ValueError("Kiln grid limits require a defined heater and a valid power series")
    if "minimumDryingTemperatureC" in job and ("heater" not in job or job["minimumDryingTemperatureC"] is None):
        raise ValueError("Adaptive drying requires a defined heater and minimum temperature")
    heater = (ElectricKiln(job["heater"], job.get("availableHeaterW"), dt, steps, latent_kj,
                           job.get("minimumDryingTemperatureC"))
              if "heater" in job else None)
    index = 0
    for count, temperature, humidity, diffusion, exchange in schedule:
        emc = equilibrium(temperature, humidity)
        for _ in range(count):
            if heater is None:
                states = [lot.trial(dt, emc, diffusion, exchange) for lot in lots]
            else:
                states, emc = heater.step(lots, index, temperature, humidity, diffusion, exchange)
            index += 1
            for lot, state in zip(lots, states, strict=True):
                lot.advance(state, index * dt, emc)
    outputs = [lot.result(target, gradient_limit, latent_kj) for lot in lots]
    with Path("wood-kiln-moisture.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["jobId", "elapsedSeconds", "meanMoistureDryBasis", "coreMoistureDryBasis",
                         "surfaceMoistureDryBasis", "waterKg", "equilibriumMoistureDryBasis"])
        for lot in lots:
            writer.writerows(lot.trace)
    totals = {key: math.fsum(lot[key] for lot in outputs) for key in (
        "dryWoodKg", "initialWaterKg", "finalWaterKg", "evaporatedWaterKg", "absorbedWaterKg",
        "waterBalanceErrorKg", "evaporationThermalKWh")}
    report = {"schema": "panai.wood-kiln-result.v1", "facilityId": facility, "startAt": label,
              "durationSeconds": steps * dt, "processedLots": len(outputs),
              "passedLots": sum(lot["targetMet"] for lot in outputs), "totals": totals}
    filename = "wood-kiln-result.json"
    files = [request.name, filename, "wood-kiln-moisture.csv"]
    if heater is not None:
        report["heater"], heater_files = heater.write(facility, label)
        files.extend(heater_files)
    Path(filename).write_text(json.dumps({**report, "lots": outputs}, allow_nan=False, separators=(",", ":")),
                              encoding="utf-8")
    return {**report, "files": files}
