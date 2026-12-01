"""Confined groundwater flow and conservative chloride transport on a MODFLOW 6 grid."""

import csv
from datetime import date, datetime, timedelta
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess

import numpy as np


validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
record, scalar, unique_object = (validation[name] for name in ("record", "scalar", "unique_object"))
GRAVITY = 9.80665
DAY_SECONDS = 86400


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable groundwater component ID")
    return value


def integer(value, maximum, minimum=0):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Expected an integer in [{minimum}, {maximum}]")
    return value


def geometry(job):
    geology = job.get("geology")
    geometry_fields = ("rows", "columns", "dxM", "dyM")
    grid = record(job["grid"], geometry_fields if "geology" in job else (*geometry_fields, "topM"))
    rows, cols = integer(grid["rows"], 128, 1), integer(grid["columns"], 128, 2)
    dx, dy = (scalar(grid[key], .05, 5000) for key in ("dxM", "dyM"))
    layers = job["layers"]
    if not isinstance(layers, list) or not 1 <= len(layers) <= 24 or len(layers) * rows * cols > 20000:
        raise ValueError("Provide 1 to 24 layers and at most 20000 total grid cells")
    shape = (len(layers), rows, cols)
    thickness, layer_names = [], []
    kx, ky, kz = (np.empty(shape) for _ in range(3))
    for layer, spec in enumerate(layers):
        required = ("id", "kxMS", "kyMS", "kzMS")
        record(spec, required if "geology" in job else (*required, "thicknessM"))
        uid = identifier(spec["id"])
        if uid in layer_names:
            raise ValueError(f"Duplicate rock layer {uid}")
        layer_names.append(uid)
        if "geology" not in job:
            thickness.append(scalar(spec["thicknessM"], .01, 1000))
        for axis, target in (("kxMS", kx), ("kyMS", ky), ("kzMS", kz)):
            target[layer] = scalar(spec[axis], 1e-14, .1)
    if "geology" in job:
        record(geology, ("geologyId", "topM", "bottomsM"))
        identifier(geology["geologyId"])
        surface_rows = geology["bottomsM"]
        if not isinstance(surface_rows, list) or len(surface_rows) != shape[0]:
            raise ValueError("Geology must supply the bottom elevation of every layer")
        slices = []
        for index, values in enumerate([geology["topM"], *surface_rows]):
            if not isinstance(values, list) or len(values) != rows * cols:
                raise ValueError("Geology elevations must cover the complete grid")
            slices.append(np.asarray([scalar(value, -12000 if index == 0 else -36000, 9000)
                                      for value in values]).reshape(rows, cols))
        top, bottom = slices[0], np.stack(slices[1:])
        thickness = -np.diff(np.stack(slices), axis=0)
        if np.any(thickness < .01 - 1e-9) or np.any(thickness > 1000 + 1e-9):
            raise ValueError("Geology surfaces cross or exceed their supported thickness")
    else:
        top = np.full((rows, cols), scalar(grid["topM"], -12000, 9000))
        thickness = np.broadcast_to(np.asarray(thickness)[:, None, None], shape)
        bottom = top - np.cumsum(thickness, axis=0)
    return shape, dx, dy, top, bottom, thickness, layer_names, (kx, ky, kz)


def add_fractures(specs, shape, thickness, conductivities, density, viscosity):
    if not isinstance(specs, list) or len(specs) > 64:
        raise ValueError("Provide at most 64 fracture patches")
    markers = np.full(shape, "", dtype=object)
    effects = []
    names = set()
    for spec in specs:
        record(spec, ("id", "layer", "rowStart", "rowEnd", "columnStart", "columnEnd", "apertureM"))
        uid = identifier(spec["id"])
        if uid in names:
            raise ValueError(f"Duplicate fracture ID {uid}")
        names.add(uid)
        layer = integer(spec["layer"], shape[0] - 1)
        first_row = integer(spec["rowStart"], shape[1] - 1)
        last_row = integer(spec["rowEnd"], shape[1] - 1, first_row)
        first_col = integer(spec["columnStart"], shape[2] - 1)
        last_col = integer(spec["columnEnd"], shape[2] - 1, first_col)
        region = (layer, slice(first_row, last_row + 1), slice(first_col, last_col + 1))
        local_thickness = thickness[region]
        aperture = scalar(spec["apertureM"], 1e-6, min(.01, float(local_thickness.min()) * .1))
        if np.any(markers[region] != ""):
            raise ValueError(f"Fracture {uid} overlaps a previously declared patch")
        markers[region] = uid
        transmissivity = density * GRAVITY * aperture ** 3 / (12 * viscosity)
        fraction = aperture / local_thickness
        for conductivity in conductivities[:2]:
            conductivity[region] = (1 - fraction) * conductivity[region] + transmissivity / local_thickness
        effects.append({"fractureId": uid, "affectedCells": int(markers[region].size),
                        "equivalentTangentialTransmissivityM2S": transmissivity})
    return markers, effects


def boundary_conditions(job, shape):
    heads = record(job["fixedHeads"], (), ("west", "east", "north", "south"))
    if not heads:
        raise ValueError("At least one fixed-head boundary is required")
    layers, rows, cols = shape
    sides = {
        "west": [(k, r, 0) for k in range(layers) for r in range(rows)],
        "east": [(k, r, cols - 1) for k in range(layers) for r in range(rows)],
        "north": [(k, 0, c) for k in range(layers) for c in range(cols)],
        "south": [(k, rows - 1, c) for k in range(layers) for c in range(cols)],
    }
    chd = {}
    for face, value in heads.items():
        level = scalar(value, -12000, 12000)
        for cell in sides[face]:
            if cell in chd and chd[cell] != level:
                raise ValueError("Intersecting fixed-head boundaries disagree at a shared cell")
            chd[cell] = level
    wells = job.get("wells", [])
    if not isinstance(wells, list) or len(wells) > 128:
        raise ValueError("Provide at most 128 wells")
    sinks, names = {}, set()
    for item in wells:
        record(item, ("id", "cell", "flowM3S"))
        uid = identifier(item["id"])
        position = item["cell"]
        if not isinstance(position, list) or len(position) != 3:
            raise ValueError("Well cell must contain layer, row and column")
        cell = tuple(integer(index, size - 1) for index, size in zip(position, shape))
        if uid in names or cell in chd or cell in sinks:
            raise ValueError("Duplicate well ID or occupied well cell")
        names.add(uid)
        sinks[cell] = (uid, scalar(item["flowM3S"], -100, 100))
    return chd, sinks


def confined_storage_config(storage, shape, chd):
    record(storage, ("specificStoragePerM", "initialHeadM"))
    values = storage["specificStoragePerM"]
    if not isinstance(values, list) or len(values) != shape[0]:
        raise ValueError("Provide one positive specific storage value per confined layer")
    specific = np.asarray([scalar(value, 1e-12, .1) for value in values])[:, None, None]
    raw = storage["initialHeadM"]
    if isinstance(raw, list):
        if len(raw) != math.prod(shape):
            raise ValueError("Initial groundwater heads must cover the full layer, row and column grid")
        heads = np.asarray([scalar(value, -12000, 12000) for value in raw]).reshape(shape)
    else:
        heads = np.full(shape, scalar(raw, -12000, 12000))
    for cell, head in chd.items():
        heads[cell] = head
    return np.broadcast_to(specific, shape), heads


def daily_well_rates(wells, series, days):
    names = {uid for uid, _ in wells.values()}
    if not isinstance(series, dict) or not series.keys() <= names:
        raise ValueError("Daily well rates must identify existing wells")
    output = {}
    for uid, rate in wells.values():
        rates = series.get(uid)
        if uid not in series:
            output[uid] = [rate] * days
        elif not isinstance(rates, list) or len(rates) != days:
            raise ValueError(f"Well {uid} requires one flow rate per transport day")
        else:
            output[uid] = [scalar(value, -100, 100) for value in rates]
    return output


def transport_monitors(items, shape):
    if not isinstance(items, list) or len(items) > 64:
        raise ValueError("Provide at most 64 groundwater observation points")
    monitors = {}
    for item in items:
        record(item, ("id", "cell"))
        name = identifier(item["id"])
        cell = item["cell"]
        if name in monitors or not isinstance(cell, list) or len(cell) != 3:
            raise ValueError("Use a unique observation ID and a three-index groundwater cell")
        monitors[name] = tuple(integer(value, bound - 1) for value, bound in zip(cell, shape, strict=True))
    return monitors


def transport_configuration(spec, recharge, shape, chd, wells):
    record(spec, ("startDate", "days", "stepsPerDay", "porosity", "initialChlorideMgL", "boundaryChlorideMgL",
                  "longitudinalDispersivityM", "transverseDispersivityM"),
           ("wellInjectionChlorideMgL", "hydraulicStorage", "wellFlowDailyM3S", "observationCells"))
    start = date.fromisoformat(spec["startDate"])
    days = integer(spec["days"], 730, 1)
    substeps = integer(spec["stepsPerDay"], 24, 1)
    if math.prod(shape) * days * substeps > 1500000:
        raise ValueError("Groundwater transport exceeds the cell-time output budget")
    porosity = scalar(spec["porosity"], .01, .8)
    longitudinal = scalar(spec["longitudinalDispersivityM"], 0, 10000)
    transverse = scalar(spec["transverseDispersivityM"], 0, longitudinal)
    injections = spec.get("wellInjectionChlorideMgL", {})
    rates = daily_well_rates(wells, spec.get("wellFlowDailyM3S", {}), days)
    positive_wells = {uid for uid, values in rates.items() if any(rate > 0 for rate in values)}
    if not isinstance(injections, dict) or injections.keys() != positive_wells:
        raise ValueError("Set chloride concentration for each injection well")
    injections = {uid: scalar(value, 0, 100000) * .001 for uid, value in injections.items()}
    record(recharge, ("fieldId", "cells", "daily"))
    identifier(recharge["fieldId"])
    day_rows = recharge["daily"]
    if not isinstance(day_rows, list) or len(day_rows) != days:
        raise ValueError("Soil recharge must cover each groundwater transport day")
    volumes, masses = [], []
    for index, row in enumerate(day_rows):
        if not isinstance(row, list) or len(row) != 3 or row[0] != (start + timedelta(days=index)).isoformat():
            raise ValueError("Recharge must match the contiguous groundwater calendar")
        volume = scalar(row[1], 0, 1e9)
        mass = scalar(row[2], 0, 1e10)
        if not volume and mass:
            raise ValueError("Recharge solute mass requires recharge water")
        volumes.append(volume)
        masses.append(mass)
    cells = recharge["cells"]
    if not isinstance(cells, list) or not 1 <= len(cells) <= 128:
        raise ValueError("Select 1 to 128 recharge cells")
    weights = {}
    for row in cells:
        record(row, ("row", "column", "fraction"))
        cell = (0, integer(row["row"], shape[1] - 1), integer(row["column"], shape[2] - 1))
        weight = scalar(row["fraction"], 1e-9, 1)
        if cell in chd or cell in weights:
            raise ValueError("Recharge requires distinct top-layer cells outside fixed-head boundaries")
        weights[cell] = weight
    if not math.isclose(math.fsum(weights.values()), 1., abs_tol=1e-9, rel_tol=0):
        raise ValueError("Recharge cell fractions must sum to one")
    storage = confined_storage_config(spec["hydraulicStorage"], shape, chd) if "hydraulicStorage" in spec else None
    return {"start": start, "substeps": substeps, "fieldId": recharge["fieldId"], "weights": weights,
            "volumes": volumes, "masses": masses, "porosity": porosity,
            "initial": scalar(spec["initialChlorideMgL"], 0, 100000) * .001,
            "boundary": scalar(spec["boundaryChlorideMgL"], 0, 100000) * .001,
            "injections": injections, "longitudinal": longitudinal, "transverse": transverse,
            "storage": storage, "wellRates": rates, "monitors": transport_monitors(spec.get("observationCells", []), shape)}


def native_model(flopy, shape, dx, dy, top, bottom, coefficients, chd, wells, transport=None):
    sim = flopy.mf6.MFSimulation(sim_name="groundwater", sim_ws=".")
    if transport:
        sim.simulation_data.float_precision = 15
        sim.simulation_data.float_characters = 25
    periods = [(DAY_SECONDS, transport["substeps"], 1.)] * len(transport["volumes"]) if transport else [(1., 1, 1.)]
    flopy.mf6.ModflowTdis(sim, time_units="SECONDS", nper=len(periods), perioddata=periods)
    model = flopy.mf6.ModflowGwf(sim, modelname="groundwater", save_flows=True)
    storage = transport["storage"] if transport else None
    convergence = {"outer_dvclose": 1e-9, "outer_maximum": 100, "inner_dvclose": 1e-10,
                   "inner_maximum": 500, "rcloserecord": 1e-10}
    if storage is not None:
        convergence.update(outer_dvclose=1e-11, outer_maximum=200, inner_dvclose=1e-12,
                           inner_maximum=1000, rcloserecord=1e-12)
    ims = flopy.mf6.ModflowIms(sim, linear_acceleration="BICGSTAB", **convergence)
    sim.register_ims_package(ims, [model.name])
    layers, rows, cols = shape
    flopy.mf6.ModflowGwfdis(model, length_units="METERS", nlay=layers, nrow=rows, ncol=cols,
                          delr=dx, delc=dy, top=top, botm=bottom)
    initial = storage[1] if storage is not None else math.fsum(chd.values()) / len(chd)
    flopy.mf6.ModflowGwfic(model, strt=initial)
    flopy.mf6.ModflowGwfnpf(model, icelltype=0, k=coefficients[0], k22=coefficients[1], k33=coefficients[2],
                           save_specific_discharge=True, save_flows=True)
    if storage is not None:
        flopy.mf6.ModflowGwfsto(model, iconvert=0, ss=storage[0], sy=0., transient={0: True}, save_flows=True)
    if transport:
        add_native_transport(flopy, sim, model, shape, dx, dy, top, bottom, chd, wells, transport)
    else:
        flopy.mf6.ModflowGwfchd(model, stress_period_data=[(index, level) for index, level in chd.items()], save_flows=True)
        if wells:
            flopy.mf6.ModflowGwfwel(model, stress_period_data=[(index, rate) for index, (_, rate) in wells.items()], save_flows=True)
    save = "ALL" if transport else "LAST"
    flopy.mf6.ModflowGwfoc(model, head_filerecord="groundwater.hds", budget_filerecord="groundwater.cbc",
                         saverecord=[("HEAD", save), ("BUDGET", save)], printrecord=[("BUDGET", "LAST")])
    sim.write_simulation(silent=True)
    executable = Path(os.environ["PANAI_MODFLOW6_EXECUTABLE"]).resolve(strict=True)
    output = subprocess.run([executable], capture_output=True, text=True, timeout=45)
    Path("groundwater-native.log").write_text(output.stdout + output.stderr, encoding="utf-8")
    if output.returncode or "Normal termination of simulation" not in output.stdout:
        raise ValueError(f"MODFLOW 6 failed: {output.stdout[-1600:]} {output.stderr[-600:]}")
    version = re.search(r"^\s*VERSION\s+(6\.\d+(?:\.\d+)+\S*)", output.stdout, re.MULTILINE)
    if not version:
        raise ValueError("Could not read the MODFLOW 6 version from the native run")
    return version.group(1)


def add_native_transport(flopy, sim, flow, shape, dx, dy, top, bottom, chd, wells, config):
    auxiliary = "CHLORIDE"
    flopy.mf6.ModflowGwfchd(flow, pname="HEADS", auxiliary=[auxiliary], save_flows=True,
                           stress_period_data=[(cell, head, config["boundary"]) for cell, head in chd.items()])
    sources = [("HEADS", "AUX", auxiliary)]
    if wells:
        periods = {day: [(cell, config["wellRates"][uid][day], config["injections"].get(uid, 0.))
                         for cell, (uid, _) in wells.items()] for day in range(len(config["volumes"]))}
        flopy.mf6.ModflowGwfwel(flow, pname="WELLS", auxiliary=[auxiliary], save_flows=True,
                               stress_period_data=periods)
        sources.append(("WELLS", "AUX", auxiliary))
    recharge = {}
    for period, (volume, mass) in enumerate(zip(config["volumes"], config["masses"], strict=True)):
        concentration = mass / volume if volume else 0.
        recharge[period] = [(cell, volume * weight / (dx * dy * DAY_SECONDS), concentration)
                            for cell, weight in config["weights"].items()]
    flopy.mf6.ModflowGwfrch(flow, pname="SOIL", auxiliary=[auxiliary], save_flows=True,
                           stress_period_data=recharge)
    sources.append(("SOIL", "AUX", auxiliary))
    gwt = flopy.mf6.ModflowGwt(sim, modelname="chloride", save_flows=True)
    ims = flopy.mf6.ModflowIms(sim, filename="chloride.ims", outer_dvclose=1e-10, outer_maximum=200,
                              inner_dvclose=1e-11, inner_maximum=1000, rcloserecord=1e-12,
                              linear_acceleration="BICGSTAB")
    sim.register_ims_package(ims, [gwt.name])
    layers, rows, cols = shape
    flopy.mf6.ModflowGwtdis(gwt, length_units="METERS", nlay=layers, nrow=rows, ncol=cols,
                           delr=dx, delc=dy, top=top, botm=bottom)
    flopy.mf6.ModflowGwtic(gwt, strt=config["initial"])
    flopy.mf6.ModflowGwtmst(gwt, porosity=config["porosity"], save_flows=True)
    flopy.mf6.ModflowGwtadv(gwt, scheme="UPSTREAM")
    flopy.mf6.ModflowGwtdsp(gwt, alh=config["longitudinal"], ath1=config["transverse"], atv=config["transverse"])
    flopy.mf6.ModflowGwtssm(gwt, sources=sources, save_flows=True)
    flopy.mf6.ModflowGwtoc(gwt, concentration_filerecord="chloride.ucn", budget_filerecord="chloride.cbc",
                         saverecord=[("CONCENTRATION", "ALL"), ("BUDGET", "ALL")], printrecord=[("BUDGET", "LAST")])
    flopy.mf6.ModflowGwfgwt(sim, exgtype="GWF6-GWT6", exgmnamea=flow.name, exgmnameb=gwt.name)


def read_results(flopy, shape, chd, wells, recharge=None, has_storage=False):
    with flopy.utils.HeadFile("groundwater.hds", precision="double") as output:
        heads = output.get_data()
    if heads.shape != shape or not np.isfinite(heads).all() or np.max(np.abs(heads)) >= 1e10:
        raise ValueError("Invalid native confined head field")
    flux = np.full((math.prod(shape), 3), np.nan)
    budget = []
    with flopy.utils.CellBudgetFile("groundwater.cbc", precision="double") as output:
        records = output.get_data(text="DATA-SPDIS")[-1]
        nodes = records["node"].astype(int) - 1
        flux[nodes] = np.column_stack(tuple(records[key] for key in ("qx", "qy", "qz")))
        for kind, cells in (("CHD", chd), ("WEL", wells), ("RCH", recharge)):
            if not cells:
                continue
            used = set()
            for row in output.get_data(text=kind)[-1]:
                cell = tuple(map(int, np.unravel_index(int(row["node"]) - 1, shape)))
                rate = float(row["q"])
                if cell not in cells or cell in used or not math.isfinite(rate):
                    raise ValueError(f"Unexpected native {kind} budget record")
                used.add(cell)
                budget.append((kind, cell, wells[cell][0] if kind == "WEL" else "", rate))
            if used != cells.keys():
                raise ValueError(f"Incomplete native {kind} budget")
        if has_storage:
            storage = output.get_data(text="STO-SS")[-1]
            if storage.shape != shape or not np.isfinite(storage).all():
                raise ValueError("Invalid native confined water storage field")
            budget.extend(("STO-SS", cell, "", float(storage[cell])) for cell in np.ndindex(shape))
    if not np.isfinite(flux).all():
        raise ValueError("Incomplete native specific-discharge field")
    return heads, flux.reshape((*shape, 3)), budget


def pumping_configuration(spec, wells):
    record(spec, ("startAt", "durationSeconds", "pumps"))
    start = spec["startAt"]
    if not isinstance(start, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", start):
        raise ValueError("Pumping startAt must be a UTC timestamp with whole seconds")
    datetime.fromisoformat(start)
    duration = integer(spec["durationSeconds"], 604800, 1)
    expected = {uid for uid, rate in wells.values() if rate < 0}
    pumps = spec["pumps"]
    if not isinstance(pumps, dict) or not expected or pumps.keys() != expected:
        raise ValueError("Provide pump parameters for every extraction well")
    result = {}
    for uid, row in pumps.items():
        record(row, ("dischargeHeadM", "additionalHeadLossM", "pumpEfficiency", "motorEfficiency"))
        result[uid] = (scalar(row["dischargeHeadM"], -12000, 12000), scalar(row["additionalHeadLossM"], 0, 3000),
                       scalar(row["pumpEfficiency"], .01, 1), scalar(row["motorEfficiency"], .01, 1))
    return start, duration, result


def pumping_result(domain, config, heads, budget, density):
    start, duration, pumps = config
    result = []
    for package, cell, uid, rate in budget:
        if package != "WEL" or uid not in pumps:
            continue
        if rate >= 0:
            raise ValueError(f"Native well {uid} did not report extraction")
        discharge, losses, pump_efficiency, motor_efficiency = pumps[uid]
        intake = float(heads[cell])
        lift = discharge - intake + losses
        required_head = max(0., lift)
        hydraulic = density * GRAVITY * (-rate) * required_head
        result.append({"wellId": uid, "flowM3S": -rate, "modeledIntakeHeadM": intake, "dischargeHeadM": discharge,
                       "additionalHeadLossM": losses, "requiredPumpHeadM": required_head, "hydraulicW": hydraulic,
                       "pumpEfficiency": pump_efficiency, "motorEfficiency": motor_efficiency,
                       "electricW": hydraulic / (pump_efficiency * motor_efficiency)})
    power = math.fsum(row["electricW"] for row in result)
    energy = power * duration / 3600
    load = {"schema": "panai.electrical-load.v1", "sourceKind": "groundwater-pumps", "sourceId": domain,
            "startAt": start, "horizonSeconds": duration, "energyWh": energy, "intervals": [[0, duration, power]]}
    Path("groundwater-electrical-load.json").write_text(json.dumps(load, allow_nan=False), encoding="utf-8")
    return {"startAt": start, "durationSeconds": duration, "electricW": power, "energyWh": energy,
            "extractedVolumeM3": math.fsum(row["flowM3S"] for row in result) * duration, "pumps": result}


def confined_storage_step(water, point, old_head, new_head, old_concentration, coefficient, dt):
    rates = water.get_data(text="STO-SS", kstpkper=point)[0]
    if rates.shape != new_head.shape or not np.isfinite(rates).all():
        raise ValueError("Native confined storage returned an invalid cell budget")
    change = -rates * dt
    expected = coefficient * (new_head - old_head)
    if not np.allclose(change, expected, rtol=1e-6, atol=1e-8):
        raise ValueError("Native confined storage does not match specific storage and head change")
    # GWT's MST term uses the previous concentration for elastic water exchanged
    # with storage, in addition to changes in the fixed mobile pore volume.
    return math.fsum(change.flat), math.fsum((change * old_concentration).flat)


def read_transport(flopy, domain, config, shape, dx, dy, thickness, layer_tops, wells):
    periods, substeps = len(config["volumes"]), config["substeps"]
    expected_steps = [(step, day) for day in range(periods) for step in range(substeps)]
    dt = DAY_SECONDS / substeps
    days, water_days, observations = [], [], []
    storage_config = config["storage"]
    elastic_mass = []
    old_concentration = np.full(shape, config["initial"])
    if storage_config is not None:
        specific, old_head = storage_config
        coefficient = specific * thickness * dx * dy
    timeline = "groundwater-chloride-budget.csv"
    with (flopy.utils.CellBudgetFile("groundwater.cbc", precision="double") as water,
          flopy.utils.CellBudgetFile("chloride.cbc", precision="double") as solute,
          flopy.utils.HeadFile("groundwater.hds", precision="double") as heads,
          flopy.utils.HeadFile("chloride.ucn", text="CONCENTRATION", precision="double") as concentration_file):
        if water.get_kstpkper() != expected_steps or solute.get_kstpkper() != expected_steps:
            raise ValueError("Native water and chloride budgets do not match the requested calendar")
        with Path(timeline).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("date", "soilRechargeM3", "rechargeChlorideKg", "allChlorideInputsKg",
                             "allChlorideOutputsKg", "aquiferStorageChangeKg", "balanceResidualKg"))
            for day in range(periods):
                volumes, masses, inflow, outflow, storage = [], [], [], [], []
                water_in_volume, water_out_volume, water_stored, well_extracted = [], [], [], []
                for index in range(substeps):
                    point = (index, day)
                    head = heads.get_data(kstpkper=point)
                    if head.shape != shape or not np.isfinite(head).all() or np.any(head < layer_tops - 1e-6):
                        raise ValueError("Native groundwater head fell outside the confined-model range")
                    recharge = water.get_data(text="RCH", kstpkper=point)[0]
                    cells = {tuple(map(int, np.unravel_index(row["node"] - 1, shape))) for row in recharge}
                    if len(recharge) != len(cells) or cells != config["weights"].keys():
                        raise ValueError("Native recharge records differ from the declared soil cells")
                    volume = math.fsum(recharge["q"]) * dt
                    mass = math.fsum(recharge["q"] * recharge["CHLORIDE"]) * dt
                    volumes.append(volume)
                    masses.append(mass)
                    rates = [float(rate) for rate in water.get_data(text="CHD", kstpkper=point)[0]["q"]]
                    if wells:
                        native_wells = water.get_data(text="WEL", kstpkper=point)[0]
                        observed = {tuple(map(int, np.unravel_index(row["node"] - 1, shape))): float(row["q"])
                                    for row in native_wells}
                        if (len(native_wells) != len(observed) or observed.keys() != wells.keys() or
                                any(not math.isclose(rate, config["wellRates"][wells[cell][0]][day],
                                                     rel_tol=1e-9, abs_tol=1e-12) for cell, rate in observed.items())):
                            raise ValueError("Native well flow changed from the prescribed daily schedule")
                        rates.extend(observed.values())
                        well_extracted.append(math.fsum(max(0., -rate) for rate in observed.values()) * dt)
                    water_in = math.fsum(max(0., rate) for rate in rates) + volume / dt
                    water_out = math.fsum(max(0., -rate) for rate in rates)
                    stored_water = 0.
                    if storage_config is not None:
                        stored_water, elastic_chloride = confined_storage_step(
                            water, point, old_head, head, old_concentration, coefficient, dt)
                        elastic_mass.append(elastic_chloride)
                        old_head = head
                    if not math.isclose(water_in - stored_water / dt, water_out, rel_tol=1e-6, abs_tol=1e-8):
                        raise ValueError("Native groundwater water budget did not close during recharge")
                    water_in_volume.append(water_in * dt)
                    water_out_volume.append(water_out * dt)
                    water_stored.append(stored_water)
                    exchange = solute.get_data(text="SOURCE-SINK MIX", kstpkper=point)[0]["q"]
                    native_storage = solute.get_data(text="STORAGE-AQUEOUS", kstpkper=point)[0]
                    inflow.append(math.fsum(max(0., rate) for rate in exchange) * dt)
                    outflow.append(math.fsum(max(0., -rate) for rate in exchange) * dt)
                    storage.append(-math.fsum(native_storage.flat) * dt)
                    concentration = concentration_file.get_data(kstpkper=point)
                    if (concentration.shape != shape or not np.isfinite(concentration).all() or
                            np.any(concentration < -1e-8)):
                        raise ValueError("Native groundwater chloride concentration is invalid")
                    old_concentration = concentration
                total_water, total_mass, added, removed, stored = map(math.fsum, (volumes, masses, inflow, outflow, storage))
                for actual, expected in ((total_water, config["volumes"][day]), (total_mass, config["masses"][day])):
                    if not math.isclose(actual, expected, rel_tol=1e-8, abs_tol=1e-8):
                        raise ValueError("Native aquifer recharge differs from the supplied soil water or chloride")
                residual = math.fsum((added, -removed, -stored))
                if not math.isclose(added - removed, stored, rel_tol=1e-6, abs_tol=1e-6):
                    raise ValueError("Native daily chloride transport mass did not close")
                stamp = (config["start"] + timedelta(days=day)).isoformat()
                days.append((total_water, total_mass, added, removed, stored, residual))
                writer.writerow((stamp, *days[-1]))
                incoming, outgoing, water_change, extracted = map(
                    math.fsum, (water_in_volume, water_out_volume, water_stored, well_extracted))
                water_days.append((stamp, incoming, outgoing, water_change, incoming - outgoing - water_change,
                                   extracted, float(head.min()), float(head.max())))
                for name, cell in config["monitors"].items():
                    observations.append((stamp, name, *cell, float(head[cell]), 1000 * max(0., float(concentration[cell]))))
    final_mass = float(np.sum(concentration * thickness * dx * dy * config["porosity"]))
    initial_mass = float(np.sum(thickness * dx * dy * config["porosity"])) * config["initial"]
    total_water, total_mass, added, removed, stored, _ = (math.fsum(column) for column in zip(*days, strict=True))
    elastic = math.fsum(elastic_mass)
    residual = math.fsum((initial_mass, added, -removed, -final_mass, -elastic))
    if (not math.isclose(final_mass - initial_mass + elastic, stored, rel_tol=1e-6, abs_tol=1e-6) or
            not math.isclose(residual, 0., abs_tol=1e-6 + 1e-6 * (initial_mass + added))):
        raise ValueError("Native final groundwater concentration does not close with the solute inventory")
    field = "groundwater-chloride-field.csv"
    with Path(field).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("layer", "row", "column", "chlorideMgL"))
        writer.writerows((*cell, 1000 * max(0., float(concentration[cell]))) for cell in np.ndindex(shape))
    result = {"schema": "panai.groundwater-chloride.v1", "domainId": domain, "fieldId": config["fieldId"],
              "startDate": config["start"].isoformat(), "days": periods, "dayBoundary": "UTC",
              "soilRechargeM3": total_water, "rechargeChlorideKg": total_mass, "soluteInKg": added, "soluteOutKg": removed,
              "initialAquiferChlorideKg": initial_mass, "finalAquiferChlorideKg": final_mass,
              "storageChangeKg": stored, "massResidualKg": residual, "peakFinalChlorideMgL": 1000 * float(concentration.max())}
    summary = "groundwater-chloride.json"
    water_report = "groundwater-water-daily.csv"
    with Path(water_report).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("date", "externalInM3", "externalOutM3", "confinedStorageChangeM3",
                         "balanceResidualM3", "wellExtractionM3", "headMinimumM", "headMaximumM"))
        writer.writerows(water_days)
    if storage_config is not None:
        result["confinedStorage"] = {"waterChangeM3": math.fsum(row[3] for row in water_days),
            "waterResidualM3": math.fsum(row[4] for row in water_days), "elasticSoluteStorageChangeKg": elastic}
    result["wellExtractionM3"] = math.fsum(row[5] for row in water_days)
    files = [timeline, field, summary, water_report, "chloride.ucn", "chloride.cbc"]
    if observations:
        filename = "groundwater-observations.csv"
        with Path(filename).open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("date", "observationId", "layer", "row", "column", "headM", "chlorideMgL"))
            writer.writerows(observations)
        files.append(filename)
    Path(summary).write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
    return result, files


def run_job(backend, device, request):
    import flopy

    job = json.loads(request.read_bytes(), object_pairs_hook=unique_object)
    record(job, ("schemaVersion", "domainId", "grid", "layers", "fixedHeads"),
           ("fluid", "fractures", "wells", "geology", "dewateringPower", "chlorideTransport", "soilRecharge"))
    integer(job["schemaVersion"], 1, 1)
    domain = identifier(job["domainId"])
    fluid = record(job.get("fluid", {}), (), ("densityKgM3", "dynamicViscosityPaS"))
    density = scalar(fluid.get("densityKgM3", 998.2), 900, 1200)
    viscosity = scalar(fluid.get("dynamicViscosityPaS", .001002), .0001, .02)
    shape, dx, dy, top, bottom, thickness, layers, coefficients = geometry(job)
    fracture_ids, effects = add_fractures(job.get("fractures", []), shape, thickness, coefficients, density, viscosity)
    chd, wells = boundary_conditions(job, shape)
    pumps = pumping_configuration(job["dewateringPower"], wells) if "dewateringPower" in job else None
    transport = None
    if "soilRecharge" in job or "chlorideTransport" in job:
        if "soilRecharge" not in job or "chlorideTransport" not in job or pumps is not None:
            raise ValueError("Chloride transport requires recharge and its transport clock in a separate flow study")
        transport = transport_configuration(job["chlorideTransport"], job["soilRecharge"], shape, chd, wells)
    layer_tops = np.concatenate((top[None, :, :], bottom[:-1]), axis=0)
    has_storage = transport is not None and transport["storage"] is not None
    if has_storage and np.any(transport["storage"][1] < layer_tops):
        raise ValueError("Initial head falls below the top of a confined aquifer layer")
    version = native_model(flopy, shape, dx, dy, top, bottom, coefficients, chd, wells, transport)
    heads, flux, budget = read_results(flopy, shape, chd, wells, transport["weights"] if transport else None, has_storage)
    if np.any(heads < layer_tops - 1e-6):
        raise ValueError("Native heads fall below the layer top; this confined model cannot represent dewatering")
    inward = math.fsum(max(0., rate) for kind, _, _, rate in budget if kind != "STO-SS")
    outward = math.fsum(max(0., -rate) for kind, _, _, rate in budget if kind != "STO-SS")
    release = math.fsum(rate for kind, _, _, rate in budget if kind == "STO-SS")
    if not math.isclose(inward + release, outward, rel_tol=1e-6, abs_tol=1e-8):
        raise ValueError(f"Native groundwater budget does not close: in={inward:g}, out={outward:g}")
    with Path("groundwater-field.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("layer", "row", "column", "layerId", "fractureId", "xM", "yM", "zM", "headM",
                         "gaugePressurePa", "qxMS", "qyMS", "qzMS", "kxMS", "kyMS", "kzMS"))
        for cell in np.ndindex(shape):
            layer, row, col = cell
            z = bottom[cell] + thickness[cell] / 2
            head = heads[cell]
            writer.writerow((*cell, layers[layer], fracture_ids[cell], (col + .5) * dx, (shape[1] - row - .5) * dy,
                             z, head, (head - z) * density * GRAVITY, *flux[cell],
                             *(axis[cell] for axis in coefficients)))
    with Path("groundwater-budget.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("package", "layer", "row", "column", "wellId", "signedInflowM3S"))
        writer.writerows((kind, *cell, uid, rate) for kind, cell, uid, rate in budget)
    summary = {"schema": "panai.groundwater-result.v1", "domainId": domain, "solverVersion": version,
               "gridShape": shape, "headMinM": float(heads.min()), "headMaxM": float(heads.max()),
               "inflowM3S": inward, "outflowM3S": outward, "balanceResidualM3S": inward + release - outward,
               "netWellInflowM3S": math.fsum(rate for kind, _, _, rate in budget if kind == "WEL"),
               "fractures": effects}
    if has_storage:
        summary["netStorageReleaseM3S"] = release
    if "geology" in job:
        summary["geologyId"] = job["geology"]["geologyId"]
    files = [request.name, "groundwater-summary.json", "groundwater-field.csv", "groundwater-budget.csv",
             "groundwater.hds", "groundwater.cbc", "groundwater-native.log"]
    if (shape[0] == 1 and 8 <= shape[1] <= 24 and 8 <= shape[2] <= 24
            and set(job["fixedHeads"]) == {"west", "east"}
            and not wells and transport is None and "geology" not in job
            and job["fixedHeads"]["west"] > job["fixedHeads"]["east"]):
        reference = {"schema": "panai.groundwater-head-reference.v1", "domainId": domain,
                     "solverVersion": version, "grid": job["grid"], "fixedHeads": job["fixedHeads"],
                     "conductivityMS": [axis[0].tolist() for axis in coefficients[:2]],
                     "headM": heads[0].tolist()}
        filename = "groundwater-head-reference.json"
        Path(filename).write_text(json.dumps(reference, allow_nan=False, separators=(",", ":")), encoding="utf-8")
        files.append(filename)
    if pumps is not None:
        summary["dewateringPower"] = pumping_result(domain, pumps, heads, budget, density)
        files.append("groundwater-electrical-load.json")
    if transport:
        summary["chlorideTransport"], transport_files = read_transport(
            flopy, domain, transport, shape, dx, dy, thickness, layer_tops, wells)
        files.extend(transport_files)
    Path("groundwater-summary.json").write_text(json.dumps(summary, indent=2, allow_nan=False), encoding="utf-8")
    return {**summary, "files": files}
