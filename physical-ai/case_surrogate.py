"""Train and verify bounded offline surrogates against PanAI reference solvers."""

import argparse
import csv
from contextlib import chdir
import hashlib
from itertools import product
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
from scipy.stats import qmc

import board_thermal

ROOT = Path(__file__).resolve().parents[1]
FRAME_DIRECTORY = ROOT / "cae" / "advanced"
if str(FRAME_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(FRAME_DIRECTORY))
FRAME_SECTION = (.0093, 6.2e-5, 2.0e-5, 3.4e-7)
FRAME_BOUNDS = {
    "spanM": (3., 7.), "leftHeightM": (2.5, 5.), "rightHeightM": (2.5, 5.),
    "frameSectionScale": (.7, 1.4), "horizontalNPerM": (-700., 700.), "verticalNPerM": (-1400., -300.),
}
THERMAL_BOUNDS = {
    "boardWidthMm": (50., 110.), "boardLengthMm": (65., 130.), "ambientC": (15., 42.),
    "convectionWPerM2K": (12., 45.), "couplingWPerK": (.08, .40),
    "sourceAW": (.2, 2.4), "sourceBW": (.1, 1.3), "pulseWindows": (3., 10.),
}
DOMAINS = {"frame": FRAME_BOUNDS, "board": THERMAL_BOUNDS}
THRESHOLD = {"frame": .10, "board": .05}
UNIT = {"frame": "mm", "board": "degC"}
THERMAL_STEP = .25
THERMAL_STEPS = 16
DEGREE = 5
POWERS = [indices for indices in product(range(DEGREE + 1), repeat=3) if sum(indices) <= DEGREE]
SCHEMA = "panai.case-surrogates.v1"


def native_frame(case):
    from ifc_building_frame import solve

    span, left_height, right_height = (case[k] for k in ("spanM", "leftHeightM", "rightHeightM"))
    left = np.array([0., 0., left_height])
    right = np.array([span, 0., right_height])
    x = (right-left)/np.linalg.norm(right-left)
    y = np.array([0., 1., 0.])
    columns = np.column_stack(([0., 0., 1.], y, [-1., 0., 0.]))
    beam = np.column_stack((x, y, np.cross(x, y)))
    section = tuple(v * case["frameSectionScale"] for v in FRAME_SECTION)
    members = {"left": (np.zeros(3), left, columns, section),
               "right": (np.array([span, 0., 0.]), right, columns, section),
               "roof": (left, right, beam, section)}
    joints = [(("left", 1.), ("roof", 0.)), (("right", 1.), ("roof", 1.))]
    load = {"roof": [case["horizontalNPerM"], 0., case["verticalNPerM"]]}
    result = solve(members, joints, [("left", 0.), ("right", 0.)], load, .5)
    return 1000. * np.array([result["members"][key][-1]["translationM"] for key in ("left", "right")])


def frame_features(case):
    normalized = [(2*case[key]-low-high)/(high-low)
                  for key, (low, high) in list(FRAME_BOUNDS.items())[:3]]
    geometry = np.array([np.prod(np.power(normalized, indices)) for indices in POWERS])
    loads = np.array([case["horizontalNPerM"], case["verticalNPerM"]])
    return np.outer(loads / (1000. * case["frameSectionScale"]), geometry).ravel()


def board_inputs(case):
    width_m = case["boardWidthMm"] / 1000
    length_m = case["boardLengthMm"] / 1000
    area = width_m * length_m
    weights = np.array([.46, .54])
    capacity = 540. * area * weights
    convection = 2 * case["convectionWPerM2K"] * area * weights
    pulse = round(case["pulseWindows"])
    watts = np.zeros((THERMAL_STEPS, 2))
    watts[:pulse, 0] = case["sourceAW"]
    watts[2:min(pulse+4, THERMAL_STEPS), 1] = case["sourceBW"]
    return capacity, convection, watts


def native_board(case, workspace):
    capacity, convection, watts = board_inputs(case)
    ambient = case["ambientC"]
    names = ["a", "b"]
    request = {
        "schemaVersion": 1, "boardId": "board-surrogate-case", "ambientC": ambient,
        "nodes": [{"id": name, "initialC": ambient, "capacityJPerK": float(c),
                   "ambientConductanceWPerK": float(g)}
                  for name, c, g in zip(names, capacity, convection, strict=True)],
        "links": [{"from": "a", "to": "b", "conductanceWPerK": case["couplingWPerK"]}],
        "heat": {"stepSeconds": THERMAL_STEP, "steps": THERMAL_STEPS,
                 "sources": [{"id": name, "nodeId": name,
                              "energyJ": (THERMAL_STEP * watts[:, index]).tolist()}
                             for index, name in enumerate(names)]},
    }
    with TemporaryDirectory(prefix="board-reference-", dir=workspace) as directory:
        with chdir(directory):
            path = Path("input.json")
            path.write_text(json.dumps(request, allow_nan=False))
            board_thermal.run_job("board-thermal", "cpu", path)
            with Path("board-thermal-temperatures.csv").open(newline="") as stream:
                rows = csv.reader(stream)
                next(rows)
                return np.array([[float(value) for value in row[1:]] for row in rows])


def board_system(case):
    capacity, convection, watts = board_inputs(case)
    coupling = case["couplingWPerK"]
    conductance = np.diag(convection) + coupling * np.array([[1., -1.], [-1., 1.]])
    matrix = -THERMAL_STEP * conductance / capacity[:, None]
    bases = np.array([np.linalg.matrix_power(matrix, p) for p in range(DEGREE + 1)])
    return capacity, convection, bases, THERMAL_STEP * watts / capacity


def board_features(bases, previous, drive):
    return np.concatenate((bases[1:] @ previous, bases @ drive), axis=0).T


def samples(kind, count, seed):
    bounds = DOMAINS[kind]
    rows = qmc.LatinHypercube(d=len(bounds), seed=seed).random(count)
    for row in rows:
        case = {key: float(low + v*(high-low)) for (key, (low, high)), v in zip(bounds.items(), row, strict=True)}
        if kind == "board":
            case["pulseWindows"] = float(round(case["pulseWindows"]))
        yield case


def reference(kind, case, workspace):
    return native_frame(case) if kind == "frame" else native_board(case, workspace)


def digest(document):
    return hashlib.sha256(json.dumps(document, sort_keys=True, allow_nan=False).encode()).hexdigest()


def validate_case(kind, case):
    bounds = DOMAINS[kind]
    if not isinstance(case, dict) or case.keys() != bounds.keys() or any(
        type(v) not in (int, float) or not np.isfinite(v) for v in case.values()
    ):
        raise ValueError(f"Expected finite numerical fields: {', '.join(bounds)}")
    if kind == "board" and (
        min(case[k] for k in ("boardWidthMm", "boardLengthMm", "couplingWPerK")) <= 0
        or min(case[k] for k in ("convectionWPerM2K", "sourceAW", "sourceBW")) < 0
        or not 1 <= case["pulseWindows"] <= THERMAL_STEPS or case["pulseWindows"] % 1 != 0
    ):
        raise ValueError("Board needs positive dimensions and coupling, passive heat inputs and a valid pulse length")
    if kind == "frame" and min(case[k] for k in list(FRAME_BOUNDS)[:4]) <= 0:
        raise ValueError("Frame geometry and section scale must be positive")


def train(workspace):
    models = {}
    for kind, count in (("frame", 150), ("board", 64)):
        features, targets, identities = [], [], []
        for case in samples(kind, count, seed=872):
            value = reference(kind, case, workspace)
            identities.append(digest(case))
            if kind == "frame":
                features.append(frame_features(case)[None])
                targets.append(value.reshape(1, -1))
            else:
                _, _, bases, drive = board_system(case)
                prior = value[:-1] - case["ambientC"]
                features.extend(board_features(bases, state, power) for state, power in zip(prior, drive, strict=True))
                targets.append(np.diff(value, axis=0).ravel())
        fit = np.linalg.lstsq(np.concatenate(features), np.concatenate(targets), rcond=1e-10)[0]
        models[kind] = {"coefficients": fit.tolist(), "trainingCaseSha256": identities}
    return {"schema": SCHEMA, "trainingSeed": 872, "models": models}


def estimate(kind, case, model):
    coefficients = np.array(model["models"][kind]["coefficients"])
    shape = (2*len(POWERS), 6) if kind == "frame" else (2*DEGREE+1,)
    if coefficients.shape != shape or not np.isfinite(coefficients).all():
        raise ValueError("Invalid frozen predictor coefficients")
    if kind == "frame":
        return (frame_features(case) @ coefficients).reshape(2, 3)
    capacity, _, bases, drive = board_system(case)
    state = np.zeros(2)
    history = [state]
    for power in drive:
        state = state + board_features(bases, state, power) @ coefficients
        history.append(state)
    field = np.asarray(history)
    # Nodes cannot lose temperature below ambient or collectively store more than the input.
    if field.min() < -1e-6 or np.any(field @ capacity > np.r_[0., np.cumsum(drive @ capacity)] + 1e-6):
        raise ValueError("Predicted board temperatures violate passive energy bounds")
    return case["ambientC"] + field


def choose(kind, case, model, workspace, compare=False, fallback=False, tolerance=None):
    validate_case(kind, case)
    tolerance = THRESHOLD[kind] if tolerance is None else tolerance
    in_domain = all(low <= case[key] <= high for key, (low, high) in DOMAINS[kind].items())
    predicted, error, reason = None, None, None
    if in_domain:
        try:
            predicted = estimate(kind, case, model)
        except ValueError as exc:
            reason = str(exc)
    else:
        reason = "outside-training-domain"
    native = reference(kind, case, workspace) if compare or (reason and fallback) else None
    if predicted is not None and native is not None:
        error = float(np.max(np.abs(predicted-native)))
        if error > tolerance:
            reason = "reference-error-exceeds-tolerance"
    if reason:
        selected = native if fallback else None
    else:
        selected = predicted
    source = ("reference" if reason else "surrogate") if selected is not None else "rejected"
    axes = ({"locations": ["left-column-top", "right-column-top"], "components": ["x", "y", "z"]}
            if kind == "frame" else {"stepS": THERMAL_STEP, "nodes": ["a", "b"], "firstTimeS": 0.})
    return {"source": source, "comparedWithReference": predicted is not None and native is not None,
            "reason": reason, "maximumError": error, "tolerance": tolerance, "unit": UNIT[kind],
            "caseSha256": digest(case), "axes": axes,
            "values": selected.tolist() if selected is not None else None}


def verify(model, workspace):
    report = {}
    for kind in DOMAINS:
        cases = list(samples(kind, 24, seed=2913))
        seen = set(model["models"][kind]["trainingCaseSha256"])
        for case in cases:
            assert digest(case) not in seen
        rows = [choose(kind, case, model, workspace, compare=True) for case in cases]
        assert all(row["source"] == "surrogate" for row in rows), rows
        outside = dict(cases[0])
        key = next(iter(DOMAINS[kind]))
        outside[key] = 1.10 * DOMAINS[kind][key][1]
        rejected = choose(kind, outside, model, workspace)
        recovered = choose(kind, outside, model, workspace, compare=True, fallback=True)
        strict = choose(kind, cases[0], model, workspace, compare=True, fallback=True, tolerance=1e-12)
        assert rejected["source"] == "rejected" and rejected["reason"] == "outside-training-domain"
        assert recovered["source"] == "reference" and recovered["reason"] == "outside-training-domain"
        assert strict["source"] == "reference" and strict["reason"] == "reference-error-exceeds-tolerance"
        errors = [row["maximumError"] for row in rows]
        report[kind] = {"heldOutSeed": 2913, "cases": cases, "results": rows, "unit": UNIT[kind],
                        "meanMaximumError": float(np.mean(errors)), "worstMaximumError": max(errors),
                        "outOfDomainCase": outside, "outOfDomainRejected": rejected,
                        "outOfDomainFallback": recovered, "errorFallback": strict}
    return report


def read_model(path):
    document = json.loads(path.read_text())
    if document.get("schema") != SCHEMA:
        raise ValueError("Unrecognized surrogate artifact")
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    fit = commands.add_parser("train")
    fit.add_argument("output", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("model", type=Path)
    check.add_argument("output", type=Path)
    predict = commands.add_parser("predict")
    predict.add_argument("model", type=Path)
    predict.add_argument("kind", choices=DOMAINS)
    predict.add_argument("input", type=Path)
    predict.add_argument("output", type=Path)
    predict.add_argument("--compare", action="store_true")
    predict.add_argument("--fallback", action="store_true")
    args = parser.parse_args()
    workspace = args.output.resolve().parent
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.command == "train":
        result = train(workspace)
    else:
        model = read_model(args.model)
        if args.command == "verify":
            result = verify(model, workspace)
        else:
            case = json.loads(args.input.read_text())
            result = choose(args.kind, case, model, workspace, args.compare, args.fallback)
        result["modelSha256"] = hashlib.sha256(args.model.read_bytes()).hexdigest()
    with args.output.open("x") as stream:
        json.dump(result, stream, indent=2, allow_nan=False)
        stream.write("\n")
    if result.get("source") == "rejected":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
