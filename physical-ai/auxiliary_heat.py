"""Reserve auxiliary electric heat from an analytic, time-resolved thermal shortfall."""

from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[key] for key in ("record", "scalar", "unique_object"))


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Auxiliary heat needs stable heater and storage IDs")
    return value


def delta_kernel(time, decay):
    return -math.expm1(-decay * time) / decay if decay else time


def integrated_kernel(time, decay):
    x = decay * time
    if x < .001:
        return time ** 2 * (.5 - x / 6 + x ** 2 / 24 - x ** 3 / 120)
    return (time - delta_kernel(time, decay)) / decay


class Deficit:
    def __init__(self, duration, initial, slope, decay, minimum_temperature):
        self.duration, self.initial, self.slope, self.decay = duration, initial, slope, decay
        self.minimum_temperature = minimum_temperature

    def watts(self, time):
        return self.initial + self.slope * delta_kernel(time, self.decay)

    def segment(self, offset, duration):
        return Deficit(duration, self.watts(offset), self.slope * math.exp(-offset * self.decay), self.decay,
                       self.minimum_temperature)

    def joules(self, time):
        return self.initial * time + self.slope * integrated_kernel(time, self.decay)

    def delivered(self, cap):
        stop = self.watts(self.duration)
        if min(self.initial, stop) >= cap:
            return cap * self.duration
        if max(self.initial, stop) <= cap:
            return max(0., self.joules(self.duration))
        rising = self.slope > 0
        low, high = 0., self.duration
        for _ in range(48):
            middle = (low + high) / 2
            if (self.watts(middle) < cap) == rising:
                low = middle
            else:
                high = middle
        crossing = (low + high) / 2
        tail = self.duration - crossing
        return (self.joules(crossing) + cap * tail if rising else
                cap * crossing + self.segment(crossing, tail).joules(tail))


def windowed_deficit(profile, step):
    record(profile, ("schema", "bufferId", "startAt", "durationSeconds", "unservedDemandJ", "segments"))
    if profile["schema"] != "panai.thermal-shortfall.v1":
        raise ValueError("Auxiliary heat requires an analytic thermal shortfall")
    source = identity(profile["bufferId"])
    start = profile["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Auxiliary heat requires a whole-second UTC origin")
    datetime.fromisoformat(start)
    duration = scalar(profile["durationSeconds"], 1, 256 * 3600)
    count = round(duration / step)
    if not 1 <= count <= 256 or not math.isclose(count * step, duration, rel_tol=0, abs_tol=1e-8):
        raise ValueError("Auxiliary heat requires a complete electrical clock of up to 256 windows")
    duration = count * step
    rows = profile["segments"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4096:
        raise ValueError("Expected bounded analytic deficit segments")
    windows = [[] for _ in range(count)]
    cursor = 0.
    index = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 5:
            raise ValueError("Deficit segment needs duration, initial power, slope, decay and minimum temperature")
        elapsed, initial, slope, decay, minimum = row
        elapsed = scalar(elapsed, 0, duration)
        deficit = Deficit(elapsed, scalar(initial, 0, 1e9), scalar(slope, -1e24, 1e24), scalar(decay, 0, 1e9),
                          scalar(minimum, 200, 600))
        endpoint = deficit.watts(elapsed)
        if not elapsed or not -1e-6 <= endpoint <= 1e9:
            raise ValueError("Thermal deficit segments must carry finite nonnegative power")
        end = cursor + elapsed
        if end > duration + 1e-7:
            raise ValueError("Deficit segments exceed the original heat clock")
        left = cursor
        while left < min(end, duration):
            boundary = (index + 1) * step
            right = min(end, boundary, duration)
            windows[index].append(deficit.segment(left - cursor, right - left))
            left = right
            if left == boundary:
                index += 1
        cursor = end
    energy = math.fsum(piece.joules(piece.duration) for window in windows for piece in window)
    if (not math.isclose(cursor, duration, rel_tol=0., abs_tol=1e-7) or not all(windows) or
            not math.isclose(energy, scalar(profile["unservedDemandJ"], 0, 1e18), rel_tol=1e-8, abs_tol=1e-4)):
        raise ValueError("Analytic shortfall does not reconcile with its heat ledger or clock")
    return source, start, windows


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "heaterId", "stepSeconds", "thermalEfficiency", "ratedElectricalW",
                  "maximumDeliveryK", "heatShortfall"),
                 ("availableAuxiliaryW",))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected auxiliary heat schema version 1")
    heater = identity(job["heaterId"])
    step = job["stepSeconds"]
    if type(step) is not int or not 1 <= step <= 3600:
        raise ValueError("Use an integer electrical step from 1 to 3600 seconds")
    efficiency = scalar(job["thermalEfficiency"], .01, 1)
    rating = scalar(job["ratedElectricalW"], 1, 1e8)
    temperature = scalar(job["maximumDeliveryK"], 200, 1000)
    source, start, windows = windowed_deficit(job["heatShortfall"], step)
    eligible = [[piece for piece in window if piece.minimum_temperature <= temperature] for window in windows]
    requested = [min(rating, max((max(piece.initial, piece.watts(piece.duration)) for piece in window), default=0.) / efficiency)
                 for window in eligible]
    replay = "availableAuxiliaryW" in job
    offers = job["availableAuxiliaryW"] if replay else requested
    if not isinstance(offers, list) or len(offers) != len(windows):
        raise ValueError("Electrical offer must cover every original auxiliary heat window")
    powers, caps = [], []
    for reserve, offer in zip(requested, offers, strict=True):
        power = scalar(offer, 0, 1e8 * (1 + 1e-9))
        if power > reserve and not math.isclose(power, reserve, rel_tol=1e-9, abs_tol=1e-7):
            raise ValueError("Grid offer exceeds the original auxiliary heat reservation")
        powers.append(power)
        caps.append(min(power, reserve) * efficiency if power > 1e-9 else 0.)
    bridge = Path(__file__).with_name("physical_ai_thermal_exchange_native.py")
    mode = os.environ.get("PANAI_THERMAL_EXCHANGE_MODE", "auto")
    if _device == "cuda:0":
        if mode not in ("auto", "cuda"):
            raise ValueError("Explicit CUDA execution cannot silently switch to CPU")
        mode = "cuda"
    elif _device != "cpu" or mode not in ("auto", "python", "cpu"):
        raise ValueError("Auxiliary heat supports CPU auto/reference/native or explicit CUDA")
    if mode == "python":
        delivered = None
    elif bridge.is_file():
        native = runpy.run_path(str(bridge))["native_integrals"]
        delivered = native(eligible, caps, mode=mode)
    elif mode in ("cpu", "cuda"):
        raise RuntimeError("Native thermal exchange bridge unavailable")
    else:
        delivered = None
    rows = []
    for index, (window, usable, reserve, power, heat_cap) in enumerate(zip(windows, eligible, requested, powers, caps, strict=True)):
        before = max(0., math.fsum(piece.joules(piece.duration) for piece in window))
        eligible_j = max(0., math.fsum(piece.joules(piece.duration) for piece in usable))
        supplied = (delivered[index] if delivered is not None else
                    math.fsum(piece.delivered(heat_cap) for piece in usable) if heat_cap else 0.)
        electric = supplied / efficiency
        tolerance = max(1e-6, 1e-9 * before)
        if (supplied < -tolerance or supplied > min(before, eligible_j) + tolerance or
                electric > power * step + tolerance / efficiency):
            raise RuntimeError("Auxiliary heat exceeded available electrical energy or process shortfall")
        rows.append({"offsetSeconds": index * step, "reservedW": reserve, "availableW": power,
                     "unservedBeforeJ": before, "auxiliaryHeatJ": supplied, "unservedAfterJ": max(0., before - supplied),
                     "temperatureBlockedJ": max(0., before - eligible_j), "consumedElectricalJ": electric,
                     "conversionLossJ": electric - supplied})
    totals = {key: math.fsum(row[key] for row in rows) for key in (
        "unservedBeforeJ", "auxiliaryHeatJ", "unservedAfterJ", "temperatureBlockedJ", "consumedElectricalJ", "conversionLossJ")}
    report = {"schema": "panai.auxiliary-heat-result.v1", "heaterId": heater, "bufferId": source, "startAt": start,
              "stepSeconds": step, "steps": len(rows), "maximumDeliveryK": temperature,
              "mode": "grid-replay" if replay else "rated-heater",
              "reservedWh": math.fsum(requested) * step / 3600, "totals": totals}
    filename = "auxiliary-heat-result.json"
    Path(filename).write_text(json.dumps({**report, "windows": rows}, allow_nan=False, separators=(",", ":")), encoding="utf-8")
    files = [request.name, filename]
    if not replay:
        load_name = "auxiliary-heat-reservation.json"
        load = {"schema": "panai.electrical-load.v1", "sourceKind": "auxiliary-heat-reservation", "sourceId": heater,
                "startAt": start, "horizonSeconds": step * len(rows), "energyWh": report["reservedWh"],
                "intervals": [[row["offsetSeconds"], step, row["reservedW"]] for row in rows]}
        Path(load_name).write_text(json.dumps(load, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(load_name)
    return {**report, "files": files}
