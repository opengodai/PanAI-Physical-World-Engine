"""Isobaric equilibrium of a registered CALPHAD alloy database."""
import csv
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import runpy

validation = runpy.run_path(str(Path(__file__).with_name("physical_ai_tank_loop.py")))
record, scalar, integer, unique_object = (
    validation[name] for name in ("record", "scalar", "integer", "unique_object")
)


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
        raise ValueError("Expected a stable alloy or database ID")
    return value


def registered_database(database_id):
    registry = Path(os.environ["PANAI_CALPHAD_REGISTRY"]).resolve(strict=True)
    with registry.open("rb") as stream:
        entries = stream.read(131073)
    if len(entries) > 131072:
        raise ValueError("The CALPHAD registry is too large")
    entries = json.loads(entries, object_pairs_hook=unique_object)
    if not isinstance(entries, dict) or database_id not in entries:
        raise ValueError("Unknown registered CALPHAD database")
    entry = record(entries[database_id], ("file", "sha256", "source", "license", "temperatureRangeK", "liquidPhases"))
    relative = Path(entry["file"])
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() != ".tdb":
        raise ValueError("Expected a local registry-relative TDB file")
    path = (registry.parent / relative).resolve(strict=True)
    if registry.parent not in path.parents or not path.is_file():
        raise ValueError("CALPHAD database escaped its registry directory")
    if not all(isinstance(entry[key], str) and 0 < len(entry[key]) <= 512 for key in ("source", "license")):
        raise ValueError("A database registry entry requires source and license metadata")
    with path.open("rb") as stream:
        contents = stream.read(2097153)
    if len(contents) > 2097152 or hashlib.sha256(contents).hexdigest() != entry["sha256"]:
        raise ValueError("CALPHAD database exceeds its size limit or its checksum changed")
    bounds = entry["temperatureRangeK"]
    if not isinstance(bounds, list) or len(bounds) != 2:
        raise ValueError("Expected the database temperature range in kelvin")
    minimum = scalar(bounds[0], 1, 5999)
    maximum = scalar(bounds[1], minimum, 6000)
    liquid = entry["liquidPhases"]
    if (not isinstance(liquid, list) or not 1 <= len(liquid) <= 16 or
            any(not isinstance(name, str) or not re.fullmatch(r"[A-Z0-9_]{1,48}", name) for name in liquid)):
        raise ValueError("Expected the registry's liquid phase names")
    return entry, contents, minimum, maximum, set(liquid)


def conditions(job, minimum, maximum):
    composition = job["compositionMoleFractions"]
    if (not isinstance(composition, dict) or not 2 <= len(composition) <= 5 or
            any(not re.fullmatch(r"[A-Z]{1,2}", name) or name == "VA" for name in composition)):
        raise ValueError("Provide 2 to 5 element mole fractions")
    fractions = {name: scalar(value, 1e-6, 1) for name, value in composition.items()}
    if not math.isclose(math.fsum(fractions.values()), 1., abs_tol=1e-9, rel_tol=0):
        raise ValueError("Element mole fractions must sum to one")
    grid = job["temperaturesK"]
    if not isinstance(grid, list) or not 2 <= len(grid) <= 128:
        raise ValueError("Provide 2 to 128 temperatures in kelvin")
    temperatures = [scalar(value, minimum, maximum) for value in grid]
    if any(b <= a for a, b in zip(temperatures, temperatures[1:])):
        raise ValueError("Temperatures must be strictly increasing")
    return fractions, temperatures, scalar(job["pressurePa"], 100, 1e8)


def equilibrium_rows(eq, temperatures, fractions, weights):
    # Remove singleton pressure and composition axes, retaining temperature and phase slots.
    data = eq.squeeze(drop=True)
    if data.coords["T"].values.tolist() != temperatures:
        raise RuntimeError("Equilibrium temperatures differ from the requested grid")
    phase = data.Phase.transpose("T", "vertex").values
    amount = data.NP.transpose("T", "vertex").values
    composition = data.X.sel(component=list(fractions)).transpose("T", "vertex", "component").values
    gibbs = data.GM.transpose("T").values
    for index, temperature in enumerate(temperatures):
        active = []
        for label, fraction, mole in zip(phase[index], amount[index], composition[index], strict=True):
            if not label:
                if math.isfinite(fraction) and fraction != 0:
                    raise RuntimeError(f"Unnamed phase has nonzero amount at {temperature} K")
                continue
            fraction = scalar(float(fraction), -1e-9, 1 + 1e-8)
            mole = [scalar(float(value), -1e-9, 1 + 1e-8) for value in mole]
            if not math.isclose(math.fsum(mole), 1., rel_tol=0, abs_tol=1e-7):
                raise RuntimeError(f"Phase composition did not close at {temperature} K")
            mass = max(0., fraction) * math.fsum(x * weight for x, weight in zip(mole, weights, strict=True))
            active.append((str(label), max(0., fraction), mass, mole))
        total = math.fsum(item[1] for item in active)
        error = max(abs(math.fsum(fraction * mole[n] for _, fraction, _, mole in active) - value)
                    for n, value in enumerate(fractions.values()))
        if not math.isfinite(gibbs[index]) or abs(total - 1) > 1e-6 or error > 1e-6:
            raise RuntimeError(f"Equilibrium failed to conserve phase or element amounts at {temperature} K")
        yield temperature, float(gibbs[index]), active, max(abs(total - 1), error)


def run_job(_backend, _device, request):
    from pycalphad import Database, equilibrium, variables as v
    from pycalphad.core.utils import filter_phases

    job = record(json.loads(request.read_bytes(), object_pairs_hook=unique_object),
                 ("schemaVersion", "materialId", "databaseId", "compositionMoleFractions",
                  "temperaturesK", "pressurePa"))
    integer(job["schemaVersion"], 1, 1)
    material = identifier(job["materialId"])
    database_id = identifier(job["databaseId"])
    entry, contents, low, high, liquid = registered_database(database_id)
    fractions, temperatures, pressure = conditions(job, low, high)
    # Match the upstream text-file reader's universal newline handling after hashing raw bytes.
    database = Database.from_file(io.StringIO(contents.decode("utf-8"), newline=None), fmt="tdb")
    if not set(fractions) <= database.elements or not liquid <= database.phases.keys():
        raise ValueError("The registered database lacks a requested element or declared liquid phase")
    weights = [scalar(database.refstates[name]["mass"], .01, 350) for name in fractions]
    components = [*fractions, "VA"] if "VA" in database.elements else list(fractions)
    phases = sorted(filter_phases(database, components))
    if not liquid.intersection(phases):
        raise ValueError("No registered liquid phase can represent the requested alloy")
    reference = max(fractions, key=fractions.get)
    state = {v.P: pressure, v.N: 1, v.T: temperatures,
             **{v.X(name): fraction for name, fraction in fractions.items() if name != reference}}
    eq = equilibrium(database, components, phases, state)

    curve = []
    found_phases = set()
    worst_error = 0.
    with (Path("phase-equilibrium.csv").open("x", newline="", encoding="utf-8") as phases_csv,
          Path("phase-instances.csv").open("x", newline="", encoding="utf-8") as instances_csv):
        totals = csv.writer(phases_csv)
        totals.writerow(["temperatureK", "gibbsJPerMol", "liquidMassFraction", *[f"moleFraction_{p}" for p in phases]])
        rows = csv.writer(instances_csv)
        rows.writerow(["temperatureK", "phase", "phaseInstance", "moleFraction", "massFraction",
                       *[f"X_{name}" for name in fractions]])
        for temperature, gibbs, active, error in equilibrium_rows(eq, temperatures, fractions, weights):
            mass = math.fsum(item[2] for item in active)
            part = math.fsum(value for label, _, value, _ in active if label in liquid) / mass
            phase_amounts = dict.fromkeys(phases, 0.)
            for index, (label, fraction, weight, mole) in enumerate(active, 1):
                rows.writerow([temperature, label, index, fraction, weight / mass, *mole])
                phase_amounts[label] += fraction
                found_phases.add(label)
            totals.writerow([temperature, gibbs, part, *phase_amounts.values()])
            curve.append({"temperatureK": temperature, "liquidMassFraction": part})
            worst_error = max(worst_error, error)
    provenance = {"databaseId": database_id, "databaseSha256": entry["sha256"],
                  "databaseSource": entry["source"], "databaseLicense": entry["license"]}
    result = {"schema": "panai.alloy-liquid-curve.v1", "materialId": material, **provenance,
              "compositionMoleFractions": fractions, "pressurePa": pressure, "points": curve}
    with Path("liquid-fraction.json").open("x", encoding="utf-8") as stream:
        json.dump(result, stream, allow_nan=False, separators=(",", ":"))
    files = [request.name, "phase-equilibrium.csv", "phase-instances.csv", "liquid-fraction.json"]
    amounts = [point["liquidMassFraction"] for point in curve]
    full_range = amounts[0] <= 1e-9 and amounts[-1] >= 1 - 1e-9
    usable_for_casting = full_range and all(b + 1e-9 >= a for a, b in zip(amounts, amounts[1:]))
    if usable_for_casting:
        # Suppress solver-scale endpoint noise without moving any temperature knot.
        previous = 0.
        with Path("casting-liquid-curve.txt").open("x", encoding="utf-8") as stream:
            stream.write("PANAI_LIQUID_MASS_CURVE 1\n")
            for temperature, value in zip(temperatures, amounts, strict=True):
                value = 0. if value <= 1e-9 else 1. if value >= 1 - 1e-9 else value
                previous = max(previous, value)
                stream.write(f"{temperature:.17g} {previous:.17g}\n")
        files.append("casting-liquid-curve.txt")
    return {"materialId": material, **provenance, "temperatureSamples": len(curve),
            "phaseNames": sorted(found_phases), "pressurePa": pressure, "maximumMassBalanceResidual": worst_error,
            "firstLiquidMassFraction": curve[0]["liquidMassFraction"], "lastLiquidMassFraction": curve[-1]["liquidMassFraction"],
            "castingCurveAvailable": usable_for_casting, "files": files}
