"""Build and run a bounded EPA SWMM dynamic-wave rainfall and drainage event."""

import csv
from contextlib import nullcontext
import ctypes
import json
import math
import os
from pathlib import Path
import runpy


helpers = runpy.run_path(str(Path(__file__).with_name("physical_ai_power_grid.py")))
record, scalar, unique_object, identifier = (helpers[key] for key in ("record", "scalar", "unique_object", "identifier"))
ROUTING_TICKS_PER_SECOND = 4


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"Expected integer in [{low}, {high}]")
    return value


def time_label(seconds):
    return f"{seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"


def add_surface_weirs(sections, spec, junctions, outfalls, pipes, rims):
    if not isinstance(spec, dict) or spec.get("exchangeMode", "native-overflow") == "native-overflow":
        return {}
    if spec.get("exchangeMode") != "native-weir":
        raise ValueError("Expected native-overflow or native-weir for SWMM surface exchange")
    coordinates = ("eastingM", "northingM") if "demGrid" in spec else ("row", "column")
    openings = helpers["collection"](spec.get("links"), (1, 24),
                                      (*coordinates, "widthM", "flowCoefficient", "maxCaptureM3S"))
    taken = {name.casefold() for name in (*junctions, *outfalls, *pipes)}
    result = {}
    sections["WEIRS"] = []
    for number, (name, opening) in enumerate(sorted(openings.items()), start=1):
        if name not in junctions or junctions[name]["pondedAreaM2"] != 0:
            raise ValueError("A native surface weir must bind an unponded SWMM junction")
        surcharge = scalar(junctions[name].get("surchargeDepthM"), .01, 100)
        width = scalar(opening["widthM"], .01, 1000)
        coefficient = scalar(opening["flowCoefficient"], .001, 10)
        elevation = junctions[name]["invertM"] + rims[name]
        outfall, weir = f"pan-surface-stage-{number}", f"pan-surface-weir-{number}"
        if outfall in taken or weir in taken:
            raise ValueError("Reserved surface exchange object IDs collide with the drainage network")
        # The outfall flap prevents native reverse flow; inlet capture is budgeted separately.
        sections["OUTFALLS"].append(f"{outfall} {elevation} FIXED {elevation} YES")
        sections["WEIRS"].append(f"{weir} {name} {outfall} TRANSVERSE {rims[name]} {coefficient} NO 0 0 NO")
        sections["XSECTIONS"].append(f"{weir} RECT_OPEN {surcharge} {width} 0 0 1")
        result[name] = (outfall, weir)
    return result


def compile_model(job):
    sections = {}
    rain = job["rainMmPerHour"]
    if not isinstance(rain, list) or not 1 <= len(rain) <= 80:
        raise ValueError("Rain needs 1 to 80 one-minute intensities")
    horizon = len(rain) * 60
    sections["OPTIONS"] = [
        "FLOW_UNITS CMS", "INFILTRATION HORTON", "FLOW_ROUTING DYNWAVE", "ALLOW_PONDING YES",
        "START_DATE 01/01/2000", "START_TIME 00:00:00", "REPORT_START_DATE 01/01/2000",
        # SWMM floors its date difference to whole seconds. Keep the requested integer on that side of the boundary.
        "REPORT_START_TIME 00:00:00", "END_DATE 01/01/2000", f"END_TIME {(horizon + .25) / 3600:.12f}",
        "REPORT_STEP 00:00:10", "WET_STEP 00:00:01", "DRY_STEP 00:00:01",
        f"ROUTING_STEP {1 / ROUTING_TICKS_PER_SECOND}",
        "VARIABLE_STEP 0", "INERTIAL_DAMPING PARTIAL",
    ]
    sections["RAINGAGES"] = ["gage INTENSITY 0:01 1.0 TIMESERIES rain"]
    sections["TIMESERIES"] = [f"rain {time_label(i * 60)} {scalar(value, 0, 2000)}" for i, value in enumerate(rain)]
    sections["TIMESERIES"].append(f"rain {time_label(horizon)} 0")
    junctions = helpers["collection"](job["junctions"], (1, 24), ("invertM", "rimDepthM", "pondedAreaM2"),
                                      ("surchargeDepthM",))
    rim, no_storage = {}, set()
    sections["JUNCTIONS"] = []
    for name, node in junctions.items():
        rim[name] = scalar(node["rimDepthM"], .05, 100)
        elevation = scalar(node["invertM"], -1000, 9000)
        area = scalar(node["pondedAreaM2"], 0, 1e7)
        surcharge = scalar(node.get("surchargeDepthM", 0), 0, 100)
        if area == 0:
            no_storage.add(name)
        sections["JUNCTIONS"].append(f"{name} {elevation} {rim[name]} 0 {surcharge} {area}")
    outfalls = helpers["collection"](job["outfalls"], (1, 8), ("invertM",), ("stageSeriesM", "flapGate"))
    if junctions.keys() & outfalls.keys():
        raise ValueError("Drainage nodes require distinct IDs")
    sections["OUTFALLS"] = []
    for index, (name, node) in enumerate(outfalls.items(), start=1):
        invert = scalar(node["invertM"], -1000, 9000)
        gated = node.get("flapGate", False)
        if type(gated) is not bool:
            raise ValueError("SWMM flap gate flag must be a boolean")
        flag = "YES" if gated else "NO"
        if "stageSeriesM" not in node:
            sections["OUTFALLS"].append(f"{name} {invert} FREE {flag}")
            continue
        series = node["stageSeriesM"]
        if not isinstance(series, list) or not 2 <= len(series) <= 256:
            raise ValueError("Provide 2 to 256 outfall stage samples")
        prev = -1
        stage_id = f"tailwater-{index}"
        for row in series:
            if not isinstance(row, list) or len(row) != 2:
                raise ValueError("Outfall samples require elapsed seconds and stage elevation")
            elapsed, stage = integer(row[0], 0, horizon), scalar(row[1], -1000, 9100)
            if elapsed <= prev:
                raise ValueError("Outfall stage sample times must increase")
            sections["TIMESERIES"].append(f"{stage_id} {time_label(elapsed)} {stage}")
            prev = elapsed
        if series[0][0] != 0 or prev != horizon:
            raise ValueError("Outfall stages must cover the stormwater simulation clock")
        sections["OUTFALLS"].append(f"{name} {invert} TIMESERIES {stage_id} {flag}")
    pipes = helpers["collection"](job["pipes"], (1, 48), ("fromNode", "toNode", "lengthM", "diameterM", "manningN"))
    edges = {name: [] for name in junctions}
    sections["CONDUITS"], sections["XSECTIONS"] = [], []
    for name, pipe in pipes.items():
        upstream, downstream = identifier(pipe["fromNode"]), identifier(pipe["toNode"])
        if upstream not in junctions or downstream not in junctions.keys() | outfalls.keys() or upstream == downstream:
            raise ValueError("Pipe must connect a junction to a distinct drainage node")
        edges[upstream].append(downstream)
        length, diameter, roughness = (scalar(pipe[key], low, high) for key, low, high in (
            ("lengthM", 1, 10000), ("diameterM", .05, 20), ("manningN", .005, .2)))
        sections["CONDUITS"].append(f"{name} {upstream} {downstream} {length} {roughness} 0 0 0 0")
        sections["XSECTIONS"].append(f"{name} CIRCULAR {diameter} 0 0 0 1")
    reaches_outfall = set(outfalls)
    for _ in junctions:
        reaches_outfall.update(node for node, successors in edges.items() if reaches_outfall.intersection(successors))
    if not junctions.keys() <= reaches_outfall:
        raise ValueError("Every junction needs a drainage path to an outfall")
    boundaries = add_surface_weirs(sections, job.get("surfaceCoupling"), junctions, outfalls, pipes, rim)
    catchments = helpers["collection"](job["catchments"], (1, 24), ("drainNode", "areaHa", "widthM", "slopePercent",
                                                                  "imperviousPercent"))
    sections["SUBCATCHMENTS"], sections["SUBAREAS"], sections["INFILTRATION"] = [], [], []
    for name, item in catchments.items():
        outlet = identifier(item["drainNode"])
        if outlet not in junctions:
            raise ValueError("Catchment outlet must identify a junction")
        area, width, slope, impervious = (scalar(item[key], low, high) for key, low, high in (
            ("areaHa", .0001, 1000), ("widthM", .1, 100000), ("slopePercent", .001, 50), ("imperviousPercent", 0, 100)))
        sections["SUBCATCHMENTS"].append(f"{name} gage {outlet} {area} {impervious} {width} {slope} 0")
        sections["SUBAREAS"].append(f"{name} 0.015 0.2 0 2 25 OUTLET")
        sections["INFILTRATION"].append(f"{name} 25 5 4 7 0")
    sections["REPORT"] = ["SUBCATCHMENTS ALL", "NODES ALL", "LINKS ALL"]
    Path("stormwater.inp").write_text("".join(f"[{name}]\n" + "\n".join(rows) + "\n\n"
                                            for name, rows in sections.items()), encoding="ascii")
    return rim, no_storage, horizon, tuple(pipes), boundaries


def native_library():
    lib = ctypes.CDLL(os.environ["PANAI_SWMM_LIBRARY"])
    signatures = {
        "open": ([ctypes.c_char_p] * 3, ctypes.c_int), "start": ([ctypes.c_int], ctypes.c_int),
        "step": ([ctypes.POINTER(ctypes.c_double)], ctypes.c_int),
        "end": ([], ctypes.c_int), "report": ([], ctypes.c_int), "close": ([], ctypes.c_int),
        "getVersion": ([], ctypes.c_int), "getError": ([ctypes.c_char_p, ctypes.c_int], ctypes.c_int),
        "getIndex": ([ctypes.c_int, ctypes.c_char_p], ctypes.c_int),
        "getValue": ([ctypes.c_int, ctypes.c_int], ctypes.c_double),
        "setValue": ([ctypes.c_int, ctypes.c_int, ctypes.c_double], None),
        "getMassBalErr": ([ctypes.POINTER(ctypes.c_float)] * 3, ctypes.c_int),
    }
    api = {}
    for name, (args, result) in signatures.items():
        fn = getattr(lib, "swmm_" + name)
        fn.argtypes, fn.restype = args, result
        api[name] = fn
    if api["getVersion"]() != 52004:
        raise ValueError("Stormwater worker expects native EPA SWMM 5.2.4")
    return api


def solve(rims, no_storage, horizon, report_seconds, pipes, coupling=None, boundaries=None):
    api = native_library()

    def call(name, *args):
        code = api[name](*args)
        if code:
            message = ctypes.create_string_buffer(512)
            api["getError"](message, len(message))
            raise RuntimeError(f"SWMM {name} failed ({code}): {message.value.decode(errors='replace')}")

    try:
        paths = [os.fsencode(Path(name).resolve()) for name in ("stormwater.inp", "stormwater.rpt", "stormwater.out")]
        # The 5.2.4 API accepts full paths; respect the native 259-character file buffer.
        if any(len(path) > 240 for path in paths):
            raise ValueError("SWMM job artifact path is too long")
        call("open", *paths)
        call("start", 1)
        indices = {name: api["getIndex"](2, name.encode("ascii")) for name in rims}
        links = {name: api["getIndex"](3, name.encode("ascii")) for name in pipes}
        exchange_links = {name: (api["getIndex"](2, outfall.encode("ascii")), api["getIndex"](3, weir.encode("ascii")))
                          for name, (outfall, weir) in (boundaries or {}).items()}
        if min(*indices.values(), *links.values(), *(item for link in exchange_links.values() for item in link)) < 0:
            raise RuntimeError("SWMM did not retain all modeled junctions and pipes")
        intervals = {name: [0.] * (horizon // report_seconds) for name in rims}
        overflow_volumes = {name: [0.] * (horizon // report_seconds) for name in sorted(no_storage)}
        reverse = dict.fromkeys(links, 0.)
        surface_series = ({name: [0.] * (horizon // report_seconds) for name in coupling.monitors}
                          if coupling else {})
        previous_overflow = dict.fromkeys(no_storage, 0.)
        with (Path("stormwater-junctions.csv").open("x", newline="", encoding="utf-8") as stream,
              Path("stormwater-pipe-flows.csv").open("x", newline="", encoding="utf-8") as pipe_file,
              (Path("coupled-exchange.csv").open("x", newline="", encoding="utf-8") if coupling else nullcontext()) as exchange):
            writer = csv.writer(stream)
            writer.writerow(("elapsedSeconds", "junctionId", "waterDepthM", "pondedDepthM", "overflowM3S"))
            pipe_writer = csv.writer(pipe_file)
            pipe_writer.writerow(("elapsedSeconds", "pipeId", "signedFlowM3S"))
            if coupling:
                coupling_writer = csv.writer(exchange)
                coupling_writer.writerow(("elapsedSeconds", "junctionId", "initialPipeHeadM", "initialSurfaceDepthM",
                                          "surfaceToSWMMM3", "swmmToSurfaceM3", "appliedTailwaterStageM",
                                          "nativeTailwaterStageM"))
            elapsed = ctypes.c_double()
            ticks = horizon * ROUTING_TICKS_PER_SECOND
            for tick in range(1, ticks + 1):
                if coupling:
                    heads = {name: api["getValue"](304, indices[name]) for name in coupling.grouped}
                    if not all(math.isfinite(value) for value in heads.values()):
                        raise RuntimeError("SWMM returned a nonfinite head at a coupled junction")
                    captured = coupling.capture(heads, previous_overflow)
                    stages = {}
                    for name, (rate, _) in captured.items():
                        api["setValue"](306, indices[name], rate)
                        if name in exchange_links:
                            outfall, _ = exchange_links[name]
                            stage = coupling.water_stage(name)
                            api["setValue"](304, outfall, stage)
                            stages[name] = stage
                call("step", ctypes.byref(elapsed))
                seconds = tick / ROUTING_TICKS_PER_SECOND
                if not math.isclose(elapsed.value * 86400, 0 if tick == ticks else seconds, abs_tol=1e-5):
                    raise RuntimeError("SWMM routing step disagrees with the fixed simulation clock")
                bucket = (tick - 1) // (report_seconds * ROUTING_TICKS_PER_SECOND)
                for name, index in indices.items():
                    depth, overflow = (api["getValue"](prop, index) for prop in (303, 308))
                    if not all(math.isfinite(value) and value >= 0 for value in (depth, overflow)):
                        raise RuntimeError("SWMM returned invalid junction depth or overflow")
                    ponded = max(0., depth - rims[name])
                    intervals[name][bucket] = max(intervals[name][bucket], ponded)
                    if name in overflow_volumes:
                        flow = overflow
                        if name in exchange_links:
                            if overflow > 1e-8:
                                raise ValueError(f"Native weir surcharge depth exceeded at {name}")
                            flow = api["getValue"](410, exchange_links[name][1])
                            if not math.isfinite(flow) or flow < -1e-9:
                                raise RuntimeError("One-way native surface weir reported invalid flow")
                            flow = max(0., flow)
                        overflow_volumes[name][bucket] += flow / ROUTING_TICKS_PER_SECOND
                        previous_overflow[name] = flow
                    writer.writerow((seconds, name, depth, ponded, overflow))
                if coupling:
                    native_stages = {name: api["getValue"](304, outfall) for name, (outfall, _) in exchange_links.items()}
                    if any(not math.isclose(stage, native_stages[name], rel_tol=0, abs_tol=1e-6)
                           for name, stage in stages.items()):
                        raise RuntimeError("SWMM did not apply the supplied surface boundary stage")
                    coupling.route(previous_overflow, bucket)
                    if tick % (report_seconds * ROUTING_TICKS_PER_SECOND) == 0:
                        coupling.record_budget(bucket)
                    for name, cell in coupling.monitors.items():
                        surface_series[name][bucket] = max(surface_series[name][bucket],
                                                          coupling.volume[cell] / coupling.area)
                    for name, (rate, depth) in captured.items():
                        coupling_writer.writerow((seconds, name, heads[name], depth,
                                                   rate * coupling.dt, previous_overflow[name] * coupling.dt,
                                                   stages.get(name), native_stages.get(name)))
                for name, index in links.items():
                    rate = api["getValue"](410, index)
                    if not math.isfinite(rate):
                        raise RuntimeError("SWMM returned nonfinite pipe flow")
                    reverse[name] += max(0., -rate) / ROUTING_TICKS_PER_SECOND
                    pipe_writer.writerow((seconds, name, rate))
        call("end")
        runoff, routing, quality = ctypes.c_float(), ctypes.c_float(), ctypes.c_float()
        call("getMassBalErr", ctypes.byref(runoff), ctypes.byref(routing), ctypes.byref(quality))
        call("report")
    finally:
        api["close"]()
    if not all(math.isfinite(value) and abs(value) <= 2 for value in (runoff.value, routing.value)):
        raise ValueError("SWMM water balance exceeded the 2 percent relative error limit")
    return intervals, overflow_volumes, runoff.value, routing.value, reverse, surface_series


def run_job(_backend, _device, request):
    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "networkId", "sampleSeconds", "rainMmPerHour", "junctions", "outfalls", "pipes", "catchments"),
                 ("surfaceCoupling", "pumpGridW"))
    integer(job["schemaVersion"], 1, 1)
    network = identifier(job["networkId"])
    sample = integer(job["sampleSeconds"], 5, 60)
    rims, no_storage, horizon, pipes, boundaries = compile_model(job)
    if horizon % sample:
        raise ValueError("Stormwater sample interval must divide the event horizon")
    coupling = None
    if "pumpGridW" in job and ("surfaceCoupling" not in job or job["pumpGridW"] is None):
        raise ValueError("Stormwater pump allocation requires a coupled surface and explicit intervals")
    if "surfaceCoupling" in job:
        surface = runpy.run_path(str(Path(__file__).with_name("physical_ai_surface_flood.py")))
        elevations = {item["id"]: item["invertM"] + rims[item["id"]] for item in job["junctions"] if item["id"] in no_storage}
        coupling = surface["SurfaceExchange"](job["surfaceCoupling"], elevations, 1 / ROUTING_TICKS_PER_SECOND,
                                               sample, horizon // sample, job.get("pumpGridW"))
    intervals, overflow, runoff, routing, reverse, surface_series = solve(rims, no_storage, horizon, sample,
                                                                         pipes, coupling, boundaries)
    artifact = {"schema": "panai.stormwater-ponding.v1", "networkId": network, "sampleSeconds": sample,
                "horizonSeconds": horizon, "peakPondedM": intervals}
    Path("stormwater-ponding.json").write_text(json.dumps(artifact, allow_nan=False), encoding="utf-8")
    summary = {"schema": "panai.stormwater-result.v1", "networkId": network, "horizonSeconds": horizon,
               "engineVersion": "5.2.4", "sampleSeconds": sample, "runoffErrorPercent": runoff,
               "routingErrorPercent": routing, "maximumPondedM": {key: max(series) for key, series in intervals.items()},
               "reversePipeVolumeM3": reverse}
    files = [request.name, "stormwater.inp", "stormwater.rpt", "stormwater.out", "stormwater-junctions.csv",
             "stormwater-ponding.json", "stormwater-summary.json", "stormwater-pipe-flows.csv"]
    if coupling:
        summary["surfaceCoupling"] = coupling.write()
        summary["surfaceCoupling"]["exchangeMode"] = "native-weir" if boundaries else "native-overflow"
        if not math.isclose(summary["surfaceCoupling"]["fromSWMMM3"], math.fsum(
                value for series in overflow.values() for value in series), rel_tol=1e-9, abs_tol=1e-8):
            raise ValueError("Coupled exchange did not match the native overflow budget")
        data = {**artifact, "peakPondedM": surface_series}
        Path("coupled-surface-depths.json").write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
        files.extend(("coupled-surface-grid.csv", "coupled-exchange.csv", "coupled-surface-depths.json",
                      "coupled-surface-budget.csv"))
        if coupling.corners is not None:
            files.append("surface-flood-map.geojson")
        if coupling.pumps:
            summary["pumping"], pump_files = coupling.pumps.write(network, "stormwater-pump")
            files.extend(pump_files)
    elif overflow:
        source = {"schema": "panai.stormwater-overflow.v1", "networkId": network,
                  "sampleSeconds": sample, "horizonSeconds": horizon, "volumesM3": overflow}
        Path("stormwater-overflow.json").write_text(json.dumps(source, allow_nan=False), encoding="utf-8")
        files.append("stormwater-overflow.json")
    Path("stormwater-summary.json").write_text(json.dumps(summary, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}
