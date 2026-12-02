"""Solve a bounded steady heat field using the native Code_Aster runtime."""

import csv
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess


def deck_text(length, width, nx, ny, conductivity, left, right, output):
    return f"""import json
from code_aster import CA
from code_aster.Commands import DEBUT, AFFE_MODELE, DEFI_MATERIAU, AFFE_MATERIAU
from code_aster.Commands import AFFE_CHAR_THER, DEFI_LIST_REEL, THER_LINEAIRE, FIN
from code_aster.Cata.Syntax import _F
from code_aster.Utilities.version import get_version

DEBUT()
mesh = CA.Mesh.buildRectangle(lx={length!r}, ly={width!r}, nx={nx}, ny={ny}, info=0)
model = AFFE_MODELE(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', MODELISATION='PLAN', PHENOMENE='THERMIQUE'))
material = DEFI_MATERIAU(THER=_F(LAMBDA={conductivity!r}, RHO_CP=1.0))
properties = AFFE_MATERIAU(MAILLAGE=mesh, AFFE=_F(TOUT='OUI', MATER=material))
boundary = AFFE_CHAR_THER(MODELE=model, TEMP_IMPO=(
    _F(GROUP_MA='LEFT', TEMP={left!r}), _F(GROUP_MA='RIGHT', TEMP={right!r})))
times = DEFI_LIST_REEL(VALE=0.0)
result = THER_LINEAIRE(MODELE=model, CHAM_MATER=properties, TYPE_CALCUL='STAT',
                       INCREMENT=_F(LIST_INST=times), EXCIT=_F(CHARGE=boundary))
field = result.getField('TEMP', result.getIndexes()[-1])
values, (nodes, components) = field.getValuesWithDescription(['TEMP'])
coordinates = mesh.getCoordinates()
with open({str(output)!r}, 'w', encoding='utf-8') as stream:
    json.dump({{'version': get_version(),
               'nodes': [[int(node), *map(float, coordinates[int(node)]), float(value)]
                         for node, value in zip(nodes, values, strict=True)]}}, stream, allow_nan=False)
FIN()
"""


def run_job(_backend, _device, request):
    validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_world.py")))
    record, scalar = validation["record"], validation["scalar"]
    case = json.loads(request.read_bytes(), object_pairs_hook=validation["unique_object"])
    record(case, ("schemaVersion", "assetId", "lengthM", "widthM", "elementsX", "elementsY",
                  "conductivityWmK", "leftTemperatureK", "rightTemperatureK"))
    asset = case["assetId"]
    if (type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1
            or not isinstance(asset, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", asset)):
        raise ValueError("Expected Code_Aster heat schema version 1 and a world asset ID")
    nx, ny = case["elementsX"], case["elementsY"]
    if type(nx) is not int or type(ny) is not int or not 2 <= nx <= 48 or not 1 <= ny <= 24:
        raise ValueError("Use 2 to 48 longitudinal and 1 to 24 transverse elements")
    length, width = (scalar(case[key], 1e-4, 1000.) for key in ("lengthM", "widthM"))
    conductivity = scalar(case["conductivityWmK"], 1e-5, 1e5)
    left, right = (scalar(case[key], 1., 5000.) for key in ("leftTemperatureK", "rightTemperatureK"))
    executable = Path(os.environ.get("PANAI_CODE_ASTER_EXECUTABLE") or Path(__file__).with_name("run_aster"))
    deck, native = Path("aster-slab.comm").absolute(), Path("aster-native-heat.json").absolute()
    deck.write_text(deck_text(length, width, nx, ny, conductivity, left, right, native), encoding="utf-8")
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env["PATH"] = str(executable.parent) + os.pathsep + env.get("PATH", os.defpath)
    log = Path("aster-solver.log")
    with log.open("xb") as stream:
        result = subprocess.run([executable, "--no-mpi", "--workdir", str(Path("aster-work").absolute()), deck],
                                stdout=stream, stderr=subprocess.STDOUT, env=env, timeout=120, check=False)
    if result.returncode:
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 2400))
            message = stream.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Native Code_Aster failed ({result.returncode})\n{message}")
    if native.stat().st_size > 262144:
        raise ValueError("Native Code_Aster temperature field exceeds its budget")
    result = json.loads(native.read_bytes())
    version, rows = result["version"], result["nodes"]
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", version):
        raise ValueError("Invalid Code_Aster runtime version")
    expected = (nx + 1) * (ny + 1)
    if len(rows) != expected or len({row[0] for row in rows}) != expected:
        raise ValueError("Code_Aster temperature field is missing native mesh nodes")
    if any(type(node) is not int or not all(math.isfinite(v) for v in (x, y, z, temperature))
           or not -1e-8 <= x <= length + 1e-8 or not -1e-8 <= y <= width + 1e-8
           for node, x, y, z, temperature in rows):
        raise ValueError("Native Code_Aster heat field contains invalid node data")
    error = max(abs(temperature - (left + (right - left) * x / length)) for _, x, _, _, temperature in rows)
    if error > 1e-4:
        raise ValueError("Native steady temperature field exceeds the analytical error bound")
    csv_file = "aster-temperature-field.csv"
    with Path(csv_file).open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(("nodeId", "xM", "yM", "zM", "temperatureK"))
        writer.writerows(rows)
    info = {"schema": "panai.aster-temperature-field.v1", "assetId": asset, "nativeVersion": version,
            "referenceFrame": "slab-local", "unit": "K", "nodeCount": expected,
            "maximumAnalyticalErrorK": error, "fieldFile": csv_file}
    port = "aster-temperature-field.json"
    Path(port).write_text(json.dumps(info, allow_nan=False), encoding="utf-8")
    return {**info, "files": [request.name, deck.name, native.name, log.name, csv_file, port]}
