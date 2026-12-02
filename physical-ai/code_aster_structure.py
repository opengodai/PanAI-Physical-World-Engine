"""Read and execute a restricted, digest-pinned Code_Aster displacement case."""

import ast
import hashlib
import json
import math
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile


COMMANDS = {"DEBUT", "LIRE_MAILLAGE", "AFFE_MODELE", "DEFI_MATERIAU", "AFFE_MATERIAU",
            "AFFE_CARA_ELEM", "AFFE_CHAR_MECA", "MECA_STATIQUE", "IMPR_RESU", "FIN"}
IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}")


def restricted_deck(text):
    if len(text) > 65536:
        raise ValueError("Oversized Code_Aster structural command deck")
    tree = ast.parse(text)
    variables = set()
    methods = []

    def value(node, depth=0):
        if depth > 12:
            raise ValueError("Excessive Code_Aster command nesting")
        if isinstance(node, ast.Name) and node.id in variables:
            return
        if isinstance(node, ast.Constant):
            item = node.value
            if type(item) in (int, float) and -1e30 <= item <= 1e30:
                return
            if isinstance(item, str) and re.fullmatch(r"[A-Za-z0-9_ .-]{1,128}", item):
                return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            if isinstance(node.operand, ast.Constant) and type(node.operand.value) in (float, int):
                return value(node.operand, depth + 1)
        if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) <= 200:
            for child in node.elts:
                value(child, depth + 1)
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_F":
            keywords(node, depth + 1)
            return
        raise ValueError("Code_Aster input contains expressions outside the structural subset")

    def keywords(call, depth=0):
        if (call.args or len(call.keywords) > 32 or any(not item.arg or not IDENTIFIER.fullmatch(item.arg)
                                                        for item in call.keywords)):
            raise ValueError("Code_Aster commands require named arguments")
        fields = {item.arg: item.value for item in call.keywords}
        if len(fields) != len(call.keywords):
            raise ValueError("Repeated Code_Aster command argument")
        for child in fields.values():
            value(child, depth)
        return fields

    for statement in tree.body:
        target = None
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name):
            target = statement.targets[0].id
        elif not isinstance(statement, ast.Expr):
            raise ValueError("Only direct Code_Aster commands and result assignments are accepted")
        call = statement.value
        if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id not in COMMANDS:
            raise ValueError("Unsupported Code_Aster structural command")
        command = call.func.id
        params = keywords(call)
        if command == "DEBUT" and (set(params) - {"PAR_LOT"} or params and ast.literal_eval(params["PAR_LOT"]) != "NON"):
            raise ValueError("Unsupported Code_Aster study initialization")
        if command == "LIRE_MAILLAGE" and {key: ast.literal_eval(item) for key, item in params.items()} != {
                "FORMAT": "MED", "UNITE": 20}:
            raise ValueError("The deck must read only MED unit 20")
        if command == "IMPR_RESU":
            if (set(params) != {"FORMAT", "UNITE", "RESU"} or ast.literal_eval(params["FORMAT"]) != "MED"
                    or ast.literal_eval(params["UNITE"]) != 80 or not isinstance(params["RESU"], ast.Call)):
                raise ValueError("The deck must write only displacement MED unit 80")
            result = keywords(params["RESU"])
            if (set(result) != {"RESULTAT", "NOM_CHAM", "NOM_CHAM_MED"}
                    or ast.literal_eval(result["NOM_CHAM"]) != ("DEPL",)
                    or ast.literal_eval(result["NOM_CHAM_MED"]) != ("Bld_DISP",)):
                raise ValueError("The deck must publish one Bld_DISP displacement field")
        if command == "FIN" and params:
            raise ValueError("Unsupported Code_Aster finalization arguments")
        side_effect = command in {"DEBUT", "IMPR_RESU", "FIN"}
        if (target is None) != side_effect:
            raise ValueError("Unexpected result assignment in Code_Aster command deck")
        if target:
            if not IDENTIFIER.fullmatch(target) or target in variables or target in COMMANDS or target == "_F":
                raise ValueError("Invalid Code_Aster result name")
            variables.add(target)
        methods.append(command)
    required = ("DEBUT", "LIRE_MAILLAGE", "MECA_STATIQUE", "IMPR_RESU", "FIN")
    if (not methods or methods[0] != "DEBUT" or methods[-1] != "FIN"
            or any(methods.count(method) != 1 for method in required)
            or [methods.index(method) for method in required] != sorted(methods.index(method) for method in required)):
        raise ValueError("The deck lacks the expected Code_Aster linear structural sequence")


READ_MED = """
import json, sys
import medcoupling as med
import numpy as np
path = sys.argv[1]
mesh, = med.GetMeshNames(path)
iteration, order = med.GetNodeFieldIterations(path, mesh, "Bld_DISP")[-1]
field = med.ReadFieldNode(path, mesh, 0, "Bld_DISP", iteration, order)
values = field.getArray().toNumPyArray()
coordinates = field.getMesh().getCoords().toNumPyArray()
if not 1 <= len(values) <= 100000 or values.shape[1] < 3 or len(values) != len(coordinates):
    raise ValueError("Unexpected displacement mesh shape")
if not np.isfinite(values).all() or not np.isfinite(coordinates).all():
    raise ValueError("Nonfinite displacement field")
print(json.dumps({"nodeCount":len(values),"maximumTranslationM":float(np.linalg.norm(values[:,:3],axis=1).max())}))
"""


def solve_structure(executable, deck, mesh, result, log_name):
    temp = result.parent
    env = dict(os.environ, OMP_NUM_THREADS="1", PATH=str(executable.parent) + os.pathsep + os.environ.get("PATH", os.defpath))
    native = temp / "structure.export"
    if any(character.isspace() for character in str(temp)):
        raise ValueError("Code_Aster export requires a work path without whitespace")
    native.write_text(f"P time_limit 90\nP memory_limit 1024\nP mpi_nbcpu 1\nP ncpus 1\n"
                      f"F comm {deck} D 1\nF mmed {mesh} D 20\nF rmed {result} R 80\n", encoding="utf-8")
    with Path(log_name).open("xb") as log:
        process = subprocess.run([executable, "--no-mpi", "--workdir", temp / "work", native],
                                 stdout=log, stderr=subprocess.STDOUT, env=env, timeout=110, check=False)
    if process.returncode or not result.is_file() or not 1 <= result.stat().st_size <= 64 * 1024 * 1024:
        raise ValueError("Code_Aster did not produce a valid structural displacement artifact")
    readback = subprocess.check_output([executable.with_name("python"), "-I", "-B", "-c", READ_MED, result],
                                      env=env, text=True, timeout=30)
    native_log = Path(log_name).read_text(encoding="utf-8", errors="replace")
    status = re.findall(r"DIAGNOSTIC JOB\s*:\s*([^\n]+)", native_log)
    if not status:
        raise ValueError("Code_Aster did not report a structural job diagnostic")
    return {"nativeDiagnostic": status[-1].strip(), **json.loads(readback)}


def run_job(_backend, _device, request):
    here = Path(__file__).parent
    world = runpy.run_path(str(here / "physical_ai_world.py"))
    case = json.loads(request.read_bytes(), object_pairs_hook=world["unique_object"])
    world["record"](case, ("schemaVersion", "assetId", "modelId", "frameId", "sourceSha256", "deckFile",
                           "deckSha256", "meshFile", "meshSha256"))
    if type(case["schemaVersion"]) is not int or case["schemaVersion"] != 1:
        raise ValueError("Expected Code_Aster structure schema version 1")
    for key, extension in (("deckFile", "comm"), ("meshFile", "med")):
        if not isinstance(case[key], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\." + extension, case[key]):
            raise ValueError("Select .comm and .med basenames from aster-inputs")
    for key in ("deckSha256", "meshSha256", "sourceSha256"):
        if not isinstance(case[key], str) or not re.fullmatch(r"[a-f0-9]{64}", case[key]):
            raise ValueError("Expected lowercase SHA-256 values")
    identity = hashlib.sha256((case["deckSha256"] + case["meshSha256"]).encode("ascii")).hexdigest()
    if identity != case["sourceSha256"]:
        raise ValueError("The combined command and mesh checksum does not match the world model")
    snapshot = runpy.run_path(str(here / "physical_ai_lidar_map.py"))["snapshot"]
    directory = Path(os.environ["PANAI_PHYSICAL_AI_PROJECT_ROOT"]) / "aster-inputs"
    executable = Path(os.environ.get("PANAI_CODE_ASTER_EXECUTABLE") or here / "run_aster")
    log_name = "aster-structure.log"
    with tempfile.TemporaryDirectory(prefix=".aster-", dir=".") as folder:
        temp = Path(folder).resolve()
        deck, mesh, result = (temp / name for name in ("source.comm", "source.med", "displacement.rmed"))
        snapshot(directory, case["deckFile"], deck, case["deckSha256"], 65536)
        snapshot(directory, case["meshFile"], mesh, case["meshSha256"], 64 * 1024 * 1024)
        restricted_deck(deck.read_text(encoding="utf-8"))
        metrics = solve_structure(executable, deck, mesh, result, log_name)
        for path in (deck, mesh, result):
            path.rename(path.name)
    info = {"schema": "panai.aster-displacement-field.v1", "assetId": case["assetId"], "modelId": case["modelId"],
            "frameId": case["frameId"], "sourceSha256": identity,
            "displacementFile": result.name, **metrics}
    receipt = "aster-displacement.json"
    Path(receipt).write_text(json.dumps(info, allow_nan=False), encoding="utf-8")
    return {**info, "files": [request.name, deck.name, mesh.name, result.name, log_name, receipt]}
