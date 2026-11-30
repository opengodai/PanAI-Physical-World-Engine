"""Sample native SPICE threshold events and verify the built-in HDL input filter."""

import csv
import json
import os
from pathlib import Path
import re
import runpy
import subprocess


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, unique_object = (validation[name] for name in ("record", "unique_object"))


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected an integer in [{low}, {high}]")
    return value


def sampled_bits(events, period):
    record(events, ("schema", "circuitId", "probe", "risingV", "fallingV", "initialState", "stopPs", "transitions"))
    if events["schema"] != "panai.circuit-thresholds.v1":
        raise ValueError("Expected circuit threshold stimulus")
    state = integer(events["initialState"], 0, 1)
    end = integer(events["stopPs"], period, 10**15)
    count = end // period
    if count > 20000:
        raise ValueError("Choose a sample period yielding 1 to 20000 clock cycles")
    transitions = events["transitions"]
    if not isinstance(transitions, list) or len(transitions) > 2400:
        raise ValueError("Expected a bounded threshold transition sequence")
    previous_time, previous_state = 0, state
    for pair in transitions:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Expected transition time and state")
        time = integer(pair[0], previous_time + 1, end)
        next_state = integer(pair[1], 0, 1)
        if next_state == previous_state:
            raise ValueError("Threshold events must alternate logical state")
        previous_time, previous_state = time, next_state
    index = 0
    bits = []
    for tick in range(1, count + 1):
        while index < len(transitions) and transitions[index][0] <= tick * period:
            state = transitions[index][1]
            index += 1
        bits.append(state)
    return bits


def verilate(bits, stable, period):
    source = Path(__file__).with_name("physical_ai_digital_input.sv")
    Path("digital-input.sv").write_bytes(source.read_bytes())
    Path("digital-stimulus.txt").write_text("".join(f"{bit}\n" for bit in bits), encoding="utf-8")
    executable = Path(os.environ["PANAI_VERILATOR_EXECUTABLE"]).resolve(strict=True)
    version = subprocess.run([executable, "--version"], check=True, capture_output=True, text=True, timeout=8).stdout.strip()
    compiled = subprocess.run([executable, "--binary", "--timing", "-j", "2", "--top-module", "tb",
                               "--Mdir", "digital-obj", f"-GSTABLE_CYCLES={stable}",
                               f"-GSAMPLE_PERIOD_PS=64'd{period}", "digital-input.sv"],
                              capture_output=True, text=True, timeout=45)
    log = compiled.stdout + compiled.stderr
    Path("digital-compile.log").write_text(log, encoding="utf-8")
    if compiled.returncode:
        raise ValueError(f"Verilator compile failed: {log[-1800:]}")
    executed = subprocess.run([Path("digital-obj/Vtb").resolve(strict=True)], capture_output=True, text=True, timeout=15)
    log = executed.stdout + executed.stderr
    Path("digital-simulation.log").write_text(log, encoding="utf-8")
    if executed.returncode:
        raise ValueError(f"Verilator simulation failed: {log[-1800:]}")
    return version


def waveform(bits, period, stable):
    changes = []
    previous_bit = previous_sync = previous_filtered = reference = pending = 0
    with Path("digital-native.csv").open(newline="", encoding="utf-8") as native, Path(
            "digital-waveform.csv").open("x", newline="", encoding="utf-8") as output:
        reader, writer = csv.reader(native), csv.writer(output)
        if next(reader) != ["cycle", "sampleTimePs", "input", "synchronized", "filtered"]:
            raise ValueError("Verilator returned unexpected signal columns")
        writer.writerow(("cycle", "sampleTimePs", "input", "synchronized", "filtered"))
        for index, (bit, row) in enumerate(zip(bits, reader, strict=True)):
            tick, timestamp, stimulus, sync, filtered = map(int, row)
            pending = 0 if previous_sync == reference else pending + 1
            if pending == stable:
                reference, pending = previous_sync, 0
            if (tick, timestamp, stimulus, sync, filtered) != (index, (index + 1) * period, bit, previous_bit, reference):
                raise ValueError(f"Verilator disagrees with the input filter reference at cycle {index}")
            if filtered != previous_filtered:
                changes.append([timestamp, filtered])
            writer.writerow((index, timestamp, stimulus, sync, filtered))
            previous_bit, previous_sync, previous_filtered = bit, sync, filtered
    return changes, reference


def run_job(backend, device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "logicId", "samplePeriodNs", "stableCycles", "stimulus"))
    integer(job["schemaVersion"], 1, 1)
    logic = job["logicId"]
    if not isinstance(logic, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", logic):
        raise ValueError("Expected a stable logic asset ID")
    period = integer(job["samplePeriodNs"], 1, 10**9) * 1000
    stable = integer(job["stableCycles"], 1, 32)
    events = job["stimulus"]
    bits = sampled_bits(events, period)
    version = verilate(bits, stable, period)
    changes, final = waveform(bits, period, stable)
    summary = {"schema": "panai.digital-input-result.v1", "logicId": logic, "sourceCircuitId": events["circuitId"],
               "probe": events["probe"], "nativeVersion": version, "clockPeriodPs": period, "stableCycles": stable,
               "clockCycles": len(bits), "analogTransitionCount": len(events["transitions"]),
               "filteredTransitions": changes, "finalFiltered": final}
    Path("digital-summary.json").write_text(json.dumps(summary, allow_nan=False, indent=2), encoding="utf-8")
    return {**summary, "files": [request.name, "digital-input.sv", "digital-stimulus.txt", "digital-waveform.csv",
                                 "digital-summary.json", "digital-compile.log", "digital-simulation.log"]}
