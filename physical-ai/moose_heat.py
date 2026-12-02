"""Run the MOOSE transient finite-element heat equation on a bounded slab."""

import csv
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def run_job(_backend, _device, request):
    world = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    record, scalar = world["record"], world["scalar"]
    job = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    record(job, ("schemaVersion", "assetId", "lengthM", "elements", "diffusivityM2S", "initialTemperatureK",
                 "leftTemperatureK", "rightTemperatureK", "probeM", "stepSeconds", "steps"))
    asset = job["assetId"]
    if (type(job["schemaVersion"]) is not int or job["schemaVersion"] != 1
            or not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset)):
        raise ValueError("Expected MOOSE heat schema version 1 and a world asset ID")
    elements, steps = job["elements"], job["steps"]
    if type(elements) is not int or not 4 <= elements <= 512 or type(steps) is not int or not 1 <= steps <= 600:
        raise ValueError("Use 4 to 512 elements and 1 to 600 fixed time steps")
    length = scalar(job["lengthM"], 1e-5, 1e4)
    probe = scalar(job["probeM"], 0, length)
    dt = scalar(job["stepSeconds"], 1e-5, 86400.)
    diffusivity = scalar(job["diffusivityM2S"], 1e-12, 100.)
    initial, left, right = (scalar(job[field], 1., 5000.) for field in
                            ("initialTemperatureK", "leftTemperatureK", "rightTemperatureK"))

    deck = "moose-slab.i"
    Path(deck).write_text(f"""[Mesh]
  type = GeneratedMesh
  dim = 1
  nx = {elements}
  xmin = 0
  xmax = {length:.17g}
[]
[Variables]
  [temperature]
    initial_condition = {initial:.17g}
  []
[]
[Kernels]
  [time]
    type = TimeDerivative
    variable = temperature
  []
  [diffusion]
    type = MatDiffusion
    variable = temperature
    diffusivity = {diffusivity:.17g}
  []
[]
[BCs]
  [left]
    type = DirichletBC
    variable = temperature
    boundary = left
    value = {left:.17g}
  []
  [right]
    type = DirichletBC
    variable = temperature
    boundary = right
    value = {right:.17g}
  []
[]
[Executioner]
  type = Transient
  solve_type = NEWTON
  dt = {dt:.17g}
  num_steps = {steps}
  nl_abs_tol = 1e-10
  nl_rel_tol = 1e-10
  petsc_options_iname = '-pc_type'
  petsc_options_value = 'lu'
[]
[Postprocessors]
  [probe_temperature]
    type = PointValue
    variable = temperature
    point = '{probe:.17g} 0 0'
    execute_on = 'INITIAL TIMESTEP_END'
  []
[]
[Outputs]
  [samples]
    type = CSV
    file_base = moose-native
    precision = 17
    execute_on = 'INITIAL TIMESTEP_END'
  []
[]
""", encoding="utf-8")
    executable = Path(os.environ.get("PANAI_MOOSE_EXECUTABLE") or Path(__file__).with_name("moose-opt"))
    env = dict(os.environ, OMP_NUM_THREADS="1")
    log = "moose-solver.log"
    with Path(log).open("xb") as stream:
        result = subprocess.run([executable, "-i", deck], stdout=stream, stderr=subprocess.STDOUT,
                                env=env, timeout=120, check=False)
    if result.returncode != 0:
        with Path(log).open("rb") as stream:
            stream.seek(max(0, Path(log).stat().st_size - 2000))
            message = stream.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Native MOOSE failed ({result.returncode})\n{message}")
    native = "moose-native.csv"
    with Path(native).open(newline="", encoding="utf-8") as stream:
        rows = [(float(row["time"]), float(row["probe_temperature"])) for row in csv.DictReader(stream)]
    if len(rows) != steps + 1 or any(not math.isclose(time, i * dt, rel_tol=1e-9, abs_tol=1e-10)
                                     or not math.isfinite(value) or not 0 <= value <= 1e5
                                     for i, (time, value) in enumerate(rows)):
        raise ValueError("MOOSE output does not match the declared fixed-step temperature clock")

    output = "moose-temperature.csv"
    with Path(output).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("timeSeconds", "temperatureK"))
        writer.writerows((i * dt, value) for i, (_, value) in enumerate(rows))
    with executable.open("rb") as stream:
        solver = hashlib.file_digest(stream, "sha256").hexdigest()
    return {"assetId": asset, "probeM": probe, "solver": "MOOSE", "solverSha256": solver,
            "samples": len(rows), "endTemperatureK": rows[-1][1], "files": [request.name, deck, native, output, log]}
