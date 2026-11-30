"""Build bounded SPICE transient and AC decks from typed circuit and KiCad data."""

import csv
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess
from xml.etree import ElementTree


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
PASSIVE_LIMITS = {"R": (1e-6, 1e15), "C": (1e-15, 1e3), "L": (1e-15, 1e6)}
PREFIX = {"": 1., "r": 1., "k": 1e3, "meg": 1e6, "g": 1e9, "t": 1e12,
          "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", value):
        raise ValueError("Expected a stable circuit, component or netlist identifier")
    return value


def net_label(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 128 or
            any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("Expected a circuit net name")
    return value


def passive_value(label, kind):
    if not isinstance(label, str):
        raise ValueError("Missing passive component value")
    label = re.sub(r"\s+", "", label.strip()).replace("Ω", "ohm").replace("µ", "u").replace("μ", "u")
    if kind == "R":
        label = re.sub(r"ohms?$", "", label, flags=re.IGNORECASE)
    elif label.lower().endswith({"C": "f", "L": "h"}[kind]) and len(label) > 1:
        label = label[:-1]
    match = re.fullmatch(r"([0-9]+)([rRkKmMmunpfµ])([0-9]+)", label)
    if match:
        first, prefix, fractions = match.groups()
        return float(first + "." + fractions) * (1e6 if prefix == "M" else PREFIX[prefix.lower()])
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]*)?|\.[0-9]+)([eE][+-]?[0-9]+|meg|[RrKkMmGgTtuUnNpPfF])?", label)
    if not match:
        raise ValueError(f"Unsupported KiCad passive value {label!r}")
    value, suffix = match.groups()
    if suffix and suffix[0].lower() == "e":
        return float(value + suffix)
    return float(value) * (1e6 if suffix == "M" else PREFIX[(suffix or "").lower()])


def registered_netlist(uid):
    setting = Path(os.environ.get("PANAI_CIRCUIT_REGISTRY", ""))
    if not setting.is_absolute() or not setting.is_file():
        raise ValueError("Set PANAI_CIRCUIT_REGISTRY to an absolute netlist registry path")
    registry = setting.resolve(strict=True)
    with registry.open("rb") as stream:
        raw = stream.read(131073)
    if len(raw) > 131072:
        raise ValueError("Circuit registry exceeds its size limit")
    entries = json.loads(raw, object_pairs_hook=unique_object)
    if not isinstance(entries, dict) or uid not in entries:
        raise ValueError("Unknown registered KiCad XML netlist")
    entry = record(entries[uid], ("file", "sha256"))
    if not isinstance(entry["file"], str):
        raise ValueError("Expected a registry-relative XML file")
    relative = Path(entry["file"])
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".xml":
        raise ValueError("Expected a registry-relative XML file")
    path = (registry.parent / relative).resolve(strict=True)
    if not path.is_file() or registry.parent not in path.parents:
        raise ValueError("KiCad netlist escaped its registry directory")
    with path.open("rb") as stream:
        data = stream.read(2097153)
    checksum = hashlib.sha256(data).hexdigest()
    if len(data) > 2097152 or checksum != entry["sha256"]:
        raise ValueError("KiCad netlist exceeds its size limit or its checksum changed")
    contents = data.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)", contents, re.IGNORECASE):
        raise ValueError("KiCad netlists must not contain XML document declarations")
    root = ElementTree.fromstring(contents)
    if root.tag != "export" or root.find("components") is None or root.find("nets") is None:
        raise ValueError("Expected a native KiCad XML netlist")
    pins = {}
    names = set()
    for net in root.findall("./nets/net"):
        name = net_label(net.get("name"))
        if name in names:
            raise ValueError("Duplicate KiCad net name")
        names.add(name)
        for node in net.findall("node"):
            key = (node.get("ref"), node.get("pin"))
            if key in pins:
                raise ValueError("Duplicate KiCad component pin assignment")
            pins[key] = name
    elements, ids = [], set()
    for component in root.findall("./components/comp"):
        ref = identifier(component.get("ref"))
        kind = ref[0].upper()
        if kind not in PASSIVE_LIMITS or ref in ids or not all((ref, pin) in pins for pin in ("1", "2")):
            raise ValueError(f"KiCad component {ref} needs a supported two-terminal R, C or L")
        ids.add(ref)
        elements.append({"id": ref, "kind": kind, "positive": pins[(ref, "1")], "negative": pins[(ref, "2")],
                         "valueSI": passive_value(component.findtext("value"), kind)})
    if not elements:
        raise ValueError("KiCad netlist has no passive components")
    return elements, checksum


def source_value(spec, stop):
    if "valueSI" in spec and "points" not in spec:
        return format(scalar(spec["valueSI"], -1e6, 1e6), ".16g")
    points = spec.get("points")
    if "valueSI" in spec or not isinstance(points, list) or not 2 <= len(points) <= 512:
        raise ValueError("A source requires a DC value or two to 512 PWL points")
    terms = []
    previous = -1.
    for index, point in enumerate(points):
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("PWL points require time and amplitude")
        time, amplitude = scalar(point[0], 0, stop), scalar(point[1], -1e6, 1e6)
        if time <= previous or (index == 0 and time != 0):
            raise ValueError("PWL points must start at zero and increase strictly")
        previous = time
        terms.extend((format(time, ".16g"), format(amplitude, ".16g")))
    return "PWL(" + " ".join(terms) + ")"


def ac_sweep(spec):
    record(spec, ("scale", "points", "startHz", "stopHz"))
    scale, count = spec["scale"], spec["points"]
    if scale not in ("lin", "dec", "oct") or type(count) is not int or not 2 <= count <= 10000:
        raise ValueError("Choose lin, dec or oct with 2 to 10000 points")
    start = scalar(spec["startHz"], 1e-6, 1e11)
    stop = scalar(spec["stopHz"], start, 1e12)
    if stop <= start:
        raise ValueError("AC stop frequency must exceed the start frequency")
    base = 10 if scale == "dec" else 2
    intervals = count if scale == "lin" else 1 + count * math.log(stop / start, base)
    if intervals > 20000 or (scale != "lin" and intervals < 2):
        raise ValueError("Choose an AC sweep with 2 to 20000 output frequencies")
    return scale, count, start, stop


def diode_model(model):
    record(model, ("saturationA", "ideality"), ("seriesOhm", "junctionCapF"))
    terms = {"IS": scalar(model["saturationA"], 1e-24, 1.),
             "N": scalar(model["ideality"], .1, 10.),
             "RS": scalar(model.get("seriesOhm", 0), 0, 1e8),
             "CJO": scalar(model.get("junctionCapF", 0), 0, 1.)}
    return " ".join(f"{key}={value:.16g}" for key, value in terms.items())


def deck_for(elements, probes, ground, analysis, stop, heat_ids, switches):
    if not 1 <= len(elements) <= 512 or not isinstance(probes, list) or not 1 <= len(probes) <= 32:
        raise ValueError("Provide 1 to 512 circuit elements and 1 to 32 voltage probes")
    ids = set()
    aliases = {ground: "0"}
    lines, currents, models = ["PanAI typed circuit"], [], []
    heat_resistors = {}
    switched = set()
    driven, ac_driven, has_ground = False, False, False
    ac = analysis.startswith("ac ")
    for index, spec in enumerate(elements, 1):
        record(spec, ("id", "kind", "positive", "negative"), ("valueSI", "points", "acMagnitude", "acPhaseDeg", "model"))
        uid = identifier(spec["id"])
        if uid.lower() in ids:
            raise ValueError(f"Duplicate component {uid}")
        ids.add(uid.lower())
        kind = spec["kind"]
        if kind not in ("R", "C", "L", "V", "I", "D"):
            raise ValueError("Circuit element must be R, C, L, V, I or D")
        nets = [net_label(spec[key]) for key in ("positive", "negative")]
        if nets[0] == nets[1]:
            raise ValueError(f"Circuit element {uid} connects to the same net twice")
        node_a, node_b = (aliases.setdefault(net, f"n{len(aliases)}") for net in nets)
        has_ground = has_ground or "0" in (node_a, node_b)
        name = f"{kind}{index}"
        if kind in ("V", "I"):
            record(spec, ("id", "kind", "positive", "negative"),
                   ("valueSI", "acMagnitude", "acPhaseDeg") if ac else ("valueSI", "points"))
            if ac:
                value = f"DC {scalar(spec.get('valueSI', 0), -1e6, 1e6):.16g}"
                if "acMagnitude" in spec:
                    magnitude = scalar(spec["acMagnitude"], 1e-15, 1e6)
                    phase = scalar(spec.get("acPhaseDeg", 0), -360, 360)
                    value += f" AC {magnitude:.16g} {phase:.16g}"
                    ac_driven = True
                elif "acPhaseDeg" in spec:
                    raise ValueError("AC phase requires a source amplitude")
            else:
                value = source_value(spec, stop)
            driven = True
            if kind == "V":
                currents.append((uid, f"i({name.lower()})"))
        elif kind == "D":
            record(spec, ("id", "kind", "positive", "negative", "model"))
            value = f"diode{index}"
            models.append(f".model {value} D ({diode_model(spec['model'])})")
        else:
            record(spec, ("id", "kind", "positive", "negative", "valueSI"))
            value = format(scalar(spec["valueSI"], *PASSIVE_LIMITS[kind]), ".16g")
            if uid in heat_ids:
                if kind != "R":
                    raise ValueError("Circuit heat pickup supports constant-resistance elements")
                heat_resistors[uid] = (node_a, node_b, float(value))
        if uid in switches:
            if kind != "V" or "points" in spec:
                raise ValueError("A series interlock requires an independent DC voltage source")
            gate, on, off = switches[uid]
            internal, control, model = f"sw_internal{index}", f"sw_control{index}", f"sw_model{index}"
            lines.extend((f"v_sw{index} {control} 0 {gate}", f"s_sw{index} {internal} {node_a} {control} 0 {model}"))
            models.append(f".model {model} SW (RON={on:.16g} ROFF={off:.16g} VT=0.5 VH=0)")
            node_a = internal
            switched.add(uid)
        lines.append(f"{name} {node_a} {node_b} {value}")
    if set(switches) != switched:
        raise ValueError("Every thermal switch must name a DC voltage source")
    if not driven or not has_ground:
        raise ValueError("A circuit needs a source and a connected ground net")
    if ac and not ac_driven:
        raise ValueError("An AC sweep needs at least one nonzero AC source amplitude")
    names = [net_label(probe) for probe in probes]
    if len(set(names)) != len(names) or any(probe == ground or probe not in aliases for probe in names):
        raise ValueError("Choose distinct existing non-ground voltage probes")
    voltage = [(name, f"v({aliases[name]})") for name in names]
    vectors = [native for _, native in [*voltage, *currents]]
    lines += models + [".control", "set wr_vecnames", "set wr_singlescale", "set numdgt=15", analysis]
    if ac:
        names = []
        for index, vector in enumerate(vectors):
            for part in ("real", "imag"):
                native = f"s{index}_{part}"
                lines.append(f"let {native} = {part}({vector})")
                names.append(native)
        vectors = names
    lines.append("wrdata circuit-native.dat " + " ".join(vectors))
    for index, uid in enumerate(heat_ids):
        if uid not in heat_resistors:
            raise ValueError(f"Heat pickup resistor {uid} is missing")
        node_a, node_b, _ = heat_resistors[uid]
        positive = f"v({node_a})" if node_a != "0" else "0"
        negative = f"v({node_b})" if node_b != "0" else "0"
        lines.append(f"let heatv{index} = {positive} - {negative}")
    if heat_ids:
        lines.append("wrdata circuit-heat-native.dat " + " ".join(f"heatv{i}" for i in range(len(heat_ids))))
    lines += ["quit 0", ".endc", ".end"]
    return lines, voltage, currents, heat_resistors


def run_transient(lines):
    Path("circuit-generated.cir").write_text("\n".join(lines) + "\n", encoding="utf-8")
    executable = Path(os.environ["PANAI_NGSPICE_EXECUTABLE"]).resolve(strict=True)
    version = subprocess.run([executable, "--version"], check=True, capture_output=True, text=True, timeout=5)
    match = re.search(r"ngspice-(\d+(?:\.\d+)*)", version.stdout)
    if not match:
        raise ValueError("Could not read the native ngspice version")
    result = subprocess.run([executable, "-n", "-b", "circuit-generated.cir"], capture_output=True, text=True, timeout=40)
    log = result.stdout + result.stderr
    Path("circuit-native.log").write_text(log, encoding="utf-8")
    if result.returncode or not Path("circuit-native.dat").is_file() or re.search(r"^\s*(?:error|fatal error):", log, re.I | re.M):
        raise ValueError(f"ngspice analysis failed: {log[-1800:]}")
    return match.group(1)


def read_waveforms(voltage, currents, stop):
    combined = [*voltage, *currents]
    minima, maxima = [math.inf] * len(combined), [-math.inf] * len(combined)
    last, count = -1., 0
    with (Path("circuit-native.dat").open(encoding="utf-8") as source,
          Path("circuit-waveforms.csv").open("x", newline="", encoding="utf-8") as stream):
        header = source.readline().lower().split()
        if header != ["time", *(native for _, native in combined)]:
            raise ValueError("ngspice waveform channels do not match the requested signals")
        writer = csv.writer(stream)
        writer.writerow(("timeS", *(f"voltageV:{name}" for name, _ in voltage), *(f"sourceCurrentA:{name}" for name, _ in currents)))
        for line in source:
            time, *sample = map(float, line.split())
            if (count >= 250000 or not 0 <= time <= stop + 1e-10 or time <= last or len(sample) != len(combined) or
                    not all(map(math.isfinite, sample))):
                raise ValueError("Invalid or excessive native waveform samples")
            writer.writerow((time, *sample))
            for index, value in enumerate(sample):
                minima[index], maxima[index] = min(minima[index], value), max(maxima[index], value)
            count += 1
            last = time
    if count < 2 or not math.isclose(last, stop, rel_tol=1e-8, abs_tol=1e-13):
        raise ValueError("ngspice did not finish the requested transient")
    signals = [{"id": name, "unit": "V" if index < len(voltage) else "A", "minimum": minima[index],
                "maximum": maxima[index], "final": sample[index]} for index, (name, _) in enumerate(combined)]
    return count, signals


def heat_clock(spec, stop):
    record(spec, ("resistorIds", "stepSeconds"))
    values = spec["resistorIds"]
    if not isinstance(values, list) or not 1 <= len(values) <= 16:
        raise ValueError("Select 1 to 16 heat pickup resistors")
    names = [identifier(value) for value in values]
    if len(set(names)) != len(names):
        raise ValueError("Heat pickup resistor IDs must be unique")
    step = scalar(spec["stepSeconds"], 1e-12, stop)
    count = round(stop / step)
    if not 1 <= count <= 256 or not math.isclose(step * count, stop, rel_tol=1e-12, abs_tol=1e-15):
        raise ValueError("Circuit heat needs 1 to 256 complete windows")
    return names, stop / count, count


def integrate_heat(circuit, names, step, count, stop, resistors):
    windows = [[0.] * count for _ in names]
    resistance = [resistors[name][2] for name in names]
    index = 0
    with Path("circuit-heat-native.dat").open(encoding="utf-8") as stream:
        header = stream.readline().lower().split()
        if header != ["time", *(f"heatv{i}" for i in range(len(names)))]:
            raise ValueError("Native differential-voltage channels do not match the heat pickups")
        t, *previous = map(float, stream.readline().split())
        if (not math.isfinite(t) or abs(t) > max(1e-15, stop * 1e-12) or len(previous) != len(names) or
                not all(map(math.isfinite, previous))):
            raise ValueError("Native resistor heat data must start at time zero")
        before = 0.
        for sample_index, line in enumerate(stream, 2):
            t, *values = map(float, line.split())
            if sample_index > 250000 or before >= stop or not before < t <= stop + max(1e-15, stop * 1e-10):
                raise ValueError("Native resistor heat time must be increasing and within the transient")
            if len(values) != len(names) or not all(map(math.isfinite, values)):
                raise ValueError("Invalid native resistor voltage data")
            end = min(stop, t)
            cursor = before
            while cursor < end:
                boundary = stop if index == count - 1 else (index + 1) * step
                right = min(end, boundary)
                a, b = (cursor - before) / (end - before), (right - before) / (end - before)
                duration = right - cursor
                for heat, old, new, ohms in zip(windows, previous, values, resistance, strict=True):
                    begin_v = old + a * (new - old)
                    end_v = old + b * (new - old)
                    heat[index] += duration * (begin_v ** 2 + begin_v * end_v + end_v ** 2) / (3 * ohms)
                cursor = right
                if right == boundary:
                    index += 1
            before, previous = end, values
        if index == count - 1 and math.isclose(before, stop, rel_tol=1e-12, abs_tol=1e-15):
            for heat, voltage, ohms in zip(windows, previous, resistance, strict=True):
                heat[index] += (stop - before) * voltage ** 2 / ohms
            index += 1
        if index != count:
            raise ValueError("Native resistor voltage data do not cover every heat window")
    return {"schema": "panai.circuit-resistor-heat.v1", "circuitId": circuit, "stepSeconds": step,
            "steps": count, "resistors": [{"elementId": name, "resistanceOhm": ohms, "energyJ": energy}
                                          for name, ohms, energy in zip(names, resistance, windows, strict=True)]}


def read_frequency_response(voltage, currents, sweep):
    scale, points, start, stop = sweep
    combined = [*voltage, *currents]
    magnitudes, frequencies = [[] for _ in combined], []
    with (Path("circuit-native.dat").open(encoding="utf-8") as source,
          Path("circuit-waveforms.csv").open("x", newline="", encoding="utf-8") as stream):
        expected = ["frequency", *(f"s{i}_{part}" for i in range(len(combined)) for part in ("real", "imag"))]
        if source.readline().lower().split() != expected:
            raise ValueError("Native AC channels do not match the requested signals")
        writer = csv.writer(stream)
        labels = [f"{kind}:{name}" for kind, groups in (("voltageV", voltage), ("sourceCurrentA", currents)) for name, _ in groups]
        writer.writerow(("frequencyHz", *(f"{label}:{key}" for label in labels for key in ("real", "imag", "magnitude", "phaseDeg"))))
        for line in source:
            frequency, *values = map(float, line.split())
            if (len(frequencies) >= 20001 or not math.isfinite(frequency) or frequency <= 0 or
                    (frequencies and frequency <= frequencies[-1]) or frequency > stop * (1 + 1e-9) or
                    len(values) != 2 * len(combined) or not all(map(math.isfinite, values))):
                raise ValueError("Invalid or excessive native AC samples")
            frequencies.append(frequency)
            row = [frequency]
            for index, (real, imag) in enumerate(zip(values[::2], values[1::2], strict=True)):
                magnitude = math.hypot(real, imag)
                magnitudes[index].append(magnitude)
                row.extend((real, imag, magnitude, math.degrees(math.atan2(imag, real)) if magnitude else None))
            writer.writerow(row)
    if len(frequencies) < 2 or not math.isclose(frequencies[0], start, rel_tol=1e-9):
        raise ValueError("Native AC sweep did not start at the requested frequency")
    if scale == "lin":
        if len(frequencies) != points or not math.isclose(frequencies[-1], stop, rel_tol=1e-9):
            raise ValueError("Native linear sweep did not cover its requested points")
    elif frequencies[-1] * (10 if scale == "dec" else 2) ** (1 / points) < stop * (1 - 1e-9):
        raise ValueError("Native logarithmic sweep ended before its requested range")
    signals = [{"id": name, "unit": "V" if i < len(voltage) else "A",
                "magnitudeMinimum": min(magnitudes[i]), "magnitudeMaximum": max(magnitudes[i]),
                "magnitudeFinal": magnitudes[i][-1]} for i, (name, _) in enumerate(combined)]
    return len(frequencies), signals


def digital_thresholds(circuit, spec, voltage, stop):
    record(spec, ("probe", "risingV", "fallingV", "initialState"))
    probe = net_label(spec["probe"])
    if probe not in dict(voltage):
        raise ValueError("Threshold events require a selected voltage probe")
    rise = scalar(spec["risingV"], -1e6, 1e6)
    fall = scalar(spec["fallingV"], -1e6, 1e6)
    state = spec["initialState"]
    if rise <= fall or type(state) is not int or state not in (0, 1):
        raise ValueError("Provide ordered hysteresis limits and a binary initial state")
    end_ps = int((Decimal(str(stop)) * 10**12).to_integral_value(rounding=ROUND_FLOOR))
    changes = []
    with Path("circuit-waveforms.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        first = next(reader)
        old_time, old_value = float(first["timeS"]), float(first[f"voltageV:{probe}"])
        if old_time != 0:
            raise ValueError("Threshold replay requires a native initial sample at time zero")
        state = 1 if old_value >= rise else 0 if old_value <= fall else state
        initial_state = state
        for row in reader:
            time, value = float(row["timeS"]), float(row[f"voltageV:{probe}"])
            threshold = fall if state else rise
            if (state and value <= threshold) or (not state and value >= threshold):
                weight = (threshold - old_value) / (value - old_value)
                crossing = old_time + weight * (time - old_time)
                ticks = int((Decimal(str(crossing)) * 10**12).to_integral_value(rounding=ROUND_CEILING))
                if ticks <= end_ps:
                    if len(changes) >= 2400 or (changes and ticks <= changes[-1][0]):
                        raise ValueError("Circuit threshold events exceed their count or time resolution")
                    state = 1 - state
                    changes.append([ticks, state])
            old_time, old_value = time, value
    return {"schema": "panai.circuit-thresholds.v1", "circuitId": circuit, "probe": probe,
            "risingV": rise, "fallingV": fall, "initialState": initial_state, "stopPs": end_ps,
            "transitions": changes}


def apply_resistor_temperatures(elements, specification):
    if not isinstance(specification, list) or not 1 <= len(specification) <= 16:
        raise ValueError("Provide 1 to 16 resistor temperature adjustments")
    resistors = {element["id"]: element for element in elements if isinstance(element, dict) and element.get("kind") == "R"}
    applied = {}
    for spec in specification:
        record(spec, ("resistorId", "temperatureC", "referenceTemperatureC", "coefficientPerK"))
        name = identifier(spec["resistorId"])
        if name not in resistors or name in applied:
            raise ValueError("Temperature adjustments need known and distinct resistor IDs")
        original = scalar(resistors[name]["valueSI"], *PASSIVE_LIMITS["R"])
        actual = scalar(spec["temperatureC"], -150, 2000)
        reference = scalar(spec["referenceTemperatureC"], -150, 2000)
        coefficient = scalar(spec["coefficientPerK"], -.05, .05)
        effective = scalar(original * (1 + coefficient * (actual - reference)), *PASSIVE_LIMITS["R"])
        applied[name] = {**spec, "referenceOhm": original, "effectiveOhm": effective}
    output = [{**element, "valueSI": applied[element["id"]]["effectiveOhm"]}
              if isinstance(element, dict) and element.get("id") in applied and element.get("kind") == "R"
              else element for element in elements]
    return output, list(applied.values())


def thermal_switches(specification, stop):
    if not isinstance(specification, list) or not 1 <= len(specification) <= 16:
        raise ValueError("Provide 1 to 16 thermal source switches")
    result = {}
    for spec in specification:
        record(spec, ("sourceId", "controlPoints", "onResistanceOhm", "offResistanceOhm"))
        name = identifier(spec["sourceId"])
        if name in result:
            raise ValueError("Thermal switches need distinct DC source IDs")
        on = scalar(spec["onResistanceOhm"], 1e-9, 1e3)
        off = scalar(spec["offResistanceOhm"], 1e3, 1e15)
        gate = source_value({"points": spec["controlPoints"]}, stop)
        if (off <= on or any(type(point[1]) is not int or point[1] not in (0, 1) for point in spec["controlPoints"])):
            raise ValueError("Thermal switches need increasing resistance and binary control levels")
        result[name] = (gate, on, off)
    return result


def run_job(backend, device, request):
    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "circuitId", "groundNet", "probes"),
           ("elements", "kicadNetlistId", "stepSeconds", "stopSeconds", "acSweep", "threshold", "heatLoads",
            "resistorTemperatures", "thermalSourceSwitches"))
    if type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1:
        raise ValueError("Expected circuit schema version 1")
    circuit = identifier(job["circuitId"])
    sweep = None
    if "acSweep" in job:
        if {"stepSeconds", "stopSeconds", "threshold", "heatLoads", "thermalSourceSwitches"} & job.keys():
            raise ValueError("Choose AC sweep or transient settings")
        sweep = ac_sweep(job["acSweep"])
        scale, points, start, stop = sweep
        analysis = f"ac {scale} {points} {start:.16g} {stop:.16g}"
    else:
        step = scalar(job.get("stepSeconds"), 1e-12, 100)
        stop = scalar(job.get("stopSeconds"), step, 1000)
        if stop / step > 20000:
            raise ValueError("Limit the transient to 20000 requested intervals")
        analysis = f"tran {step:.16g} {stop:.16g} 0 {step:.16g}"
    supplied = job.get("elements", [])
    if not isinstance(supplied, list):
        raise ValueError("Circuit elements must be a list")
    components, provenance = [], {}
    if "kicadNetlistId" in job:
        uid = identifier(job["kicadNetlistId"])
        components, digest = registered_netlist(uid)
        provenance = {"kicadNetlistId": uid, "kicadNetlistSha256": digest, "importedComponents": len(components)}
    elements = [*components, *supplied]
    if "resistorTemperatures" in job:
        elements, adjusted = apply_resistor_temperatures(elements, job["resistorTemperatures"])
        provenance["resistorTemperatureAdjustments"] = adjusted
    heat = heat_clock(job["heatLoads"], stop) if "heatLoads" in job else None
    switches = thermal_switches(job["thermalSourceSwitches"], stop) if "thermalSourceSwitches" in job else {}
    deck, voltage, currents, resistors = deck_for(elements, job["probes"], net_label(job["groundNet"]),
                                                analysis, stop, heat[0] if heat else (), switches)
    version = run_transient(deck)
    if sweep:
        count, signals = read_frequency_response(voltage, currents, sweep)
        settings = {"analysis": "ac", "acSweep": job["acSweep"]}
    else:
        count, signals = read_waveforms(voltage, currents, stop)
        settings = {"analysis": "transient", "stopSeconds": stop}
    summary = {"schema": "panai.circuit-result.v1", "circuitId": circuit, "solverVersion": version,
               **settings, "sampleCount": count, "signals": signals, **provenance}
    if switches:
        summary["switchedSupplyIds"] = list(switches)
    files = [request.name, "circuit-generated.cir", "circuit-native.log", "circuit-waveforms.csv", "circuit-summary.json"]
    if heat is not None:
        loads = integrate_heat(circuit, *heat, stop, resistors)
        Path("circuit-resistor-heat.json").write_text(json.dumps(loads, allow_nan=False, separators=(",", ":")),
                                                    encoding="utf-8")
        files.extend(("circuit-resistor-heat.json", "circuit-heat-native.dat"))
        summary["resistorHeatEnergyJ"] = math.fsum(value for row in loads["resistors"] for value in row["energyJ"])
    if "threshold" in job:
        result = digital_thresholds(circuit, job["threshold"], voltage, stop)
        Path("circuit-thresholds.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
        summary["thresholdEventCount"] = len(result["transitions"])
        files.append("circuit-thresholds.json")
    Path("circuit-summary.json").write_text(json.dumps(summary, allow_nan=False, indent=2), encoding="utf-8")
    return {**summary, "files": files}
