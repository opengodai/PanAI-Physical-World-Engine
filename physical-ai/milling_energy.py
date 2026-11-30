"""Replay a registered native mill-motion and mill-stock run as a grid load."""

import csv
from datetime import datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, vector, unique_object = (validation[name] for name in ("record", "scalar", "vector", "unique_object"))
MOTION = ("move", "segment", "phase", "start_s", "end_s", "from_x_mm", "from_y_mm", "from_z_mm",
          "to_x_mm", "to_y_mm", "to_z_mm", "peak_mm_s", "accel_mm_s2", "ramp_s", "cruise_s")
REMOVAL = ("move", "segment", "phase", "start_s", "end_s", "removed_mm3", "cumulative_removed_mm3",
           "average_removal_mm3_s", "interference_mm3")
INPUTS = {"motion": ("milling-motion.csv", 16 << 20), "removal": ("milling-removal.csv", 16 << 20),
          "stock": ("milling-stock.json", 65536)}
FEED = {"plunge", "cut"}
RAPID = {"traverse", "retract"}


def identity(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a machine or milling trace ID")
    return value


def bounded_bytes(path, limit):
    if not path.is_file():
        raise ValueError("Expected a regular milling registry or trace file")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Milling trace or registry exceeds its byte budget")
    return raw


def capture_trace(trace):
    registry = Path(os.environ["PANAI_MILLING_ENERGY_REGISTRY"]).resolve(strict=True)
    entries = json.loads(bounded_bytes(registry, 131072), object_pairs_hook=unique_object)
    if not isinstance(entries, dict) or trace not in entries:
        raise ValueError("Unknown registered milling trace")
    fields = record(entries[trace], INPUTS)
    digests = {}
    for key, (destination, limit) in INPUTS.items():
        entry = record(fields[key], ("file", "sha256"))
        if not isinstance(entry["file"], str) or Path(entry["file"]).is_absolute():
            raise ValueError("Expected a registry-relative milling file")
        source = (registry.parent / entry["file"]).resolve(strict=True)
        if registry.parent not in source.parents:
            raise ValueError("Milling trace escaped its registry")
        raw = bounded_bytes(source, limit)
        digest = hashlib.sha256(raw).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"Registered milling {key} SHA-256 changed")
        Path(destination).write_bytes(raw)
        digests[destination] = digest
    return digests


def clock(job):
    spec = record(job, ("startAt", "stepSeconds", "steps"))
    start, step, count = (spec[name] for name in ("startAt", "stepSeconds", "steps"))
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Milling electrical clock needs a whole-second UTC timestamp")
    if type(step) is not int or type(count) is not int or not (1 <= step <= 3600 and 1 <= count <= 256):
        raise ValueError("Milling electrical clock supports 1 to 256 equal intervals")
    datetime.fromisoformat(start) + timedelta(seconds=step * count)
    return start, step, count


def close(first, second):
    return math.isclose(first, second, rel_tol=1e-9, abs_tol=1e-8)


def rows(stream, header):
    reader = csv.DictReader(stream)
    if tuple(reader.fieldnames or ()) != header:
        raise ValueError("Unexpected native milling CSV fields")
    return reader


def segments(stock, horizon, mass, drive_efficiency):
    with Path("milling-motion.csv").open(newline="") as motion, Path("milling-removal.csv").open(newline="") as removal:
        previous, total, endpoint, count = 0., 0., None, 0
        for index, (move, chip) in enumerate(zip(rows(motion, MOTION), rows(removal, REMOVAL), strict=True), start=1):
            if None in move or None in chip or None in move.values() or None in chip.values():
                raise ValueError("Malformed native milling CSV row")
            if any(move[key] != chip[key] for key in MOTION[:5]) or move["move"] != str(index):
                raise ValueError("Motion and material records describe different moves")
            begin, end = (scalar(float(move[key]), 0, horizon) for key in ("start_s", "end_s"))
            phase = move["phase"]
            if begin != previous or begin >= end or phase not in FEED | RAPID:
                raise ValueError("Milling records must cover a continuous clock within the dispatch horizon")
            left, right = [tuple(scalar(float(move[f"{label}_{axis}_mm"]), -1e6, 1e6) for axis in "xyz")
                           for label in ("from", "to")]
            if endpoint is not None and left != endpoint:
                raise ValueError("Milling motion has a discontinuous endpoint")
            displacement = tuple(b - a for a, b in zip(left, right, strict=True))
            path = math.hypot(*displacement)
            peak, accel, ramp, cruise = (scalar(float(move[key]), 0, 1e9) for key in
                                        ("peak_mm_s", "accel_mm_s2", "ramp_s", "cruise_s"))
            span = end - begin
            if (not path or not ramp or not close(peak, accel * ramp) or
                    not close(path, peak * (ramp + cruise)) or not close(span, 2 * ramp + cruise)):
                raise ValueError("Invalid acceleration profile in milling motion")
            removed, accumulated, rate = (scalar(float(chip[key]), 0, 8e18) for key in
                                          ("removed_mm3", "cumulative_removed_mm3", "average_removal_mm3_s"))
            total += removed
            if (float(chip["interference_mm3"]) != 0 or phase in RAPID and removed != 0 or
                    not close(rate * span, removed) or not close(total, accumulated)):
                raise ValueError("Invalid material removal on milling segment")
            kinetic_j = .5 * sum(weight * (peak / 1000 * delta / path) ** 2
                                  for weight, delta in zip(mass, displacement, strict=True)) / drive_efficiency
            previous, endpoint, count = end, right, index
            yield index, begin, end, phase, removed, ramp, kinetic_j, left, right
    if (not count or count != stock.get("completedMoves") or count != stock.get("inputMoves") or
            not close(previous, stock["completedThroughSeconds"]) or not close(total, stock["removedVolumeMm3"])):
        raise ValueError("Milling material receipt does not match the motion and removal histories")


def limited_scale(t, duration, aux, cutting_w, accel_w, limits, step, minimum):
    horizon = len(limits) * step
    first = int(t // step)
    last = first

    def peak_at(scale):
        return aux + cutting_w * scale + accel_w * scale**3

    cap = limits[first]
    while True:
        if peak_at(minimum) > cap:
            return None
        scale = 1.
        if peak_at(scale) > cap:
            lo, hi = minimum, 1.
            for _ in range(40):
                trial = (lo + hi) / 2
                if peak_at(trial) <= cap:
                    lo = trial
                else:
                    hi = trial
            scale = lo
        end = t + duration / scale
        if end > horizon:
            return None
        covered = max(first, math.ceil(end / step) - 1)
        if covered <= last:
            return scale
        cap = min(cap, *limits[last + 1:covered + 1])
        last = covered


def add_interval_power(energy, peak, step, start, end, watts, ramp, acceleration_j):
    cursor = start
    while cursor < end:
        index = int(cursor // step)
        right = min(end, (index + 1) * step)
        left_ramp = min(1., (cursor - start) / ramp) if ramp else 1.
        right_ramp = min(1., (right - start) / ramp) if ramp else 1.
        stationary = watts if isinstance(watts, (int, float)) else watts[index]
        energy[index] += stationary * (right - cursor) + acceleration_j * (right_ramp**2 - left_ramp**2)
        accel_w = 2 * acceleration_j * right_ramp / ramp if left_ramp < 1 else 0.
        peak[index] = max(peak[index], stationary + accel_w)
        cursor = right


def energy_profile(config, stock, step, count, supply=None, move_log=None, checkpoint=None):
    spec = record(config, ("feedAuxW", "rapidAuxW", "standbyW", "specificCutJMm3", "spindleEfficiency",
                           "driveEfficiency", "equivalentAxisMassKg"))
    feed, rapid, standby = (scalar(spec[key], 0, 1e7) for key in ("feedAuxW", "rapidAuxW", "standbyW"))
    spindle = scalar(spec["specificCutJMm3"], 0, 1e4) / scalar(spec["spindleEfficiency"], .01, 1)
    drive_efficiency = scalar(spec["driveEfficiency"], .01, 1)
    mass = vector(spec["equivalentAxisMassKg"], 0, 1e6)
    horizon = step * count
    energy, peak = [[0.] * count for _ in range(2)]
    limits, minimum = supply or ([math.inf] * count, 1.)
    idle = [min(standby, limit) for limit in limits]
    fixed_j = cutting_j = axis_j = idle_j = 0.
    cursor = active_end = waiting = removed_total = prefix_removed = original_end = 0.
    completed = slowed = pauses = 0
    prefix = checkpoint["completedMoves"] if checkpoint else 0
    prefix_end = checkpoint["originalSeconds"] if checkpoint else 0.
    tip = None

    def idle_between(begin, end):
        add_interval_power(energy, peak, step, begin, end, idle, 0., 0.)
        return math.fsum(idle[i] * max(0., min(end, (i + 1) * step) - max(begin, i * step))
                         for i in range(int(begin // step), min(count, math.ceil(end / step))))

    for index, start, end, phase, removed, ramp, acceleration_j, left, right in segments(
            stock, max(horizon, scalar(stock["completedThroughSeconds"], 0, 1e15)), mass, drive_efficiency):
        if tip is None:
            tip = left
        if index <= prefix:
            prefix_removed += removed
            original_end, completed, tip = end, index, right
            continue
        if checkpoint and index == prefix + 1:
            if (not close(prefix_removed, checkpoint["removedMm3"]) or not close(start, prefix_end) or
                    tuple(checkpoint["tipMm"]) != left):
                raise ValueError("Milling checkpoint does not match its native motion and material prefix")
            prefix_end = start
        native_end = end
        start, end = start - prefix_end, end - prefix_end
        if end > horizon:
            raise ValueError("Dispatch horizon is shorter than the remaining nominal milling moves")
        duration = end - start
        aux = feed if phase in FEED else rapid
        cutting = removed * spindle
        if supply is not None:
            before = cursor
            scale = None
            while cursor < horizon:
                scale = limited_scale(cursor, duration, aux, cutting / duration, 2 * acceleration_j / ramp,
                                      limits, step, minimum)
                if scale is not None:
                    break
                cursor = (int(cursor // step) + 1) * step
            if cursor > before:
                pauses += 1
                waiting += cursor - before
                idle_j += idle_between(before, cursor)
                move_log.writerow(("wait", index, phase, before, cursor, 0, 0, *tip))
            if scale is None:
                continue
            start, end = cursor, cursor + duration / scale
            ramp /= scale
            acceleration_j *= scale**2
            slowed += scale < 1.
            move_log.writerow(("move", index, phase, start, end, scale, removed, *right))
        fixed_j += aux * (end - start)
        cutting_j += cutting
        axis_j += acceleration_j
        add_interval_power(energy, peak, step, start, end, aux + cutting / (end - start), ramp, acceleration_j)
        removed_total += removed
        completed, tip = index, right
        original_end = native_end
        cursor = active_end = end
    idle_j += idle_between(cursor, horizon)
    demand_j = math.fsum(energy)
    if not close(demand_j, fixed_j + cutting_j + axis_j + idle_j):
        raise ValueError("Milling electrical energy does not close across dispatch intervals")
    parts = {"activeAuxWh": fixed_j / 3600, "spindleCutWh": cutting_j / 3600,
             "axisAccelerationWh": axis_j / 3600, "standbyWh": idle_j / 3600, "demandWh": demand_j / 3600}
    progress = {"priorCompletedMoves": prefix, "completedMoves": completed, "newlyCompletedMoves": completed - prefix,
                "priorRemovedMm3": prefix_removed, "jobRemovedMm3": removed_total, "removedMm3": prefix_removed + removed_total}
    outcome = None
    if supply is not None:
        if any(value > cap + 1e-7 for value, cap in zip(peak, limits, strict=True)):
            raise ValueError("Milling replay exceeded a dispatch interval power ceiling")
        planned = stock["completedMoves"]
        outcome = {**progress, "state": "completed" if completed == planned else "incomplete",
                   "plannedMoves": planned, "slowedMoves": slowed,
                   "pauseCount": pauses, "waitingSeconds": waiting, "completedThroughSeconds": active_end,
                   "nextMove": completed + 1 if completed < planned else None, "tipMm": tip,
                   "originalThroughSeconds": original_end, "plannedRemovedMm3": stock["removedVolumeMm3"],
                   "supplyBudgetWh": math.fsum(limits) * step / 3600}
    return energy, peak, active_end, parts, progress, outcome


def load_checkpoint(job, digests, stock, start, power_digest):
    if "checkpoint" not in job:
        return None
    value = record(job["checkpoint"], ("schema", "machineId", "traceId", "inputSha256", "powerSha256",
                                        "notBefore", "completedMoves", "originalSeconds", "tipMm", "removedMm3"))
    if (value["schema"] != "panai.milling-checkpoint.v1" or value["machineId"] != job["machineId"] or
            value["traceId"] != job["traceId"] or value["inputSha256"] != digests or value["powerSha256"] != power_digest):
        raise ValueError("Milling checkpoint identity, trace or power parameters differ from the original job")
    if (not isinstance(value["notBefore"], str) or
            not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value["notBefore"]) or
            datetime.fromisoformat(start) < datetime.fromisoformat(value["notBefore"])):
        raise ValueError("Milling continuation overlaps the original dispatch window")
    if type(value["completedMoves"]) is not int or not 0 <= value["completedMoves"] < stock["completedMoves"]:
        raise ValueError("Expected a partial milling prefix")
    scalar(value["originalSeconds"], 0, stock["completedThroughSeconds"])
    scalar(value["removedMm3"], 0, stock["removedVolumeMm3"] + 1e-8)
    vector(value["tipMm"], -1e6, 1e6)
    return value


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "machineId", "traceId", "electricalClock", "power"),
                 ("gridSupply", "expectedTraceSha256", "reservationFloorW", "checkpoint"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected milling energy schema version 1")
    machine, trace = identity(job["machineId"]), identity(job["traceId"])
    reservation_floor = scalar(job.get("reservationFloorW", 0), 0, 1e9)
    start, step, count = clock(job["electricalClock"])
    digests = capture_trace(trace)
    if "expectedTraceSha256" in job and job["expectedTraceSha256"] != digests:
        raise ValueError("Milling replay trace differs from the original dispatch load trace")
    stock = json.loads(Path("milling-stock.json").read_bytes(), object_pairs_hook=unique_object)
    if not isinstance(stock, dict) or stock.get("schema") != "panai.mill-stock.v1" or stock.get("status") != "completed":
        raise ValueError("Milling electrical replay requires a completed stock receipt")
    power_digest = hashlib.sha256(json.dumps(job["power"], sort_keys=True, separators=(",", ":"), allow_nan=False)
                                  .encode("utf-8")).hexdigest()
    checkpoint = load_checkpoint(job, digests, stock, start, power_digest)
    extra_files = []
    if "gridSupply" in job:
        supply = record(job["gridSupply"], ("availableW", "minimumSpeedScale"))
        if not isinstance(supply["availableW"], list) or len(supply["availableW"]) != count:
            raise ValueError("Milling supply must cover every interval of the replay clock")
        limits = [scalar(watts, 0, 1e9) for watts in supply["availableW"]]
        minimum = scalar(supply["minimumSpeedScale"], .1, 1.)
        with Path("milling-dispatch-moves.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("event", "move", "phase", "startSeconds", "endSeconds", "speedScale",
                             "removedMm3", "tipXmm", "tipYmm", "tipZmm"))
            energy, peaks, duration, parts, progress, outcome = energy_profile(job["power"], stock, step, count,
                                                                                (limits, minimum), writer, checkpoint)
        next_checkpoint = None
        if outcome["state"] == "incomplete":
            next_window = datetime.fromisoformat(start) + timedelta(seconds=step * count)
            next_checkpoint = {"schema": "panai.milling-checkpoint.v1", "machineId": machine, "traceId": trace,
                               "inputSha256": digests, "powerSha256": power_digest,
                               "notBefore": next_window.isoformat(timespec="seconds").replace("+00:00", "Z"),
                               "completedMoves": outcome["completedMoves"], "originalSeconds": outcome["originalThroughSeconds"],
                               "tipMm": outcome["tipMm"], "removedMm3": outcome["removedMm3"]}
        Path("milling-dispatch.json").write_text(json.dumps({"schema": "panai.milling-dispatch.v1", "machineId": machine,
            "traceId": trace, "inputSha256": digests, **outcome, "checkpoint": next_checkpoint}, allow_nan=False), encoding="utf-8")
        extra_files.extend(("milling-dispatch.json", "milling-dispatch-moves.csv"))
    else:
        energy, peaks, duration, parts, progress, outcome = energy_profile(job["power"], stock, step, count,
                                                                            checkpoint=checkpoint)
    intervals = [[i * step, step, joules / step] for i, joules in enumerate(energy)]
    if any(not 0 <= row[2] <= 1e9 for row in intervals):
        raise ValueError("Milling power exceeds the electrical load contract")
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "milling-machine", "sourceId": machine,
            "startAt": start, "horizonSeconds": step * count, "energyWh": parts["demandWh"], "intervals": intervals}
    Path("milling-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
    if not outcome:
        reserve = [max(reservation_floor, value) for value in peaks]
        if any(not 0 <= value <= 1e9 for value in reserve):
            raise ValueError("Milling capacity exceeds the electrical load contract")
        reservation = {**load, "sourceKind": "milling-reservation", "energyWh": math.fsum(reserve) * step / 3600,
                       "intervals": [[index * step, step, watts] for index, watts in enumerate(reserve)]}
        Path("milling-power-reservation.json").write_text(json.dumps(reservation, allow_nan=False), encoding="utf-8")
        extra_files.append("milling-power-reservation.json")
    with Path("milling-power-profile.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("startSeconds", "durationSeconds", "meanW", "peakW"))
        writer.writerows((*interval, peak) for interval, peak in zip(intervals, peaks, strict=True))
    summary = {"schema": "panai.milling-energy.v1", "machineId": machine, "traceId": trace, "startAt": start,
               "stepSeconds": step, "steps": count, "cycleSeconds": duration,
               "moves": progress["newlyCompletedMoves"], "removedMm3": progress["jobRemovedMm3"],
               "peakW": max(peaks),
               "dispatchPeakMeanW": max(row[2] for row in intervals), "inputSha256": digests, **parts}
    if outcome:
        summary["dispatch"] = outcome
    if checkpoint:
        summary["continuation"] = progress
    Path("milling-energy-summary.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**summary, "files": [request.name, *digests, "milling-electrical-load.json", "milling-power-profile.csv",
                                 "milling-energy-summary.json", *extra_files]}
